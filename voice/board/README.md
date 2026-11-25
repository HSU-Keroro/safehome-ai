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

## 공통 설정과 앱 연동

`GET /api/v1/home-settings`의 음성 안내 켜짐·속도를 매 안내에 읽는다. 속도 배율은 slow=0.65, normal=1.0, fast=1.5이며 연결 실패 시 마지막 설정을 유지한다.
자신이 시작한 승인 대기 요청을 조회하므로 앱에서 승인·취소해도 파이에서 결과를 안내할 수 있다. 다른 요청 전체를 자동 낭독하지 않는다. 완료 안내는 실제 결과를 짧게 요약하며 실패·만료를 성공으로 읽지 않는다.

폰은 녹음·재생 전에 `/api/v1/audio/input-lease`를 점유한다. 보드는 약 0.2초마다 조회하고 arecord를 닫고 VAD 버퍼를 비운 뒤 ack한다. 점유가 해제·만료되면 다시 듣는다. 백엔드 연결 실패 중에는 마이크를 대기한다. 10초 TTL과 단일 서버 프로세스 제약은 백엔드 `contracts/home-audio.md`를 참고한다.

백엔드 → 보드 → 앱 순서로 배포한다. 이전 버전으로 되돌릴 때는 앱·보드부터 되돌린다. 구 백엔드에 새 보드 프로그램만 연결하면 마이크가 계속 대기할 수 있다.

확인 질문이 대기 중일 때만 한 글자 `음`, `嗯`도 `응`의 STT 오인식으로 승인 처리한다. `음?`, `음 잠깐`은 승인하지 않는다. 이 보정은 보드의 대기 질문 경로에만 적용한다.

## 검증

```bash
python3 -m pytest voice/board/tests -q
```

이 명령은 모델·오디오 장치 없이 대화, 앱 승인 결과, 안내 요약, 설정, 입력 전환을 검사한다. 마이크·스피커 청취 및 실제 보드 NPU는 별도 실기기 검증이 필요하다. 기기 실행 결과는 가정 시뮬레이터 기준이며 실제 가전 검증이 아니다.
