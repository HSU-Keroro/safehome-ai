# Scripts

헬로시니 팀원 모델 PC 테스트 도구는 `tools/local-test/`에서 별도로 관리합니다. [실행 안내](../docs/hello-sini-v7-local.md)를 참고하세요. 모델 가중치는 Git에 포함하지 않습니다.

AI 개발 환경 설치, 학습·변환 실행, 보드 추론 성능(tok/s, TTFT, 메모리) 측정에 반복해서 사용하는 스크립트를 관리합니다.

측정 스크립트가 만드는 tok/s, TTFT 수치는 실제 측정 결과이며, `ml/README.md`·수행계획서에 적힌 목표치와 구분해서 기록합니다.

## 선택적인 Mac 모델 수동 시험

운영 Qwen3-1.7B RKLLM 서버와 별개인 연구용 도구이다. 시연 실행에서 호출하지 않는다. torch와 transformers가 설치된 별도 환경에서만 실행한다. 이 준비 작업에서는 모델을 실행하거나 다운로드하지 않았다.

- `try_llama.py`: Llama-3.2-1B-Instruct의 고정 revision이 로컬 Hugging Face 캐시에 있어야 한다(`local_files_only=True`). `--device auto|mps|cpu`, `--prompt` 지원. 접근 권한과 모델 이용 조건을 별도 확인한다.
- `try_qwen.py`: Qwen3.5-2B 텍스트 응답 수동 시험. MPS가 필요하며 최초 실행 시 고정 revision의 토크나이저·모델을 네트워크로 다운로드한다. 운영 모델 교체나 속도 비교 결과로 간주하지 않는다.

두 도구는 학습·기기 제어를 수행하지 않는다. 가중치, 캐시, 계정 토큰은 커밋하지 않는다. 실행 의존성은 해당 모델을 지원하는 torch/transformers 환경이며 보드용 requirements에 섞지 않는다.
