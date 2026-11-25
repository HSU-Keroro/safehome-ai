"""제공 LLM 서버 (프로세스 A) — RKLLM 런타임을 NPU 에서 돌리고 OpenAI 호환 HTTP API 로 서빙.
실행:  python3 fastapi_server.py --model ~/rkllm/<팀모델>.rkllm [--port 8080] [--chat-template auto|none|llama3|qwen]
       (보통은 run_server.sh 한 줄로 띄운다)
팀이 바꾸는 것: --model 경로. system 지시는 클라이언트가 messages 에 넣으면 chat template 에 적용된다.
모델 계열 무관: 변환 시 함께 생긴 <모델>.rkllm.json(템플릿 조각)을 읽어 system 을 넣는다(auto). 추론 모델의 <think>…</think> 는 출력에서 뺀다."""
import argparse, json, os, re, sys, threading, time, uuid
sys.path.insert(0, str(__import__('pathlib').Path.home() / 'rkllm/server'))
import rkllm_binding as rk

from pathlib import Path
import math
_perf = {}
_original_callback = rk.callback_impl

def measured_callback(result, userdata, state):
    if state == rk.LLMCallState.RKLLM_RUN_FINISH and bool(result):
        p = result.contents.perf
        values = {name: getattr(p, name) for name, _ in rk.RKLLMPerfStat._fields_}
        if all(isinstance(v, (int, float)) and math.isfinite(v) and v >= 0 for v in values.values()):
            _perf.update(values)
    return _original_callback(result, userdata, state)
rk.callback = rk.LLMResultCallback_type(measured_callback)

def greedy_sampling():
    p = rk.RKLLMSamplingParam()
    p.top_k = 1; p.top_p = 1.0; p.temperature = 1.0
    p.repeat_penalty = 1.0
    p.frequency_penalty = 0.0; p.presence_penalty = 0.0
    p.mirostat = 0; p.mirostat_tau = 5.0; p.mirostat_eta = 0.1
    return p

def host_metrics():
    status = {}
    for line in Path('/proc/self/status').read_text().splitlines():
        if line.startswith(('VmRSS:', 'VmHWM:')):
            key, val = line.split(':',1); status[key+'_kb'] = int(val.split()[0])
    status['thermal_celsius'] = {}
    for temp in Path('/sys/class/thermal').glob('thermal_zone*/temp'):
        try: status['thermal_celsius'][temp.with_name('type').read_text().strip()] = int(temp.read_text()) / 1000
        except (OSError, ValueError): pass
    return status
print('[profile] explicit top_k=1, repeat_penalty=1.0; no clock pinning; original server/binding unchanged',flush=True)

from fastapi import Body, FastAPI
from fastapi.responses import JSONResponse, StreamingResponse
import uvicorn

# system 지시를 넣을 때 쓰는 모델별 chat template (rkllm_set_chat_template 에 그대로 전달)
TEMPLATES = {
    "llama3": ("<|start_header_id|>system<|end_header_id|>\n\n{system}<|eot_id|>",
               "<|start_header_id|>user<|end_header_id|>\n\n",
               "<|eot_id|><|start_header_id|>assistant<|end_header_id|>\n\n"),
    "qwen":   ("<|im_start|>system\n{system}<|im_end|>\n",
               "<|im_start|>user\n",
               "<|im_end|>\n<|im_start|>assistant\n"),
}

ap = argparse.ArgumentParser()
ap.add_argument("--model", required=True, help="~/rkllm/<이름>.rkllm 절대 경로")
ap.add_argument("--port", type=int, default=8080)
ap.add_argument("--platform", default="rk3588")
ap.add_argument("--chat-template", default="auto", choices=["auto", "none", "llama3", "qwen"],
                help="auto: <모델>.rkllm.json 사이드카에서 템플릿 조각을 읽음(없으면 none). none: 내장 템플릿만 사용(system 무시)")
ap.add_argument("--keep-think", action="store_true", help="추론 모델의 <think>…</think> 블록을 출력에 남긴다 (기본: 제거)")
ap.add_argument("--max-context", type=int, default=0, help="런타임 컨텍스트 길이. 0 이면 사이드카의 max_context(변환 시 값), 없으면 4096")
args = ap.parse_args()

