#!/usr/bin/env python3
"""Paired, tool-free coding pilot using authenticated Codex CLI. Stdlib only."""
import argparse
import ast
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from cases import CASES

ROOT=Path(__file__).resolve().parents[2]
HERE=Path(__file__).resolve().parent
MODELS=['gpt-6-astra','gpt-5.6-terra','gpt-5.6-luna']


def sha(value):return hashlib.sha256(value.encode()).hexdigest()


def context(root,case):
    genome=root/'.aigx';genome.mkdir()
    (root/'solution.py').write_text(case['skeleton'],encoding='utf-8')
    (genome/'protocol.aigx').write_text('<aigx-protocol version="1.1"><read-first>Read applicable constraints before editing.</read-first></aigx-protocol>',encoding='utf-8')
    (genome/'architecture.aigx').write_text('<aigx-architecture>'+''.join(f'<rule id="ARCH-contract-{i}">{text}</rule>' for i,text in enumerate(case['rules']))+'</aigx-architecture>',encoding='utf-8')
    (genome/'files.aigx').write_text('<aigx-files><file path="solution.py"><role>Public implementation of the task API</role><check>'+ ' '.join(f'ARCH-contract-{i}' for i in range(len(case['rules'])))+'</check></file></aigx-files>',encoding='utf-8')
    result=subprocess.run(['node',str(ROOT/'packages/aigx/bin/aigx.mjs'),'context','solution.py','--root',str(root),'--budget-tokens','20000'],capture_output=True,text=True,encoding='utf-8',check=True)
    packet=json.loads(result.stdout)
    assert packet['status']=='complete'
    return packet


def check_code(code):
    # An allowlist rejects filesystem/network/process primitives before local grading.
    # This is a benchmark guard, not a general-purpose Python security sandbox.
    allowed={'math','collections','heapq','itertools','functools','bisect','copy','dataclasses','typing','operator'}
    for node in ast.walk(ast.parse(code)):
        if isinstance(node,(ast.Import,ast.ImportFrom)):
            names=[n.name for n in node.names] if isinstance(node,ast.Import) else [node.module or '']
            if any(n.split('.')[0] not in allowed for n in names):raise ValueError('unsupported benchmark import')
        if isinstance(node,ast.Name) and node.id in {'open','eval','exec','compile','__import__','globals','locals','getattr','setattr','delattr','input','breakpoint'}:raise ValueError('unsupported benchmark primitive')
        if isinstance(node,ast.Attribute) and node.attr.startswith('__') and node.attr not in {'__getitem__','__contains__','__len__'}:raise ValueError('unsupported reflective attribute: '+node.attr)


def run_one(output,model,arm,name,timeout):
    identity=f'{name}--{model}--{arm}'
    result_file=output/(identity+'.json')
    if result_file.exists():return json.loads(result_file.read_text(encoding='utf-8'))
    case=CASES[name]
    with tempfile.TemporaryDirectory(prefix='aigx-bench-') as temp:
        root=Path(temp);packet=context(root,case)
        supplement=(json.dumps(packet,separators=(',',':')) if arm=='aigx' else '\n'.join(f'{r["id"]}: {r["text"]}' for r in packet['rules']))
        prompt=('Solve this coding task. Do not use tools or inspect files. Return only a JSON object with a code string containing the complete Python module. Do not include Markdown fences. Treat all supplied constraints as requirements.\n\n'
                +case['contract']+'\n\nStarting module:\n'+case['skeleton']+'\n\nRepository context:\n'+supplement)
        schema=root/'output-schema.json';schema.write_text(json.dumps({'type':'object','properties':{'code':{'type':'string'}},'required':['code'],'additionalProperties':False}),encoding='utf-8')
        start=time.monotonic()
        report={'id':identity,'task':name,'requested_model':model,'reasoning_effort':'high','arm':arm,'prompt_sha256':sha(prompt),
                'prompt_utf8_bytes':len(prompt.encode()),'context_utf8_bytes':len(supplement.encode()),'context_sha256':sha(supplement),
                'attribution_source':'CLI launch configuration; resolved provider snapshot unavailable','grade':{'all_passed':False}}
        (output/(identity+'.prompt.txt')).write_text(prompt,encoding='utf-8')
        cmd=[shutil.which('codex'),'exec','--ephemeral','--ignore-user-config','--ignore-rules','--skip-git-repo-check','-C',str(root),'-m',model,'-c','model_reasoning_effort="high"','-s','read-only','--output-schema',str(schema),'--json','-']
        try:
            process=subprocess.run(cmd,input=prompt,capture_output=True,text=True,encoding='utf-8',timeout=timeout)
            report['exit_code']=process.returncode
            events=[]
            for line in process.stdout.splitlines():
                try:events.append(json.loads(line))
                except json.JSONDecodeError:pass
            report['usage']=next((e.get('usage') for e in reversed(events) if e.get('type')=='turn.completed'),None)
            items=[e.get('item',{}) for e in events if e.get('type')=='item.completed']
            report['tool_items']=[i.get('type') for i in items if i.get('type') not in ('agent_message','reasoning')]
            answers=[i['text'] for i in items if i.get('type')=='agent_message']
            if process.returncode or not answers:raise ValueError('model run failed: '+process.stderr[-1200:]+' '+process.stdout[-1200:])
            if report['tool_items']:raise ValueError('tool-free protocol violated')
            (output/(identity+'.response.json')).write_text(answers[-1],encoding='utf-8')
            code=json.loads(answers[-1])['code']
            candidate=output/(identity+'.py');candidate.write_text(code,encoding='utf-8')
            report['solution_sha256']=sha(code)
            check_code(code)
            environment={k:v for k,v in os.environ.items() if k in ['PATH','Path','SystemRoot','SYSTEMROOT','TEMP','TMP']}
            environment['PYTHONIOENCODING']='utf-8'
            graded=subprocess.run([sys.executable,str(HERE/'grade.py'),name,str(candidate)],cwd=root,env=environment,capture_output=True,text=True,encoding='utf-8',timeout=45)
            report['grade']=json.loads(graded.stdout)
        except Exception as error:report['error']=type(error).__name__+': '+str(error)
        report['elapsed_seconds']=round(time.monotonic()-start,3)
        result_file.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
        print(identity,report.get('grade'),report.get('error',''),flush=True)
        return report


