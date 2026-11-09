# 백엔드용 STT·TTS API

앱은 safehome-backend에 연결하고, 백엔드는 같은 컴퓨터의 이 내부 API를 호출합니다.
SenseVoice INT8와 한국어 VITS를 시작할 때 한 번씩 로드합니다. Qwen API(8001)와는 별도 프로세스입니다.
이 서비스는 인식·음성 합성만 하며 요청 승인이나 기기 실행을 하지 않습니다.

## 실행

Python 3.11 이상, 저장소 루트에서 실행합니다. 모델은 팀 공유 자료에서 별도로 받습니다.

```bash
python -m pip install -r voice/requirements-api.txt
export SAFEHOME_STT_MODEL_PATH="/절대경로/models/sense-voice"
export SAFEHOME_TTS_MODEL_PATH="/절대경로/models/tts-ko"
python -m uvicorn voice.api:create_app --factory --host 127.0.0.1 --port 8002 --workers 1
```

Windows PowerShell은 `export NAME="값"` 대신 `$env:NAME="값"`을 사용합니다.
`GET http://127.0.0.1:8002/health`와 `/docs`에서 상태·규약을 확인합니다.
`SAFEHOME_VOICE_TIMEOUT` 기본 30초는 업로드·모델 처리 각각의 제한 시간입니다.
모델 연산은 HTTP 제한 시간이 지나도 강제로 중단되지 않습니다. 실제 연산이 끝날 때까지 다음 요청은 503입니다.
동시 요청은 STT·TTS 공통으로 한 건만 처리하며 대기열은 없습니다.
모델 로딩 실패 시 서버 시작이 실패합니다. 자동 다운로드는 하지 않습니다.

## STT — POST /internal/v1/stt

백엔드가 WAV **파일 내용 자체**를 본문에 보냅니다. multipart나 JSON/base64가 아닙니다.

- `Content-Type: audio/wav`
- `X-Request-ID`: 영문·숫자·하이픈·밑줄 1~128자
- 16-bit PCM WAV, 모노 또는 스테레오, 최대 30초·6MB
- 샘플레이트: 16000 / 22050 / 24000 / 44100 / 48000 Hz. 권장 16000 Hz 모노.
- AAC/M4A/MP3 자동 변환은 없습니다. 앱·백엔드에서 WAV로 맞춰야 합니다.

```bash
curl http://127.0.0.1:8002/internal/v1/stt \
  -H 'Content-Type: audio/wav' -H 'X-Request-ID: voice-001' \
  --data-binary @sample.wav
```

성공 응답(200):

```json
{"request_id":"voice-001","text":"가스 밸브 잠겼는지 확인해 줘","language":"ko"}
```

인식 문장을 앱에 보여준 뒤 사용자가 ‘명령 실행’을 누르면 기존 백엔드
`POST /api/v1/requests`의 `input.type="text"`로 제출합니다.
이 STT API는 AI를 자동 호출하지 않습니다. 확인 질문에 대한 후속 발화는 백엔드의
기존 세션과 `reply_to_request_id` 규칙을 유지해야 합니다.

## TTS — POST /internal/v1/tts

```json
{"request_id":"req-001","text":"가스 밸브 상태를 확인할게요.","speed":1.0}
```

`request_id` 규칙은 STT와 같습니다. `text`는 비어 있지 않은 최대 500자,
`speed`는 기본 1.0, API 허용 범위 0.5~2.0입니다. 이 범위는 서비스 운영 제한이며 모델 자체의 최솟값·최댓값이나 음질 보장이 아닙니다.
추가 필드는 허용하지 않습니다.

성공 응답(200): **audio/wav 바이너리**, `X-Request-ID` 헤더로 요청을 식별합니다.
백엔드가 받은 음성을 앱으로 전달하거나 별도 다운로드 경로로 제공해야 합니다.
기존 `speech.requested` 이벤트의 `text`를 합성하는 데 사용할 수 있습니다.
모델의 원문 대신 **백엔드가 확정한 확인 질문·처리 결과 안내**를 전달하세요.

```bash
curl http://127.0.0.1:8002/internal/v1/tts \
  -H 'Content-Type: application/json' \
  -d '{"request_id":"req-001","text":"가스 밸브 상태를 확인할게요.","speed":1.0}' \
  --output notice.wav
```

## 오류·보관·남은 연결

오류는 `{"error":{"code":"...","message":"..."}}`입니다.
400 잘못된 JSON, 408 전송 시간 초과, 413 파일 크기 초과, 415 형식 미지원,
422 잘못된 필드·WAV·음성 인식 없음, 503 처리 중·실행 실패, 504 모델 처리 시간 초과.
403은 로컬 이외의 접속입니다. 프록시를 통해 외부에 노출하지 마세요.

녹음과 합성 파일은 처리용 임시 폴더에서 자동 삭제하며 입력 문장·녹음·모델 경로를 오류 로그나 응답에 노출하지 않습니다.
응답은 `Cache-Control: no-store`입니다. 백엔드의 파일 보관·세션 인증·앱 전송은 별도로 구현해야 합니다.

- 현재 제공 범위: 내부 STT/TTS API, 기존 음성 CLI·Qwen API 유지.
- 미구현: safehome-backend의 앱용 업로드·음성 제공 경로, 앱 녹음·재생 연결.
- 미확인: Android 실기기와 Orange Pi의 설치·처리 속도·동시 메모리. RKLLM 연결은 별도입니다.
- 검사: `python -m unittest discover -s voice/tests -v` (테스트용 httpx 필요), 기존 AI API는 `python -m unittest discover -s serving/tests -v`.
