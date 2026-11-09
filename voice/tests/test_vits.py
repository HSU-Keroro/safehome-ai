"""제공 VITS 설정·출력 오디오·파일 보존 검사. 실제 음질 평가는 별도."""
import contextlib
import io
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from voice import vits
from voice.__main__ import parser


class VitsTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()

    def engine(self, samples):
        engine = vits.VitsTTS.__new__(vits.VitsTTS)
        engine.engine = Mock(num_speakers=1)
        engine.engine.generate.return_value = SimpleNamespace(samples=samples, sample_rate=22050)
        return engine

    def test_missing_model_stops_before_loading(self):
        with patch.dict('sys.modules', {'sherpa_onnx': Mock()}) as modules:
            with self.assertRaisesRegex(ValueError, '제공 모델'):
                vits.VitsTTS(self.root)
            modules['sherpa_onnx'].OfflineTts.assert_not_called()

    def test_constructor_uses_provided_vits_files_and_cpu(self):
        for name in ('model.onnx', 'tokens.txt'):
            (self.root/name).write_bytes(b'placeholder')
        data = self.root/'espeak-ng-data'
        data.mkdir()
        (data/'phontab').write_bytes(b'placeholder')
        runtime = Mock()
        with patch.dict('sys.modules', {'sherpa_onnx': runtime}), contextlib.redirect_stderr(io.StringIO()):
            vits.VitsTTS(self.root, threads=3)
        runtime.OfflineTtsVitsModelConfig.assert_called_once_with(
            model=str(self.root/'model.onnx'), tokens=str(self.root/'tokens.txt'),
            lexicon='', data_dir=str(data))
        self.assertEqual(runtime.OfflineTtsModelConfig.call_args.kwargs['provider'], 'cpu')
        self.assertEqual(runtime.OfflineTtsModelConfig.call_args.kwargs['num_threads'], 3)

    def test_generation_options_and_pcm16(self):
        import numpy as np
        output = self.root/'speech.wav'
        engine = self.engine([-2, -.5, 0, .5, 2])
        with contextlib.redirect_stderr(io.StringIO()):
            engine.synthesize('가스 밸브를 확인할게요.', output, speed=.9)
        engine.engine.generate.assert_called_once_with('가스 밸브를 확인할게요.', sid=0, speed=.9)
        with wave.open(str(output), 'rb') as wav:
            self.assertEqual((wav.getframerate(), wav.getnchannels(), wav.getsampwidth()), (22050, 1, 2))
            self.assertEqual(np.frombuffer(wav.readframes(5), dtype='<i2').tolist(),
                             [-32767, -16384, 0, 16384, 32767])

    def test_empty_or_invalid_audio_not_saved(self):
        for samples in ([], [float('nan')], [[.1]]):
            with self.subTest(samples=samples):
                output = self.root/'speech.wav'
                with self.assertRaises(RuntimeError):
                    self.engine(samples).synthesize('안녕하세요', output)
                self.assertFalse(output.exists())

    def test_existing_audio_preserved(self):
        output = self.root/'speech.wav'
        output.write_bytes(b'original')
        engine = self.engine([.1])
        with self.assertRaises(FileExistsError):
            engine.synthesize('안녕하세요', output)
        self.assertEqual(output.read_bytes(), b'original')
        engine.engine.generate.assert_not_called()

    def test_speed_and_speaker_validation(self):
        for options in ({'speed': float('nan')}, {'speed': 0}, {'speaker': -1}, {'speaker': 1}):
            with self.assertRaises(ValueError):
                self.engine([.1]).synthesize('안녕하세요', self.root/'speech.wav', **options)
        for speed in ('nan', 'inf', '0'):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                parser().parse_args(['tts', '--text', '안녕하세요', '--speed', speed])


if __name__ == '__main__':
    unittest.main()
