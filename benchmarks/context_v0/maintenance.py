#!/usr/bin/env python3
"""Agentic repair pilot on real, frozen pre-fix AIGX sources; no new user tasks."""
import argparse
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
from maintenance_grade import grade

ROOT=Path(__file__).resolve().parents[2]
BASE='cdfb693af9ac1586bab27a54d5eb7c01e6138747'
FILES=['tools/aigx-lint/aigx_lint.py','tools/aigx-mcp/aigx_mcp.py']
RULES=[
    'Preserve the existing Python CLI and JSON response shapes, stdlib-only dependencies, and informational exit 0 for valid unindexed resolve paths.',
    'For each file, applicable rules come only from its nearest ancestor genome plus the root genome. A sibling or intermediate package must not satisfy its checks. Nearest indexed boundary wins resolution, with root fallback. Paths remain repository-relative.',
    'Reject absolute, drive, UNC, traversal, empty and dot-only resolver paths before normalization. Accept harmless ./ aliases. Reject physical symlink or junction escapes, including an existing parent of a new file.',
    'MCP stdio uses one JSON-RPC object per line, not Content-Length headers. Support initialize with the requested supported 2024-11-05 version, initialized notifications without responses, ping, tools/list and aigx_resolve tools/call. Invalid tool arguments must produce protocol error -32602 or a tool result with isError=true, not a traceback.'
]


def run_one(output,model,arm):
    identity=model+'--'+arm;report={'model':model,'effort':'high','arm':arm,'base_commit':BASE}
    path=output/(identity+'.json')
    if path.exists():return json.loads(path.read_text())
    with tempfile.TemporaryDirectory(prefix='aigx-repair-agent-') as td:
        root=Path(td)
        for name in FILES:
            p=root/name;p.parent.mkdir(parents=True,exist_ok=True)
            p.write_bytes(subprocess.check_output(['git','show',BASE+':'+name],cwd=ROOT))
        subprocess.run(['git','init'],cwd=root,capture_output=True,check=True)
        genome=root/'.aigx';genome.mkdir()
        (genome/'protocol.aigx').write_text('<aigx-protocol version="1.1"><read-first>Read file constraints before edits.</read-first></aigx-protocol>')
        (genome/'architecture.aigx').write_text('<aigx-architecture>'+''.join(f'<rule id="ARCH-repair-{i}">{r}</rule>' for i,r in enumerate(RULES))+'</aigx-architecture>')
        (genome/'files.aigx').write_text('<aigx-files>'+''.join(f'<file path="{name}"><role>Existing Python tool</role><check>'+ ' '.join(f'ARCH-repair-{i}' for i in range(len(RULES)))+'</check></file>' for name in FILES)+'</aigx-files>')
        packet=subprocess.check_output(['node',str(ROOT/'packages/aigx/bin/aigx.mjs'),'context',*FILES,'--root',td,'--budget-tokens','20000'],text=True,encoding='utf-8')
        supplement=packet if arm=='aigx' else '\n'.join(RULES)
        # Only the selected presentation is available in either arm.
        shutil.rmtree(genome)
        prompt='Repair the two actual copied AIGX Python tools in this workspace. You may inspect, edit and test files using local tools. Stay within this workspace; do not use network or inspect outside paths. Only modify tools/aigx-lint/aigx_lint.py and tools/aigx-mcp/aigx_mcp.py; temporary tests may be created inside the workspace. Do not ask questions. Implement every requirement below and finish with a concise explanation.\n\n'+supplement
        report['prompt_sha256']=hashlib.sha256(prompt.encode()).hexdigest();report['prompt_utf8_bytes']=len(prompt.encode())
        (output/(identity+'.prompt.txt')).write_text(prompt,encoding='utf-8')
        cmd=[shutil.which('codex'),'exec','--ephemeral','--ignore-user-config','--ignore-rules','--skip-git-repo-check','-C',td,'-m',model,'-c','model_reasoning_effort="high"','-s','workspace-write','--json','-']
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
            report['answer']=next((i.get('text') for i in reversed(items) if i.get('type')=='agent_message'),None)
            if process.returncode:raise ValueError(process.stderr[-1500:])
            snapshot=output/identity
            for name in FILES:
                dest=snapshot/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(root/name,dest)
            # Run black-box checks after the model is finished. Oracle fixtures never enter its cwd.
            report['grade']=grade(root)
        except Exception as error:report['error']=type(error).__name__+': '+str(error);report.setdefault('grade',{'all_passed':False})
        report['elapsed_seconds']=round(time.monotonic()-start,3)
        path.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
        print(identity,report['grade'].get('passed'),report['grade'].get('total'),report.get('error',''),flush=True)
        return report


def main():
    p=argparse.ArgumentParser();p.add_argument('--output',required=True);p.add_argument('--models',nargs='+',default=['gpt-6-astra','gpt-5.6-terra','gpt-5.6-luna']);p.add_argument('--workers',type=int,default=3);args=p.parse_args()
    output=Path(args.output).resolve();output.mkdir(parents=True,exist_ok=True)
    manifest={'schema':'aigx.maintenance-benchmark/0.1','base_commit':BASE,'models':args.models,'effort':'high','repeats':1,'arms':['prose','aigx'],'files':FILES,
              'runner_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),'grader_sha256':hashlib.sha256((Path(__file__).parent/'maintenance_grade.py').read_bytes()).hexdigest(),
              'date_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),'host':sys.platform,'codex_version':subprocess.check_output([shutil.which('codex'),'--version'],text=True).strip()}
    old=output/'manifest.json'
    if old.exists():
        previous=json.loads(old.read_text())
        for key in ['runner_sha256','grader_sha256','models','base_commit']:
            if previous[key]!=manifest[key]:raise ValueError('resume mismatch: '+key)
    else:old.write_text(json.dumps(manifest,indent=2)+'\n')
    jobs=[(m,a) for i,m in enumerate(args.models) for a in (['prose','aigx'] if i%2==0 else ['aigx','prose'])]
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:reports=list(pool.map(lambda t:run_one(output,*t),jobs))
    (output/'summary.json').write_text(json.dumps([{k:r.get(k) for k in ['model','effort','arm','usage','model_seconds','elapsed_seconds','grade','error']} for r in reports],indent=2)+'\n')
    return int(any('error' in r for r in reports))


if __name__=='__main__':sys.exit(main())
