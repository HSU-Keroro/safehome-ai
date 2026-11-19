# Qwen·음성·공통 백엔드 연결

## 구성

- `safehome-backend`: 앱·보드 요청, 9종 상태, 확인·취소·만료, 실행 후 재조회.
- `serving.guarded_rkllm`: 기존 파이 RKLLM HTTP 서버를 내부 의도 API로 연결. 원문 모델 출력과 실행 전 보정은 로그에서 구분한다.
- `voice/board/`: 보드 마이크·보드 STT/TTS·보드 스피커 실행본.
- `voice.api`: 앱 녹음 업로드와 결과 합성을 위한 선택적 음성 API. 시험 구성에서는 맥 CPU에서 실행했다. 이것을 파이 음성 경로와 혼동하지 않는다.

외부 클라우드 추론은 사용하지 않는다. 맥 백엔드/브리지와 파이 Qwen을 연결하는 개발 구성은 보드 단독 실행과 다르다. 학습 Qwen3-1.7B의 W8A8 파일과 제공 음성 모델은 별도 전달한다.

## 파이 Qwen을 내부 AI API로 연결

RKLLM Toolkit/Runtime 1.3.0으로 변환·검증한 모델을 제공 보드 서버에 로드하고, loopback 8081로 실행한다. 제공 보드 패키지의 실제 인자를 확인한다. 모델과 채팅 템플릿 sidecar를 함께 둔다. 검증 기준은 문맥4096, 원본 시스템 지시, top_k1/repeat_penalty1.0이다. 이 저장소의 어댑터는 서버 내부 샘플링 구현을 대체하지 않는다.

SSH `-L 127.0.0.1:18091:127.0.0.1:8081` 터널을 연 뒤 이 레포 루트에서:

```bash
python -m pip install -r serving/requirements-rkllm.txt
SAFEHOME_RKLLM_URL=http://127.0.0.1:18091/v1/chat/completions \
SAFEHOME_INFERENCE_TIMEOUT=25 \
python -m uvicorn serving.guarded_rkllm:app --host 127.0.0.1 --port 8002
```

이 경로는 Hugging Face 모델을 로딩하지 않으므로 Transformers·PyTorch 설치가 필요하지 않다. `SAFEHOME_INTERPRET_LOG` 기본값은 작업 폴더의 `logs/interpret.jsonl`이다. 로그에 사용자 입력이 포함되므로 공유하지 않는다. 가스 열기·전열 켜기·도어락 해제는 허용 출력으로 전달하지 않으며 최종 실행 허가는 백엔드가 다시 검사한다.

## 앱 음성 API (선택)

```bash
python -m pip install -r voice/requirements-api.txt
SAFEHOME_STT_MODEL_PATH=/absolute/models/sense-voice \
SAFEHOME_TTS_MODEL_PATH=/absolute/models/tts-ko \
python -m uvicorn voice.api:create_app --factory --host 127.0.0.1 --port 8003 --workers 1
```

백엔드에 `SAFEHOME_VOICE_URL=http://127.0.0.1:8003`을 설정한다. 앱 녹음 변환에는 백엔드의 ffmpeg도 필요하다. 앱은 인식 문장을 확인 후 기존 요청 API에 제출한다. 파이 음성만 쓰면 이 음성 서버가 필요하지 않다. 자세한 보드 시작 방법은 [보드 안내](../voice/board/README.md)를 참고한다.

## 자동 검사

모델이나 실제 서버에 요청하지 않는 계약·가드 검사:

```bash
python -m unittest discover -s serving/tests -v
python -m unittest discover -s voice/tests -v
python -m unittest discover -s voice/board/tests -v
```
