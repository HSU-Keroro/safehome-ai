"""Supertonic 3 INT8의 로컬 CPU 추론과 별도 모델 준비."""

import math
import shutil
import sys
import tarfile
import tempfile
import time
import urllib.request
import wave
from pathlib import Path

DEFAULT_TTS_MODEL = Path("models/supertonic-3")
ARCHIVE_DIRECTORY = "sherpa-onnx-supertonic-3-tts-int8-2026-05-11"
MODEL_URL = (
    "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/"
    f"{ARCHIVE_DIRECTORY}.tar.bz2"
)
MODEL_FILES = {
    "duration_predictor": "duration_predictor.int8.onnx",
    "text_encoder": "text_encoder.int8.onnx",
    "vector_estimator": "vector_estimator.int8.onnx",
    "vocoder": "vocoder.int8.onnx",
    "tts_json": "tts.json",
    "unicode_indexer": "unicode_indexer.bin",
    "voice_style": "voice.bin",
}


def check_tts_model_directory(path: Path) -> Path:
    path = path.expanduser().resolve()
    missing = [
        name for name in MODEL_FILES.values()
        if not (path / name).is_file() or (path / name).stat().st_size == 0
    ]
    if missing:
        raise ValueError(
            f"로컬 Supertonic 모델 파일이 없습니다: {path} ({', '.join(missing)}). "
            "download-tts-model 명령으로 준비하거나 전체 모델 폴더를 복사하세요."
        )
    return path


def prepare_supertonic_model(output: Path, archive: Path | None = None) -> Path:
    """공개 모델 다운로드 또는 이미 받은 압축 파일을 안전하게 가져온다."""
    output = output.expanduser().resolve()
    if output.exists():
        raise FileExistsError(f"모델 경로가 이미 있습니다: {output}. 다른 경로를 사용하세요.")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".supertonic-", dir=output.parent) as temporary:
        temporary = Path(temporary)
        if archive is None:
            archive = temporary / "model.tar.bz2"
            print(f"공개 TTS 모델 다운로드 → {output} (인터넷 필요)", file=sys.stderr)
            with urllib.request.urlopen(MODEL_URL, timeout=60) as response, archive.open("xb") as target:
                shutil.copyfileobj(response, target)
        else:
            archive = archive.expanduser().resolve()
        staged = temporary / "model"
        staged.mkdir()
        with tarfile.open(archive, "r:bz2") as bundle:
            # 경로를 추출하지 않고 지정한 일반 파일만 복사한다. 링크·경로 탈출을 허용하지 않는다.
            for name in (*MODEL_FILES.values(), "LICENSE", "README.md"):
                member = bundle.getmember(f"{ARCHIVE_DIRECTORY}/{name}")
                if not member.isfile():
                    raise ValueError(f"모델 압축 파일에 일반 파일이 아닌 항목이 있습니다: {name}")
                with bundle.extractfile(member) as source, (staged / name).open("xb") as target:
                    shutil.copyfileobj(source, target)
        check_tts_model_directory(staged)
        # 검증된 폴더만 공개하고 기존 폴더는 보존한다.
        output.mkdir()
        try:
            for source in staged.iterdir():
                source.rename(output / source.name)
        except BaseException:
            shutil.rmtree(output)
            raise
    return check_tts_model_directory(output)


class SupertonicTTS:
    def __init__(self, model_path: Path = DEFAULT_TTS_MODEL, threads: int = 2):
        path = check_tts_model_directory(model_path)
        if threads < 1:
            raise ValueError("TTS 스레드 수는 1 이상이어야 합니다.")
        try:
            import sherpa_onnx
        except ImportError as exc:
            raise RuntimeError("python -m pip install -r voice/requirements.txt로 설치하세요.") from exc
        self.runtime = sherpa_onnx
        config = sherpa_onnx.OfflineTtsConfig(
            model=sherpa_onnx.OfflineTtsModelConfig(
                supertonic=sherpa_onnx.OfflineTtsSupertonicModelConfig(
                    **{key: str(path / name) for key, name in MODEL_FILES.items()}
                ),
                debug=False, num_threads=threads, provider="cpu",
            )
        )
        if not config.validate():
            raise ValueError("Supertonic 모델 설정이 올바르지 않습니다.")
        print(f"TTS 모델 로딩: {path} · Supertonic 3 INT8 · CPU · {threads} threads", file=sys.stderr)
        self.engine = sherpa_onnx.OfflineTts(config)

    def synthesize(self, text: str, path: Path, speaker: int = 0, speed: float = 1.0, steps: int = 8):
        import numpy as np

        if not text.strip():
            raise ValueError("읽을 문장이 비어 있습니다.")
        if not 0 <= speaker < self.engine.num_speakers:
            raise ValueError(f"목소리 번호는 0부터 {self.engine.num_speakers - 1}까지입니다.")
        if not math.isfinite(speed) or speed <= 0 or steps < 1:
            raise ValueError("속도는 양의 유한수, 추론 단계 수는 1 이상이어야 합니다.")
        config = self.runtime.GenerationConfig()
        config.sid = speaker
        config.speed = speed
        config.num_steps = steps
        config.extra["lang"] = "ko"
        start = time.perf_counter()
        audio = self.engine.generate(text, config)
        samples = np.asarray(audio.samples)
        if samples.ndim != 1 or not samples.size or not np.isfinite(samples).all() or audio.sample_rate <= 0:
            raise RuntimeError("TTS가 올바른 오디오를 생성하지 못했습니다.")
        pcm = np.rint(np.clip(samples, -1, 1) * 32767).astype("<i2")
        with wave.open(str(path), "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(audio.sample_rate)
            wav.writeframes(pcm.tobytes())
        print(f"TTS 추론 시간: {time.perf_counter() - start:.3f}초", file=sys.stderr)
