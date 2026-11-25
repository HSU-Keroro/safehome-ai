"""Exercise the deployed token filter without importing/initializing the NPU runtime."""
import ast
import json
from pathlib import Path
import re
from types import SimpleNamespace
import time
import unittest

SERVER = Path(__file__).resolve().parents[1] / 'stop_server.py'


def harness(tokens):
    # The standalone server initializes the NPU at import time. Compile only its
    # unchanged pure/token functions, substituting the external token source.
    tree = ast.parse(SERVER.read_text())
    names = {'strip_think', 'stream_filter', 'fill_response', 'produce'}
    functions = ast.Module(body=[n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names], type_ignores=[])
    aborts = []
    env = dict(json=json, re=re, time=time, args=SimpleNamespace(keep_think=False),
               THINK_RE=re.compile(r'<think>.*?</think>\s*', re.S),
               RESP_RE=re.compile(r',\s*"response"\s*:'),
               SMALL_RE=re.compile(r'"intent"\s*:\s*"small_talk"'),
               FILL=json.loads(SERVER.with_name('fill_table.json').read_text()),
               model=SimpleNamespace(abort=lambda: aborts.append(True) or 0),
               rk=SimpleNamespace(generate_stream=lambda *a: iter(tokens)),
               greedy_sampling=lambda: None, max_tokens_holder=[256])
    exec(compile(functions, str(SERVER), 'exec'), env)
    return env, aborts


class ResponseStopTest(unittest.TestCase):
    def test_split_key_aborts_once_and_discards_trailing_tokens(self):
        head = '{"intent":"device_status","needs_confirm":false,"targets":["tv"],"action":null'
        env, aborts = harness([head, ', "res', 'ponse":', '"unused', ' text"}'])
        events = list(env['produce']('unused', True))
        result = json.loads(''.join(v for k, v in events if k == 'text'))
        self.assertEqual(aborts, [True])
        self.assertEqual(result['targets'], ['tv'])
        self.assertEqual(result['response'], 'TV 전원 상태를 확인할게요.')
        self.assertTrue(events[-1][1]['aborted'])
        self.assertEqual(events[-1][1]['post_abort_tokens'], 2)

    def test_small_talk_is_generated_to_completion(self):
        raw = '{"intent":"small_talk","needs_confirm":false,"targets":[],"action":null,"response":"안녕하세요"}'
        env, aborts = harness(list(raw))
        out = ''.join(v for k, v in env['produce']('unused', True) if k == 'text')
        self.assertEqual(out, raw)
        self.assertEqual(aborts, [])

    def test_disabled_or_missing_response_keeps_original_output(self):
        for raw, enabled in [('{"intent":null}', True), ('{"intent":null,"response":"원문"}', False)]:
            env, aborts = harness(list(raw))
            self.assertEqual(''.join(v for k, v in env['produce']('unused', enabled) if k == 'text'), raw)
            self.assertEqual(aborts, [])

    def test_think_tag_spanning_tokens_does_not_leak(self):
        env, _ = harness([])
        self.assertEqual(''.join(env['stream_filter'](['<thi', 'nk>secret</thi', 'nk>answer'])), 'answer')


if __name__ == '__main__': unittest.main()
