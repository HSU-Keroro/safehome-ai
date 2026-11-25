"""SafeHome 음성 v13: 마이크(card 3) → VAD → SenseVoice STT → 팀 백엔드(앱과 같은 요청·승인·결과) → VITS TTS(card 4).

v12와 다른 점: 보드는 모델을 직접 부르지 않고 판단·승인·실행도 하지 않는다.
  STT 문장 → SAFEHOME_API_URL(기본 127.0.0.1:18000, SSH 역방향 터널 → 백엔드 :8000)
  백엔드 → 내부 AI API → 이 보드의 RKLLM(:8081, NPU) → 백엔드 검증·확인 대기 → 공통 가정 상태
  TTS는 백엔드가 검증한 결과(request status/results)만 읽는다. 모델 response는 읽지 않는다.
오디오 장치·VAD·STT·TTS 설정은 v12(safehome_voice_device9.py)와 동일하다.

실행:
  python3 safehome_voice_backend.py           # 마이크
  python3 safehome_voice_backend.py --text    # 키보드 입력 (STT 없이 백엔드·TTS 점검)
  python3 safehome_voice_backend.py --wav a.wav
  --no-audio : 스피커 대신 logs/tts-*.wav 저장,  --no-tts : TTS 생략
"""
import argparse, json, os, subprocess, sys, tempfile, time, wave
from pathlib import Path

import numpy as np
import sherpa_onnx

from speech_text import tts_text
from voice_backend import Api, Dialogue
from mic_handoff import MicHandoff
from voice_preferences import VoicePreferences

HOME = Path.home()
HERE = Path(__file__).resolve().parent
MODELS = HOME / "voice" / "models"

ap = argparse.ArgumentParser()
ap.add_argument("--text", action="store_true", help="키보드 입력 모드")
ap.add_argument("--wav", help="wav 파일 입력")
ap.add_argument("--no-audio", action="store_true", help="스피커 재생 대신 wav 저장")
ap.add_argument("--no-tts", action="store_true", help="TTS 생략")
ap.add_argument("--mic-device", default=os.getenv("SAFEHOME_MIC_DEVICE", "plughw:3,0"),
                help="arecord 입력 장치 (arecord -l로 확인, 가능하면 카드 이름 사용)")
ap.add_argument("--speaker-device", default=os.getenv("SAFEHOME_SPEAKER_DEVICE", "plughw:4,0"),
                help="aplay 출력 장치 (aplay -l로 확인, 가능하면 카드 이름 사용)")
args = ap.parse_args()
MIC = ["arecord", "-q", "-D", args.mic_device, "-f", "S16_LE", "-r", "16000", "-c", "1", "-t", "raw"]
SPK = ["aplay", "-q", "-D", args.speaker_device]

LOGDIR = HERE / "logs"; LOGDIR.mkdir(parents=True, exist_ok=True)
LOG = LOGDIR / ("session-" + str(time.time_ns()) + ".jsonl")
DIALOGUE = Dialogue(Api())
VOICE_PREFERENCES = VoicePreferences(DIALOGUE.api.base, DIALOGUE.api.session)

tts = None
if not args.no_tts:
    tts = sherpa_onnx.OfflineTts(sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(
        vits=sherpa_onnx.OfflineTtsVitsModelConfig(model=str(MODELS / "tts-ko/model.onnx"),
            tokens=str(MODELS / "tts-ko/tokens.txt"), lexicon="", data_dir=str(MODELS / "tts-ko/espeak-ng-data")),
        num_threads=2)))


def speak(text):
    if not tts or not text: return None
    enabled, speed = VOICE_PREFERENCES.read()
    if not enabled:
        print("[음성 안내] 꺼짐 · 화면에서 결과를 확인하세요.", flush=True)
        return None
    print(f"[음성 설정] 속도={speed}", flush=True)
    normalized = tts_text(text)
    if normalized != text:
        print('[발음]', normalized, flush=True)
        with open(LOGDIR / 'tts-normalization.jsonl', 'a', encoding='utf-8') as f:
            f.write(json.dumps({'original': text, 'tts_text': normalized}, ensure_ascii=False) + '\n')
    t0 = time.time(); a = tts.generate(normalized, sid=0, speed=speed)
    pcm = (np.clip(np.asarray(a.samples, dtype=np.float32), -1, 1) * 32767).astype(np.int16)
    path = (LOGDIR / ("tts-" + str(time.time_ns()) + ".wav")) if args.no_audio else Path(tempfile.mktemp(suffix=".wav"))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(a.sample_rate); w.writeframes(pcm.tobytes())
    gen = time.time() - t0
    if not args.no_audio:
        try: subprocess.run(SPK + [str(path)], check=True)
        finally: path.unlink(missing_ok=True)
    return round(gen, 2)


def report(say, rec, started, stt_sec=None):
    active = globals().get('mic')
    if active is not None and active.poll() is None:
        active.kill()  # Do not record the speaker's own TTS.
    rec.update(time=time.strftime('%F %T'), stt_seconds=stt_sec, backend_seconds=round(time.perf_counter() - started, 3),
               note='모델 원문은 내부 AI API 로그(interpret.jsonl)에 따로 남는다. 여기는 백엔드 결과만 기록.')
    for step in rec.get('trace', []):
        print(f"[백엔드] {step['status']}: {step['message']}", flush=True)
    if rec.get('error'): print('[오류]', rec['error'], flush=True)
    print(f"[말하기] {say}   (백엔드 {rec['backend_seconds']:.2f}초" + (f", STT {stt_sec:.2f}초)" if stt_sec else ")"), flush=True)
    rec['spoken'] = say
    try: rec['tts_seconds'] = speak(say)
    except Exception as e:
        rec['tts_error'] = f'{type(e).__name__}: {e}'
        print('[음성 출력 오류]', rec['tts_error'], flush=True)
    with open(LOG, "a", encoding="utf-8") as f: f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def handle(text, stt_sec=None):
    text = text.strip()
    if not text: return
    active = globals().get('mic')
    if active is not None and active.poll() is None:
        active.kill()
    print(f"\n[입력] {text}", flush=True)
    t0 = time.perf_counter()
    say, rec = DIALOGUE.handle(text)
    report(say, rec, t0, stt_sec)


