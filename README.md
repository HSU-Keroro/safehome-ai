# SafeHome AI

거동이 불편한 고령 1인 가구를 위한 온디바이스 AI 외출·취침 안전 점검 에이전트의 LLM·음성 저장소입니다.

의도 분류용 LLM 학습(LoRA)·평가·양자화(W8A8)·RKLLM 변환, Orange Pi 보드 추론과 VAD·STT·TTS 음성 파이프라인을 관리합니다. 규칙 엔진·MQTT 기기 제어·모바일 앱은 각각 `safehome-backend`, `safehome-frontend` 저장소에서 관리합니다.

## 현재 상태

현재 기준 모델은 추가 학습한 **Qwen3-1.7B의 RKLLM W8A8**입니다. `serving/guarded_rkllm.py`가 파이 NPU 서버를 내부 AI API로 연결하고, `voice/board/`는 파이 마이크·STT·TTS·스피커를 공통 백엔드와 연결합니다. 앱 녹음용 선택적 음성 API도 제공합니다. [공통 연결 실행 안내](docs/shared-voice-integration.md)를 먼저 확인하세요. 모델 가중치는 별도 전달합니다.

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
python -m voice stt --model models/sense-voice --record-seconds 5
python -m voice tts --text "불을 꺼 드릴까요?"
```

## 저장소 간 책임 경계

- 이 저장소(`safehome-ai`)는 의도 JSON을 생성할 뿐 기기를 직접 제어하지 않습니다.
- `safehome-backend`가 JSON 검증, 위험 동작 판단, 사용자 확인과 기기 제어를 담당합니다.
- 공통 규약의 기준 위치는 `safehome-backend`의 `contracts/`입니다. 이 저장소는 그 규약을 참조만 하고 별도 규약을 만들지 않습니다.
- `serving/`이 `safehome-backend`와 HTTP로 연결하는 방안을 1차로 문서화하지만, `voice/`까지 반드시 별도 프로세스로 실행한다고 확정하지는 않았습니다.
- 실행 중 GitHub나 외부 인터넷에 접속해야 하는 구조로 만들지 않습니다. 파이 마이크 경로의 음성은 보드에서 처리합니다. 앱 경로는 개발 환경의 음성 API로 업로드하며 실행 위치를 별도로 설명합니다.
- 기기 상태 관리는 이 저장소가 아니라 `safehome-backend`가 담당합니다.

## 모델 선정

- 최종 시연: Qwen3-1.7B 추가 학습 모델, 9종 기기 요청 해석, RKLLM W8A8.
- Llama 비교와 초기 목표 성능은 과거 실험이며 현재 파이 배포 모델과 구분합니다.
- 양자화는 제공 도커/템플릿의 기본 W8A8·normal·opt1·hybrid0을 사용했습니다. 팀이 학습·병합한 모델과 학습 분할에서 선정한 캘리브레이션301개를 적용했습니다. 알고리즘을 자체 개발하거나 양자화 옵션의 최적값을 탐색했다고 주장하지 않습니다.
- 보드 추가120문항 개발 진단은 핵심값108/120(90%)였으며 STT/TTS·앱·기기 실행을 제외한 수치입니다. 전체 음성 성공률과 구분합니다.

## 안전 원칙

- 파이 마이크 경로의 음성 원본은 보드에서 처리합니다. 앱 마이크 경로는 설정된 로컬 음성 API를 사용합니다. 팀이 직접 작성한 개인정보 없는 학습·평가 문장은 `ml/README.md`에 따라 클라우드 GPU 학습에 사용할 수 있습니다.
- 모델 가중치, 체크포인트, 학습 로그, 음성 녹음 파일은 저장소에 커밋하지 않습니다.

## 브랜치 규칙

- `main`: 시연 또는 제출 가능한 안정 버전
- `develop`: 팀 기능이 합쳐지는 최신 개발 버전
- `feat/<name>`: 기능 개발
- `fix/<name>`: 버그 수정
- `docs/<name>`: 문서 수정
- `chore/<name>`: 설정과 개발 환경 작업

작업 브랜치는 `develop`에서 만들고 Pull Request도 `develop`으로 보냅니다. 시연 가능한 이정표에서만 `develop`을 `main`에 병합합니다. 자세한 절차는 [CONTRIBUTING.md](CONTRIBUTING.md)를 확인하세요.
