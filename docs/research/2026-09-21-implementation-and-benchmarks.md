# AIGX implementation and measured results

The context/evidence foundation and correctness fixes were pushed to `main` as
[`9677015`](https://github.com/Lolner95/AIGX/commit/96770158e6a2415b4efa32948bae1080f3e57173).
[GitHub CI passed](https://github.com/Lolner95/AIGX/actions/runs/35658384288).
The experiments below exercise that implementation. Model generations use requested selectors
`gpt-6-astra`, `gpt-5.6-terra`, and `gpt-5.6-luna`, all with `high` reasoning effort, through authenticated
Codex CLI `0.154.0-alpha.6.2`. The CLI did not provide an immutable resolved provider snapshot.

The evidence supports scoped context retrieval and explicit verification. It does **not** establish
that wrapping identical requirements in AIGX makes a model intrinsically more accurate, or that the
authoring model can substitute for testing. The local suite is deliberately adversarial, but is not
a public SWE-bench or Terminal-Bench evaluation.

## What is implemented

`aigx context` assembles requested file boundaries, expanded referenced rules, source locations,
content fingerprints, relevant decisions and verification evidence. `history` adds contribution
records. Conflicts, gaps, stale evidence, unknown attribution and budget overflow remain visible.
Required constraints are retained even when they exceed the requested budget.

`record` writes immutable records; `verify` executes explicitly supplied argv and records its outcome
against declared input hashes; `import-trace` preserves revision-bound imported contributions without
inventing current anchors. The optional Codex pre/post patch observer records host model names and
actual changed paths while leaving unavailable reasoning effort unknown. The [usage guide](../context-v0.md)
describes configuration and coverage limits.

The repair work also fixes MCP newline framing, nearest/root scope resolution, sibling leakage,
path aliases and physical escapes, partial-staging hazards during rename repair, and missing domain-card
parser output. Normative-document authority and stale roadmap/complexity claims were corrected.
Checked local core copies keep the installed npm CLI self-contained and free of external dependencies.

This is a file-level context and evidence foundation. Compiler-backed symbols, dependency graphs,
automatic test selection, persistent indexes, merge-aware line ownership and signed attribution are
future work. Packets supplement configured bootstrap instructions and do not replace full genome lint.

The repository also uses its own records: the model-evidence design decision and three AIGX-arm
repair contributions are stored under `.aigx/extensions/context-v0/records/`. They include requested
model/effort, file anchors, report links and success/failure summaries. Requested selectors are marked
declared rather than presented as attested provider identities. For example:

```sh
node packages/aigx/bin/aigx.mjs history benchmarks/results/2026-09-21-repair-v0/gpt-6-astra--aigx/tools/aigx-lint/aigx_lint.py --budget-tokens 20000
```

This returns the recorded Astra/High contribution with current hash freshness. Generated submissions
are excluded from ordinary `rg` searches and genome discovery to avoid confusing failed or old sample
code with maintained implementation. Their explicit file paths remain available for audits.

## Validation of the implementation

- 16 Node core tests pass, covering Python/Node/Rust and library behavior where applicable, editor
  scope, MCP exchanges, immutable evidence, freshness, budgets, Git staging, and actual hook payloads.
- 17 Python tests pass: export behavior, independent coding-oracle checks, and calibration of the
  repair grader against the reference implementation.
- All 10 conformance fixtures agree across Python, Node and the built Rust CLI.
- The release preflight passes; an npm tarball resolves context from outside the checkout.
- The reference implementation passes all 22 repair acceptance checks; the original `cdfb693` tools
  pass 7/22. [Calibration evidence](../../benchmarks/results/2026-09-21-maintenance-v0/reference.json),
  [original baseline](../../benchmarks/results/2026-09-21-maintenance-v0/baseline.json).

A [verification receipt](../../.aigx/extensions/context-v0/records/verify-context-v0-windows-20260921.json)
binds the core regression run to declared source/test hashes. It is scoped evidence, not proof of
all possible behavior or a cryptographic attestation.

## Paired coding pilot

Four tasks cover idempotent transfers, snapshot transactions with phantom/ABA conflicts, temporal
routing with individual windows, and exact resource/dependency scheduling. Their frozen oracles
contain 826 deterministic scenarios in total. Each model receives the same contract, skeleton and
semantic constraints in two presentations: expanded prose or an actual generated AIGX packet.
Models return code without tools. There is one generation per model/task/presentation cell.

| Requested model, High | Prose | AIGX packet |
|---|---:|---:|
| GPT-6 Astra | 4/4 tasks; 826/826 scenarios | 4/4 tasks; 826/826 scenarios |
| Terra | 4/4 tasks; 826/826 scenarios | 4/4 tasks; 826/826 scenarios |
| Luna | 4/4 tasks; 826/826 scenarios | 3/3 graded tasks; 664/664 scenarios; 1 ungraded |

All 23 graded first attempts passed (4,794 scenario executions). The remaining Luna scheduler
response was rejected by the evaluator's reflective-attribute guard before grading and before its
source was saved. Its correctness is unknown, not a measured coding failure. The guard now retains
outputs first and accepts ordinary indexing/containment/length protocol methods. Both arms of a
separately labeled Luna scheduler follow-up passed 162/162 scenarios. That follow-up is **not**
substituted into the original first-attempt score.

The first pilot is largely saturated. Hundreds of deterministic scenarios do not create hundreds
of independent model samples. They measure the behavior of one generated program per cell.
[Original summary](../../benchmarks/results/2026-09-21-context-v0/summary.json),
[paired follow-up](../../benchmarks/results/2026-09-21-luna-scheduler-followup/summary.json),
[frozen task definitions](../../benchmarks/context_v0/cases.py).

### Usage and timing

Totals across the four tasks, including the ungraded original Luna AIGX attempt:

| Model | Prose input tokens | AIGX input tokens | Prose output tokens | AIGX output tokens | Prose elapsed sum | AIGX elapsed sum |
|---|---:|---:|---:|---:|---:|---:|
| Astra | 56,663 | 59,159 | 3,892 | 2,878 | 140.4 s | 115.2 s |
| Terra | 53,003 | 55,616 | 4,646 | 3,657 | 108.4 s | 102.3 s |
| Luna | 46,850 | 49,348 | 7,078 | 7,500 | 233.5 s | 187.0 s |

AIGX added roughly 4–5% to total input tokens relative to already-curated equivalent prose.
The source/anchor envelope costs tokens. Those tokens need to earn their place by reducing discovery
work, preventing stale assumptions, or supporting verification. Raw input/output counts are retained;
reasoning counts are reported separately and must not be blindly added to provider output totals.

Elapsed sums include generation and grading and are not wall-clock campaign durations. Concurrency,
cache hits, service load, and stochastic reasoning are confounders. The Luna follow-up reverses the
initial timing direction (30.8 s prose versus 62.9 s AIGX), illustrating why this is insufficient evidence
for a speed claim. Subscription usage is not a dollar-cost estimate.

## Repairs to actual pre-fix source

The second valid comparison supplies the original Python validator and MCP bridge at commit
`cdfb693af9ac1586bab27a54d5eb7c01e6138747`. Each model must produce both repaired files under the
same requirements. The withheld grader checks API compatibility, scope, aliases, physical containment,
MCP framing, notifications, ping, tool listing, resolution and argument errors.

| Requested model, High | Prose context | AIGX context |
|---|---|---|
| Astra | 22/22 checks | 22/22 checks |
| Terra | 22/22 checks | Compilation failure |
| Luna | 22/22 checks | 22/22 checks |

Terra's AIGX response contains `if __name__ == "__main__":n    sys.exit(main())`, which is invalid
Python. This is a real generated-code failure, preserved without correction. The first invalid file
is retained; the initial runner stopped before saving its second returned file. The runner now saves
the whole response and all files before validating, and its original version is archived by hash.
[Failed source](../../benchmarks/results/2026-09-21-repair-v0/gpt-5.6-terra--aigx/tools/aigx-lint/aigx_lint.py),
[repair results](../../benchmarks/results/2026-09-21-repair-v0/summary.json).

Five of six repairs pass every acceptance check. Luna's AIGX repair took 571.2 seconds of generation, compared with 234.0 seconds for its prose repair; no universal latency benefit appears.

One repair per presentation is too little evidence to rank models or attribute a failure causally to
the packet. This test evaluates supplied-source repair synthesis; it cannot measure autonomous
debugging because tools are intentionally unavailable to the model.

### Excluded attempts and calibration correction

Before supplied-source repair, six agentic attempts were launched with workspace-write requested.
The host enforced a read-only tool policy and denied even file reads. All source pairs remained
byte-identical to the original tools. These attempts are infrastructure-invalid and are excluded
from correctness comparisons. Their costs and answers remain in the
[infrastructure classification](../../benchmarks/results/2026-09-21-maintenance-v0/infrastructure-classification.json).
No permission setting was weakened to bypass the denial; supplied-source generation was the fallback.

Calibration on the reference implementation exposed a grader fixture mistake before maintenance
model results were observed: informational resolution applies to an existing file with no index entry;
the fixture had omitted creating that file. The correction is recorded with old/new hashes, and all
archived submissions were regraded uniformly. Original scores remain intact.
[Correction audit](../../benchmarks/results/2026-09-21-maintenance-v0/grader-correction.json),
[corrected excluded scores](../../benchmarks/results/2026-09-21-maintenance-v0/corrected-grades.json).

Two preliminary Luna routing smoke runs and a connectivity probe were excluded from scored
comparisons. The [artifact index](../../benchmarks/results/README.md) distinguishes every experiment.

## Scoped retrieval at metadata scale

The synthetic probe creates 50 entries per shard plus a root entry. Only one source file per shard
is materialized, so these are indexed-metadata counts, not a validated production source corpus.
The selected target and applicable rules stay fixed while unrelated shards grow.

| Shards | Indexed entries | Whole parse/resolve median, 3 runs | Scoped cold packet, 1 run | Scoped warm p50, 10 runs | Packet bytes |
|---|---:|---:|---:|---:|---:|
| 1 | 51 | 52.5 ms | 271.2 ms | 194.6 ms | 2,038 |
| 100 | 5,001 | 2,689.0 ms | 227.5 ms | 195.0 ms | 2,038 |
| 1,000 | 50,001 | 20,003.2 ms | 165.7 ms | 159.3 ms | 2,038 |

Whole-repository parsing returns a simpler boundary; packet construction also hashes inputs and
asks Git for its revision. These are different workloads. The useful result is that unrelated shards
do not increase this packet's payload or require their indexes to be parsed. Small repositories pay
fixed packet-construction overhead. Applicable index size, evidence volume, target count and host
filesystem performance still matter. [Raw timings](../../benchmarks/results/2026-09-21-context-v0/scaling.json),
[probe source](../../benchmarks/context_v0/scale.mjs).

## What these results mean for the next implementation

1. Keep the default context focused on requested paths and referenced constraints. Do not attach
   full contribution history to every coding request; history is already opt-in.
2. Use model/effort identity for traceability. Choose verification depth from change risk and test
   evidence, not a model prestige ranking. Even a valid response schema can contain broken source.
3. Preserve unknown and stale states. A stored successful command is useful only for the inputs it
   actually covered; edits and incomplete capture must remain visible.
4. Evaluate retrieval and maintenance next: repeated, real multi-file tasks with supported tool
   permissions, measured discovery cost, hidden regression tests and blinded review. Add external
   benchmark replication before adopting a production routing policy.
5. Introduce symbol graphs and automatic test selection only when their measured savings justify
   the indexing complexity. This release already provides stable records and fingerprints to attach
   those future capabilities to.

The practical gain is a repository that can supply focused constraints and explain its evidence.
The current data does not justify promising a universal model accuracy or speed improvement.
