# Voice

마이크 입출력, VAD·STT·TTS와 백엔드 연결을 관리합니다. 현재 구현은 **faster-whisper STT + Supertonic 3 INT8 TTS의 터미널 테스트 도구**입니다. 웹 화면은 없습니다. 백엔드·LLM·기기 제어는 아직 연결하지 않습니다.

STT는 사전 학습된 Whisper 모델을 CPU INT8로 실행하고, 한국어와 Silero VAD를 사용합니다. TTS는 sherpa-onnx로 Supertonic 3의 사전 학습된 INT8 모델을 CPU에서 실행합니다. 두 기능 모두 모델 준비 후 인터넷 없이 동작하며, API 키나 직접 학습은 필요하지 않습니다. 이 도구는 별도로 테스트한 마음AI 제공 SenseVoice/VITS와 다른 구성입니다. 프로젝트의 최종 음성 모델을 교체한다는 의미는 아닙니다.

## 설치

저장소 루트에서 Python 3.11 이상의 별도 환경을 사용하세요.

```bash
python3 -m venv .venv-voice
source .venv-voice/bin/activate
python -m pip install -r voice/requirements.txt
```

Orange Pi의 64-bit Debian/Ubuntu에서는 오디오 입출력 라이브러리를 설치합니다.

```bash
sudo apt update
sudo apt install libportaudio2
```

macOS에서는 PortAudio가 sounddevice의 pip 패키지에 포함됩니다. 마이크 권한을 요청하면 사용 중인 터미널 앱의 권한을 허용하세요. eSpeak NG는 더 이상 필요하지 않습니다.

faster-whisper 1.2.1과 PyAV 19 사이에 오디오 디코딩 호환 문제가 있으므로 requirements에서 `av<19`로 제한합니다. 별도로 최신 PyAV로 올리지 마세요.

## 모델 준비 — 다운로드할 때만 인터넷 필요

### STT

```bash
python -m voice download-model --size base --output models/whisper-base
```

직접 학습하거나 API 키를 입력할 필요는 없습니다. `tiny`, `base`, `small`, `medium`, `large-v3`의 다국어 모델을 선택할 수 있습니다. 우선 base를 비교 기준으로 사용하고 보드에서 인식률·지연·메모리를 측정하세요. `.en` 영어 전용 모델은 사용하지 않습니다.

인터넷이 되는 PC에서 다운로드한 전체 폴더를 Orange Pi의 `models/whisper-base/`로 복사해도 됩니다. CTranslate2 형식의 `model.bin`, `config.json`, `tokenizer.json` 및 제공되는 vocabulary/preprocessor 파일을 함께 옮기세요. 원본 Whisper `.pt` 파일이나 LLM 모델 폴더를 지정하면 안 됩니다.

`stt`는 로컬 폴더만 로드하며 Hugging Face 오프라인 모드를 설정합니다. 토크나이저가 누락되어도 자동 다운로드하지 않고 오류로 중단합니다. 공개 모델을 받는 `download-model` 명령은 별도 준비 단계입니다. 운영 시에는 설치·모델 준비를 끝낸 뒤 인터넷을 끊어 테스트하세요.

### TTS

```bash
python -m voice download-tts-model
```

고정 버전의 공개 Supertonic 3 INT8 압축 파일(약 122MB)을 받아 `models/supertonic-3/`에 준비합니다. 모델 라이선스도 함께 보관합니다. 기존 폴더는 덮어쓰지 않습니다. 준비된 폴더 전체를 Orange Pi로 복사하면 보드에서 다운로드할 필요가 없습니다.

이미 받은 동일한 압축 파일이 있으면 네트워크 없이 가져올 수 있습니다.

```bash
python -m voice download-tts-model \
  --archive /path/to/sherpa-onnx-supertonic-3-tts-int8-2026-05-11.tar.bz2
```

`tts`는 지정한 로컬 모델 파일만 읽으며 자동 다운로드하지 않습니다. `duration_predictor.int8.onnx`, `text_encoder.int8.onnx`, `vector_estimator.int8.onnx`, `vocoder.int8.onnx`, `tts.json`, `unicode_indexer.bin`, `voice.bin`이 모두 필요합니다. 원본 Supertonic SDK용 폴더를 그대로 지정하지 마세요.

