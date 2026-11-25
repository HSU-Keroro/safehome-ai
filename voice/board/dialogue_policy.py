"""Short follow-ups are resolved only against a live backend-owned proposal."""
import re,unicodedata
NAMES={'gas':'가스 밸브','door':'도어락','light':'조명','heater':'전열기구','tv':'텔레비전','air_conditioner':'에어컨','air_purifier':'공기청정기','curtain':'커튼','robot_vacuum':'로봇청소기'}
def compact(text):
 return re.sub(r"[\s,.!。！]",'',unicodedata.normalize('NFC',text)).casefold()
def scope(proposal):
 if not proposal:return None
 return {k:proposal[k] for k in ('kind','target','action','actions') if k in proposal}
def action_reply(text,p):
 if not p or p.get('kind') not in {'guarded_control','clarify_device'}:return None
 t=compact(text)
 t=re.sub(r'^(?:응|네|예|어|그래|좋아)','',t)
 verbs={'open':'열어','close':'닫아','unlock':'(?:열어|잠금해제해)','lock':'(?:잠가|잠궈)', 'turn_on':'켜','turn_off':'꺼', 'start':'(?:시작해|돌려)', 'pause':'(?:일시정지해|잠깐멈춰)', 'stop':'멈춰', 'return_to_base':'복귀해'}
 allowed={'gas':['open','close'],'door':['unlock','lock'],'curtain':['open','close'],'robot_vacuum':['start','pause','stop','turn_off','return_to_base']}.get(p['target'],['turn_on','turn_off'])
 for a in allowed:
  if re.fullmatch(verbs[a]+r'(?:줘|주세요|주라|주렴)?',t):return a
 return None
def confirmation(text,p=None):
 t=compact(text)
 if t in {'응','음','嗯','네','예','어','그래','좋아','해줘','네해주세요','응해줘','그래해줘','그렇게해줘','그래그렇게해줘'}:return 'approve'
 if t.rstrip('?？') in {'아니','아니요','취소','취소해','취소해줘','아니취소해','하지마','그냥둬','아니냅둬'}:return 'cancel'
 a=action_reply(text,p)
 if a and p.get('kind')=='guarded_control' and a==p['action']:return 'approve'
 return None
def followup(text,p):
 a=action_reply(text,p)
 if not a:return None
 if p['kind']=='guarded_control' and a==p['action']:return None
 return dict(intent='device_control',needs_confirm=False,targets=[p['target']],action=a,response='요청을 확인했어요.')
def clarification(text,output):
 # Does not gate valid model interpretations, spelling errors, or everyday narration.
 if output.get('intent') not in {None,'small_talk'}:return None
 t=compact(text)
 aliases={'curtain':r'커튼|커텐|블라인드','robot_vacuum':r'로봇청소기|청소기','gas':r'가스밸브|가스','door':r'도어락','light':r'조명','heater':r'전열기구','tv':r'티비|텔레비전|tv','air_conditioner':r'에어컨','air_purifier':r'공기청정기'}
 hits=[d for d,rx in aliases.items() if re.fullmatch('(?:'+rx+r')(?:을|를|좀|초조|처조|처줘|초줘)?',t)]
 if len(hits)!=1:return None
 d=hits[0]
 question=(NAMES[d]+'을 열까요, 닫을까요?') if d=='curtain' else (NAMES[d]+'를 어떻게 할까요? 켜기나 끄기처럼 말씀해 주세요.')
 if d=='robot_vacuum':question='로봇청소기를 시작할까요, 멈출까요?'
 if d=='gas':question='가스 밸브를 닫아 드릴까요?'
 if d=='door':question='도어락을 잠가 드릴까요?'
 return d,question
def error_message(answer):
 if not isinstance(answer,dict):return None
 if answer.get('targets')==['tv'] and 'channel' in str(answer.get('action','')):
  return '채널 변경은 아직 지원하지 않아요. 텔레비전 켜기와 끄기는 할 수 있어요.'
 return None
