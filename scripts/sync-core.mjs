#!/usr/bin/env node
// The npm CLI bundles the canonical parser/context sources; no runtime package dependency.
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
const base = new URL('../', import.meta.url)
let failed = false
for (const name of ['index.mjs', 'context.mjs']) {
  const source = readFileSync(new URL('packages/parser/' + name, base), 'utf8')
  const target = new URL('packages/aigx/lib/' + name, base)
  if (process.argv.includes('--check')) {
    let actual = ''; try { actual = readFileSync(target, 'utf8') } catch {}
    if (source !== actual) { console.error('Outdated CLI core: ' + name); failed = true }
  } else {
    mkdirSync(fileURLToPath(new URL('packages/aigx/lib/', base)), { recursive: true })
    writeFileSync(target, source)
  }
}
process.exitCode = failed ? 1 : 0
