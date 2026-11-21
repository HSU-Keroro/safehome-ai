import io
import threading
import time
import unittest
import wave

from fastapi.testclient import TestClient
from voice.api import MAX_BYTES, create_app


def wav_bytes(frames=160, rate=16000, width=2):
    buffer = io.BytesIO()
    with wave.open(buffer, 'wb') as wav:
        wav.setnchannels(1)
        wav.setsampwidth(width)
        wav.setframerate(rate)
        wav.writeframes(b'\0' * frames * width)
    return buffer.getvalue()


class Engine:
    def transcribe(self, audio):
        self.audio = audio
        return '가스 밸브 잠겼는지 확인해 줘'

    def synthesize(self, text, speed):
        self.speech = (text, speed)
        return wav_bytes()


class VoiceAPITest(unittest.TestCase):
    def stt(self, client, data=None, **kwargs):
        return client.post('/internal/v1/stt', content=wav_bytes() if data is None else data,
                           headers={'Content-Type': 'audio/wav', 'X-Request-ID': 'req-test'}, **kwargs)

    def test_models_loaded_once_and_both_contracts(self):
        engine, loads = Engine(), []
        def factory():
            loads.append(1)
            return engine
        with TestClient(create_app(factory)) as client:
            self.assertEqual(self.stt(client).json(), {'request_id': 'req-test',
                             'text': '가스 밸브 잠겼는지 확인해 줘', 'language': 'ko'})
            result = client.post('/internal/v1/tts', json={
                'request_id': 'req-test', 'text': '가스 밸브 상태를 확인할게요.', 'speed': 0.9})
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.headers['content-type'], 'audio/wav')
            self.assertEqual(result.headers['x-request-id'], 'req-test')
            self.assertEqual(result.headers['cache-control'], 'no-store')
            self.assertEqual(result.content, wav_bytes())
            self.assertEqual(engine.speech, ('가스 밸브 상태를 확인할게요.', 0.9))
            self.assertEqual(engine.audio, wav_bytes())
            self.assertEqual(loads, [1])

    def test_invalid_audio_and_limits(self):
        with TestClient(create_app(Engine)) as client:
            for data in (b'', b'not wav', wav_bytes(width=1), wav_bytes(frames=16000 * 31),
                         wav_bytes()[:-2], wav_bytes(rate=8000)):
                self.assertEqual(self.stt(client, data).status_code, 422)
            self.assertEqual(self.stt(client, b'x' * (MAX_BYTES + 1)).status_code, 413)
            self.assertEqual(client.post('/internal/v1/stt', content=wav_bytes(), headers={
                'X-Request-ID': 'req-test', 'Content-Type': 'audio/mpeg'}).status_code, 415)
            self.assertEqual(client.post('/internal/v1/stt', content=wav_bytes(), headers={
                'Content-Type': 'audio/wav'}).status_code, 422)

    def test_tts_input_limits(self):
        body = {'request_id': 'req-test', 'text': '안녕하세요.'}
        with TestClient(create_app(Engine)) as client:
            for change in ({'text': ' '}, {'text': 'x' * 501}, {'speed': .2}, {'speed': 2.1},
                           {'speed': '1'}, {'extra': True}, {'request_id': '../private'}):
                self.assertEqual(client.post('/internal/v1/tts', json={**body, **change}).status_code, 422)
            self.assertEqual(client.post('/internal/v1/tts', content='{', headers={
                'Content-Type': 'application/json'}).status_code, 400)

    def test_empty_stt_and_failure_do_not_expose_input(self):
        class Empty(Engine):
            def transcribe(self, audio):
                return ' '
        with TestClient(create_app(Empty)) as client:
            self.assertEqual(self.stt(client).json()['error']['code'], 'NO_SPEECH')
        class Broken(Engine):
            def synthesize(self, *args):
                raise RuntimeError('private model path')
        with TestClient(create_app(Broken)) as client:
            result = client.post('/internal/v1/tts', json={'request_id': 'r', 'text': 'private text'})
            self.assertEqual(result.status_code, 503)
            self.assertNotIn('private', result.text)

    def test_timeout_owns_shared_gate_until_worker_finishes(self):
        release = threading.Event()
        class Slow(Engine):
            def transcribe(self, audio):
                release.wait(2)
                return '조명 꺼 줘'
        with TestClient(create_app(Slow, timeout=.02)) as client:
            try:
                self.assertEqual(self.stt(client).status_code, 504)
                self.assertEqual(client.post('/internal/v1/tts', json={
                    'request_id': 'r', 'text': '안내'}).status_code, 503)
                self.assertTrue(client.get('/health').json()['busy'])
            finally:
                release.set()
            for _ in range(100):
                if not client.get('/health').json()['busy']:
                    break
                time.sleep(.01)
            self.assertFalse(client.get('/health').json()['busy'])

    def test_lan_clients_rejected(self):
        with TestClient(create_app(Engine), client=('192.168.0.10', 1234)) as client:
            self.assertEqual(client.get('/health').status_code, 403)


if __name__ == '__main__':
    unittest.main()
