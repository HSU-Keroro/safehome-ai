"""python -m voice: 한국어 STT·TTS 터미널 테스트."""

import argparse
import json
import math
import sys
import tempfile
from pathlib import Path

from .local import (
    WhisperSTT, copy_new_file, download_whisper_model,
    record_wav, sounddevice_module, speak,
)
from .supertonic import DEFAULT_TTS_MODEL, prepare_supertonic_model


def positive_int(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("1 이상의 정수가 필요합니다.")
    return number


def recording_duration(value):
    number = float(value)
    if not math.isfinite(number) or not 0 < number <= 120:
        raise argparse.ArgumentTypeError("녹음 시간은 0초 초과, 120초 이하여야 합니다.")
    return number


def audio_device(value):
    return int(value) if value.isdecimal() else value


def speech_speed(value):
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("발화 속도는 0보다 큰 유한수여야 합니다.")
    return number


def parser():
    root = argparse.ArgumentParser(description=__doc__)
    commands = root.add_subparsers(dest="command", required=True)

    prepare = commands.add_parser("download-model", help="온라인 준비: 공개 Whisper 모델 다운로드")
    prepare.add_argument("--size", choices=["tiny", "base", "small", "medium", "large-v3"], default="base")
    prepare.add_argument("--output", type=Path, required=True, help="모델을 저장할 폴더")

    tts_prepare = commands.add_parser("download-tts-model", help="Supertonic 3 INT8 모델 준비")
    tts_prepare.add_argument("--output", type=Path, default=DEFAULT_TTS_MODEL)
    tts_prepare.add_argument("--archive", type=Path, help="선택: 이미 받은 tar.bz2 파일 (다운로드 생략)")

    commands.add_parser("devices", help="마이크·스피커 장치와 번호 확인")

    stt = commands.add_parser("stt", help="오프라인 한국어 STT (파일 또는 마이크)")
    stt.add_argument("--model", type=Path, required=True, help="로컬 CTranslate2 Whisper 모델 폴더")
    source = stt.add_mutually_exclusive_group(required=True)
    source.add_argument("--audio", type=Path, help="WAV·MP3 등 로컬 오디오 파일")
    source.add_argument("--record-seconds", type=recording_duration, help="마이크 녹음 시간 (최대 120초)")
    stt.add_argument("--input-device", type=audio_device, help="devices에 표시된 입력 장치 번호 또는 이름")
    stt.add_argument("--sample-rate", type=positive_int, default=16000, help="녹음 샘플레이트 (기본 16000)")
    stt.add_argument("--save-recording", type=Path, help="선택: 마이크 녹음을 WAV로 보관")
    stt.add_argument("--threads", type=positive_int, default=4)
    stt.add_argument("--json", action="store_true", help="텍스트·구간·추론 시간을 JSON으로 출력")

    tts = commands.add_parser("tts", help="오프라인 한국어 TTS (Supertonic 3 INT8)")
    tts.add_argument("--model", type=Path, default=DEFAULT_TTS_MODEL, help="로컬 Supertonic 3 INT8 모델 폴더")
    tts.add_argument("--text", required=True, help="읽을 한국어 문장")
    tts.add_argument("--output", type=Path, help="선택: 생성한 음성을 WAV로 보관")
    tts.add_argument("--no-play", action="store_true", help="스피커 재생 없이 파일만 저장 (--output 필요)")
    tts.add_argument("--output-device", type=audio_device, help="devices에 표시된 출력 장치 번호 또는 이름")
    tts.add_argument("--speaker", type=int, choices=range(10), default=0, help="목소리 번호 (0부터 9)")
    tts.add_argument("--speed", type=speech_speed, default=1.0, help="발화 속도 배율 (기본 1.0)")
    tts.add_argument("--steps", type=positive_int, default=8, help="추론 단계 수 (기본 8)")
    tts.add_argument("--threads", type=positive_int, default=2)
    return root


def run_stt(args):
    if args.audio is not None:
        if args.save_recording or args.input_device is not None:
            raise ValueError("--save-recording과 --input-device는 마이크 녹음에서만 사용하세요.")
        audio = args.audio.expanduser().resolve()
        if not audio.is_file():
            raise FileNotFoundError(f"오디오 파일이 없습니다: {audio}")
    if args.save_recording is not None and args.save_recording.expanduser().exists():
        raise FileExistsError(f"녹음 파일이 이미 있습니다: {args.save_recording}")
    # 모델 로딩을 마친 뒤 녹음하므로 실제 녹음 시작 안내가 정확하다.
    engine = WhisperSTT(args.model, threads=args.threads)
    if args.audio is not None:
        result = engine.transcribe(audio)
    else:
        with tempfile.TemporaryDirectory(prefix="safehome-stt-") as temporary:
            audio = Path(temporary) / "microphone.wav"
            record_wav(audio, args.record_seconds, args.input_device, args.sample_rate)
            if args.save_recording is not None:
                copy_new_file(audio, args.save_recording)
                print(f"녹음 저장: {args.save_recording.expanduser().resolve()}", file=sys.stderr)
            result = engine.transcribe(audio)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(result["text"])
        print(f"추론 시간: {result['elapsed_seconds']:.3f}초", file=sys.stderr)
    if not result["text"]:
        print("인식된 발화가 없습니다. 마이크·음량·녹음 내용을 확인하세요.", file=sys.stderr)
    return 0


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.command == "stt":
            return run_stt(args)
        if args.command == "tts":
            if args.no_play and args.output is None:
                raise ValueError("--no-play를 사용하려면 --output을 지정하세요.")
            speak(
                args.text, args.output, not args.no_play, args.output_device,
                model_path=args.model, speaker=args.speaker, speed=args.speed,
                steps=args.steps, threads=args.threads,
            )
        elif args.command == "devices":
            devices = sounddevice_module().query_devices()
            if not len(devices):
                raise RuntimeError("오디오 장치를 찾지 못했습니다. 마이크·스피커 연결과 앱 권한을 확인하세요.")
            print(devices)
        elif args.command == "download-model":
            print(f"준비 완료: {download_whisper_model(args.size, args.output)}")
        elif args.command == "download-tts-model":
            print(f"준비 완료: {prepare_supertonic_model(args.output, args.archive)}")
        return 0
    except KeyboardInterrupt:
        print("\n테스트를 중단했습니다.", file=sys.stderr)
        return 130
    except Exception as exc:
        # CLI에서는 장치·모델·라이브러리 오류를 traceback 없이 안내한다.
        print(f"오류: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
