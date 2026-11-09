"""마음AI 제공 SenseVoice INT8·한국어 VITS의 로컬 CPU 실행."""
import shutil
import sys
import tempfile
import time
import wave
from pathlib import Path

from .vits import DEFAULT_TTS_MODEL, VitsTTS


def check_model_directory(path: Path) -> Path:
    path = path.expanduser().resolve()
    missing = [name for name in ('model.int8.onnx', 'tokens.txt')
               if not (path / name).is_file() or (path / name).stat().st_size == 0]
    if missing:
        raise ValueError(f'SenseVoice 제공 모델 파일이 없습니다: {path} ({", ".join(missing)}). 모델 폴더를 별도로 전달받으세요.')
    return path


class SenseVoiceSTT:
    def __init__(self, model_path: Path, threads: int = 4):
        path = check_model_directory(model_path)
        if threads < 1:
            raise ValueError('STT 스레드 수는 1 이상이어야 합니다.')
        import sherpa_onnx
        print(f'SenseVoice INT8 STT 로딩: {path} · CPU', file=sys.stderr)
        self.recognizer = sherpa_onnx.OfflineRecognizer.from_sense_voice(
            model=str(path / 'model.int8.onnx'), tokens=str(path / 'tokens.txt'),
            language='ko', use_itn=True, num_threads=threads, provider='cpu')

    def transcribe(self, audio_path: Path) -> dict:
        import numpy as np
        with wave.open(str(audio_path), 'rb') as wav:
            if wav.getsampwidth() != 2 or wav.getcomptype() != 'NONE':
                raise ValueError('16-bit PCM WAV 파일을 사용하세요.')
            rate, channels = wav.getframerate(), wav.getnchannels()
            samples = np.frombuffer(wav.readframes(wav.getnframes()), dtype='<i2').astype(np.float32) / 32768
        if not samples.size:
            raise ValueError('음성 파일이 비어 있습니다.')
        if channels > 1:
            samples = samples.reshape(-1, channels).mean(axis=1)
        started = time.perf_counter()
        stream = self.recognizer.create_stream()
        stream.accept_waveform(rate, samples)
        self.recognizer.decode_stream(stream)
        return {'text': stream.result.text.strip(), 'language': 'ko',
                'elapsed_seconds': round(time.perf_counter() - started, 3)}


def sounddevice_module():
    try:
        import sounddevice
    except (ImportError, OSError) as exc:
        raise RuntimeError(
            "오디오 라이브러리를 로드할 수 없습니다. voice/requirements.txt와 "
            "PortAudio(Linux: libportaudio2)를 설치하세요."
        ) from exc
    return sounddevice


def record_wav(path: Path, seconds: float, device=None, sample_rate: int = 16000):
    sd = sounddevice_module()
    sd.check_input_settings(device=device, channels=1, dtype="int16", samplerate=sample_rate)
    print(f"지금 말씀하세요. {seconds:g}초 녹음합니다.", file=sys.stderr, flush=True)
    try:
        audio = sd.rec(
            round(seconds * sample_rate), samplerate=sample_rate,
            channels=1, dtype="int16", device=device,
        )
        status = sd.wait()
    finally:
        sd.stop()
    if status:
        raise RuntimeError(f"녹음 데이터가 유실되었습니다: {status}")
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(audio.astype("<i2", copy=False).tobytes())


def play_wav(path: Path, device=None):
    sd = sounddevice_module()
    with wave.open(str(path), "rb") as wav:
        if wav.getsampwidth() != 2 or wav.getcomptype() != "NONE":
            raise ValueError("재생에는 16-bit PCM WAV가 필요합니다.")
        sd.check_output_settings(
            device=device, channels=wav.getnchannels(), dtype="int16",
            samplerate=wav.getframerate(),
        )
        with sd.RawOutputStream(
            device=device, samplerate=wav.getframerate(),
            channels=wav.getnchannels(), dtype="int16",
        ) as stream:
            while data := wav.readframes(4096):
                if sys.byteorder != "little":
                    from array import array
                    samples = array("h", data)
                    samples.byteswap()
                    data = samples.tobytes()
                if stream.write(data):
                    raise RuntimeError("재생 데이터가 유실되었습니다. 출력 장치를 확인하세요.")


def copy_new_file(source: Path, destination: Path):
    """명시적으로 요청한 파일만 저장하고 기존 파일을 덮어쓰지 않는다."""
    destination = destination.expanduser().resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("xb") as target, source.open("rb") as origin:
        shutil.copyfileobj(origin, target)


def speak(
    text: str, output: Path | None = None, play: bool = True, device=None,
    model_path: Path = DEFAULT_TTS_MODEL, speaker: int = 0, speed: float = 1.0,
    threads: int = 2,
):
    if not text.strip():
        raise ValueError("읽을 문장이 비어 있습니다.")
    if output is not None and output.expanduser().exists():
        raise FileExistsError(f"출력 파일이 이미 있습니다: {output}. 다른 경로를 사용하세요.")
    engine = VitsTTS(model_path, threads=threads)
    with tempfile.TemporaryDirectory(prefix="safehome-tts-") as temporary:
        wav_path = Path(temporary) / "speech.wav"
        engine.synthesize(text, wav_path, speaker=speaker, speed=speed)
        if output is not None:
            copy_new_file(wav_path, output)
            print(f"WAV 저장: {output.expanduser().resolve()}", file=sys.stderr)
        if play:
            play_wav(wav_path, device=device)
