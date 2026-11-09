"""모델 준비의 파일 보호와 한국어 생성 옵션·PCM 출력을 검증한다."""

import contextlib
import io
import tarfile
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from voice import supertonic
from voice.__main__ import parser


class SupertonicTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()

    def archive(self, link=False, missing=False):
        path = self.root / "model.tar.bz2"
        with tarfile.open(path, "w:bz2") as bundle:
            for name in (*supertonic.MODEL_FILES.values(), "LICENSE", "README.md"):
                if missing and name == "voice.bin":
                    continue
                member = tarfile.TarInfo(f"{supertonic.ARCHIVE_DIRECTORY}/{name}")
                if link and name == "voice.bin":
                    member.type = tarfile.SYMTYPE
                    member.linkname = "../../outside"
                    bundle.addfile(member)
                else:
                    member.size = 5
                    bundle.addfile(member, io.BytesIO(b"model"))
            member = tarfile.TarInfo("../../outside")
            member.size = 3
            bundle.addfile(member, io.BytesIO(b"bad"))
        return path

    def test_archive_import_uses_only_known_files_without_network(self):
        archive = self.archive()
        output = self.root / "models" / "supertonic"
        with patch("voice.supertonic.urllib.request.urlopen") as network:
            self.assertEqual(supertonic.prepare_supertonic_model(output, archive), output)
        network.assert_not_called()
        self.assertTrue((output / "LICENSE").is_file())
        self.assertEqual(len(list(output.iterdir())), 9)
        self.assertFalse((self.root / "outside").exists())

    def test_invalid_archive_leaves_no_partial_model(self):
        for options in ({"link": True}, {"missing": True}):
            with self.subTest(options=options):
                output = self.root / "model"
                with self.assertRaises((ValueError, KeyError)):
                    supertonic.prepare_supertonic_model(output, self.archive(**options))
                self.assertFalse(output.exists())
                self.assertFalse(list(self.root.glob(".supertonic-*")))

    def test_existing_model_directory_is_preserved(self):
        output = self.root / "model"
        output.mkdir()
        original = output / "voice.bin"
        original.write_bytes(b"original")
        with self.assertRaises(FileExistsError):
            supertonic.prepare_supertonic_model(output, self.archive())
        self.assertEqual(original.read_bytes(), b"original")

    def test_missing_files_stop_before_native_model_load(self):
        with patch.dict("sys.modules", {"sherpa_onnx": Mock()}) as modules:
            with self.assertRaisesRegex(ValueError, "download-tts-model"):
                supertonic.SupertonicTTS(self.root)
            modules["sherpa_onnx"].OfflineTts.assert_not_called()

    def engine(self, samples):
        engine = supertonic.SupertonicTTS.__new__(supertonic.SupertonicTTS)
        engine.runtime = SimpleNamespace(
            GenerationConfig=lambda: SimpleNamespace(extra={})
        )
        engine.engine = Mock(num_speakers=10)
        engine.engine.generate.return_value = SimpleNamespace(samples=samples, sample_rate=24000)
        return engine

    def test_synthesis_generates_korean_and_clips_to_pcm16(self):
        import numpy as np

        output = self.root / "speech.wav"
        engine = self.engine([-2.0, -0.5, 0.0, 0.5, 2.0])
        text = "-v en; $(echo test) 불을 꺼 드릴까요?"
        with contextlib.redirect_stderr(io.StringIO()):
            engine.synthesize(text, output, speaker=5, speed=0.9, steps=6)
        actual_text, config = engine.engine.generate.call_args.args
        self.assertEqual(actual_text, text)
        self.assertEqual((config.sid, config.speed, config.num_steps, config.extra), (5, 0.9, 6, {"lang": "ko"}))
        with wave.open(str(output), "rb") as wav:
            self.assertEqual((wav.getframerate(), wav.getnchannels(), wav.getsampwidth()), (24000, 1, 2))
            self.assertEqual(np.frombuffer(wav.readframes(5), dtype="<i2").tolist(), [-32767, -16384, 0, 16384, 32767])

    def test_empty_or_nonfinite_audio_is_not_written(self):
        for samples in ([], [float("nan")], [[0.1]]):
            with self.subTest(samples=samples):
                output = self.root / "speech.wav"
                with self.assertRaises(RuntimeError):
                    self.engine(samples).synthesize("안녕하세요", output)
                self.assertFalse(output.exists())

    def test_cli_rejects_invalid_speed_or_voice(self):
        for options in (["--speed", "nan"], ["--speed", "inf"], ["--speed", "0"], ["--speaker", "10"]):
            with self.subTest(options=options), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit):
                    parser().parse_args(["tts", "--text", "안녕하세요", *options])


if __name__ == "__main__":
    unittest.main()
