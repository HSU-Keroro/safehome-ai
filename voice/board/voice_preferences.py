"""Read the shared home's speech preferences without changing dialogue or execution."""
import json
import urllib.request

SPEEDS = {'slow': 0.65, 'normal': 1.0, 'fast': 1.5}


class VoicePreferences:
    def __init__(self, base, session=None):
        self.base = base.rstrip('/')
        self.session = session
        self.value = {'voiceGuide': True, 'voiceSpeed': 'normal'}

    def read(self):
        headers = {'X-Safehome-Session': self.session} if self.session else {}
        try:
            req = urllib.request.Request(self.base + '/api/v1/home-settings', headers=headers)
            with urllib.request.urlopen(req, timeout=0.75) as response:
                data = json.load(response)
            if (isinstance(data, dict) and type(data.get('voiceGuide')) is bool
                    and isinstance(data.get('voiceSpeed'), str) and data['voiceSpeed'] in SPEEDS):
                self.value = {key: data[key] for key in self.value}
        except (OSError, ValueError, TypeError):
            pass  # A temporary disconnection retains the last confirmed preference.
        return self.value['voiceGuide'], SPEEDS[self.value['voiceSpeed']]
