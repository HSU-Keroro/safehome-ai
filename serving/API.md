> 9종 기기 로컬 정책 확장: `serving/device-policy.json`과 `runtime-system-prompt.txt`를 사용합니다. 가스 열기·전열기구 켜기·도어락 해제는 금지합니다. 기본 프롬프트는 기존 9종 학습 프롬프트에서 해당 안전 정책만 수정한 실행용 사본입니다. 모델 가중치·과거 학습/평가 도구는 변경하지 않았습니다. 9종을 해석하려면 해당 기기를 학습한 모델·어댑터를 지정해야 합니다. 아래의 과거 모델 경로 예시는 9종 모델 선택을 보장하지 않습니다. 실제 모델의 변경 프롬프트 추론 정확도 및 RKLLM/오렌지파이 연결은 별도 시험 대상입니다.

# AI 내부 API 실행

`safehome-backend` PR #7의 `POST /internal/v1/interpret` 규약에 맞춘 Mac/PC용 서버입니다.
로컬 모델만 사용하며 다운로드·학습·기기 제어·STT/TTS는 하지 않습니다.
Qwen3는 `enable_thinking=false`, Llama는 학습 템플릿 날짜 `2026-10-07`을 사용합니다.
실제 파이 RKLLM 연결은 [공통 연결 안내](../docs/shared-voice-integration.md)의 `serving.guarded_rkllm:app`을 사용합니다. 아래는 별도 PC Transformers 모델 시험 경로입니다.

저장소 루트에서 의존성을 설치합니다. 기존 가상환경을 사용합니다.

```bash
python -m pip install -r serving/requirements.txt
```

모델 경로는 각자의 로컬 폴더로 지정합니다. 아래는 현재 Mac의 학습 2,430건 Qwen 설정입니다.

```bash
export SAFEHOME_MODEL_PATH="$(cd ../마음AI_음성테스트_20261101/provided/models/qwen3-1.7b-base && pwd)"
export SAFEHOME_ADAPTER_PATH="$(cd ../마음AI_음성테스트_20261101/provided/models/qwen3-1.7b-trained-3039/adapter && pwd)"
python -m uvicorn serving.api:create_app --factory --host 127.0.0.1 --port 8001 --workers 1
```

모델은 시작 시 한 번 로드합니다. 준비 후 `http://127.0.0.1:8001/docs`에서 호출할 수 있습니다.
토크나이저는 어댑터에 저장된 것을 우선 사용합니다. 다른 토크나이저는
`SAFEHOME_TOKENIZER_PATH`, 다른 학습 프롬프트는 `SAFEHOME_PROMPT_FILE`로 지정합니다.
모델·어댑터·토크나이저·프롬프트 조합은 학습 당시와 같아야 합니다.
Llama 병합 모델을 사용할 때는 `SAFEHOME_MODEL_PATH`를 해당 폴더로 바꾸고
`unset SAFEHOME_ADAPTER_PATH`를 실행합니다.

별도 터미널에서 요청합니다.

```bash
curl http://127.0.0.1:8001/internal/v1/interpret \
  -H 'Content-Type: application/json' \
  -d '{"request_id":"req-001","text":"조명 꺼 줘","context":{"last_system_message":null,"pending_confirmation":false}}'
```

성공 응답은 `{"request_id":"req-001","intent_json":{...모델의 5필드...}}`입니다.
`request_id`는 모델에 입력하지 않고 받은 값을 그대로 반환합니다.
문장·문맥은 기존 학습용 `text/context` JSON으로 렌더링합니다.
상태를 API에 누적하지 않으며 확인 질문·대기 상태는 매 요청마다 백엔드가 전달합니다.

## 백엔드 연결

백엔드 `.env`에서 다음 값을 설정하고 팀원의 실행 안내에 따라 서버를 시작합니다.

```dotenv
SAFEHOME_AI_URL=http://127.0.0.1:8001/internal/v1/interpret
SAFEHOME_DEVICE_MODE=simulated
```

앱은 백엔드를 호출합니다. AI API는 보드 내부용으로 loopback에만 바인딩합니다.
API 서버는 `workers=1`로 실행해 모델 중복 로드를 피합니다.
별도 실행 중인 3D 가정 시뮬레이터와 백엔드의 메모리 모의 기기는 아직 연결되지 않았습니다.

## 제한 및 오류

- 추론 기본 제한은 12초이며 백엔드 기본 15초보다 짧습니다. CPU처럼 느린 환경에서는
  `SAFEHOME_INFERENCE_TIMEOUT`과 백엔드의 `SAFEHOME_MODEL_TIMEOUT`을 함께 늘리세요.
- 동시에 한 건만 생성하고 나머지는 503 `MODEL_BUSY`로 거절합니다. 대기열은 없습니다.
- HTTP 시간 초과(504) 후에도 이미 시작한 생성은 즉시 중단되지 않습니다.
  해당 생성이 끝날 때까지 모델 잠금을 유지하므로 재요청을 동시에 실행하지 않습니다.
- 입력은 4,000자까지, 입력 토큰+출력 256토큰은 4,096 이내여야 합니다. 자동 잘림은 없습니다.
- 잘못된 입력은 400/422, 출력 형식·허용값·종료 토큰 문제는 502입니다.
  모델 오류 원문은 HTTP 응답에 노출하지 않습니다.
- 형식·허용값 검사는 의미 해석의 정확성을 보장하지 않습니다.
- 모델 경로 오류 등 시작 실패 시 서버가 준비되지 않습니다. `/health`는 준비된 프로세스와
  사용 중 여부만 나타내며 모델의 정답률을 뜻하지 않습니다.

모델 없이 API 경계를 검사합니다.

```bash
python -m unittest discover -s serving/tests -v
```
