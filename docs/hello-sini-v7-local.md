# 헬로시니 팀원 모델 로컬 테스트

**Built with Llama**

`tools/local-test/`는 PC 테스트 전용입니다. Orange Pi용 `serving/` 실행 코드와 의존성을 분리하며, 최종 보드 실행 코드로 사용하지 않습니다.

v7 seed42 5에폭의 병합 모델로 텍스트를 의도 JSON으로 해석합니다. 모델을 한 번 로드해 여러 문장을 테스트합니다. STT·TTS·HTTP·기기 실행은 연결하지 않습니다.

v7에 고정된 실행기가 아닙니다. 각자 병합 모델 경로를 `--model`로 지정하거나 원본 경로와 `--adapter`를 함께 지정할 수 있습니다. 학습 프롬프트와 입력 모드도 선택합니다. [공통 도구 안내](../tools/local-test/README.md)에 팀원 모델 실행 예시를 정리했습니다.

## VS Code 실행

VS Code에서 `safehome-ai` 폴더를 열고 새 터미널에서 아래 명령을 실행하세요. Python 3.11 또는 3.12를 사용하세요. 기존 `.venv` 대신 별도 환경을 사용합니다.

```bash
python3.11 -m venv .venv-hello-sini
source .venv-hello-sini/bin/activate
python -m pip install -r tools/local-test/requirements.txt
python tools/local-test/try_hello_sini.py --model models/hello-sini-v7
```

문장을 입력하면 JSON이 나옵니다. `/quit`으로 종료합니다. Mac MPS 또는 NVIDIA CUDA를 자동 선택하며, GPU가 없으면 CPU를 사용합니다. CPU는 느릴 수 있습니다.

한 문장만 실행하거나 CPU를 지정할 수도 있습니다.

```bash
python tools/local-test/try_hello_sini.py --model models/hello-sini-v7 --text "불 꺼 줘"
python tools/local-test/try_hello_sini.py --model models/hello-sini-v7 --text "응" --question "불을 꺼 드릴까요?" --pending
python tools/local-test/try_hello_sini.py --model models/hello-sini-v7 --text "불 꺼 줘" --device cpu
```

## 반복 테스트에서 문맥 설정

```text
/question 불을 꺼 드릴까요?
/pending on
응
아니, 그대로 둬
/pending off
응
/clear
불 꺼 줘
/quit
```

모든 발화는 지정한 문맥을 사용하는 독립 테스트입니다. 질문·확인 대기는 수동으로 설정하고 초기화합니다. 모델 응답을 다음 질문으로 자동 저장하지 않습니다. 실제 대화 상태 관리는 추후 백엔드와 연결해야 합니다.

## 모델 배치·공유

로컬 경로는 `models/hello-sini-v7/`이고 config, safetensors 2개, 가중치 인덱스, 토크나이저·템플릿 파일이 함께 있어야 합니다. `--model /다른/모델/경로`로 지정할 수도 있습니다.

모델 파일은 Git에서 제외합니다. 팀원에게 공유한 전체 모델 ZIP의 `model/` 안에 있는 파일을 이 경로에 배치하고 LICENSE.txt, USE_POLICY.md, NOTICE.txt도 함께 보관하세요. 토큰을 코드나 Git에 넣지 마세요. 모델 실행 자체에는 Hugging Face 로그인이 필요 없습니다. 최초 라이브러리 설치에는 인터넷이 필요합니다.

`configs/hello_sini_v7.py`는 학습 때 사용한 프롬프트·입력 구성을 그대로 보존합니다. 응답 종료는 `<|eot_id|>`(128009)이며 종료 토큰을 별도로 덧붙이지 않습니다.

## 제한

v7 검증 핵심 정답369/403(91.56%)은 모델 선택에 사용한 개발용 점수입니다. 같은 개발용 합성299건에서 병합 전후 모두261/299(87.29%)이며 출력도 일치했습니다. 기존85건과 신규15건을 합친100건에서는89/100(89.00%)입니다. 문항 구성은 서로 다르며, AI 정답·문자열 및 핵심 표현 유사 사례 등의 한계가 있습니다. 실제 음성·기기 실행 안전성·보드 성능은 검증하지 않았습니다.

기본 출력 검증은 형식과 허용 기기·동작을 확인합니다. 검증 통과가 의미 해석의 정확성이나 실제 실행 안전성을 보장하지 않습니다. LLM은 JSON만 생성하고 실제 실행 판단·대화 상태·기기 제어는 `safehome-backend`가 담당합니다. 이 코드는 기존 backend 계약을 변경하지 않습니다.
