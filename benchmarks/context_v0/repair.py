#!/usr/bin/env python3
"""Supplied-source repair fallback when child-session tool permissions are unavailable."""
import argparse
import concurrent.futures
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
from maintenance import BASE, FILES, RULES, ROOT
from maintenance_grade import grade


def run_one(output,model,arm):
    identity=model+'--'+arm
    out=output/(identity+'.json')
    if out.exists():return json.loads(out.read_text(encoding='utf-8'))
    with tempfile.TemporaryDirectory(prefix='aigx-source-repair-') as td:
        root=Path(td);sources={}
        for name in FILES:
            source=subprocess.check_output(['git','show',BASE+':'+name],cwd=ROOT).decode('utf-8')
            sources[name]=source;p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(source,encoding='utf-8',newline='\n')
        genome=root/'.aigx';genome.mkdir()
        (genome/'protocol.aigx').write_text('<aigx-protocol version="1.1"><read-first>Read file constraints before edits.</read-first></aigx-protocol>')
        (genome/'architecture.aigx').write_text('<aigx-architecture>'+''.join(f'<rule id="ARCH-repair-{i}">{r}</rule>' for i,r in enumerate(RULES))+'</aigx-architecture>')
        (genome/'files.aigx').write_text('<aigx-files>'+''.join(f'<file path="{name}"><role>Existing Python tool</role><check>'+ ' '.join(f'ARCH-repair-{i}' for i in range(len(RULES)))+'</check></file>' for name in FILES)+'</aigx-files>')
        packet=subprocess.check_output(['node',str(ROOT/'packages/aigx/bin/aigx.mjs'),'context',*FILES,'--root',td,'--budget-tokens','30000'],text=True,encoding='utf-8')
        supplement=packet if arm=='aigx' else '\n'.join(RULES)
        prompt='Repair these two real AIGX Python tools. Do not use tools or inspect files: all source is supplied here. Return a JSON object with files, an array of exactly two objects containing path and code (complete replacement source, not a diff). Preserve APIs and fix all requirements.\n\nRequirements:\n'+supplement+'\n\nSource files:\n'+json.dumps(sources)
        schema={'type':'object','properties':{'files':{'type':'array','minItems':2,'maxItems':2,'items':{'type':'object','properties':{'path':{'type':'string','enum':FILES},'code':{'type':'string'}},'required':['path','code'],'additionalProperties':False}}},'required':['files'],'additionalProperties':False}
        schema_file=root/'response-schema.json';schema_file.write_text(json.dumps(schema))
        report={'model':model,'effort':'high','arm':arm,'base_commit':BASE,'attribution_source':'CLI launch configuration; resolved provider snapshot unavailable',
                'prompt_sha256':hashlib.sha256(prompt.encode()).hexdigest(),'prompt_utf8_bytes':len(prompt.encode()),'context_utf8_bytes':len(supplement.encode())}
        (output/(identity+'.prompt.txt')).write_text(prompt,encoding='utf-8',newline='\n')
        cmd=[shutil.which('codex'),'exec','--ephemeral','--ignore-user-config','--ignore-rules','--skip-git-repo-check','-C',td,'-m',model,'-c','model_reasoning_effort="high"','-s','read-only','--output-schema',str(schema_file),'--json','-']
        start=time.monotonic()
        try:
            process=subprocess.run(cmd,input=prompt,capture_output=True,text=True,encoding='utf-8',timeout=600)
            report['model_seconds']=round(time.monotonic()-start,3);report['exit_code']=process.returncode
            events=[]
            for line in process.stdout.splitlines():
                try:events.append(json.loads(line))
                except json.JSONDecodeError:pass
            report['usage']=next((e.get('usage') for e in reversed(events) if e.get('type')=='turn.completed'),None)
            items=[e.get('item',{}) for e in events if e.get('type')=='item.completed']
            report['tool_items']=[i.get('type') for i in items if i.get('type') not in ('agent_message','reasoning')]
            if process.returncode or report['tool_items']:raise ValueError('model invocation failed or tool-free contract violated: '+process.stderr[-1000:])
            answer=next(i['text'] for i in reversed(items) if i.get('type')=='agent_message')
            (output/(identity+'.response.json')).write_text(answer,encoding='utf-8',newline='\n')
            files=json.loads(answer)['files']
            if len(files)!=2 or set(f['path'] for f in files)!=set(FILES):raise ValueError('incorrect response file set')
            report['solution_sha256']={}
            for f in files:
                dest=output/identity/f['path'];dest.parent.mkdir(parents=True,exist_ok=True);dest.write_text(f['code'],encoding='utf-8',newline='\n')
                report['solution_sha256'][f['path']]=hashlib.sha256(f['code'].encode()).hexdigest()
            for f in files:compile(f['code'],f['path'],'exec')
            report['grade']=grade(output/identity)
        except Exception as error:report['error']=type(error).__name__+': '+str(error);report.setdefault('grade',{'all_passed':False})
        report['elapsed_seconds']=round(time.monotonic()-start,3)
        out.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8',newline='\n')
        print(identity,report['grade'].get('passed'),report['grade'].get('total'),report.get('error',''),flush=True)
        return report


def main():
    p=argparse.ArgumentParser();p.add_argument('--output',required=True);p.add_argument('--models',nargs='+',default=['gpt-6-astra','gpt-5.6-terra','gpt-5.6-luna']);p.add_argument('--workers',type=int,default=3);args=p.parse_args()
    output=Path(args.output).resolve();output.mkdir(parents=True,exist_ok=True)
    here=Path(__file__).parent
    manifest={'schema':'aigx.supplied-source-repair/0.1','base_commit':BASE,'models':args.models,'effort':'high','repeats':1,'arms':['prose','aigx'],'files':FILES,
              'sources_sha256':{f:hashlib.sha256((here/f).read_bytes()).hexdigest() for f in ['repair.py','maintenance.py','maintenance_grade.py']},
              'date_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),'codex_version':subprocess.check_output([shutil.which('codex'),'--version'],text=True).strip()}
    old=output/'manifest.json'
    if old.exists():
        previous=json.loads(old.read_text())
        for key in ['sources_sha256','models','base_commit']:
            if previous[key]!=manifest[key]:raise ValueError('resume mismatch: '+key)
    else:old.write_text(json.dumps(manifest,indent=2)+'\n')
    jobs=[(m,a) for i,m in enumerate(args.models) for a in (['prose','aigx'] if i%2==0 else ['aigx','prose'])]
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:reports=list(pool.map(lambda t:run_one(output,*t),jobs))
    (output/'summary.json').write_text(json.dumps(reports,indent=2)+'\n')
    return int(any('error' in r for r in reports))


if __name__=='__main__':raise SystemExit(main())
