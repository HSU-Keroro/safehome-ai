# 팀원 모델 PC 테스트 도구

각자 학습한 Llama-3.2-1B-Instruct 모델을 같은 도구로 테스트합니다. 병합한 전체 모델 또는 원본+LoRA 어댑터를 로컬 경로로 지정합니다. 모델을 한 번 로드하여 입력 여러 건에 재사용합니다.

추가 학습·자동 다운로드·STT·TTS·HTTP·실제 기기 실행은 하지 않습니다. Orange Pi 양자화 모델의 NPU 실행 코드는 별도로 준비해야 합니다.

## 설치

저장소 루트에서 Python 3.11 또는 3.12의 별도 가상환경으로 설치합니다. PyTorch는 사용하는 CPU/GPU 환경에 맞춰 설치하세요.

```bash
python3.11 -m venv .venv-hello-sini
source .venv-hello-sini/bin/activate
python -m pip install -r tools/local-test/requirements.txt
```

## 병합 모델 테스트

각자 모델 전체 폴더를 지정합니다. 가중치·config·토크나이저·chat template이 필요합니다.

```bash
python tools/local-test/try_hello_sini.py --model models/hello-sini-v7
python tools/local-test/try_hello_sini.py --model models/team-member-merged
```

models/team-member-merged는 예시 경로입니다. 본인 파일이 있는 실제 경로를 입력하세요.

## 원본 + LoRA 테스트

병합하지 않았다면 학습에 사용한 원본의 정확한 revision을 로컬에 준비하고, 어댑터를 별도로 지정합니다. v7이나 다른 팀원의 병합 모델을 원본으로 지정하면 어댑터가 중복 적용될 수 있으니 사용하지 마세요.

```bash
python tools/local-test/try_hello_sini.py \
  --model models/llama-3.2-1b-original \
  --adapter models/team-member-adapter
```

어댑터에 tokenizer_config.json이 있으면 그 폴더의 토크나이저를 사용하고, 없으면 원본 폴더를 사용합니다. 별도로 저장한 토크나이저는 --tokenizer 경로로 지정합니다. 도구는 원본 revision이 학습 당시와 같은지 자동 입증하지 않으므로 학습 기록과 대조하세요.

## 학습 때 입력 형식이 달랐다면

기본은 v7 프롬프트, user 메시지에 text/context JSON, 템플릿 날짜2026-10-07입니다. v7과 같은 입력으로 학습했다면 그대로 사용합니다.

다른 프롬프트로 학습했다면 정확한 system 프롬프트를 UTF-8 .txt로 저장해 --prompt-file로 지정합니다. system 메시지 없이 학습했다면 빈 파일을 지정할 수 있습니다. 학습 때 user 메시지가 일반 문장이었다면 --input-mode text를 선택합니다. 이 모드는 확인 문맥을 지원하지 않으며 질문·대기를 지정하면 오류로 중단합니다. 지원하지 않는 다른 대화 형식은 이 도구에 억지로 맞추지 말고 입력 구성을 별도로 확장해야 합니다.

```bash
python tools/local-test/try_hello_sini.py \
  --model models/team-member-merged \
  --prompt-file /실제경로/system-prompt.txt \
  --input-mode json \
  --date-string 2026-10-07
```

시작할 때 모델·어댑터·토크나이저·프롬프트 경로와 입력 모드를 출력하므로, 원하는 설정인지 확인하세요.

## 문장과 문맥 테스트

```bash
python tools/local-test/try_hello_sini.py --model models/hello-sini-v7 --text "불 꺼 줘"
python tools/local-test/try_hello_sini.py --model models/hello-sini-v7 \
  --text "응" --question "불을 꺼 드릴까요?" --pending
```

반복 입력 시 아래 명령을 사용합니다.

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

각 문장은 수동으로 설정한 문맥의 독립 테스트입니다. 모델 응답이 다음 질문으로 자동 연결되지 않습니다.

## 공통 조건과 제한

- 기본 생성: 샘플링 없음, 최대 생성256토큰, 전체 길이 제한4096. --max-new-tokens 및 --max-length로 변경합니다.
- --device auto는 CUDA, MPS, CPU 순서로 선택합니다. CPU는 FP32, GPU는 FP16입니다. 장치 차이로 출력이 달라질 수 있습니다.
- 허용 출력은 헬로시니 JSON 5필드와 확정 기기·동작입니다. 형식이 다른 모델은 raw_output과 오류를 표시하며 실행하지 않습니다.
- 같은 입력·문맥·채점 기준으로 비교해야 합니다. 프롬프트를 바꿔 비교하면 모델과 프롬프트의 효과가 함께 포함됩니다. 이 수동 도구는 정답률을 자동 계산하거나 최적 모델을 선정하지 않습니다.
- HF 형식의 비양자화 Llama 모델·LoRA용입니다. GGUF, RKLLM, ONNX 및 bitsandbytes 양자화 실행은 지원하지 않습니다.
- JSON 검사 통과가 의미 해석 정확성이나 기기 실행 안전성을 입증하지 않습니다. 백엔드의 규약과 검사·상태 관리가 필요합니다.
- models/와 모델 가중치·개인 프롬프트에 포함된 비밀값은 Git에 올리지 않습니다. 모델은 별도 전달합니다.

파일 역할: try_hello_sini.py는 터미널 입력, hello_sini_local.py는 모델 로드·추론·출력 검사, requirements.txt는 PC 실행 의존성입니다. configs/hello_sini_v7.py는 기본값으로 쓰는 v7 학습 당시 프롬프트이며 팀원 모델을 v7로 고정하지 않습니다.