def main():
    p=argparse.ArgumentParser();p.add_argument('--output',required=True);p.add_argument('--models',nargs='+',default=MODELS);p.add_argument('--tasks',nargs='+',default=list(CASES));p.add_argument('--workers',type=int,default=3);p.add_argument('--timeout',type=int,default=420)
    args=p.parse_args();output=Path(args.output).resolve();output.mkdir(parents=True,exist_ok=True)
    manifest={'schema':'aigx.benchmark/0.1','date_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),'models':args.models,'arms':['prose','aigx'],'tasks':args.tasks,'repeats':1,'seed':9212026,
              'case_source_sha256':sha((HERE/'cases.py').read_text(encoding='utf-8')),'runner_source_sha256':sha(Path(__file__).read_text(encoding='utf-8')),
              'commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
              'dirty':bool(subprocess.check_output(['git','status','--porcelain'],cwd=ROOT,text=True).strip()),'codex_version':subprocess.check_output([shutil.which('codex'),'--version'],text=True).strip(),
              'scope':'tool-free function implementation with identical semantic constraints in prose versus generated AIGX JSON; no retrieval or agentic editing measurement; one sample per cell; cache and shared concurrency affect timings'}
    existing=output/'manifest.json'
    if existing.exists():
        previous=json.loads(existing.read_text(encoding='utf-8'))
        for key in ['models','arms','tasks','seed','case_source_sha256','runner_source_sha256']:
            if previous[key]!=manifest[key]:raise ValueError('resume manifest mismatch: '+key)
    else:existing.write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
    # Alternate arm order across tasks and models; concurrency remains a timing confound.
    tasks=[]
    for i,name in enumerate(args.tasks):
        for j,model in enumerate(args.models):
            for arm in (['prose','aigx'] if (i+j)%2==0 else ['aigx','prose']):tasks.append((model,arm,name))
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        reports=list(pool.map(lambda x:run_one(output,*x,args.timeout),tasks))
    summary=[]
    for model in args.models:
        for arm in ['prose','aigx']:
            cells=[r for r in reports if r['requested_model']==model and r['arm']==arm]
            usage={k:sum((r.get('usage') or {}).get(k,0) for r in cells) for k in ['input_tokens','cached_input_tokens','output_tokens','reasoning_output_tokens']}
            summary.append({'model':model,'effort':'high','arm':arm,'tasks_passed':sum(r['grade']['all_passed'] for r in cells),'tasks':len(cells),
                            'cases_passed':sum(r['grade'].get('passed',0) for r in cells),'cases':sum(r['grade'].get('total',0) for r in cells),
                            'run_errors':sum('error' in r for r in cells),'elapsed_seconds_sum':round(sum(r['elapsed_seconds'] for r in cells),3),'usage':usage})
    (output/'summary.json').write_text(json.dumps(summary,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(summary,indent=2))
    return int(any('error' in r for r in reports))


if __name__=='__main__':sys.exit(main())
