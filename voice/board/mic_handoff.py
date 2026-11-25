"""Pause ALSA capture before acknowledging phone audio ownership."""
import json
import os
import time
import urllib.request


class MicHandoff:
    def __init__(self, base, session=None, clock=time.monotonic, transport=None):
        self.url = base.rstrip('/') + '/api/v1/audio/input-lease'
        self.session, self.clock, self.transport = session, clock, transport
        self.next_check = 0
        self.paused = False
        self.owner = None
        self.acknowledged = False

    def call(self, path='', body=None):
        if self.transport:
            return self.transport(path, body)
        headers = {'Content-Type': 'application/json'}
        if self.session:
            headers['X-Safehome-Session'] = self.session
        if os.getenv('SAFEHOME_API_TOKEN'):
            headers['Authorization'] = 'Bearer ' + os.environ['SAFEHOME_API_TOKEN']
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(self.url + path, data=data, headers=headers)
        with urllib.request.urlopen(request, timeout=.6) as response:
            return json.load(response)

    def should_pause(self):
        if self.clock() < self.next_check:
            return self.paused
        self.next_check = self.clock() + .2
        try:
            state = self.call('?board=true')
            if type(state.get('active')) is not bool:
                raise ValueError('invalid handoff status')
            self.paused = state['active']
            self.owner = state.get('owner') if self.paused else None
            self.acknowledged = bool(state.get('acknowledged'))
        except (OSError, ValueError):
            # A disconnected board must not continue capturing while the phone
            # can still reach the hub. Retry until the backend recovers.
            self.paused, self.owner, self.acknowledged = True, None, False
        return self.paused

    def acknowledge_stopped(self):
        """Caller must close arecord and clear VAD buffers BEFORE calling this."""
        if not self.owner or self.acknowledged:
            return
        try:
            result = self.call('/ack', {'owner': self.owner})
            self.acknowledged = result.get('owner') == self.owner and bool(result.get('acknowledged'))
        except (OSError, ValueError):
            pass
