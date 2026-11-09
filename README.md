# SafeHome AI

거동이 불편한 고령 1인 가구를 위한 온디바이스 AI 외출·취침 안전 점검 에이전트의 LLM·음성 저장소입니다.

의도 분류용 LLM 학습(LoRA)·평가·양자화(W8A8)·RKLLM 변환, Orange Pi 보드 추론과 VAD·STT·TTS 음성 파이프라인을 관리합니다. 규칙 엔진·MQTT 기기 제어·모바일 앱은 각각 `safehome-backend`, `safehome-mobile` 저장소에서 관리합니다.

## 현재 상태

`tools/local-test/`에 PC용 Llama 테스트 도구, `configs/`에 기본 프롬프트, `serving/`에 Qwen3·Llama를 실행하는 백엔드 연동용 AI API가 있습니다. `voice/`는 faster-whisper STT·Supertonic 3 INT8 TTS의 독립 터미널 테스트 도구입니다. 이 음성 도구와 백엔드의 연결 및 RKLLM 보드 실행은 아직 구현하지 않았습니다. AI API 실행은 [serving/API.md](serving/API.md)를 참고하세요.

## 저장소 구조

```text
safehome-ai/
├── ml/       데이터 준비, LoRA 학습·어댑터 병합, 평가, 캘리브레이션·양자화·RKLLM 변환
├── serving/  Orange Pi 모델 로딩, NPU 추론, 추론 요청 처리
├── voice/    마이크 입출력, VAD·STT·TTS, 백엔드 연결
├── configs/  학습·추론에서 쓰는 프롬프트·chat template·공통 설정
├── scripts/  AI 실행·성능 측정 도구
├── tools/local-test/ 팀원별 Llama 모델의 PC 테스트 도구 (보드 실행과 분리)
└── docs/     AI 환경 설치·학습·변환·보드 실행 문서
```

`ml/`은 학습(클라우드 GPU)과 변환(별도 x86_64 도커) 환경으로, `serving/`·`voice/`는 Orange Pi 보드 실행 환경으로 의존성을 분리해서 관리합니다. 자세한 환경 구분은 `ml/README.md`를 참고합니다.

## PC에서 팀원 모델 테스트

설치 및 실행은 [헬로시니 로컬 테스트 안내](docs/hello-sini-v7-local.md)를 참고하세요. `tools/local-test/`는 Hugging Face 전체 모델 또는 원본+LoRA의 PC 추론 도구이며, Orange Pi의 양자화·NPU 추론용 `serving/` 코드가 아닙니다. 모델은 별도 전달받고 `--model`로 경로를 지정합니다. v7의 기본 경로 예시는 `models/hello-sini-v7/`입니다.

## 터미널에서 STT·TTS 테스트

웹 실행 코드는 없습니다. 설치·모델 준비·마이크 녹음·파일 인식·TTS 재생 방법은 [voice/README.md](voice/README.md)를 참고하세요.

```bash
python -m voice stt --model models/whisper-base --record-seconds 5
python -m voice tts --text "불을 꺼 드릴까요?"
```

## 저장소 간 책임 경계

- 이 저장소(`safehome-ai`)는 의도 JSON을 생성할 뿐 기기를 직접 제어하지 않습니다.
- `safehome-backend`가 JSON 검증, 위험 동작 판단, 사용자 확인과 기기 제어를 담당합니다.
- 공통 규약의 기준 위치는 `safehome-backend`의 `contracts/`입니다. 이 저장소는 그 규약을 참조만 하고 별도 규약을 만들지 않습니다.
- `serving/`이 `safehome-backend`와 HTTP로 연결하는 방안을 1차로 문서화하지만, `voice/`까지 반드시 별도 프로세스로 실행한다고 확정하지는 않았습니다.
- 실행 중 GitHub나 외부 인터넷에 접속해야 하는 구조로 만들지 않습니다. 실제 사용자의 음성은 보드 내부에서 처리합니다.
- 기기 상태 관리는 이 저장소가 아니라 `safehome-backend`가 담당합니다.

## 모델 선정

- 기본: **Llama-3.2-1B-Instruct** — NPU 속도 목표(수행계획서 기준 15 tok/s 이상, TTFT 500ms 이하)에 유리한 경량 모델. 이 수치는 계획서의 목표치이며 아직 측정 결과가 아닙니다.
- 비교: Qwen3.5-2B — 한국어 응답 품질 비교
- 같은 평가셋·채점표(0/1/2)로 두 모델을 비교하고, 보드에서 실제 tok/s·TTFT를 측정한 뒤 최종 모델을 확정합니다.
- NPU 목표 성능 미달 시 CPU 추론 또는 더 작은 양자화 모델(Qwen3 0.6B급)로 대체합니다.

## 안전 원칙

- 실제 사용자의 음성 원본은 보드 외부로 전송하지 않습니다. 팀이 직접 작성한 개인정보 없는 학습·평가 문장은 `ml/README.md`에 따라 클라우드 GPU 학습에 사용할 수 있습니다.
- 모델 가중치, 체크포인트, 학습 로그, 음성 녹음 파일은 저장소에 커밋하지 않습니다.

## 브랜치 규칙

- `main`: 시연 또는 제출 가능한 안정 버전
- `develop`: 팀 기능이 합쳐지는 최신 개발 버전
- `feat/<name>`: 기능 개발
- `fix/<name>`: 버그 수정
- `docs/<name>`: 문서 수정
- `chore/<name>`: 설정과 개발 환경 작업

작업 브랜치는 `develop`에서 만들고 Pull Request도 `develop`으로 보냅니다. 시연 가능한 이정표에서만 `develop`을 `main`에 병합합니다. 자세한 절차는 [CONTRIBUTING.md](CONTRIBUTING.md)를 확인하세요.