print(f"[SafeHome v13] 백엔드: {DIALOGUE.api.base}  로그: {LOG}", flush=True)

if args.text:
    print("문장을 입력하세요 (빈 줄=종료).")
    while True:
        try: line = input("> ")
        except EOFError: break
        if not line.strip(): break
        handle(line)
    sys.exit(0)

cfg = sherpa_onnx.VadModelConfig(); cfg.sample_rate = 16000
cfg.silero_vad.model = str(MODELS / "silero_vad.onnx"); cfg.silero_vad.threshold = 0.4
cfg.silero_vad.min_silence_duration = 0.5; cfg.silero_vad.min_speech_duration = 0.25
vad = sherpa_onnx.VoiceActivityDetector(cfg, buffer_size_in_seconds=30)
asr = sherpa_onnx.OfflineRecognizer.from_sense_voice(model=str(MODELS / "sense-voice/model.int8.onnx"),
    tokens=str(MODELS / "sense-voice/tokens.txt"), language="ko", use_itn=True, num_threads=4)

PREROLL = 8000
audio = {"buf": np.zeros(0, np.float32), "offset": 0}


def feed(chunk):
    a = audio; a["buf"] = np.concatenate([a["buf"], chunk])
    if len(a["buf"]) > 16000 * 30:
        cut = len(a["buf"]) - 16000 * 30; a["buf"] = a["buf"][cut:]; a["offset"] += cut
    vad.accept_waveform(chunk); done = False
    while not vad.empty():
        start, n = vad.front.start, len(vad.front.samples); vad.pop()
        lo = max(0, start - PREROLL - a["offset"]); hi = max(lo, start + n - a["offset"])
        seg = a["buf"][lo:hi]
        wav = LOGDIR / ("stt-" + str(time.time_ns()) + ".wav")
        with wave.open(str(wav), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
            w.writeframes((np.clip(seg, -1, 1) * 32767).astype(np.int16).tobytes())
        t0 = time.time(); st = asr.create_stream(); st.accept_waveform(16000, seg); asr.decode_stream(st)
        print(f"   (녹음 {len(seg)/16000:.1f}초, 최대음량 {np.abs(seg).max():.2f}, {wav.name})", flush=True)
        handle(st.result.text, round(time.time() - t0, 2)); done = True
    return done


if args.wav:
    with wave.open(args.wav) as w:
        sr = w.getframerate(); x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
        if w.getnchannels() > 1: x = x.reshape(-1, w.getnchannels())[:, 0]
    if sr != 16000:
        n = int(len(x) * 16000 / sr); x = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)
    x = np.concatenate([np.zeros(16000, np.float32), x, np.zeros(16000, np.float32)])
    for i in range(0, len(x), 512): feed(x[i:i + 512])
    vad.flush(); feed(np.zeros(512, np.float32)); sys.exit(0)


def open_mic():
    return subprocess.Popen(MIC, stdout=subprocess.PIPE)


print(f"[오디오] 마이크={args.mic_device}, 스피커={args.speaker_device}", flush=True)
print("[SafeHome v13] 듣는 중… 선택한 파이 마이크에 대고 말하세요 (Ctrl+C 종료)", flush=True)
mic = open_mic()
handoff = MicHandoff(DIALOGUE.api.base, DIALOGUE.api.session)
try:
    next_confirmation_poll = 0.0
    while True:
        if handoff.should_pause():
            if mic is not None:
                mic.kill(); mic.stdout.close(); mic.wait(); mic = None
                vad.reset(); audio.update(buf=np.zeros(0, np.float32), offset=0)
                print("[오디오 전환] 휴대폰 사용 또는 연결 확인 중 · 파이 마이크 대기", flush=True)
            handoff.acknowledge_stopped()
            time.sleep(.05)
            continue
        if mic is None:
            vad.reset(); audio.update(buf=np.zeros(0, np.float32), offset=0)
            mic = open_mic()
            print("[오디오 전환] 파이 마이크 다시 듣는 중…", flush=True)
        changed = False
        if DIALOGUE.pending and time.monotonic() >= next_confirmation_poll:
            next_confirmation_poll = time.monotonic() + 0.5
            t0 = time.perf_counter()
            update = DIALOGUE.poll_pending()
            if update is not None:
                print("\n[앱 결정] 승인·취소 결과 수신", flush=True)
                report(*update, started=t0)
                changed = True
        if not changed:
            data = mic.stdout.read(1024)
            if not data:
                raise RuntimeError(f"마이크 입력이 종료됐어요: {args.mic_device}. arecord 오류와 장치 연결을 확인하세요.")
            changed = feed(np.frombuffer(data, np.int16).astype(np.float32) / 32768)
        if changed:
            mic.kill(); mic.stdout.close(); mic.wait(); vad.reset(); audio.update(buf=np.zeros(0, np.float32), offset=0); mic = open_mic()
            print("\n[SafeHome v13] 듣는 중…", flush=True)
except KeyboardInterrupt:
    pass
finally:
    if mic is not None:
        mic.kill(); mic.stdout.close(); mic.wait()
