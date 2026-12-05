"""Real provider smoke test. Run on the target laptop with authorized practice inputs.
No business state is changed. Report only actual observed evidence, not simulated scores.
"""
import argparse,json,os,time
from pathlib import Path
from .ai import Trace,transcribe,ocr,extract
from .db import ROOT
from .catalog import product_record

def main():
    p=argparse.ArgumentParser();p.add_argument('--audio',type=Path);p.add_argument('--image',type=Path);p.add_argument('--text',default='Please give me the rice I usually order, but not the expensive one.');args=p.parse_args()
    products=[product_record(r) for r in json.loads((ROOT/'seed'/'catalog.json').read_text(encoding='utf-8'))]
    jobs=[('text',lambda t:extract(args.text,products,{'recent_items':[]},t).model_dump(mode='json'))]
    if args.audio:jobs.append(('audio',lambda t:transcribe(args.audio,t)))
    if args.image:jobs.append(('image',lambda t:ocr(args.image,t)))
    failed=False
    for kind,run in jobs:
        t=Trace()
        try:out=run(t);status='ok'
        except Exception as e:out=str(e);status='error';failed=True
        print(json.dumps({'kind':kind,'status':status,'result':out,'elapsed_ms':round((time.perf_counter()-t.start)*1000,2),'steps':t.steps},ensure_ascii=False,indent=2))
    return int(failed)
if __name__=='__main__':raise SystemExit(main())
