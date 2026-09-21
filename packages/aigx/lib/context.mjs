/** Experimental context/evidence API. Stdlib only; existing AIGX 1.1 model is unchanged. */
import { readFileSync, readdirSync, existsSync, mkdirSync, writeFileSync, linkSync, unlinkSync } from 'node:fs'
import { resolve, join, relative, dirname } from 'node:path'
import { createHash, randomUUID } from 'node:crypto'
import { execFileSync, spawnSync } from 'node:child_process'
import { parseGenomeDir, applicableGenomes, safePath, normalizePath, stripComments } from './index.mjs'

export const CONTEXT_VERSION = 'aigx.context/0.1'
export const RECORD_VERSION = 'aigx.record/0.1'
const RECORD_DIR = '.aigx/extensions/context-v0/records'
const digest = value => createHash('sha256').update(value).digest('hex')
const posix = p => p.replace(/\\/g, '/')
const text = s => s.replace(/\s+/g, ' ').trim()
const stable = value => JSON.stringify(value, (_, v) => v && !Array.isArray(v) && typeof v === 'object'
  ? Object.fromEntries(Object.keys(v).sort().map(k => [k, v[k]])) : v)
const hashFile = (root, p) => {
  const value = safePath(root, p)
  return existsSync(join(root, value)) ? digest(readFileSync(join(root, value))) : null
}
const git = (root, args) => {
  try { return execFileSync('git', args, { cwd: root, encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'], timeout: 5000 }).trim() } catch { return null }
}

/** Only walk ancestors of targets. Large unrelated workspaces are not scanned. */
function scopeDirs(root, paths, excludes = []) {
  const ignoresFile = '.aigxignore'
  const ignores = [...excludes, ...(existsSync(join(root, ignoresFile)) ? readFileSync(join(root, safePath(root, ignoresFile)), 'utf8')
    .split(/\r?\n/).map(s => s.split('#')[0].trim().replace(/\/+$/, '')).filter(Boolean) : [])]
  const dirs = new Set()
  for (const target of paths) {
    let dir = dirname(join(root, target))
    let found = false
    while (true) {
      const name = posix(relative(root, join(dir, '.aigx')))
      if ((!found || dir === root) && !ignores.some(p => name === p || name.startsWith(p + '/')) && existsSync(join(root, name))) {
        safePath(root, name)
        dirs.add(name); found = true
      }
      if (dir === root) break
      const parent = dirname(dir)
      if (parent === dir) break
      dir = parent
    }
  }
  return [...dirs].sort()
}

function sourceRules(root, dir) {
  const rules = []
  for (const name of readdirSync(join(root, dir)).sort()) {
    if (!name.endsWith('.aigx') || ['files.aigx', 'protocol.aigx', 'product.aigx'].includes(name)) continue
    const path = safePath(root, dir + '/' + name), original = readFileSync(join(root, path), 'utf8')
    const clean = original.replace(/<!--[\s\S]*?-->/g, m => m.replace(/[^\n]/g, ' '))
    for (const m of clean.matchAll(/<rule\s+id="([^"]+)"\s*>([\s\S]*?)<\/rule>/g)) {
      rules.push({ id: m[1], text: text(m[2]), source: { path, line: clean.slice(0, m.index).split('\n').length, sha256: digest(original) } })
    }
  }
  return rules
}

function assertString(value, name, max = 10000) {
  if (typeof value !== 'string' || !value.trim() || value.length > max) throw new Error('invalid ' + name)
}

export function validateRecord(record) {
  if (!record || typeof record !== 'object' || Array.isArray(record)) throw new Error('record must be an object')
  if (record.schema !== RECORD_VERSION) throw new Error('unsupported record schema')
  if (typeof record.id !== 'string' || !/^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$/.test(record.id)) throw new Error('invalid record id')
  if (!['decision', 'contribution', 'verification'].includes(record.kind)) throw new Error('invalid record kind')
  assertString(record.summary, 'summary')
  if (!Array.isArray(record.paths) || !record.paths.length || record.paths.length > 128) throw new Error('record needs paths')
  record.paths.forEach(p => { if (normalizePath(p) !== p) throw new Error('record paths must be canonical') })
  if (!['proposed', 'accepted', 'superseded'].includes(record.status)) throw new Error('invalid record status')
  if (!record.anchors || Array.isArray(record.anchors) || typeof record.anchors !== 'object') throw new Error('record needs anchors')
  for (const [p, h] of Object.entries(record.anchors)) {
    if (normalizePath(p) !== p) throw new Error('anchor paths must be canonical')
    if (!/^[a-f0-9]{64}$/.test(h)) throw new Error('invalid anchor digest')
  }
  if (!Array.isArray(record.links) || record.links.some(x => typeof x !== 'string' || !/^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$/.test(x))) throw new Error('invalid record links')
  if (record.kind === 'verification' && !['passed', 'failed', 'not_run', 'inconclusive'].includes(record.outcome)) throw new Error('invalid verification outcome')
  if (record.kind === 'contribution') {
    if (!['generated', 'modified', 'reviewed', 'verified'].includes(record.operation)) throw new Error('invalid contribution operation')
    const actor = record.actor
    if (!actor || !['ai', 'human', 'mixed', 'unknown'].includes(actor.type)) throw new Error('invalid contributor')
    for (const field of ['model', 'reasoning_effort', 'harness', 'session', 'turn']) {
      if (actor[field] !== null && typeof actor[field] !== 'string') throw new Error('invalid actor ' + field)
    }
    if (!['declared', 'runtime_observed', 'imported_declared', 'unknown'].includes(actor.source)) throw new Error('invalid attribution source')
  }
  if (Buffer.byteLength(stable(record)) > 65536) throw new Error('record exceeds 64 KiB')
  return record
}

/** Append an immutable record. Anchors can be captured, but never fabricated as verification. */
export function recordContext(root, input, { captureAnchors = false } = {}) {
  root = resolve(root)
  if (!existsSync(join(root, safePath(root, '.aigx/protocol.aigx')))) throw new Error('initialize a root AIGX genome before recording evidence')
  const record = structuredClone(input)
  record.schema ??= RECORD_VERSION
  record.id ??= randomUUID()
  record.status ??= 'proposed'
  record.links ??= []
  record.anchors ??= {}
  if (captureAnchors) {
    for (const p of record.paths || []) {
      const h = hashFile(root, p)
      if (h === null) throw new Error('cannot anchor missing file: ' + p)
      record.anchors[p] = h
    }
  }
  validateRecord(record)
  for (const p of [...record.paths, ...Object.keys(record.anchors)]) safePath(root, p)
  safePath(root, RECORD_DIR)
  mkdirSync(join(root, RECORD_DIR), { recursive: true })
  const path = join(root, RECORD_DIR, record.id + '.json')
  const temporary = join(root, RECORD_DIR, '.' + randomUUID() + '.tmp')
  try {
    writeFileSync(temporary, stable(record) + '\n', { flag: 'wx', mode: 0o600 })
    linkSync(temporary, path) // atomic publish without replacing an existing record
  } finally { if (existsSync(temporary)) unlinkSync(temporary) }
  return { id: record.id, path: posix(relative(root, path)), sha256: hashFile(root, posix(relative(root, path))) }
}

function recordsFor(root, dirs, paths) {
  const records = [], gaps = []
  for (const dir of dirs) {
    const container = dir + '/extensions/context-v0/records'
    if (!existsSync(join(root, container))) continue
    safePath(root, container)
    for (const name of readdirSync(join(root, container)).sort()) {
      if (!name.endsWith('.json')) continue
      const path = container + '/' + name
      try {
        safePath(root, path)
        const raw = readFileSync(join(root, path))
        if (raw.length > 65536) throw new Error('record exceeds 64 KiB')
        const r = validateRecord(JSON.parse(raw.toString('utf8')))
        if (!r.paths.some(p => paths.includes(p) && applicableGenomes(dirs.map(dir => ({dir})), p).some(g => g.dir === dir))) continue
        for (const p of [...r.paths, ...Object.keys(r.anchors)]) safePath(root, p)
        const observed_anchors = Object.fromEntries(Object.keys(r.anchors).map(p => [p, hashFile(root, p)]))
        const changed = Object.entries(r.anchors).filter(([p, hash]) => observed_anchors[p] !== hash).map(([p]) => p)
        const freshness = changed.length ? 'stale' : r.paths.every(p => r.anchors[p]) ? 'current' : 'unknown'
        records.push({ ...r, freshness, changed, observed_anchors, source: { path, sha256: digest(raw) } })
      } catch (e) { gaps.push({ kind: 'invalid_record', path, message: e.message }) }
    }
  }
  const duplicateIds = records.map(r => r.id).filter((id, i, a) => a.indexOf(id) !== i)
  for (const id of [...new Set(duplicateIds)]) gaps.push({ kind: 'ambiguous_record', id })
  const known = new Set(records.map(r => r.id))
  for (const r of records) for (const id of r.links) if (!known.has(id)) gaps.push({ kind: 'unresolved_record_link', record: r.id, id })
  return { records, gaps }
}

/** Reusable resolver: content fingerprints guard the parse cache, including dirty files. */
export function createContextResolver(root) {
  root = resolve(root)
  const cache = new Map()
  return (targets, options = {}) => {
    if (!Array.isArray(targets) || !targets.length || targets.length > 128) throw new Error('provide 1â€“128 target paths')
    const budget = options.budgetTokens ?? 3000
    if (!Number.isSafeInteger(budget) || budget < 1 || budget > 1000000) throw new Error('invalid budgetTokens')
    const paths = [...new Set(targets.map(p => safePath(root, p)))].sort()
    const dirs = scopeDirs(root, paths, options.excludes || [])
    const genomes = [], rules = new Map(), sourceHashes = {}
    for (const dir of dirs) {
      const files = readdirSync(join(root, dir)).filter(p => p.endsWith('.aigx')).sort()
      for (const name of files) {
        const p = safePath(root, dir + '/' + name)
        sourceHashes[p] = hashFile(root, p)
      }
      const fingerprint = digest(stable(files.map(n => [n, sourceHashes[dir + '/' + n]])))
      let cached = cache.get(dir)
      if (!cached || cached.fingerprint !== fingerprint) {
        cached = { fingerprint, genome: parseGenomeDir(join(root, dir), root, { domainCards: false }), rules: sourceRules(root, dir) }
        cache.set(dir, cached)
      }
      genomes.push(cached.genome); rules.set(dir, cached.rules)
    }
    const gaps = [], conflicts = [], boundaries = [], selectedRules = new Map()
    for (const path of paths) {
      const applicable = applicableGenomes(genomes, path)
      if (!existsSync(join(root, path))) gaps.push({ kind: 'missing_file', path })
      let found = false
      const definitions = applicable.flatMap(g => rules.get(g.dir))
      // Root constraints are retained, even where the nearest boundary overrides the role.
      for (const g of applicable) {
        const matching = g.files.filter(e => normalizePath(e.path) === path)
        if (matching.length > 1) conflicts.push({ kind: 'duplicate_boundary', path, genome: g.dir })
        for (const entry of matching) {
          boundaries.push({ ...entry, path, genome: g.dir, source: { path: g.dir + '/files.aigx', sha256: sourceHashes[g.dir + '/files.aigx'] } }); found = true
          for (const id of entry.checks) {
            const defs = definitions.filter(r => r.id === id)
            if (!defs.length) gaps.push({ kind: 'unresolved_rule', path, id })
            if (new Set(defs.map(r => r.text)).size > 1) conflicts.push({ kind: 'conflicting_rule', path, id, sources: defs.map(r => r.source) })
            for (const r of defs) selectedRules.set(r.source.path + ':' + id, r)
          }
        }
      }
      if (!found) gaps.push({ kind: 'missing_boundary', path })
    }
    const linked = recordsFor(root, dirs, paths)
    gaps.push(...linked.gaps)
    const anchors = Object.fromEntries(paths.map(p => [p, hashFile(root, p)]))
    for (const r of linked.records) sourceHashes[r.source.path] = r.source.sha256
    const packet = {
      schema: CONTEXT_VERSION, status: 'complete', task: String(options.task || '').slice(0,10000),
      snapshot: { commit: git(root, ['rev-parse', 'HEAD']), targets: anchors, sources: sourceHashes,
        fingerprint_scope: 'requested targets, applicable AIGX files, selected record files and their anchors' },
      boundaries, rules: [...selectedRules.values()], records: [], conflicts, gaps, omitted: [],
      budget: { limit: budget, unit: 'conservative UTF-8 byte upper bound, not tokenizer count', used: 0 }
    }
    packet.snapshot.fingerprint = digest(stable({ anchors, sourceHashes, recordStates: linked.records.map(r => [r.id, r.observed_anchors]) }))
    // UTF-8 byte count bounds byte-tokenizer content tokens; include the complete JSON envelope.
    const measure = () => Buffer.byteLength(stable(packet)) + 120
    const ranked = linked.records.sort((a, b) => {
      const score = r => (r.freshness === 'current' ? 10 : 0) + (r.status === 'accepted' ? 5 : 0) + (r.kind === 'decision' ? 2 : 0)
      return score(b) - score(a) || a.id.localeCompare(b.id)
    })
    for (const r of ranked) {
      if (!options.includeHistory && (r.kind === 'contribution' || r.status === 'superseded')) {
        packet.omitted.push({ id: r.id, reason: 'history_not_requested' }); continue
      }
      packet.records.push(r)
      if (measure() > budget) { packet.records.pop(); packet.omitted.push({ id: r.id, reason: 'budget' }) }
    }
    if (conflicts.length || gaps.some(g => ['unresolved_rule', 'invalid_record', 'ambiguous_record'].includes(g.kind))) packet.status = 'needs_review'
    if (measure() > budget) packet.status = 'budget_exceeded'
    packet.budget.used = measure()
    packet.id = digest(stable(packet))
    return structuredClone(packet)
  }
}

export function buildContext(root, paths, options) { return createContextResolver(root)(paths, options) }

/** Execute only an explicit caller-supplied argv; record the outcome on unchanged inputs. */
export function verifyContext(root, paths, command, options = {}) {
  root = resolve(root)
  if (!Array.isArray(command) || !command.length || command.some(s => typeof s !== 'string')) throw new Error('verification requires explicit command argv')
  if (!Array.isArray(paths) || !paths.length) throw new Error('verification requires target paths')
  paths = [...new Set(paths.map(p => safePath(root, p)))].sort()
  const anchors = Object.fromEntries(paths.map(p => [p, hashFile(root, p)]))
  if (Object.values(anchors).includes(null)) throw new Error('verification targets must exist')
  const start = Date.now()
  const result = spawnSync(command[0], command.slice(1), { cwd: root, shell: false, encoding: 'utf8',
    timeout: options.timeoutMs ?? 60000, maxBuffer: 4 * 1024 * 1024 })
  const changed = paths.some(p => hashFile(root, p) !== anchors[p])
  const outcome = changed || result.error || result.signal ? 'inconclusive' : result.status === 0 ? 'passed' : 'failed'
  const stored = recordContext(root, { schema: RECORD_VERSION, id: options.id || randomUUID(), kind: 'verification',
    summary: options.summary || 'Explicit verification command', paths, anchors, links: [], status: 'accepted', outcome,
    execution: { command, source: 'local_process', exit_code: result.status, signal: result.signal,
      duration_ms: Date.now() - start, timestamp: new Date(start).toISOString(),
      stdout_sha256: digest(result.stdout || ''), stderr_sha256: digest(result.stderr || ''),
      error: result.error?.code || null, runtime: process.version, platform: process.platform } })
  return { ...stored, outcome, exit_code: result.status, inputs_changed: changed }
}

/** Import a revision-bound Agent Trace record without upgrading declared provenance. */
export function importAgentTrace(root, trace) {
  if (!trace || !Array.isArray(trace.files) || typeof trace.id !== 'string') throw new Error('invalid Agent Trace')
  const results = []
  for (const file of trace.files) {
    safePath(root, file.path)
    for (const [index, conversation] of (file.conversations || []).entries()) {
      const model = conversation.contributor?.model_id ?? null
      results.push(recordContext(root, {
        schema: RECORD_VERSION, id: 'trace-' + digest(trace.id + file.path + index).slice(0,32),
        kind: 'contribution', summary: 'Imported contribution; ranges refer to the recorded revision',
        paths: [file.path], anchors: {}, links: [], status: 'accepted', operation: 'modified',
        actor: { type: conversation.contributor?.type || 'unknown', model, reasoning_effort: null,
          harness: trace.tool?.name ?? null, session: trace.id, turn: null, source: 'imported_declared' },
        origin: { format: 'agent-trace', version: trace.version ?? null, revision: trace.vcs?.revision ?? null,
          ranges: conversation.ranges || [], conversation: conversation.url ?? null }
      }))
    }
  }
  return results
}
