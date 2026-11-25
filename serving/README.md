# Serving

Mac/PC에서 백엔드와 연결하는 AI 내부 API는 [API.md](API.md)를 참고하세요.

Orange Pi에서 모델을 로딩하고 NPU로 추론하며, 추론 요청을 처리하는 부분을 관리합니다. `ml/`이 만든 `.rkllm` 결과물을 RKLLM Runtime으로 로드해 발화를 의도 JSON으로 변환합니다.

`safehome-backend`와는 HTTP로 연결하는 방안을 1차로 문서화합니다. 다만 이 저장소와 `voice/`를 반드시 별도 프로세스로 실행한다고 확정하지는 않았으며, 실제 프로세스·포트 구성은 이후 결정합니다.

LLM은 의도 JSON만 생성하며 기기를 직접 제어하지 않습니다. JSON 검증, 위험 동작 판단, 사용자 확인과 기기 제어는 `safehome-backend`가 담당합니다.

## 현재 파이 연결 실행본

`guarded_rkllm.py`와 `rkllm_engine.py`를 사용합니다. [실행·검증 범위](../docs/shared-voice-integration.md)를 참고하세요. 위의 초기 프로세스 미확정 설명과 달리 현재 시험 구성은 공통 backend8000 → 내부 AI8002 → SSH18091 → 파이 RKLLM8081입니다.

## 응답 생성 단축

보드용 [생성 중단 서버](STOP_SERVER.md)는 핵심 판단 뒤 사용하지 않는 안내 생성을 중단한다. 모델·양자화 교체 없이 적용한 실행 서버 변경이며, Mac 내부 어댑터는 기존 `guarded_rkllm.py`를 재사용한다.
