// Synthetic metadata scaling probe. Measures scoped context vs whole-repository parsing.
import { mkdtempSync, mkdirSync, writeFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { performance } from 'node:perf_hooks'
import { parseGenome, resolveFile } from '../../packages/parser/index.mjs'
import { buildContext, createContextResolver } from '../../packages/parser/context.mjs'

const output=process.argv[2]
if (!output) throw new Error('provide output JSON path')
const rows=[]
for (const shards of [1,100,1000]) {
  const root=mkdtempSync(join(tmpdir(),'aigx-scale-'))
  try {
    const put=(p,s)=>{mkdirSync(join(root,p,'..'),{recursive:true});writeFileSync(join(root,p),s)}
    const create=(dir,rule,entries)=>{
      put(dir+'/protocol.aigx','<aigx-protocol version="1.1"><read-first>Consult file boundaries.</read-first></aigx-protocol>')
      put(dir+'/architecture.aigx',`<aigx-architecture><rule id="${rule}">Preserve public contracts.</rule></aigx-architecture>`)
      put(dir+'/files.aigx','<aigx-files>'+entries.map(path=>`<file path="${path}"><role>Indexed implementation</role><check>${rule}</check></file>`).join('')+'</aigx-files>')
    }
    create('.aigx','ROOT-rule',['p0/f0.py'])
    for (let p=0;p<shards;p++) {
      create(`p${p}/.aigx`,`PKG-rule`,Array.from({length:50},(_,f)=>`p${p}/f${f}.py`))
      put(`p${p}/f0.py`,'# Measured target; other entries are metadata-only\n')
    }
    const measure=fn=>{const start=performance.now();const value=fn();return {ms:performance.now()-start,value}}
    const full=[]
    for(let i=0;i<3;i++)full.push(measure(()=>resolveFile(parseGenome(root),'p0/f0.py')).ms)
    const cold=measure(()=>buildContext(root,['p0/f0.py'],{budgetTokens:20000}))
    const cached=createContextResolver(root);cached(['p0/f0.py'],{budgetTokens:20000})
    const warm=[]
    for(let i=0;i<10;i++)warm.push(measure(()=>cached(['p0/f0.py'],{budgetTokens:20000})).ms)
    const sorted=[...warm].sort((a,b)=>a-b)
    rows.push({shards,indexed_entries:shards*50+1,materialized_source_files:shards,
      whole_parse_resolve_ms:full,scoped_cold_ms:cold.ms,scoped_warm_ms:warm,
      scoped_warm_p50_ms:sorted[4],scoped_warm_p95_ms:sorted[9],packet_utf8_bytes:Buffer.byteLength(JSON.stringify(cold.value)),
      applicable_sources:Object.keys(cold.value.snapshot.sources).length,status:cold.value.status})
  } finally {
    if (!resolve(root).startsWith(resolve(tmpdir())+ (process.platform==='win32'?'\\':'/'))) throw new Error('unexpected temporary root')
    rmSync(root,{recursive:true,force:true})
  }
}
writeFileSync(output,JSON.stringify({schema:'aigx.scale-probe/0.1',runtime:process.version,platform:process.platform,
  description:'Synthetic metadata-only index scale. Only f0.py in each shard exists; no claim of a validated 50k-source-file repository. Context hashes applicable files and runs git; full parse returns a simpler boundary. No model calls. Host load and warm filesystem caches affect timings.',rows},null,2)+'\n')
console.log(JSON.stringify(rows.map(r=>({shards:r.shards,full_ms:r.whole_parse_resolve_ms[0],scoped_ms:r.scoped_cold_ms,warm_p50:r.scoped_warm_p50_ms,bytes:r.packet_utf8_bytes}))))
