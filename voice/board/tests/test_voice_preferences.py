import io
import json
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from voice_preferences import VoicePreferences


def response(data):
    return io.BytesIO(json.dumps(data).encode())


def test_shared_voice_switch_speed_and_offline_retention():
    prefs = VoicePreferences('http://localhost:18000', 'home')
    with patch('urllib.request.urlopen', return_value=response({'voiceGuide': False, 'voiceSpeed': 'fast'})) as get:
        assert prefs.read() == (False, 1.5)
        assert get.call_args.args[0].get_header('X-safehome-session') == 'home'
    with patch('urllib.request.urlopen', side_effect=OSError('offline')):
        assert prefs.read() == (False, 1.5)
    with patch('urllib.request.urlopen', return_value=response({'voiceGuide': True, 'voiceSpeed': 'slow'})):
        assert prefs.read() == (True, 0.65)


def test_invalid_preferences_do_not_silence_or_crash():
    prefs = VoicePreferences('http://localhost:18000')
    for data in [None, [], {'voiceGuide': 'false', 'voiceSpeed': 'fast'}, {'voiceGuide': True, 'voiceSpeed': []}]:
        with patch('urllib.request.urlopen', return_value=response(data)):
            assert prefs.read() == (True, 1.0)
