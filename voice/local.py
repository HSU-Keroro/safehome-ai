"""인터넷 없이 실행하는 faster-whisper STT와 Supertonic TTS."""

import os
import shutil
import sys
import tempfile
import time
import wave
from pathlib import Path

from .supertonic import DEFAULT_TTS_MODEL, SupertonicTTS


def check_model_directory(path: Path) -> Path:
    """토크나이저 누락으로 발생하는 암묵적 다운로드도 차단한다."""
    path = path.expanduser().resolve()
    required = ("model.bin", "config.json", "tokenizer.json")
    missing = [name for name in required if not (path / name).is_file()]
    if missing:
        raise ValueError(
            f"로컬 Whisper 모델 파일이 없습니다: {path} ({', '.join(missing)}). "
            "먼저 download-model 명령으로 준비하거나 전체 모델 폴더를 복사하세요."
        )
    return path


class WhisperSTT:
    def __init__(self, model_path: Path, threads: int = 4):
        path = check_model_directory(model_path)
        # 운영 명령은 캐시 조회를 포함한 외부 다운로드를 허용하지 않는다.
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
        try:
            import onnxruntime

            onnxruntime.disable_telemetry_events()
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise RuntimeError("python -m pip install -r voice/requirements.txt로 설치하세요.") from exc
        print(f"STT 모델 로딩: {path} · CPU INT8 · {threads} threads", file=sys.stderr)
        self.model = WhisperModel(
            str(path), device="cpu", compute_type="int8",
            cpu_threads=threads, local_files_only=True,
        )

    def transcribe(self, audio_path: Path) -> dict:
        start = time.perf_counter()
        segments, info = self.model.transcribe(
            str(audio_path), language="ko", task="transcribe",
            vad_filter=True, condition_on_previous_text=False,
        )
        # faster-whisper는 generator를 순회해야 실제 추론이 수행된다.
        rows = [
            {"start": segment.start, "end": segment.end, "text": segment.text.strip()}
            for segment in segments
        ]
        return {
            "text": " ".join(row["text"] for row in rows if row["text"]),
            "language": info.language,
            "segments": rows,
            "elapsed_seconds": round(time.perf_counter() - start, 3),
        }


def download_whisper_model(size: str, output: Path) -> Path:
    """사용자가 명시적으로 실행하는 온라인 준비 단계."""
    # 이미 운영 모드인 프로세스에서는 온라인 전환을 하지 않는다.
    if os.environ.get("HF_HUB_OFFLINE", "").upper() in {"1", "ON", "YES", "TRUE"}:
        raise ValueError("HF_HUB_OFFLINE이 설정되어 있습니다. 온라인 준비용 터미널에서 실행하세요.")
    try:
        from faster_whisper.utils import download_model
    except ImportError as exc:
        raise RuntimeError("python -m pip install -r voice/requirements.txt로 설치하세요.") from exc
    output = output.expanduser().resolve()
    print(f"공개 STT 모델 다운로드: {size} → {output} (인터넷 필요)", file=sys.stderr)
    download_model(size, output_dir=str(output), use_auth_token=False)
    return check_model_directory(output)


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
    steps: int = 8, threads: int = 2,
):
    if not text.strip():
        raise ValueError("읽을 문장이 비어 있습니다.")
    if output is not None and output.expanduser().exists():
        raise FileExistsError(f"출력 파일이 이미 있습니다: {output}. 다른 경로를 사용하세요.")
    engine = SupertonicTTS(model_path, threads=threads)
    with tempfile.TemporaryDirectory(prefix="safehome-tts-") as temporary:
        wav_path = Path(temporary) / "speech.wav"
        engine.synthesize(text, wav_path, speaker=speaker, speed=speed, steps=steps)
        if output is not None:
            copy_new_file(wav_path, output)
            print(f"WAV 저장: {output.expanduser().resolve()}", file=sys.stderr)
        if play:
            play_wav(wav_path, device=device)
