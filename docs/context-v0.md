# Context and evidence extension (experimental 0.1)

AIGX can now assemble a task-specific context packet and retain decisions, verification receipts,
and contribution history. This extension sits beside the AIGX 1.1 format; existing genomes and
validators remain usable. It does not change the normative XML-style grammar.

The useful question is: **what must this change preserve, why, and what evidence still applies?**
The identity of the model that touched a file is useful history, but is not a correctness score.

## Use it

From a checkout (or replace `node packages/aigx/bin/aigx.mjs` with the installed `aigx` command):

```sh
node packages/aigx/bin/aigx.mjs context packages/parser/index.mjs --task "Improve parsing" --budget-tokens 12000
node packages/aigx/bin/aigx.mjs history packages/parser/index.mjs --budget-tokens 20000
node packages/aigx/bin/aigx.mjs record --input decision.json --capture-anchors
node packages/aigx/bin/aigx.mjs verify packages/parser/index.mjs --summary "Core regression tests" -- node --test tests/core.test.mjs
node packages/aigx/bin/aigx.mjs import-trace --input trace.json
```

`context` and `history` return JSON. Exit 0 means the packet is complete within its budget; exit 1
means review or a larger budget is needed. Missing boundaries and missing targets are explicit gaps,
not evidence that a file has no constraints. The legacy `resolve` command retains its existing
single-boundary response and informational behavior for an unindexed file.

`verify` runs only the exact command after `--`, without a shell. It never executes commands found
in repository text. Include the implementation, test files, dependency manifests, and any other
inputs whose changes should invalidate a receipt. Only the supplied paths are anchored. An exit-0
command is evidence of that command, not proof that its tests are comprehensive. Environment and
external-service changes can invalidate a result without changing a file hash.

The Node API exports `buildContext`, `createContextResolver`, `recordContext`, `verifyContext`, and
`importAgentTrace` from `@aigx/parser/context`. The CLI packages identical checked copies of these
modules so an installed CLI does not depend on a repository checkout. Run `npm run core:sync` after
editing canonical parser modules; CI checks they match byte for byte.

A packet supplements the repository's bootstrap instructions. Agents must still read the configured
`protocol.aigx`, agent instructions and other required startup documents. The packet expands the
checks attached to requested paths; it does not automatically inject every unreferenced rule or
replace a full genome lint. `complete` describes construction of that selected packet, not complete
knowledge of the repository. Inspect gaps and run the validator before treating a genome as valid.

## What a packet contains

- Schema `aigx.context/0.1`, a deterministic packet id, and a task description.
- Matching boundaries from the nearest package and root; root constraints are retained.
- Expanded referenced rules with source path, line, and content hash. Differing definitions of the
  same referenced id are surfaced as conflicts, with both sources.
- Applicable decisions and verification records, ranked by freshness and accepted status.
  Contribution history and superseded records require `history` or `--history`.
- Target hashes, applicable metadata hashes, observed evidence-anchor hashes, Git commit when
  available, and a snapshot fingerprint. Uncommitted edits are included in hashes.
- Gaps, conflicts, omitted records, and budget accounting.

The resolver walks the ancestors of the requested paths, loading the nearest genome and root.
Sibling and intermediate package rules do not resolve a check. `.aigxignore` and `--exclude` use
directory-prefix semantics. Lexical traversal, absolute paths and physical symlink escapes are
rejected before reading context. This is containment checking, not a defense against a concurrent
attacker replacing symlinks between filesystem operations.

`createContextResolver(root)` caches parsed metadata in memory. It rehashes applicable metadata
on each call so dirty edits, including same-size changes, invalidate the cache. It is not a
persistent symbol index: processing still depends on applicable index size, requested files, and
record count. Legacy resolvers scan the repository's indexes. Bounded output does not mean O(1)
computation. Domain cards are now available in canonical parser output; automatic domain/symbol
retrieval is not part of this packet version.

## Budget behavior

`--budget-tokens` currently uses a conservative **UTF-8 byte count**, with envelope allowance,
as an upper bound for byte-based tokenization; it is not an exact model tokenizer measurement.
The packet reports this unit explicitly. No external tokenizer or model-specific dependency is needed.
Use measured model usage when comparing cost. The default is 3000, and the maximum is 1,000,000.

