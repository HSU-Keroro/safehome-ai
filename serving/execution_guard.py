"""Trust valid model interpretation across STT spelling errors; confirm explicit conflicts."""
import json,re,unicodedata
from pathlib import Path
POLICY=json.loads(Path(__file__).with_name('execution-policy.json').read_text())
def active_clause(text):
 # Use the positive correction after "말고/대신"; never demand a known device spelling.
 t=re.sub(r'\s+','',unicodedata.normalize('NFC',text)).casefold()
 return re.split(r'말고|대신',t)[-1]

def unsupported_request(text,output):
 t=active_clause(text)
 for rule in POLICY.get('unsupported_requests',[]):
  if rule['device']==output['targets'][0] and re.search(rule['pattern']+POLICY['unsupported_request_endings'],t):
   return rule
 return None

def suggested_action(text,output):
 t=active_clause(text)
 if re.search(POLICY['negative_confirmation_expression'],t):return None
 actions=[a for a,rx in POLICY['devices'][output['targets'][0]]['actions'].items() if re.search(rx,t)]
 # Only a clear, unique opposite receives a new proposal; raw model output stays untouched.
 return actions[0] if len(actions)==1 and actions[0]!=output['action'] else None

def assess(text,output):
 t=re.sub(r'\s+','',unicodedata.normalize('NFC',text)).casefold()
 device=output['targets'][0];action=output['action'];p=POLICY['devices'][device]
 # Only explicitly combined supported targets are refused; unknown spelling never gates execution.
 mentioned=[d for d,v in POLICY['devices'].items() if re.search(v['aliases'],t)]
 if len(mentioned)>1 and re.search(POLICY['multi_control_expression'],t):return 'clarify','multiple_explicit_controls'
 unsupported=unsupported_request(text,output)
 if unsupported:return 'unsupported',unsupported['id']
 # A clear contradiction receives one concrete confirmation, never repeated spelling demands.
 if re.search(POLICY['negative_confirmation_expression'],t):return 'confirm','negative_or_conflicting_expression'
 acts=[a for a,rx in p['actions'].items() if re.search(rx,t)]
 if len(acts)==1 and acts[0]!=action:return 'confirm','explicit_action_conflict'
 if action in p.get('confirm',[]):return 'confirm','sensitive_action'
 if output['needs_confirm']:return 'confirm','model_requested_confirmation'
 return 'allow','model_interpretation_accepted'

def fingerprint(sim):
 s=sim.snapshot()
 return {'devices':dict(s['devices']),'gas_flame':s['gas_flame'],'door_open':s['door_open']}
