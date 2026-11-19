"""Internal AI endpoint compatible with safehome-backend PR #7."""
import asyncio
import logging
import os
import threading
from contextlib import asynccontextmanager
from typing import Annotated, Literal

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, StringConstraints

from .engine import InputTooLong, InvalidOutput, validate_output

logger = logging.getLogger(__name__)
NonEmpty = Annotated[str, StringConstraints(min_length=1, max_length=4000, pattern=r'\S')]


class StrictModel(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')


class Context(StrictModel):
    last_system_message: NonEmpty | None
    pending_confirmation: bool


class InterpretInput(StrictModel):
    request_id: NonEmpty
    text: NonEmpty
    context: Context


class IntentOutput(StrictModel):
    intent: Literal['device_control', 'device_status', 'confirm', 'leave_home', 'sleep',
                    'routine_result', 'out_of_scope', 'small_talk'] | None
    needs_confirm: bool
    targets: list[Literal['light', 'gas', 'heater', 'door', 'air_conditioner', 'tv',
                          'air_purifier', 'curtain', 'robot_vacuum']]
    action: Literal['turn_on', 'turn_off', 'close', 'lock', 'approve', 'cancel',
                    'leave_home', 'sleep', 'open', 'start', 'pause', 'stop', 'return_to_base'] | None
    response: NonEmpty


class InterpretOutput(StrictModel):
    request_id: NonEmpty
    intent_json: IntentOutput


def failure(status, code, message):
    return JSONResponse(status_code=status, content={'error': {'code': code, 'message': message}})


def create_app(engine_factory=None, timeout=None):
    if engine_factory is None:
        from .engine import TransformersEngine
        engine_factory = TransformersEngine
    limit = float(timeout if timeout is not None else os.getenv('SAFEHOME_INFERENCE_TIMEOUT', '12'))
    if not 0 < limit < float('inf'):
        raise ValueError('추론 제한 시간은 유한한 양수여야 합니다.')
    gate = threading.Lock()

    @asynccontextmanager
    async def lifespan(app):
        app.state.engine = engine_factory()
        app.state.jobs = set()
        yield
        # A timed-out generation still owns the model until its worker finishes.
        if app.state.jobs:
            await asyncio.gather(*app.state.jobs, return_exceptions=True)

    app = FastAPI(title='SafeHome internal AI', lifespan=lifespan)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, exc):
        malformed = any(e['type'] == 'json_invalid' for e in exc.errors())
        return failure(400 if malformed else 422, 'INVALID_JSON' if malformed else 'INVALID_INPUT',
                       '입력 JSON과 필수 필드를 확인해 주세요.')

    @app.get('/health')
    async def health():
        return {'status': 'ready', 'busy': gate.locked()}

    @app.post('/internal/v1/interpret', response_model=InterpretOutput)
    async def interpret(body: InterpretInput, request: Request):
        if not gate.acquire(blocking=False):
            return failure(503, 'MODEL_BUSY', '이전 요청을 처리 중입니다.')

        def generate():
            try:
                result = request.app.state.engine.predict(
                    body.text, body.context.last_system_message, body.context.pending_confirmation)
                try:
                    validate_output(result)
                    if not result['response'].strip() or len(result['response']) > 4000:
                        raise ValueError('invalid response')
                    if result['intent'] == 'confirm' and (
                            not body.context.pending_confirmation or not body.context.last_system_message):
                        raise ValueError('confirmation without pending question')
                except (ValueError, TypeError, KeyError) as exc:
                    raise InvalidOutput() from exc
                return {'request_id': body.request_id, 'intent_json': result}
            finally:
                gate.release()

        job = asyncio.create_task(asyncio.to_thread(generate))
        request.app.state.jobs.add(job)

        def finished(task):
            request.app.state.jobs.discard(task)
            if not task.cancelled():
                task.exception()  # Consume late failures after HTTP timeout/disconnection.

        job.add_done_callback(finished)
        try:
            return await asyncio.wait_for(asyncio.shield(job), limit)
        except TimeoutError:
            return failure(504, 'MODEL_TIMEOUT', 'AI 응답 시간이 초과되었습니다.')
        except InputTooLong:
            return failure(422, 'INPUT_TOO_LONG', '입력이 토큰 한도를 초과했습니다.')
        except InvalidOutput:
            return failure(502, 'MODEL_OUTPUT_INVALID', 'AI 응답 형식이 올바르지 않습니다.')
        except Exception:
            logger.error('Inference failed; model output and input are not logged.')
            return failure(503, 'MODEL_UNAVAILABLE', 'AI 모델을 실행할 수 없습니다.')

    return app
