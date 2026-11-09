"""네트워크·모델·실제 오디오 장치 없이 검사하는 음성 도구 회귀 테스트."""

import contextlib
import io
import json
import os
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from voice import local
from voice.__main__ import main, parser


def write_wav(path):
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(22050)
        wav.writeframes(b"\x00\x00" * 100)


class VoiceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()

    def model_folder(self):
        model = self.root / 'model'
        model.mkdir()
        for name in ('model.int8.onnx', 'tokens.txt'):
            (model / name).write_bytes(b'placeholder')
        return model

    def test_missing_tokens_stops_before_loading(self):
        model = self.model_folder()
        (model / 'tokens.txt').unlink()
        factory = Mock()
        with patch.dict('sys.modules', {'sherpa_onnx': SimpleNamespace(
                OfflineRecognizer=SimpleNamespace(from_sense_voice=factory))}):
            with self.assertRaisesRegex(ValueError, 'tokens.txt'):
                local.SenseVoiceSTT(model)
        factory.assert_not_called()

    def test_stt_loads_provided_sensevoice_cpu_korean(self):
        model = self.model_folder()
        factory = Mock()
        with patch.dict('sys.modules', {'sherpa_onnx': SimpleNamespace(
                OfflineRecognizer=SimpleNamespace(from_sense_voice=factory))}), contextlib.redirect_stderr(io.StringIO()):
            local.SenseVoiceSTT(model, threads=2)
        factory.assert_called_once_with(model=str(model/'model.int8.onnx'),
            tokens=str(model/'tokens.txt'), language='ko', use_itn=True, num_threads=2, provider='cpu')

    def test_transcription_decodes_waveform_and_strips_text(self):
        engine = local.SenseVoiceSTT.__new__(local.SenseVoiceSTT)
        engine.recognizer = Mock()
        stream = engine.recognizer.create_stream.return_value
        stream.result.text = ' 불 꺼 줘 '
        audio = self.root/'audio.wav'
        write_wav(audio)
        result = engine.transcribe(audio)
        self.assertEqual(result['text'], '불 꺼 줘')
        self.assertEqual(result['language'], 'ko')
        engine.recognizer.decode_stream.assert_called_once_with(stream)
        rate, samples = stream.accept_waveform.call_args.args
        self.assertEqual(rate, 22050)
        self.assertEqual(samples.shape, (100,))

    def test_tts_cli_passes_vits_options(self):
        with patch("voice.__main__.speak") as speak:
            status = main([
                "tts", "--text", "불을 꺼 드릴까요?", "--model", "models/custom",
                "--speaker", "5", "--speed", "0.9", "--threads", "3",
            ])
        self.assertEqual(status, 0)
        speak.assert_called_once_with(
            "불을 꺼 드릴까요?", None, True, None, model_path=Path("models/custom"),
            speaker=5, speed=0.9, threads=3,
        )

    def test_tts_engine_error_does_not_play_or_save(self):
        output = self.root / "speech.wav"
        with patch("voice.local.VitsTTS") as engine, patch("voice.local.play_wav") as play:
            engine.return_value.synthesize.side_effect = RuntimeError("generation failed")
            with self.assertRaisesRegex(RuntimeError, "generation failed"):
                local.speak("안녕하세요", output)
        self.assertFalse(output.exists())
        play.assert_not_called()

    def test_tts_save_only_cleans_temporary_audio(self):
        output = self.root / "saved.wav"
        generated = []

        def synthesize(text, path, **options):
            generated.append(path)
            write_wav(path)

        with patch("voice.local.VitsTTS") as engine, patch("voice.local.play_wav") as play:
            engine.return_value.synthesize.side_effect = synthesize
            local.speak("안녕하세요", output, play=False)
        self.assertTrue(output.is_file())
        self.assertFalse(generated[0].exists())
        play.assert_not_called()

    def test_tts_preserves_existing_output(self):
        output = self.root / "saved.wav"
        output.write_bytes(b"original")
        with patch("voice.local.VitsTTS") as engine:
            with self.assertRaises(FileExistsError):
                local.speak("안녕하세요", output)
        engine.assert_not_called()
        self.assertEqual(output.read_bytes(), b"original")

    def test_microphone_recording_uses_pcm_and_stops_device(self):
        sd = Mock()
        sd.rec.return_value.astype.return_value.tobytes.return_value = b"\x00\x00" * 16000
        sd.wait.return_value = None
        path = self.root / "recording.wav"
        with patch("voice.local.sounddevice_module", return_value=sd), contextlib.redirect_stderr(io.StringIO()):
            local.record_wav(path, 1, device=3)
        sd.stop.assert_called_once()
        with wave.open(str(path), "rb") as wav:
            self.assertEqual((wav.getnchannels(), wav.getsampwidth(), wav.getframerate()), (1, 2, 16000))
            self.assertEqual(wav.getnframes(), 16000)

    def test_recording_overflow_is_reported(self):
        sd = Mock()
        sd.wait.return_value = "input overflow"
        with patch("voice.local.sounddevice_module", return_value=sd), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaisesRegex(RuntimeError, "유실"):
                local.record_wav(self.root / "record.wav", 1)
        sd.stop.assert_called_once()

    def test_microphone_cli_deletes_recording_after_inference(self):
        paths = []

        def transcribe(path):
            paths.append(path)
            self.assertTrue(path.is_file())
            return {"text": "불 꺼 줘", "elapsed_seconds": 0.1}

        with patch("voice.__main__.SenseVoiceSTT") as engine, patch(
            "voice.__main__.record_wav", side_effect=lambda path, *args: write_wav(path)
        ), contextlib.redirect_stdout(io.StringIO()) as stdout, contextlib.redirect_stderr(io.StringIO()):
            engine.return_value.transcribe.side_effect = transcribe
            status = main(["stt", "--model", "model", "--record-seconds", "1", "--json"])
        self.assertEqual(status, 0)
        self.assertEqual(json.loads(stdout.getvalue())["text"], "불 꺼 줘")
        self.assertFalse(paths[0].exists())

    def test_missing_audio_file_does_not_load_model(self):
        with patch("voice.__main__.SenseVoiceSTT") as engine, contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(["stt", "--model", "model", "--audio", str(self.root / "missing.wav")]), 1)
        engine.assert_not_called()

    def test_tts_save_only_requires_output(self):
        with patch("voice.__main__.speak") as speak, contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(["tts", "--text", "안녕하세요", "--no-play"]), 1)
        speak.assert_not_called()

    def test_devices_reports_missing_hardware(self):
        sd = Mock()
        sd.query_devices.return_value = []
        with patch("voice.__main__.sounddevice_module", return_value=sd), contextlib.redirect_stderr(io.StringIO()) as stderr:
            self.assertEqual(main(["devices"]), 1)
        self.assertIn("오디오 장치", stderr.getvalue())

    def test_wav_playback_uses_file_sample_rate_and_selected_device(self):
        path = self.root / "play.wav"
        write_wav(path)
        sd = Mock()
        stream = Mock()
        stream.write.return_value = False
        sd.RawOutputStream.return_value.__enter__ = Mock(return_value=stream)
        sd.RawOutputStream.return_value.__exit__ = Mock(return_value=False)
        with patch("voice.local.sounddevice_module", return_value=sd):
            local.play_wav(path, device=2)
        sd.RawOutputStream.assert_called_once_with(
            device=2, samplerate=22050, channels=1, dtype="int16",
        )
        stream.write.assert_called_once_with(b"\x00\x00" * 100)

    def test_cli_rejects_invalid_recording_duration_and_multiple_sources(self):
        for seconds in ("0", "-1", "121", "nan", "inf"):
            with self.subTest(seconds=seconds), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit):
                    parser().parse_args(["stt", "--model", "model", "--record-seconds", seconds])
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            parser().parse_args(["stt", "--model", "model", "--audio", "file.wav", "--record-seconds", "1"])


if __name__ == "__main__":
    unittest.main()
