# 마음AI 제공 STT·TTS 로컬 실행

마음AI에서 제공받은 **SenseVoice INT8 STT·한국어 VITS TTS**를 사용합니다.
팀원 feat/kkm의 CLI·오디오 입출력 구조를 활용하고 실제 모델 호출을 제공 모델에 맞췄습니다.
두 모델 모두 sherpa-onnx로 CPU에서 실행합니다. 백엔드에서 호출할 STT·TTS API는 [API.md](API.md)를 참고하세요. 앱·백엔드의 음성 연동과 기기 제어는 별도 작업입니다.

## 준비

Python 3.11 이상에서 실행합니다. LLM과 음성 환경은 별도로 관리하는 것을 권장합니다.

```bash
python -m pip install -r voice/requirements.txt
```

마음AI에서 전달받은 모델 폴더를 아래처럼 준비하거나 --model로 다른 로컬 경로를 지정하세요.
**모델은 GitHub에 포함하지 않습니다.** 팀에서 별도 전달하며 이 코드에는 모델 다운로드 기능이 없습니다.

```text
models/
  sense-voice/
    model.int8.onnx
    tokens.txt
  tts-ko/
    model.onnx
    tokens.txt
    espeak-ng-data/   # 제공 폴더의 전체 내용 유지
```

macOS의 마이크 권한 요청은 사용 중인 터미널 앱에 허용하세요.
64-bit Debian/Ubuntu는 PortAudio가 필요합니다: sudo apt install libportaudio2.
Orange Pi의 실제 설치·오디오 장치·성능은 별도 확인이 필요합니다.

## 실행

저장소 루트에서 장치 목록과 STT를 확인합니다.

```bash
python -m voice devices
python -m voice stt --model models/sense-voice --record-seconds 5 --json
python -m voice stt --model models/sense-voice --audio recordings/sample.wav --json
```

모델 로딩 후 **지금 말씀하세요**가 표시되면 말하세요. 입력 파일은 16-bit PCM WAV입니다.
STT는 한국어 language=ko·역텍스트 정규화 use_itn=true를 사용합니다.
문장부호나 감정이 항상 보존되는 것은 아닙니다. 고정 시간 녹음이며 별도 VAD·웨이크워드는 구현하지 않았습니다.
스테레오 파일은 모노로 평균합니다. --input-device, --sample-rate, --threads로 실행 설정을 바꿀 수 있습니다.
녹음 시간은 최대 120초, 기본 샘플레이트는 16kHz입니다.

녹음은 기본적으로 임시 파일이며 자동 삭제합니다. 보관을 원할 때만
--save-recording recordings/sample.wav를 지정하세요. 기존 파일은 덮어쓰지 않습니다.

한국어 VITS로 문장을 읽거나 WAV로 저장합니다.

```bash
python -m voice tts --model models/tts-ko --text "가스 밸브 상태를 확인할게요."
python -m voice tts --model models/tts-ko --text "조명을 끌까요?" --speed 0.9
python -m voice tts --model models/tts-ko --text "요청을 접수했어요." --output artifacts/notice.wav --no-play
```

--speed 1.0이 기본이며 작은 값은 느리게 읽습니다. 양의 유한수만 받지만 모든 극단값의 음질을 보장하지는 않습니다.
목소리 기본값은 --speaker 0이며 제공 모델이 지원하는 범위만 허용합니다.
--output-device, --threads로 출력 장치와 CPU 스레드를 지정합니다.
eSpeak 실행 프로그램을 외부 명령으로 호출하지 않으며 제공 모델의 espeak-ng-data를 사용합니다.

## 모델 공유와 검증 범위

- STT·TTS 단독 테스트에는 Qwen이 필요 없습니다. SenseVoice와 VITS 파일을 별도로 전달받으면 됩니다.
- 전체 AI 연결 테스트에는 학습 Qwen의 원본+어댑터 또는 병합 모델이 별도로 필요합니다. 코드만 받아서는 학습 모델을 실행할 수 없습니다.
- 모델·음성을 외부에 전송하지 않으며 모델을 자동 다운로드하지 않습니다. 모델 준비 후 추론은 오프라인으로 실행합니다.
- 단독 도구는 지정 문구를 읽습니다. 백엔드 통합 시에는 백엔드가 확인한 질문·처리 결과를 읽도록 연결해야 합니다.
- Qwen·Llama 요청 해석 API는 serving/API.md, STT·TTS API는 voice/API.md를 참고하세요. 백엔드에서 호출해 연결하며 음성 API가 기기 처리를 시작하지 않습니다.
- CPU 실행이며 Orange Pi NPU를 자동 사용하지 않습니다. 실제 보드 속도·메모리·마이크·스피커는 미검증입니다.
- 모델·녹음·생성 음성은 Git에서 제외되는 models/, recordings/, artifacts/에 보관하세요.

모델·하드웨어 없이 자동 검사를 실행합니다. 실제 인식률·음질 평가와 구분합니다.

```bash
python -m unittest discover -s voice/tests -v
```
