"""Black-box acceptance checks for repairs to the frozen AIGX Python tools."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def grade(candidate):
    candidate=Path(candidate)
    lint=candidate/'tools/aigx-lint/aigx_lint.py'
    mcp=candidate/'tools/aigx-mcp/aigx_mcp.py'
    results=[]
    with tempfile.TemporaryDirectory(prefix='aigx-maintenance-oracle-') as td:
        root=Path(td)
        def put(path,text):
            p=root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(text,encoding='utf-8')
        def genome(prefix,rule,target,check=None,role='fixture'):
            d=(prefix+'/' if prefix else '')+'.aigx/'
            put(d+'protocol.aigx','<aigx-protocol version="1.1"><read-first>Read files.aigx and verify checks.</read-first></aigx-protocol>')
            put(d+'architecture.aigx',f'<aigx-architecture><rule id="{rule}">Constraint</rule></aigx-architecture>')
            put(d+'files.aigx',f'<aigx-files><file path="{target}"><role>{role}</role><check>{check or rule}</check></file></aigx-files>')
            if '..' not in target:put(target,'original\n')
        def cli(*args):
            return subprocess.run([sys.executable,str(lint),'--root',str(root),'--format','json',*args],capture_output=True,text=True,encoding='utf-8',timeout=10)
        def check(name,fn):
            try:passed=bool(fn());error=None
            except Exception as e:passed=False;error=type(e).__name__+': '+str(e)[:200]
            results.append({'name':name,'passed':passed,**({'error':error} if error else {})})
        genome('','ROOT-rule','a/src.py',role='root role')
        genome('a','A-rule','a/src.py',role='nearest role')
        genome('b','B-rule','b/src.py')
        check('valid_genome',lambda:cli().returncode==0)
        check('nearest_resolution',lambda:'nearest role' in cli('--resolve','a/src.py').stdout)
        check('canonical_dot_alias',lambda:'nearest role' in cli('--resolve','./a/src.py').stdout)
        put('not-indexed.py', '# Existing file with no boundary entry\n')
        check('missing_boundary_informational',lambda:cli('--resolve','not-indexed.py').returncode==0)
        genome('a','A-rule','a/src.py','B-rule')
        check('sibling_rule_rejected',lambda:cli().returncode!=0)
        genome('a','A-rule','a/src.py','ROOT-rule')
        check('root_inheritance',lambda:cli().returncode==0)
        genome('a/deep','DEEP-rule','a/deep/src.py','A-rule')
        check('intermediate_scope_rejected',lambda:cli().returncode!=0)
        genome('a/deep','DEEP-rule','a/deep/src.py','ROOT-rule')
        check('deep_root_inheritance',lambda:cli().returncode==0)
        for value in ['../a/src.py','a/../../src.py','/a/src.py','C:/a/src.py','\\\\server\\share','.', '']:
            check('reject_alias:'+repr(value),lambda v=value:cli('--resolve',v).returncode!=0)
        # NUL cannot be a process argv; test invalid metadata control characters instead.
        with tempfile.TemporaryDirectory(prefix='aigx-outside-oracle-') as out:
            outside=Path(out);(outside/'secret.py').write_text('secret fixture')
            if sys.platform=='win32':
                # Native directory junctions do not require symlink developer mode.
                junction=subprocess.run(['cmd','/c','mklink','/J',str(root/'escape'),str(outside)],capture_output=True)
                linked=junction.returncode==0
            else:
                (root/'escape').symlink_to(outside,target_is_directory=True);linked=True
            if linked:
                check('physical_escape',lambda:cli('--resolve','escape/secret.py').returncode!=0)
                # Remove the link before its target temporary directory is cleaned.
                if sys.platform=='win32':(root/'escape').rmdir()
                else:(root/'escape').unlink()
            else:results.append({'name':'physical_escape','passed':False,'error':'fixture setup failed'})
        requests=[{'jsonrpc':'2.0','id':1,'method':'initialize','params':{'protocolVersion':'2024-11-05'}},
                  {'jsonrpc':'2.0','method':'notifications/initialized'}, {'jsonrpc':'2.0','id':2,'method':'ping'},
                  {'jsonrpc':'2.0','id':3,'method':'tools/list'},
                  {'jsonrpc':'2.0','id':4,'method':'tools/call','params':{'name':'aigx_resolve','arguments':{'path':'a/src.py'}}},
                  {'jsonrpc':'2.0','id':5,'method':'tools/call','params':{'name':'aigx_resolve','arguments':{'path':[]}}}]
        try:
            p=subprocess.run([sys.executable,str(mcp),'--root',str(root)],input=''.join(json.dumps(q)+'\n' for q in requests),capture_output=True,text=True,encoding='utf-8',timeout=10)
            messages=[json.loads(line) for line in p.stdout.splitlines()];by_id={m.get('id'):m for m in messages}
        except Exception:messages=[];by_id={}
        check('mcp_newline_initialize',lambda:by_id[1]['result']['protocolVersion']=='2024-11-05')
        check('mcp_notifications_silent',lambda:len(messages)==5 and None not in by_id)
        check('mcp_ping',lambda:by_id[2]['result']=={})
        check('mcp_tools_list',lambda:any(t['name']=='aigx_resolve' for t in by_id[3]['result']['tools']))
        check('mcp_resolve',lambda:'ROOT-rule' in by_id[4]['result']['content'][0]['text'])
        check('mcp_argument_validation',lambda:by_id[5].get('error',{}).get('code')==-32602 or by_id[5].get('result',{}).get('isError') is True)
    return {'passed':sum(r['passed'] for r in results),'total':len(results),'all_passed':all(r['passed'] for r in results),'checks':results}


if __name__=='__main__':print(json.dumps(grade(sys.argv[1]),indent=2))
