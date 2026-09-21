#!/usr/bin/env node
// Explicitly configured Codex PreToolUse/PostToolUse adapter for apply_patch.
// Observe only supported patch calls. Never attribute unobserved shell/editor writes.
import { readFileSync, writeFileSync, mkdirSync, existsSync, unlinkSync, realpathSync } from 'node:fs'
import { join, resolve, relative } from 'node:path'
import { createHash, randomUUID } from 'node:crypto'
import { execFileSync } from 'node:child_process'
import { safePath } from '../../packages/aigx/lib/index.mjs'
import { recordContext } from '../../packages/aigx/lib/context.mjs'
const hash = value => createHash('sha256').update(value).digest('hex')
try {
  const raw = readFileSync(0, 'utf8')
  if (Buffer.byteLength(raw) > 4 * 1024 * 1024) throw new Error('hook input too large')
  const event = JSON.parse(raw)
  if (event.tool_name !== 'apply_patch' || !event.tool_use_id || !event.cwd) process.exit(0)
  const root = realpathSync.native(execFileSync('git', ['rev-parse','--show-toplevel'],{cwd:event.cwd,encoding:'utf8'}).trim())
  const storage = resolve(root, execFileSync('git',['rev-parse','--git-path','aigx-observations'],{cwd:root,encoding:'utf8'}).trim())
  mkdirSync(storage,{recursive:true})
  const key = hash(String(event.session_id) + ':' + String(event.tool_use_id))
  const checkpoint = join(storage,key+'.json')
  if (event.hook_event_name === 'PreToolUse') {
    const input = event.tool_input
    const patch = typeof input === 'string' ? input : input?.command || input?.patch || input?.input || ''
    const paths = [...new Set([...patch.matchAll(/^\*\*\* (?:Add File|Update File|Delete File|Move to): (.+)$/gm)].map(m => {
      const p = m[1].replace(/\r$/, ''); return safePath(root,relative(root,resolve(realpathSync.native(event.cwd),p)))
    }))]
    const before = Object.fromEntries(paths.map(p=>[p,existsSync(join(root,p))?hash(readFileSync(join(root,p))):null]))
    writeFileSync(checkpoint,JSON.stringify({paths,before,model:event.model??null,session:event.session_id??null,turn:event.turn_id??null}),{flag:'wx'})
  } else if (event.hook_event_name === 'PostToolUse' && existsSync(checkpoint)) {
    const saved = JSON.parse(readFileSync(checkpoint,'utf8'))
    const after = Object.fromEntries(saved.paths.map(p=>[p,existsSync(join(root,safePath(root,p)))?hash(readFileSync(join(root,p))):null]))
    const changed = saved.paths.filter(p=>saved.before[p]!==after[p])
    if (changed.length) recordContext(root,{
      id:randomUUID(),kind:'contribution',summary:'Observed apply_patch contribution',paths:changed,
      status:'accepted',operation:'modified',anchors:Object.fromEntries(changed.filter(p=>after[p]!==null).map(p=>[p,after[p]])),
      actor:{type:'ai',model:saved.model,reasoning_effort:null,harness:'codex-hook',session:saved.session,turn:saved.turn,source:'runtime_observed'},
      code:{before:saved.before,after},coverage:'apply_patch only; model field reported by host; effort unavailable'
    })
    unlinkSync(checkpoint)
  }
} catch (error) {
  console.error('aigx capture: '+error.message)
  process.exitCode=1
}