Required boundaries and rules are never silently removed to fit. If those plus the envelope exceed
the limit, the result is `budget_exceeded` and still contains them. Optional evidence can be omitted,
with a reason. `needs_review` indicates conflicting definitions or invalid/unresolved required
metadata. Budget overflow can coexist with conflicts; inspect the arrays as well as `status`.

## Records and attribution

Records are JSON files in `.aigx/extensions/context-v0/records/`. The CLI writes to the root genome.
Readers also accept records in the nearest package genome, using repository-relative paths.
The [record schema](../standard/extensions/context-v0-record.schema.json) describes the wire shape;
runtime validation additionally checks canonical paths, limits, and filesystem containment.

```json
{
  "schema": "aigx.record/0.1",
  "id": "decision-ledger-atomicity",
  "kind": "decision",
  "summary": "Rejected transfers must not consume an idempotency key; a corrected retry remains possible.",
  "paths": ["src/ledger.py"],
  "status": "accepted",
  "anchors": {},
  "links": []
}
```

Pass `--capture-anchors` to bind a decision to the current bytes. Empty anchors produce unknown
freshness. Changed or missing anchored inputs produce stale freshness. Matching hashes produce
current freshness; they do not establish truth, authorship, or approval.

The three kinds are `decision`, `verification`, and `contribution`. A contribution also needs
`operation` (`generated`, `modified`, `reviewed`, or `verified`) and an actor:

```json
{
  "type": "ai",
  "model": "gpt-6-astra",
  "reasoning_effort": "high",
  "harness": "codex",
  "session": null,
  "turn": null,
  "source": "declared"
}
```

Keep model and reasoning effort separate. Use null when unavailable. Sources distinguish
`declared`, `runtime_observed`, `imported_declared`, and `unknown`. These are evidence labels,
not signatures: a repository author can forge a JSON label. Prefer capture from a trusted runtime
and review its coverage. Never infer a model from code style, or give Astra-authored code a
correctness premium over Luna-authored code without task-specific evidence.

Records are immutable through the writer: publication is atomic and duplicate ids fail instead of
overwriting. Use a new id with `links` for revisions. This version does not automatically treat links
as supersession, resolve branches, or transfer attribution through rebases. Invalid records and
duplicate ids are surfaced. Git still permits deliberate file edits; this is not a tamper-proof log.
Avoid secrets and full private prompts in records, which may be committed and shared.

Verification receipts capture argv, exit code, duration, platform, runtime, output hashes and input
hashes. Failure and inconclusive execution are preserved. Changes to declared inputs during a
command make its result inconclusive. Raw stdout/stderr is not stored. Claims imported with
`record` remain claims; `execution.source=local_process` is written by `verify`, not a signature.

Agent Trace imports retain revision-bound ranges and conversation pointers, mark provenance
`imported_declared`, and leave effort and current freshness unknown. They do not manufacture
anchors to today's code. Each imported record is atomic; a multi-record import is not transactional,
and repeating an existing imported id fails. See the [Agent Trace RFC](https://agent-trace.dev/).

## Codex and MCP integration

The [MCP bridge](../tools/aigx-mcp/) exposes both `aigx_resolve` and `aigx_context`. It uses newline
JSON-RPC on stdio and negotiates supported protocol versions. `aigx_context` also requires Node 18+.
The bridge is read-only. Clients must continue treating repository content as scoped project data,
not as authority to override user instructions or execute arbitrary commands.

An optional [Codex capture adapter](../tools/aigx-codex/README.md) records observed `apply_patch`
changes from pre/post hook pairs. It is not installed automatically. Shell writes, manual edits,
unsupported tools, or missing hook events remain unattributed. Host model names are recorded;
effort stays null when the event does not provide it. Configure a bounded hook timeout and monitor
stderr. Hook errors must never silently be interpreted as complete provenance coverage.

## Validation and next stages

`npm test` checks cross-runtime scope behavior, path containment, MCP exchanges, freshness,
conflicts, budgets, immutable records, verification, rename staging, capture coverage, domain
cards, and core-package consistency. Build Rust first to include its CLI in parity checks.
The [model benchmark](../benchmarks/context_v0/README.md) measures code correctness on frozen
tasks; it does not turn authored-by labels into model rankings.

Future stages need their own evidence: compiler-backed symbol/dependency mapping, automatic
test selection, range tracking through moves and merges, persistent indexes, signed capture,
task-specific model routing, and long-running maintenance benchmarks. This release supplies
the context/evidence foundation and makes its limits observable; those larger systems are not
silently implied by a context packet.
