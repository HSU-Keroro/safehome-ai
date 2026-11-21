# Orange Pi 공통 백엔드 음성 실행

파이 마이크 → Silero VAD → SenseVoice STT → 공통 FastAPI 요청·승인·결과 → 한국어 VITS → 파이 스피커 경로다. 이 프로그램은 모델이나 기기를 직접 실행하지 않는다. 실제 Qwen RKLLM 해석은 백엔드의 내부 AI API를 거쳐 파이 NPU 서버에서 수행한다. TTS는 백엔드가 확인한 질문·결과로 만든 문장만 읽는다.

## 준비

- 제공된 RKLLM Runtime/서버와 팀 `.rkllm` 모델 및 같은 이름의 `.rkllm.json`은 별도 준비한다. 이 저장소에 모델 가중치는 없다.
- `python3 -m pip install -r voice/requirements.txt` (sherpa-onnx **1.13.8** 고정).
- 보드의 `~/voice/models/`에 `silero_vad.onnx`, `sense-voice/model.int8.onnx`, `sense-voice/tokens.txt`, `tts-ko/model.onnx`, `tts-ko/tokens.txt`, `tts-ko/espeak-ng-data/`가 필요하다.
- ALSA `arecord`, `aplay`가 필요하다. `arecord -l`과 `aplay -l`로 장치를 확인한다. 숫자 card 번호는 재연결 시 바뀔 수 있어 카드 이름 사용을 권장한다.

## 연결과 실행

맥/PC의 공통 백엔드를 쓰는 경우, 맥에서 SSH 터널을 연다. IP는 실제 보드 주소로 바꾸며 기존 호스트 키를 검증한다.

```bash
ssh -N -T -o ExitOnForwardFailure=yes \
  -L 127.0.0.1:18091:127.0.0.1:8081 \
  -R 127.0.0.1:18000:127.0.0.1:8000 orangepi@<BOARD_IP>
```

보드에서 실행한다. 아래 장치 이름은 2026-11-18 시험 장치의 예시다.

```bash
cd safehome-ai
SAFEHOME_API_URL=http://127.0.0.1:18000 python3 -u voice/board/safehome_voice_backend.py \
  --mic-device 'plughw:CARD=rockchipes8388,DEV=0' \
  --speaker-device 'plughw:CARD=Device,DEV=0'
```

`SAFEHOME_MIC_DEVICE`, `SAFEHOME_SPEAKER_DEVICE` 환경변수로도 지정할 수 있다. API의 기본 세션은 앱과 같은 `local`이다. 다른 세션을 쓰려면 `SAFEHOME_SESSION`을 앱과 맞춘다. 음성 프로그램을 중복 실행하지 않는다.

`--text`는 키보드 입력, `--wav <파일>`은 WAV 입력, `--no-audio`는 스피커 대신 WAV 저장, `--no-tts`는 합성 생략이다. 재생 중에는 마이크를 중단하고 결과 안내 후 다시 듣는다. `Ctrl+C`로 종료한다. 실패한 ALSA 재생과 입력 중단은 오류로 표시한다.

현재 `logs/`에는 발화 구간 WAV, 인식 문장과 요청 결과가 남는다. 개인 음성이 포함될 수 있으므로 공유·커밋하지 말고 시험 후 필요한 보관 범위를 정해 정리한다. 사람이 발화 중일 때 별도의 모델·음성 시험 요청을 보내지 않는다.

## 검증 범위

2026-11-18 실제 보드에서 상태 조회, 취침 질문, 음성 취소, 음성 승인 후 TV 상태 변경과 파이 스피커 청취를 확인했다. 실제 가전은 연결하지 않았으며 결과는 가정 시뮬레이터 기준이다. 앱·파이 교차 승인 후 양쪽 자동 음성, 단절·재연결, 실제 Android 기기 전체 흐름은 별도 검증 대상이다.

현재 보드 프로그램은 자신이 말한 대기 질문을 다음 발화 시 확인한다. 앱에서 승인한 결과를 파이가 즉시 자동 발화하는 기능이 검증됐다고 설명하지 않는다.