# 사이드카(convert.py 가 생성): mode · system_supported · system_fmt/prefix/postfix · user_prefix/user_postfix · max_context
_sp = os.path.expanduser(args.model) + ".json"
INFO = json.load(open(_sp, encoding="utf-8")) if os.path.exists(_sp) else None   # max_context 등은 템플릿 모드와 무관하게 사용
SIDE = None
if args.chat_template == "auto":
    if INFO is not None:
        SIDE = INFO
        if SIDE.get("mode") != "chat_template":
            print(f"[fastapi] 사이드카 mode={SIDE.get('mode')} — 커스텀 프롬프트 형식이라 system 메시지는 무시합니다", flush=True)
        elif not SIDE.get("system_supported"):
            print("[fastapi] 이 모델 템플릿은 system 역할을 거부합니다 — system 은 user 발화 앞에 합쳐서 보냅니다", flush=True)
    else:
        print(f"[fastapi] 사이드카 없음 ({_sp}) → 내장 템플릿만 사용 (system 무시). 변환 산출물의 .rkllm.json 을 함께 복사하세요", flush=True)
        args.chat_template = "none"
THINK_RE = re.compile(r"<think>.*?</think>\s*", re.S)

app = FastAPI(title="rkllm-fastapi")
lock = threading.Lock()                      # NPU 는 한 번에 한 요청
MAX_CTX = args.max_context or (INFO or {}).get("max_context") or 4096          # 변환 시 max_context 를 넘으면 init 실패
model = rk.RKLLM(os.path.expanduser(args.model), None, None, args.platform, max_context_len=MAX_CTX)   # rkllm_init — 모델을 NPU 에 적재
NAME = getattr(model, "model_name", "rkllm")
_applied_system = None
print(f"[fastapi] model loaded: {NAME}  (chat-template: {args.chat_template}, max_context_len: {MAX_CTX})", flush=True)


def apply_system(system):
    """system 지시가 바뀌었을 때만 런타임 chat template 을 다시 설정. 반환: 실제로 모델에 보낼 user 텍스트 접두사"""
    global _applied_system
    if args.chat_template == "none":
        return ""
    if SIDE is not None:                                       # auto — 모델에서 추출한 조각 사용
        if SIDE.get("mode") != "chat_template":
            return ""
        if not SIDE.get("system_supported"):
            return (system + "\n\n") if system else ""         # 템플릿이 system 을 거부 → user 앞에 합침
        if system != _applied_system:
            if system:
                model.set_chat_template(SIDE["system_fmt"].replace("{system}", system), SIDE["prefix"], SIDE["postfix"])
            else:
                model.set_chat_template("", SIDE["user_prefix"], SIDE["user_postfix"])
            _applied_system = system
        return ""
    if system != _applied_system:                              # llama3 / qwen 프리셋
        sys_fmt, prefix, postfix = TEMPLATES[args.chat_template]
        model.set_chat_template(sys_fmt.format(system=system) if system else "", prefix, postfix)
        _applied_system = system
    return ""


def strip_think(text):
    return text if args.keep_think else THINK_RE.sub("", text).lstrip()


def stream_filter(tokens):
    """스트리밍 중 <think>…</think> 를 걸러 낸다. 태그가 토큰 경계에 걸쳐 올 수 있어 접두사 가능성이 있으면 잠시 보류한다."""
    if args.keep_think:
        yield from tokens; return
    pend, inside = "", False
    for tok in tokens:
        pend += tok
        while pend:
            if inside:
                j = pend.find("</think>")
                if j < 0: pend = pend[-8:] if len(pend) > 8 else pend; break
                pend = pend[j + 8:].lstrip(); inside = False; continue
            i = pend.find("<think>")
            if i >= 0:
                if pend[:i]: yield pend[:i]
                pend = pend[i + 7:]; inside = True; continue
            # "<thi" 처럼 태그 앞부분만 온 경우는 보류
            hold = next((k for k in range(min(len(pend), 6), 0, -1) if "<think>".startswith(pend[-k:])), 0)
            if len(pend) - hold > 0: yield pend[:len(pend) - hold]
            pend = pend[len(pend) - hold:]; break
    if pend and not inside: yield pend


def sse(obj):
    return f"data: {json.dumps(obj, ensure_ascii=False)}\n\n"


@app.get("/v1/models")
def models():
    return {"object": "list", "data": [{"id": NAME, "object": "model", "owned_by": "rkllm"}]}


FILL = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fill_table.json"), encoding="utf-8"))
RESP_RE = re.compile(r',\s*"response"\s*:')
SMALL_RE = re.compile(r'"intent"\s*:\s*"small_talk"')


