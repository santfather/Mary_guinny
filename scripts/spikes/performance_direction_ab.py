#!/usr/bin/env python3
"""Corridor dialogue: two shots with/without performance_direction preset."""
from __future__ import annotations
import json, subprocess, time, urllib.request
from pathlib import Path

ROOT=Path('/Users/vladislavkovalenko/Projects/Mary_Guiness')
OUT=ROOT/'runtime/spikes/performance_direction_2026-12-12'
TOKEN=(Path.home()/'.mary-studio/api-token').read_text().strip()
BASE='http://127.0.0.1:8000'
SHOTS={
 'shot1':{'id':'029f620c-bb63-4389-9e1b-be51057ad1d2','character':'the man in the light blue shirt','intent':'firm anger','subtext':'he wants her to stay away from his father','line':'Моя бывшая жена не будет оперировать моего отца!','duration_s':73/24},
 'shot2':{'id':'7fbaf34f-3299-4552-b152-299a12f12faa','character':'the woman in the white uniform','intent':'hurt firmness','subtext':'she is being pushed away and refuses to show it','line':'Уже пытаешься отстранить меня от работы?','duration_s':57/24},
}

def api(method,path,body=None):
 data=None if body is None else json.dumps(body).encode()
 req=urllib.request.Request(BASE+path,data=data,method=method); req.add_header('X-Mary-Token',TOKEN)
 if data is not None: req.add_header('Content-Type','application/json')
 with urllib.request.urlopen(req,timeout=60) as r:return json.load(r)

def wait_admission():
 while True:
  if api('GET','/api/render-agent/status')['admission']['allowed']: return
  time.sleep(5)

def wait_job(jid):
 while True:
  j=api('GET',f'/api/jobs/{jid}')
  if j['status'] in ('completed','failed','cancelled'): return j
  time.sleep(3)

def render(shot,label):
 wait_admission(); j=api('POST',f'/api/shots/{shot}/render',{'seed':42,'render_profile':'bf16'})
 res=wait_job(j['job_id']); last=res['last_event']; art=(last.get('payload') or {}).get('artifact_ids',[])[0]
 data=urllib.request.urlopen(urllib.request.Request(f'{BASE}/api/artifacts/{art}/content',headers={'X-Mary-Token':TOKEN})).read()
 p=OUT/f'{label}.mp4'; p.write_bytes(data)
 return {'label':label,'job':j['job_id'],'attempt':last.get('attempt_id'),'path':str(p)}

def main():
 results={}
 for kind,s in SHOTS.items():
  d=api('GET',f"/api/shots/{s['id']}"); base=d['current_prompt']['prompt']
  plain=api('POST',f"/api/shots/{s['id']}/prompts",{'prompt':base}); (OUT/f'{kind}.plain.prompt.json').write_text(json.dumps(plain,indent=1,ensure_ascii=False))
  results[f'{kind}_plain']=render(s['id'],f'{kind}_plain')
  perf={'character':s['character'],'intent':s['intent'],'subtext':s['subtext'],'line':s['line'],'duration_s':s['duration_s'],'action_count':1}
  rev=api('POST',f"/api/shots/{s['id']}/prompts",{'prompt':base,'performance_direction':perf}); (OUT/f'{kind}.performance.prompt.json').write_text(json.dumps(rev,indent=1,ensure_ascii=False))
  results[f'{kind}_performance']=render(s['id'],f'{kind}_performance')
 (OUT/'results.json').write_text(json.dumps(results,indent=1,ensure_ascii=False))
 for kind in SHOTS:
  subprocess.run(['ffmpeg','-y','-v','error','-i',f'{OUT}/{kind}_plain.mp4','-i',f'{OUT}/{kind}_performance.mp4','-filter_complex','[0:v][1:v]hstack=inputs=2','-c:v','libx264','-crf','18','-pix_fmt','yuv420p',f'{OUT}/{kind}_compare.mp4'],check=True)
 print(json.dumps(results,indent=1,ensure_ascii=False))
if __name__=='__main__': main()
