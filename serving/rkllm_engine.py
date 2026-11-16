"""Adapter engine: reuse the Orange Pi RKLLM OpenAI-compatible server for /internal/v1/interpret.

No model is loaded here. The request body mirrors the board voice program (safehome_voice_device9.py):
system = runtime prompt, user = {"text", "context": {last_system_message, pending_confirmation}},
greedy (temperature 0), max_tokens 256. The model's raw text is returned untouched to the caller
through `last_raw`, so logs can keep raw output separate from any later backend correction.
"""
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

from .engine import InvalidOutput  # same class api.py maps to 502 MODEL_OUTPUT_INVALID
from .policy import RUNTIME_PROMPT, validate_output


class ModelUnavailable(RuntimeError):
    pass


def _loopback(url):
    u = urlparse(url)
    if u.scheme != 'http' or u.hostname not in {'127.0.0.1', 'localhost', '::1'}:
        raise ValueError('RKLLM URL은 loopback HTTP 주소만 허용합니다 (SSH 터널 사용).')
    return url


class RKLLMHttpEngine:
    def __init__(self, url=None, prompt=None, timeout=None):
        self.url = _loopback(url or os.getenv('SAFEHOME_RKLLM_URL', 'http://127.0.0.1:18091/v1/chat/completions'))
        prompt_file = os.getenv('SAFEHOME_PROMPT_FILE')
        self.prompt = prompt if prompt is not None else (
            Path(prompt_file).expanduser().read_text(encoding='utf-8') if prompt_file else RUNTIME_PROMPT)
        self.timeout = float(timeout if timeout is not None else os.getenv('SAFEHOME_RKLLM_TIMEOUT', '30'))
        self.last_raw = None
        self.last_seconds = None

    def messages(self, text, question, pending):
        user = json.dumps({'text': text, 'context': {
            'last_system_message': question, 'pending_confirmation': pending}}, ensure_ascii=False)
        return [{'role': 'system', 'content': self.prompt}, {'role': 'user', 'content': user}]

    def raw(self, text, question, pending):
        body = {'model': 'rkllm', 'stream': False, 'max_tokens': 256, 'temperature': 0,
                'messages': self.messages(text, question, pending)}
        req = urllib.request.Request(self.url, data=json.dumps(body, ensure_ascii=False).encode(),
                                     headers={'Content-Type': 'application/json'})
        begin = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                data = json.load(r)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ModelUnavailable('RKLLM 서버에 연결할 수 없습니다.') from exc
        self.last_seconds = time.perf_counter() - begin
        try:
            return data['choices'][0]['message']['content'].strip()
        except (KeyError, IndexError, TypeError, AttributeError) as exc:
            raise InvalidOutput('RKLLM 응답 형식이 다릅니다.') from exc

    def predict(self, text, question, pending):
        self.last_raw = None
        raw = self.raw(text, question, pending)
        self.last_raw = raw
        try:
            result = validate_output(json.loads(raw))
            if result['intent'] == 'confirm' and (not pending or not question):
                raise ValueError('confirmation without pending question')
            return result
        except (ValueError, TypeError, KeyError) as exc:
            raise InvalidOutput('모델 출력이 규약과 다릅니다.') from exc