def fill_response(head_json_text):
    """앞 4필드(닫는 } 포함) 텍스트에서 표로 response 문장을 고른다. 파싱 실패 시 기본 문장."""
    try:
        o = json.loads(head_json_text)
        k = json.dumps([o.get("intent"), o.get("needs_confirm"), sorted(o.get("targets") or []), o.get("action")], ensure_ascii=False)
        return FILL["by_key"].get(k) or FILL["by_intent"].get(str(o.get("intent"))) or FILL["default"]
    except Exception:
        return FILL["default"]


def produce(p, stop_mode):
    """토큰 이벤트 생성기. ('text', 문자열) 또는 ('end', info).
    stop_mode: 앞 4필드가 끝나 "response" 키가 보이면 NPU 생성을 abort 하고 서버가 문장을 채워 완성 JSON 을 낸다.
    small_talk 는 끝까지 생성. 키가 안 나오면 기존 출력을 그대로 낸다. 중단 판정 전에는 토큰을 모아 둔다(완성 JSON 을 한 번에 내기 위해)."""
    info = {"stop_mode": stop_mode, "aborted": False}
    buf = ""; holding = stop_mode; aborted = False; t_abort = None; post = 0
    for tok in stream_filter(rk.generate_stream(model, p, "user", False, greedy_sampling(), max_tokens_holder[0])):
        if aborted:
            post += 1; continue                        # abort 후 남은 토큰은 버리고 생성 스레드가 끝나길 기다린다(= join)
        buf += tok
        if holding:
            if SMALL_RE.search(buf):
                holding = False; info["small_talk_no_stop"] = True
                yield ("text", buf); buf_emitted = True; buf = ""; continue
            m = RESP_RE.search(buf)
            if m:
                t_abort = time.perf_counter(); info["abort_ret"] = model.abort(); aborted = True
                head = buf[:m.start()].rstrip() + "}"
                resp = fill_response(head)
                info["filled_response"] = resp
                final = buf[:m.start()] + ', "response": ' + json.dumps(resp, ensure_ascii=False) + "}"
                yield ("text", final)
                continue
        else:
            yield ("text", tok); buf = ""
    if aborted:
        info.update(aborted=True, abort_to_finish_ms=round((time.perf_counter() - t_abort) * 1000, 1), post_abort_tokens=post)
    elif holding and buf:
        yield ("text", buf)                            # 키가 안 나온 채 끝남 → 기존 출력 그대로
    yield ("end", info)


max_tokens_holder = [256]


@app.post("/v1/chat/completions")
def chat(data: dict = Body(...)):            # sync def: 스레드풀에서 실행되어 lock 이 동작
    msgs = data.get("messages", [])
    users = [m["content"] for m in msgs if m.get("role") == "user"]
    if not users:
        return JSONResponse({"error": "no user message"}, status_code=400)
    prompt = users[-1]
    system = next((m["content"] for m in msgs if m.get("role") == "system"), None)
    max_tokens = int(data.get("max_tokens", 256))
    stop_mode = bool(data.get("stop_before_response", True))      # 기본 켬. 요청에서 false 로 끌 수 있음
    if not lock.acquire(blocking=False):
        return JSONResponse({"error": "busy — one request at a time"}, status_code=503)
    _perf.clear()
    cid = f"chatcmpl-{uuid.uuid4().hex[:24]}"; created = int(time.time())
    max_tokens_holder[0] = max_tokens

    if not data.get("stream", False):
        try:
            p = apply_system(system) + prompt
            text = ""; info = {}
            for kind, val in produce(p, stop_mode):
                if kind == "text": text += val
                else: info = val
            text = strip_think(text)
        except Exception as e:
            return JSONResponse({"error": f"{type(e).__name__}: {e}"}, status_code=500)
        finally:
            lock.release()
        return {"id": cid, "object": "chat.completion", "created": created, "model": NAME, "runtime_perf": dict(_perf), "host_metrics": host_metrics(), "stop_info": info,
                "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}]}

    def gen():
        def chunk(delta, fr=None, extra=None):
            o = {"id": cid, "object": "chat.completion.chunk", "created": created, "model": NAME, "runtime_perf": dict(_perf), "host_metrics": host_metrics(),
                 "choices": [{"index": 0, "delta": delta, "finish_reason": fr}]}
            if extra: o.update(extra)
            return sse(o)
        try:
            p = apply_system(system) + prompt
            yield chunk({"role": "assistant"})
            info = {}
            for kind, val in produce(p, stop_mode):
                if kind == "text": yield chunk({"content": val})
                else: info = val
            yield chunk({}, "stop", {"stop_info": info})
            yield "data: [DONE]\n\n"
        finally:
            lock.release()
    return StreamingResponse(gen(), media_type="text/event-stream")


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")
