#!/usr/bin/env python3
"""Two Sкуф shots with and without cartoon-principles preset (app queue)."""
from __future__ import annotations
import json, subprocess, sys, time, urllib.request
from pathlib import Path

ROOT=Path('/Users/vladislavkovalenko/Projects/Mary_Guiness')
OUT=ROOT/'runtime/spikes/cartoon_principles_2026-12-12'
TOKEN=(Path.home()/'.mary-studio/api-token').read_text().strip()
BASE='http://127.0.0.1:8000'

SHOTS={
 'gesture':{'id':'ff955811-f2d0-49ce-a9c9-0fe6c500c47c','action':'sharp_gesture',
  'prompt':'Flat 2D cartoon animation. Static camera on a tripod, no camera movement. The bearded yellow creature sits still on the floor against the sofa. He suddenly raises one hand in a short, sharp gesture, then lowers it. His mouth stays closed. His body and other hand stay still.'},
 'walk':{'id':'3ce26653-2888-4a67-8057-2f84bfbcff00','action':'walk',
  'prompt':'Stylized 3D cartoon animation. Static camera on a tripod, no camera movement. The bearded yellow creature stands on the floor away from the sofa and takes three short steps across the room, then stops. His mouth stays closed. His arms hang at his sides.'},
}

def api(method,path,body=None):
    data=None if body is None else json.dumps(body).encode()
    req=urllib.request.Request(BASE+path,data=data,method=method)
    req.add_header('X-Mary-Token',TOKEN)
    if data is not None: req.add_header('Content-Type','application/json')
    with urllib.request.urlopen(req,timeout=60) as r: return json.load(r)

def wait_admission():
    while True:
        s=api('GET','/api/render-agent/status')
        if s['admission']['allowed']: return
        time.sleep(5)

def wait_job(job):
    t=time.time()
    while True:
        j=api('GET',f'/api/jobs/{job}')
        if j['status'] in ('completed','failed','cancelled'):
            return j, round(time.time()-t,1)
        if time.time()-t>900: raise TimeoutError(job)
        time.sleep(3)

def render(shot,label):
    wait_admission()
    j=api('POST',f'/api/shots/{shot}/render',{'seed':42,'render_profile':'bf16'})
    res,wall=wait_job(j['job_id'])
    if res['status']!='completed': raise RuntimeError(res)
    last=res['last_event']; attempt=last['attempt_id']; art=(last.get('payload') or {}).get('artifact_ids',[])[0]
    data=urllib.request.urlopen(urllib.request.Request(f'{BASE}/api/artifacts/{art}/content',headers={'X-Mary-Token':TOKEN}),timeout=120).read()
    path=OUT/f'{label}.mp4'; path.write_bytes(data)
    (OUT/f'{label}.job.json').write_text(json.dumps(res,indent=1,ensure_ascii=False))
    return {'label':label,'shot':shot,'attempt':attempt,'path':str(path),'wall_s':wall,'job':j['job_id']}

def main():
    results={}
    for kind,spec in SHOTS.items():
        sid=spec['id']
        rev_plain=api('POST',f'/api/shots/{sid}/prompts',{'prompt':spec['prompt']})
        (OUT/f'{kind}.plain.prompt.json').write_text(json.dumps(rev_plain,indent=1,ensure_ascii=False))
        results[f'{kind}_plain']=render(sid,f'{kind}_plain')
        rev_princ=api('POST',f'/api/shots/{sid}/prompts',{'prompt':spec['prompt'],'cartoon_principles':True,'principle_action':spec['action']})
        (OUT/f'{kind}.principles.prompt.json').write_text(json.dumps(rev_princ,indent=1,ensure_ascii=False))
        results[f'{kind}_principles']=render(sid,f'{kind}_principles')
    (OUT/'results.json').write_text(json.dumps(results,indent=1,ensure_ascii=False))
    for kind in SHOTS:
        subprocess.run(['ffmpeg','-y','-v','error','-i',f'{OUT}/{kind}_plain.mp4','-i',f'{OUT}/{kind}_principles.mp4',
                        '-filter_complex','[0:v][1:v]hstack=inputs=2','-c:v','libx264','-crf','18','-pix_fmt','yuv420p',f'{OUT}/{kind}_compare.mp4'],check=True)
    print(json.dumps(results,indent=1,ensure_ascii=False))

if __name__=='__main__': main()
