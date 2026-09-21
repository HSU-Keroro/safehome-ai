# SafeHome AI

거동이 불편한 고령 1인 가구를 위한 온디바이스 AI 외출·취침 안전 점검 에이전트의 LLM·음성 저장소입니다.

의도 분류용 LLM 학습(LoRA)·평가·양자화(W8A8)·RKLLM 변환과, sherpa-onnx 기반 VAD·STT·TTS 음성 파이프라인을 관리합니다. 규칙 엔진·MQTT 기기 제어·모바일 앱은 각각 `safehome-backend`, `safehome-mobile` 저장소에서 관리합니다.

## 현재 상태

프로젝트 초기 설정 단계입니다. `ml/`, `voice/`는 `safehome-backend`에서 분리해 온 상태이며, 기능은 `develop` 브랜치에서 순차적으로 추가합니다.

## 저장소 구조

```text
safehome-ai/
├── ml/     학습 데이터, LoRA, 평가, 양자화·RKLLM 변환
└── voice/  VAD, STT, TTS 파이프라인
```

## 모델 선정

- 기본: **Llama-3.2-1B-Instruct** — NPU 속도(15 tok/s 이상, TTFT 500ms 이하) 목표에 유리한 경량 모델
- 비교: Qwen3.5-2B — 한국어 응답 품질 비교
- 같은 평가셋·채점표(0/1/2)로 두 모델을 비교하고, 보드에서 실제 tok/s·TTFT를 측정한 뒤 최종 모델을 확정합니다.
- NPU 목표 성능 미달 시 CPU 추론 또는 더 작은 양자화 모델(Qwen3 0.6B급)로 대체합니다.

## 안전 원칙

- LLM은 의도 JSON만 생성하며 기기를 직접 제어하지 않습니다. 실제 제어는 `safehome-backend`의 규칙 엔진이 수행합니다.
- 음성 원본과 학습·평가 데이터는 저장소 외부(클라우드 서비스 등)로 전송하지 않습니다.
- 모델 가중치, 체크포인트, 학습 로그, 음성 녹음 파일은 저장소에 커밋하지 않습니다.

## 브랜치 규칙

- `main`: 시연 또는 제출 가능한 안정 버전
- `develop`: 팀 기능이 합쳐지는 최신 개발 버전
- `feat/<name>`: 기능 개발
- `fix/<name>`: 버그 수정
- `docs/<name>`: 문서 수정
- `chore/<name>`: 설정과 개발 환경 작업

작업 브랜치는 `develop`에서 만들고 Pull Request도 `develop`으로 보냅니다. 시연 가능한 이정표에서만 `develop`을 `main`에 병합합니다. 자세한 절차는 [CONTRIBUTING.md](CONTRIBUTING.md)를 확인하세요.
