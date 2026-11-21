"""마음AI 제공 한국어 VITS 모델을 sherpa-onnx로 실행한다."""
import math
import sys
import time
import wave
from pathlib import Path

DEFAULT_TTS_MODEL = Path('models/tts-ko')


def check_tts_model_directory(path):
    path = Path(path).expanduser().resolve()
    for name in ('model.onnx', 'tokens.txt'):
        if not (path / name).is_file() or not (path / name).stat().st_size:
            raise ValueError(f'VITS 제공 모델 파일이 없습니다: {path / name}')
    data = path / 'espeak-ng-data'
    if not data.is_dir() or not any(data.iterdir()):
        raise ValueError('제공 모델의 espeak-ng-data 폴더가 필요합니다.')
    return path


class VitsTTS:
    def __init__(self, model_path=DEFAULT_TTS_MODEL, threads=2):
        path = check_tts_model_directory(model_path)
        if threads < 1:
            raise ValueError('TTS 스레드 수는 1 이상이어야 합니다.')
        import sherpa_onnx
        config = sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(
            vits=sherpa_onnx.OfflineTtsVitsModelConfig(
                model=str(path / 'model.onnx'), tokens=str(path / 'tokens.txt'),
                lexicon='', data_dir=str(path / 'espeak-ng-data')),
            num_threads=threads, provider='cpu'))
        if not config.validate():
            raise ValueError('한국어 VITS 모델 설정이 올바르지 않습니다.')
        print(f'한국어 VITS TTS 로딩: {path} · CPU', file=sys.stderr)
        self.engine = sherpa_onnx.OfflineTts(config)

    def synthesize(self, text, path, speaker=0, speed=1.0):
        import numpy as np
        if not text.strip():
            raise ValueError('읽을 문장이 비어 있습니다.')
        if not 0 <= speaker < self.engine.num_speakers:
            raise ValueError(f'목소리 번호는 0부터 {self.engine.num_speakers - 1}까지입니다.')
        if not math.isfinite(speed) or speed <= 0:
            raise ValueError('속도는 양의 유한수여야 합니다.')
        path = Path(path)
        if path.exists():
            raise FileExistsError(f'출력 파일이 이미 있습니다: {path}')
        started = time.perf_counter()
        audio = self.engine.generate(text, sid=speaker, speed=speed)
        samples = np.asarray(audio.samples)
        if samples.ndim != 1 or not samples.size or not np.isfinite(samples).all() or audio.sample_rate <= 0:
            raise RuntimeError('TTS가 올바른 오디오를 생성하지 못했습니다.')
        pcm = np.rint(np.clip(samples, -1, 1) * 32767).astype('<i2')
        with path.open('xb') as target:
            with wave.open(target, 'wb') as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(audio.sample_rate)
                wav.writeframes(pcm.tobytes())
        print(f'TTS 추론 시간: {time.perf_counter() - started:.3f}초', file=sys.stderr)
