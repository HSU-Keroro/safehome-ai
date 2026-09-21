# Voice

마이크 입출력과 sherpa-onnx 기반 Silero VAD, SenseVoice STT, 한국어 VITS TTS 파이프라인을 관리합니다. Orange Pi에서 실행하며, 인식한 텍스트와 안내 문장 재생을 `safehome-backend`와 연결합니다.

`serving/`과 마찬가지로 별도 프로세스로 실행할지는 아직 확정하지 않았습니다. 실제 사용자의 음성은 보드 내부에서만 처리하며 외부로 전송하지 않습니다.