## 마이크·스피커 확인

```bash
python -m voice devices
```

기본 오디오 장치를 사용합니다. 필요하면 표시된 장치 번호를 `--input-device` 또는 `--output-device`로 지정하세요.

## STT 테스트

로컬 파일을 인식합니다. 텍스트는 stdout, 모델 로딩·추론 시간은 stderr로 출력합니다.

```bash
python -m voice stt --model models/whisper-base --audio recordings/sample.wav
python -m voice stt --model models/whisper-base --audio recordings/sample.wav --json
```

마이크를 5초 녹음해 인식합니다. 모델 로딩 후 **지금 말씀하세요**가 표시되면 말하세요.

```bash
python -m voice stt --model models/whisper-base --record-seconds 5
python -m voice stt --model models/whisper-base --record-seconds 5 --input-device 1
```

기본 녹음은 mono·16kHz·16-bit PCM입니다. 장치가 16kHz를 지원하지 않으면 `--sample-rate 48000` 등 지원하는 값으로 녹음할 수 있습니다. faster-whisper가 STT 입력을 리샘플링합니다. 녹음 시간은 최대 120초이고 `--threads`의 기본값은 4입니다.

기본적으로 녹음은 임시 파일로 처리하고 종료 시 삭제합니다. 보관을 원할 때만 경로를 지정합니다.

```bash
python -m voice stt --model models/whisper-base --record-seconds 5 \
  --save-recording recordings/sample.wav --json
```

## TTS 테스트

로컬 Supertonic 모델로 한국어 문장을 생성해 스피커로 읽습니다.

```bash
python -m voice tts --text "가스 밸브를 확인하겠습니다."
python -m voice tts --text "불을 꺼 드릴까요?" --speaker 5 --speed 0.9 --output-device 2
```

목소리는 `--speaker`로 0부터 9까지 선택합니다. `--speed 1.0`이 기본이고, 작은 값은 느리게 읽습니다. 기존 eSpeak의 `--rate`는 `--speed`로 대체했으며 단위가 다릅니다. `--steps`는 기본 8, CPU `--threads`는 기본 2입니다. 보드에서는 단계 수에 따른 음질·지연을 비교하세요. 모델 경로를 바꾸려면 `--model /path/to/supertonic-3`을 지정합니다.

WAV 저장과 재생, 또는 스피커 없이 저장만 할 수 있습니다.

```bash
python -m voice tts --text "점검을 시작합니다." --output artifacts/start.wav
python -m voice tts --text "점검을 시작합니다." --output artifacts/start-file.wav --no-play
```

기존 녹음·출력 파일은 덮어쓰지 않습니다. 다른 파일명을 사용하세요. 모델은 `models/`, 녹음은 `recordings/`, 생성 음성은 `artifacts/`에 두면 Git에서 제외됩니다.

## 범위와 검증

- STT와 TTS 모두 CPU 실행이며 Orange Pi NPU를 자동 사용하지 않습니다. Mac과 보드의 실제 성능은 다를 수 있습니다.
- Supertonic의 한국어 발음·숫자·기기 이름과 목소리는 실제 사용자에게 들려 평가해야 합니다. 자동 STT 재인식만으로 청감 품질을 판단할 수 없습니다.
- 파일·고정 시간 녹음의 단발성 테스트입니다. 웨이크워드·상시 청취·대화 상태 관리는 구현하지 않습니다.
- 오디오를 외부로 전송하지 않습니다. LLM이나 실제 기기를 실행하지 않습니다.
- 추후 인식 텍스트를 LLM에 전달하고, 백엔드가 확인한 안내 문장을 TTS로 재생합니다. 프로세스 분리 방식은 아직 확정하지 않았습니다.

하드웨어 없이 회귀 검사를 실행할 수 있습니다.

```bash
python -m unittest discover -s voice/tests -v
```

근거: [faster-whisper](https://github.com/SYSTRAN/faster-whisper), [CTranslate2 ARM64 지원](https://opennmt.net/CTranslate2/hardware_support.html), [Supertonic 3 한국어 모델·실행 예제](https://k2-fsa.github.io/sherpa/onnx/tts/all/Korean/supertonic-3-ko.html), [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx), [sounddevice 설치](https://python-sounddevice.readthedocs.io/en/latest/installation.html).
