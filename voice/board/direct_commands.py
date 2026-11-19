"""Full-utterance grammar for explicit single-device requests. Everything else falls back."""
import json,re,unicodedata
from pathlib import Path
H=Path(__file__).resolve().parent
P=json.loads((H/'direct-command-policy.json').read_text())
ALLOWED=json.loads((H/'policy.json').read_text())['allowed_control']
def parse_direct(text):
 if not isinstance(text,str) or not 0<len(text)<=2000:return None
 t=re.sub(r'\s+','',unicodedata.normalize('NFC',text)).casefold().rstrip('.!?。！？')
 matches={}
 for device,aliases in P['devices'].items():
  for alias in aliases:
   m=re.fullmatch(re.escape(alias.casefold())+r'(?:을|를|은|는)?(?:좀)?(.+)',t)
   if not m:continue
   phrase=m[1]
   if phrase in P['status_phrases']:matches[('device_status',device,None)]=True
   for action in ALLOWED[device]:
    words=[v+e for v in P['verbs'][action] for e in P['request_endings']]
    if phrase in words:matches[('device_control',device,action)]=True
 if len(matches)!=1:return None
 intent,device,action=next(iter(matches))
 return dict(intent=intent,needs_confirm=False,targets=[device],action=action,response='요청을 확인했어요.')
