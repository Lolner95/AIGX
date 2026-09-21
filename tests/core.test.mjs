import test from 'node:test'
import assert from 'node:assert/strict'
import { mkdtempSync, mkdirSync, writeFileSync, readFileSync, rmSync, symlinkSync, existsSync, copyFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { spawnSync } from 'node:child_process'
import { createRequire } from 'node:module'
import { lint as libraryLint } from '../packages/lint/index.mjs'
import { parseGenome, resolveFile, safePath } from '../packages/parser/index.mjs'
import { buildContext, createContextResolver, recordContext, importAgentTrace, verifyContext } from '../packages/parser/context.mjs'
const require = createRequire(import.meta.url)
const editor = require('../editors/vscode/lib/genome.js')
const repo = resolve(new URL('..', import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1'))
const python = process.env.PYTHON || 'python'
const validators = [
  [python, [join(repo, 'tools/aigx-lint/aigx_lint.py'), '--format', 'json']],
  [process.execPath, [join(repo, 'packages/aigx/bin/aigx.mjs'), 'lint', '--json']]
]
const rust = join(repo, 'crates/aigx/target/debug/aigx' + (process.platform === 'win32' ? '.exe' : ''))
if (existsSync(rust)) validators.push([rust, ['lint', '--json']])
function fixture(t) {
  const root = mkdtempSync(join(tmpdir(), 'aigx-test-'))
  t.after(() => rmSync(root, { recursive: true, force: true }))
  const put = (p, text) => { mkdirSync(join(root, p, '..'), {recursive:true}); writeFileSync(join(root,p), text) }
  const genome = (prefix, rule, file, check = rule, role = prefix || 'root') => {
    const d = (prefix ? prefix + '/' : '') + '.aigx/'
    put(d + 'protocol.aigx', '<aigx-protocol version="1.1"><read-first>Read applicable rules.</read-first></aigx-protocol>')
    put(d + 'architecture.aigx', `<aigx-architecture><rule id="${rule}">Constraint ${rule}</rule></aigx-architecture>`)
    put(d + 'files.aigx', `<aigx-files><file path="${file}"><role>${role}</role><check>${check}</check></file></aigx-files>`)
    put(file, 'original\n')
  }
  genome('', 'ROOT-rule', 'root.py')
  return {root, put, genome}
}
function lint(root) {
  const library=libraryLint(root)
  return [{bin:'@aigx/lint',code:library.ok?0:1,result:library},...validators.map(([bin, args]) => {
    const p = spawnSync(bin, [...args, '--root', root], {encoding:'utf8'})
    assert.equal(p.error, undefined)
    return {bin, code:p.status, result:JSON.parse(p.stdout)}
  })]
}

test('all validators reject sibling-only rules and accept root inheritance', t => {
  const {root, genome} = fixture(t)
  genome('a', 'A-rule', 'a/main.py', 'B-rule')
  genome('b', 'B-rule', 'b/main.py')
  for (const r of lint(root)) { assert.equal(r.code, 1, r.bin); assert.match(r.result.errors.join(' '), /does not resolve/) }
  genome('a', 'A-rule', 'a/main.py', 'ROOT-rule')
  for (const r of lint(root)) assert.equal(r.code, 0, r.bin)
})
test('nearest boundary wins legacy resolution; packets retain root constraints', t => {
  const {root, genome} = fixture(t)
  genome('', 'ROOT-rule', 'a/main.py', 'ROOT-rule', 'root boundary')
  genome('a', 'A-rule', 'a/main.py', 'A-rule', 'nearest boundary')
  assert.equal(resolveFile(parseGenome(root), 'a/main.py').role, 'nearest boundary')
  assert.equal(editor.resolveBoundary(root, 'a/main.py').entry.role, 'nearest boundary')
  assert.deepEqual(editor.scopedRules(root,'a/main.py').ids,new Set(['A-rule','ROOT-rule']))
  for (const [bin, args] of [[python,[join(repo,'tools/aigx-lint/aigx_lint.py'),'--resolve']], [process.execPath,[join(repo,'packages/aigx/bin/aigx.mjs'),'resolve']], ...(existsSync(rust)?[[rust,['resolve']]]:[])]) {
    const r=spawnSync(bin,[...args,'a/main.py','--root',root],{encoding:'utf8'})
    assert.equal(r.status,0); assert.match(r.stdout,/nearest boundary/)
  }
  const packet=buildContext(root,['a/main.py'],{budgetTokens:20000})
  assert.equal(packet.boundaries.length,2)
  assert.deepEqual(new Set(packet.rules.map(r=>r.id)),new Set(['A-rule','ROOT-rule']))
})
test('invalid path aliases are rejected by readers', t => {
  const {root}=fixture(t)
  for (const path of ['../root.py','/root.py','C:\\root.py','\\\\server\\share','x/../../root.py','.','']) {
    assert.throws(()=>safePath(root,path)); assert.throws(()=>editor.resolveBoundary(root,path))
    const p=spawnSync(python,[join(repo,'tools/aigx-lint/aigx_lint.py'),'--root',root,'--resolve',path,'--format','json'],{encoding:'utf8'})
    assert.notEqual(p.status,0,path)
  }
  assert.equal(safePath(root,'./root.py'),'root.py')
})
test('physical path escape through a directory symlink is rejected', t => {
  const {root,put}=fixture(t), outside=mkdtempSync(join(tmpdir(),'aigx-outside-'))
  t.after(()=>rmSync(outside,{recursive:true,force:true}))
  writeFileSync(join(outside,'private.py'),'not context')
  try { symlinkSync(outside,join(root,'link'),process.platform==='win32'?'junction':'dir') } catch (e) { t.skip('symlink unavailable: '+e.code); return }
  assert.throws(()=>safePath(root,'link/private.py'))
  put('.aigx/files.aigx','<aigx-files><file path="link/private.py"><check>ROOT-rule</check></file></aigx-files>')
  for (const r of lint(root)) assert.notEqual(r.code,0,r.bin)
})
test('MCP newline handshake, notifications, ping and invalid arguments', t => {
  const {root}=fixture(t)
  const requests=[{jsonrpc:'2.0',id:1,method:'initialize',params:{protocolVersion:'2024-11-05'}},
    {jsonrpc:'2.0',method:'notifications/initialized'}, {jsonrpc:'2.0',id:2,method:'ping'},
    {jsonrpc:'2.0',id:3,method:'tools/call',params:{name:'aigx_resolve',arguments:{path:'root.py'}}},
    {jsonrpc:'2.0',id:4,method:'tools/call',params:{name:'aigx_resolve',arguments:[]}},
    {jsonrpc:'2.0',id:5,method:'tools/call',params:{name:'aigx_context',arguments:{paths:['root.py'],budgetTokens:20000}}}]
  const result=spawnSync(python,[join(repo,'tools/aigx-mcp/aigx_mcp.py'),'--root',root],{encoding:'utf8',input:requests.map(JSON.stringify).join('\n')+'\n'})
  assert.equal(result.status,0,result.stderr)
  const messages=result.stdout.trim().split('\n').map(JSON.parse)
  assert.equal(messages.length,5)
  assert.equal(messages[0].result.protocolVersion,'2024-11-05')
  assert.equal(JSON.parse(messages[2].result.content[0].text).found,true)
  assert.equal(messages[3].error.code,-32602)
  assert.equal(JSON.parse(messages[4].result.content[0].text).schema,'aigx.context/0.1')
})
test('packets deduplicate rules and never silently truncate required constraints', t => {
  const {root,put}=fixture(t)
  put('other.py','original')
  put('.aigx/files.aigx','<aigx-files>'+['root.py','other.py'].map(p=>`<file path="${p}"><forbid>Do not erase records</forbid><check>ROOT-rule</check></file>`).join('')+'</aigx-files>')
  const p=buildContext(root,['root.py','other.py'],{budgetTokens:1})
  assert.equal(p.status,'budget_exceeded'); assert.equal(p.rules.length,1); assert.equal(p.boundaries.length,2)
  assert.ok(p.budget.used>=Buffer.byteLength(JSON.stringify(p)))
})
test('cached rules and evidence invalidate after same-size dirty edits', t => {
  const {root,put}=fixture(t)
  recordContext(root,{id:'decision-1',kind:'decision',summary:'Preserve record order',paths:['root.py'],status:'accepted'},{captureAnchors:true})
  const context=createContextResolver(root), first=context(['root.py'],{budgetTokens:20000})
  assert.equal(first.records[0].freshness,'current')
  put('root.py','modified\n')
  const second=context(['root.py'],{budgetTokens:20000})
  assert.equal(second.records[0].freshness,'stale'); assert.notEqual(first.snapshot.fingerprint,second.snapshot.fingerprint)
  put('.aigx/architecture.aigx','<aigx-architecture><rule id="ROOT-rule">Updated constraint</rule></aigx-architecture>')
  assert.equal(context(['root.py'],{budgetTokens:20000}).rules[0].text,'Updated constraint')
})
test('records are immutable, imports preserve unknown effort, and history is opt-in', t => {
  const {root}=fixture(t)
  const input={id:'decision-1',kind:'decision',summary:'Keep order',paths:['root.py']}
  recordContext(root,input)
  assert.throws(()=>recordContext(root,input),/exist/i)
  importAgentTrace(root,{id:'session1',version:'0.1',vcs:{revision:'abc'},files:[{path:'root.py',conversations:[{contributor:{type:'ai',model_id:'openai/gpt-6-astra'},ranges:[{start_line:1,end_line:1}]}]}]})
  const small=buildContext(root,['root.py'],{budgetTokens:20000})
  assert.equal(small.records.length,1)
  const full=buildContext(root,['root.py'],{budgetTokens:20000,includeHistory:true})
  const c=full.records.find(r=>r.kind==='contribution')
  assert.equal(c.actor.reasoning_effort,null); assert.equal(c.actor.source,'imported_declared'); assert.equal(c.freshness,'unknown')
})
test('conflicting rule definitions are surfaced with sources', t => {
  const {root,genome,put}=fixture(t)
  genome('a','ROOT-rule','a/main.py')
  put('a/.aigx/architecture.aigx','<aigx-architecture><rule id="ROOT-rule">Conflicting child meaning</rule></aigx-architecture>')
  const p=buildContext(root,['a/main.py'],{budgetTokens:20000})
  assert.equal(p.status,'needs_review'); assert.equal(p.conflicts[0].kind,'conflicting_rule')
})
test('domain cards are present in canonical parser output', t => {
  const {root,put}=fixture(t)
  put('src/domain.aigx','<aigx-domain key="booking" path="src"><purpose>Book slots</purpose><public_api>src/index.py</public_api><facts><fact>Atomic reservations</fact></facts></aigx-domain>')
  assert.equal(parseGenome(root).genomes[0].domainCards[0].facts[0].text,'Atomic reservations')
})
test('CLI bundled core is identical to the canonical library', () => {
  for (const name of ['index.mjs','context.mjs']) assert.equal(readFileSync(join(repo,'packages/parser',name),'utf8'),readFileSync(join(repo,'packages/aigx/lib',name),'utf8'))
})

test('verification records failure, input mutation and literal command options', t => {
  const {root}=fixture(t)
  assert.equal(verifyContext(root,['root.py'],[process.execPath,'-e','process.exit(3)']).outcome,'failed')
  assert.equal(verifyContext(root,['root.py'],[process.execPath,'-e',"require('fs').writeFileSync('root.py','changed')"]).outcome,'inconclusive')
  const result=spawnSync(process.execPath,[join(repo,'packages/aigx/bin/aigx.mjs'),'verify','root.py','--root',root,'--',process.execPath,'--version'],{encoding:'utf8'})
  assert.equal(result.status,0,result.stderr)
  assert.equal(JSON.parse(result.stdout).outcome,'passed')
})

test('rename sync preserves partial staging and supports spaces and Unicode', t => {
  const {root,put}=fixture(t)
  const git=(...args)=>{const p=spawnSync('git',args,{cwd:root,encoding:'utf8'});assert.equal(p.status,0,p.stderr);return p.stdout}
  git('init');git('add','.');git('-c','user.name=Test','-c','user.email=test@example.invalid','commit','-m','fixture')
  git('mv','root.py','new name é.py')
  const before=git('show',':.aigx/files.aigx')
  put('.aigx/files.aigx',before+'<!-- Unstaged user note -->\n')
  const sync=()=>spawnSync(python,[join(repo,'tools/aigx-sync/aigx_sync.py'),'--root',root],{encoding:'utf8',env:{...process.env,PYTHONIOENCODING:'utf-8'}})
  assert.equal(sync().status,1);assert.equal(git('show',':.aigx/files.aigx'),before)
  assert.match(readFileSync(join(root,'.aigx/files.aigx'),'utf8'),/Unstaged user note/)
  put('.aigx/files.aigx',before)
  const result=sync();assert.equal(result.status,0,result.stderr)
  assert.match(git('show',':.aigx/files.aigx'),/new name é.py/)
})

test('Codex hook records only observed changed patch paths and leaves effort unknown', t => {
  const {root,put}=fixture(t)
  assert.equal(spawnSync('git',['init'],{cwd:root}).status,0)
  const event={tool_name:'apply_patch',tool_use_id:'patch1',cwd:root,session_id:'session',turn_id:'turn',model:'gpt-6-astra',tool_input:'*** Begin Patch\n*** Update File: root.py\n@@\n-original\n+changed\n*** End Patch'}
  const call=name=>spawnSync(process.execPath,[join(repo,'tools/aigx-codex/capture.mjs')],{encoding:'utf8',input:JSON.stringify({...event,tool_input:{command:event.tool_input},hook_event_name:name})})
  const pre=call('PreToolUse');assert.equal(pre.status,0,pre.stderr)
  put('root.py','changed\n')
  const post=call('PostToolUse');assert.equal(post.status,0,post.stderr)
  const record=buildContext(root,['root.py'],{includeHistory:true,budgetTokens:20000}).records[0]
  assert.equal(record.actor.model,'gpt-6-astra');assert.equal(record.actor.source,'runtime_observed')
  assert.equal(record.actor.reasoning_effort,null);assert.equal(record.freshness,'current')
  assert.equal(call('PostToolUse').status,0)
  assert.equal(buildContext(root,['root.py'],{includeHistory:true,budgetTokens:20000}).records.length,1)
})

test('ignored domain cards do not leak into parser output', t => {
  const {root,put}=fixture(t)
  put('.aigxignore','examples\n')
  put('examples/card.aigx','<aigx-domain key="ignored"><purpose>Do not read</purpose></aigx-domain>')
  assert.deepEqual(parseGenome(root).genomes[0].domainCards,[])
})

test('malformed and ambiguous evidence is surfaced without becoming current proof', t => {
  const {root,put}=fixture(t)
  assert.throws(()=>recordContext(root,{id:12,kind:'decision',summary:'Invalid id',paths:['root.py']}),/invalid record id/)
  put('.aigx/extensions/context-v0/records/bad.json','{"schema":"unknown"}')
  const p=buildContext(root,['root.py'],{budgetTokens:20000})
  assert.equal(p.status,'needs_review');assert.equal(p.gaps[0].kind,'invalid_record')
})
