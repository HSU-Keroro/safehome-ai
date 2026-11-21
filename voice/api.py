"""Loopback-only STT/TTS service for the SafeHome backend; no device execution."""
import asyncio
import io
import logging
import math
import os
import tempfile
import threading
import wave
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

logger = logging.getLogger(__name__)
MAX_BYTES = 6_000_000
MAX_SECONDS = 30
Identifier = Annotated[str, StringConstraints(pattern=r'^[A-Za-z0-9_-]{1,128}$')]


class SpeechInput(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')
    request_id: Identifier
    text: Annotated[str, StringConstraints(min_length=1, max_length=500, pattern=r'\S')]
    speed: Annotated[float, Field(ge=0.5, le=2.0, allow_inf_nan=False)] = 1.0


class Transcription(BaseModel):
    request_id: str
    text: str
    language: str


def failure(status, code, message):
    return JSONResponse(status_code=status, content={'error': {'code': code, 'message': message}},
                        headers={'Cache-Control': 'no-store'})


def validate_wav(data):
    """Bound decoded input before it reaches the native recognizer."""
    try:
        with wave.open(io.BytesIO(data), 'rb') as wav:
            rate, channels, frames = wav.getframerate(), wav.getnchannels(), wav.getnframes()
            if (wav.getcomptype() != 'NONE' or wav.getsampwidth() != 2 or
                    channels not in (1, 2) or rate not in (16000, 22050, 24000, 44100, 48000) or
                    frames <= 0 or frames / rate > MAX_SECONDS):
                raise ValueError('unsupported WAV')
            if len(wav.readframes(frames)) != frames * channels * 2:
                raise ValueError('truncated WAV')
    except (wave.Error, EOFError, OSError) as exc:
        raise ValueError('invalid WAV') from exc


class VoiceEngine:
    def __init__(self):
        from .local import SenseVoiceSTT
        from .vits import VitsTTS
        self.stt = SenseVoiceSTT(Path(os.environ['SAFEHOME_STT_MODEL_PATH']))
        self.tts = VitsTTS(Path(os.environ['SAFEHOME_TTS_MODEL_PATH']))

    def transcribe(self, data):
        with tempfile.TemporaryDirectory(prefix='safehome-stt-') as directory:
            path = Path(directory) / 'input.wav'
            path.write_bytes(data)
            return self.stt.transcribe(path)['text']

    def synthesize(self, text, speed):
        with tempfile.TemporaryDirectory(prefix='safehome-tts-') as directory:
            path = Path(directory) / 'output.wav'
            self.tts.synthesize(text, path, speed=speed)
            return path.read_bytes()


def create_app(engine_factory=VoiceEngine, timeout=None):
    limit = float(timeout if timeout is not None else os.getenv('SAFEHOME_VOICE_TIMEOUT', '30'))
    if not math.isfinite(limit) or limit <= 0:
        raise ValueError('음성 처리 제한 시간은 유한한 양수여야 합니다.')
    gate = threading.Lock()

    @asynccontextmanager
    async def lifespan(app):
        app.state.engine = engine_factory()
        app.state.jobs = set()
        yield
        if app.state.jobs:
            await asyncio.gather(*app.state.jobs, return_exceptions=True)

    app = FastAPI(title='SafeHome internal voice', lifespan=lifespan)

    @app.middleware('http')
    async def local_only(request, call_next):
        # Backend and this service run on the same computer/board.
        if request.client is None or request.client.host not in {'127.0.0.1', '::1', 'testclient'}:
            return failure(403, 'LOCAL_ONLY', '백엔드 내부 연결만 허용합니다.')
        return await call_next(request)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, error):
        malformed = any(item['type'] == 'json_invalid' for item in error.errors())
        return failure(400 if malformed else 422, 'INVALID_INPUT', '음성 요청의 필드와 값을 확인해 주세요.')

    async def execute(operation):
        if not gate.acquire(blocking=False):
            return failure(503, 'VOICE_BUSY', '이전 음성 요청을 처리 중입니다.')

        def work():
            try:
                return operation()
            finally:
                gate.release()

        job = asyncio.create_task(asyncio.to_thread(work))
        app.state.jobs.add(job)

        def finished(task):
            app.state.jobs.discard(task)
            if not task.cancelled():
                task.exception()

        job.add_done_callback(finished)
        try:
            return await asyncio.wait_for(asyncio.shield(job), limit)
        except TimeoutError:
            return failure(504, 'VOICE_TIMEOUT', '음성 처리 시간이 초과되었습니다.')
        except Exception:
            logger.error('Voice operation failed; audio, text and local paths are not logged.')
            return failure(503, 'VOICE_UNAVAILABLE', '음성 모델을 실행할 수 없습니다.')

    @app.get('/health')
    async def health():
        return {'status': 'ready', 'busy': gate.locked()}

    @app.post('/internal/v1/stt', response_model=Transcription,
              openapi_extra={'requestBody': {'required': True, 'content': {
                  'audio/wav': {'schema': {'type': 'string', 'format': 'binary'}}}}})
    async def stt(request: Request, x_request_id: Identifier = Header()):
        if request.headers.get('content-type', '').split(';')[0].strip().lower() != 'audio/wav':
            return failure(415, 'UNSUPPORTED_AUDIO', 'audio/wav 형식으로 보내 주세요.')
        data = bytearray()
        try:
            async with asyncio.timeout(limit):
                async for chunk in request.stream():
                    if len(data) + len(chunk) > MAX_BYTES:
                        return failure(413, 'AUDIO_TOO_LARGE', '음성 파일은 6MB 이하여야 합니다.')
                    data.extend(chunk)
        except TimeoutError:
            return failure(408, 'UPLOAD_TIMEOUT', '음성 파일 전송 시간이 초과되었습니다.')
        try:
            validate_wav(data)
        except ValueError:
            return failure(422, 'INVALID_AUDIO', '30초 이하의 16-bit PCM WAV를 사용하세요.')

        def recognize():
            text = app.state.engine.transcribe(bytes(data)).strip()
            if not text:
                return failure(422, 'NO_SPEECH', '음성을 인식하지 못했습니다. 다시 말씀해 주세요.')
            if len(text) > 4000:
                raise ValueError('invalid transcript length')
            return JSONResponse({'request_id': x_request_id, 'text': text, 'language': 'ko'},
                                headers={'Cache-Control': 'no-store'})
        return await execute(recognize)

    @app.post('/internal/v1/tts', response_class=Response,
              responses={200: {'content': {'audio/wav': {'schema': {'type': 'string', 'format': 'binary'}}}}})
    async def tts(body: SpeechInput):
        def synthesize():
            audio = app.state.engine.synthesize(body.text, body.speed)
            return Response(audio, media_type='audio/wav', headers={
                'X-Request-ID': body.request_id, 'Cache-Control': 'no-store'})
        return await execute(synthesize)

    return app
