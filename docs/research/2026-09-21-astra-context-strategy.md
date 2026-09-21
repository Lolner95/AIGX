# AIGX: context, provenance, and evidence for better coding agents

Research date: 2026-09-21. Repository: `Lolner95/AIGX`, branch `main`, inspected at `cdfb693af9ac1586bab27a54d5eb7c01e6138747`.

This is a research and design proposal, not an implemented extension or a change to AIGX 1.1. Baseline observations, external findings, and proposed behavior are distinguished below. No model-performance experiment was run. Local probe output is saved in [baseline evidence](2026-09-21-baseline-evidence.json).

## 1. Recommendation

Evolve AIGX into a system that gives a coding agent the smallest useful set of project constraints, decisions, dependencies, and verification evidence for its current task. Preserve its sparse, per-file core. Add optional records for history and evidence, and a resolver that selects the relevant records at the current code revision.

The useful unit is a **change with its context and evidence**. A label such as “Astra High built this file” is only one part of that record. A maintainer needs to know what was changed, why, which assumptions mattered, what was tested, and what has changed since.

The intended product experience is:

> “Before changing this booking function, show me its contract, the decision behind atomic reservation, the relevant callers, the regression test, and the unresolved risks. Tell me which agents contributed if that helps me investigate the change.”

The central hypothesis is that this reduces rediscovery and incorrect assumptions. It must be tested against a lean AGENTS.md baseline and today's AIGX. More recorded information does not imply that more information should be inserted into every prompt.

## 2. What is already valuable

AIGX separates guidance from source code, addresses boundaries by file, uses stable rule references, includes a validator, and offers several integration paths. Those are useful foundations for a portable context layer. The existing `role`, `forbid`, `gotcha`, and `check` fields are a compact way to describe constraints that are hard to infer from a file alone.

The repository also already recognizes the distinction between normative guidance and derived code structure. Its [JIT hydration document](../jit-hydration.md) recommends combining AIGX with graph tools without copying a graph dump into the genome. Extend that approach.

Keep the existing core easy to adopt: a small repository should still be able to use AIGX without a database, external service, model call, or IDE extension.

## 3. Baseline audit: what the downloaded code actually guarantees

### Local validation

| Check | Observed result |
|---|---|
| Python root lint | Pass: 1 genome, 24 rule IDs, 20 file entries; warning for 55% forbid density |
| Existing conformance suite | Pass: 8 fixtures across Python, Node, and Rust |
| Export unit tests | Pass: 10 tests |
| Rust `cargo check --locked` | Pass |
| Rust executable build | Pass after adding the installed MSVC library directory to the command's temporary `LIB` environment |
| Rust runtime conformance | Included in the passing three-validator run |

These results establish a working baseline for the covered cases. They do not establish semantic correctness of project guidance or interoperability with a real MCP client.

The first Rust build failed because the linker could not locate `msvcrt.lib`. Prepending the existing `MSVC/14.50.35717/lib/onecore/x64` directory to `LIB` for that command allowed compilation. No persistent machine configuration was changed. The separate scope probes below exercised Python and Node only.

### Findings to address before adding large new features

| Priority | Finding and evidence | Consequence / proposed action |
|---|---|---|
| P0 | `tools/aigx-mcp/aigx_mcp.py:24` reads headers and `:42` writes `Content-Length` framing. A newline-delimited initialize request followed by EOF produced no response. | The server is incompatible with the specified stdio transport. Add real client handshake tests and correct framing. Even its advertised 2024-11-05 MCP version requires newline-delimited JSON-RPC. [MCP transport specification](https://modelcontextprotocol.io/specification/2024-11-05/basic/transports) |
| P0 | Python `gather` builds a union of all rule IDs; `cmd_validate` checks against that union. Node does the same. A package-A check referencing a rule defined only in sibling package B passed both validators. | Implement the applicable scope from spec §5.2 and V2: root plus nearest package genome, excluding unrelated siblings. |
| P0 | With a root entry and a nearer package entry for the same target, both tested CLIs returned the root entry. They iterate through sorted genomes and return the first match. | Resolve scope before searching. Define how root guidance and nearer boundaries combine, and surface conflicts instead of allowing directory order to decide. The spec needs explicit duplicate-boundary composition semantics. |
| P0 | Python `cmd_resolve` normalizes with `lstrip("./")`. Resolving `../SPEC.md` returned the root `SPEC.md` boundary with `found: true`. | Reject invalid paths before normalization. This probe demonstrates wrong-target aliasing, not an external file-content disclosure. Add traversal, absolute path, UNC, drive, and symlink tests. |
| P1 | Root lint passes despite `.aigx/architecture.aigx:2` calling `SPEC.md` the authority and `:10` naming `standard/AIGX-1.1.md` as the normative authority. | Structural validity does not catch contradictory meaning. Add explicit supersession and authority metadata; review contradictory guidance. |
| P1 | `docs/roadmap.md:37` says the VS Code extension has not started, while an implementation and release entry exist. | Link status claims to evidence and invalidate them when implementation changes. |
| P1 | Python resolve calls `gather`, which discovers genomes and parses their contents, then scans entries. Node is similar; parser `resolveFile` also loops over genomes and files. | Returned context is bounded by an entry, but computation is not O(1). Replace blanket complexity claims with measured cold/warm behavior and add an incremental index. |
| P1 | `packages/parser/index.mjs:128` always returns `domainCards: []`. | The schema describes more information than this parser extracts. Add populated domain-card fixtures before relying on those fields. |
| P1 | Resolve returns check IDs and the original block, without a complete expansion of applicable rule text or verification evidence. | A consumer still needs follow-up reads. Add a batched, structured context response with deduplicated rules and source locations. |
| P1 | No attribution, reasoning-effort, evidence-run, or semantic-freshness fields exist in the canonical 1.1 schema. | Design optional extension records; do not silently put new fields into the closed 1.1 JSON objects. |

The MCP diagnosis is grounded in the implementation and the protocol, not a claim that every editor configuration has been tested. The monorepo findings were reproduced with temporary fixtures and both available executable validators. Other observations above are source inspection.

The sync hook also deserves targeted tests for partially staged files: it reads a working-tree `files.aigx`, rewrites it, and stages the entire file. That can include unrelated unstaged edits. This is a code-inspection risk, not a reproduced failure in this audit. Inspect rename parsing, deletions, cross-package moves, ignored genomes, and non-ASCII paths at the same time.

### Existing model history

The recent inspected commits include a trailer declaring `Co-Authored-By: Claude Opus 4.8`. Preserve that string as **declared commit metadata**. It does not independently verify the executing model, reasoning effort, or ownership of every surviving line. No local `refs/notes/*` references were present after the normal clone; normal clone behavior does not prove that no remote notes exist.

For historical code, import whatever evidence exists and leave missing details unknown. Do not infer a model from coding style, a commit date, or the current task's model.

## 4. What the research supports—and does not

### Context needs to earn its cost

OpenAI's September 11 Astra guidance recommends narrower skill triggers, progressive disclosure, and revisiting instructions accumulated for earlier models. It specifically warns against mandatory stacks of documents before every edit. This supports making AIGX task-selective and pruning redundant rules; it does not establish a numeric speedup for AIGX. [Rethinking skills and prompts for GPT-6 Astra](https://developers.openai.com/blog/rethinking-skills-and-prompts-for-gpt-6-astra)

The evidence from independent studies is mixed:

| Primary source | Finding relevant to AIGX | Limit of the inference |
|---|---|---|
| [Gloaguen et al., Evaluating AGENTS.md, February 2026](https://arxiv.org/html/2602.11988v1) | Generated context files reduced resolution rates in most tested settings and increased costs; developer-written context performed better, sometimes improving success while still adding cost. | This studies particular agents, tasks, and context-generation approaches. It does not show that every context file is harmful or evaluate this proposed resolver. |
| [Lulla et al., On the Impact of AGENTS.md, January 2026](https://arxiv.org/html/2601.20404v1) | In 124 PRs across 10 repositories, context was associated with lower median runtime and output-token use. | Efficiency and observed completion behavior are not a universal proof of patch correctness or an Astra result. |
| [Khatri, Two-Agent Ablation Study, July 2026](https://arxiv.org/abs/2607.27250) | Reports no measurable correctness improvement from context strategy across its 288 evaluated runs and emphasizes implementation failures. | Small repository/task sample and bounded sensitivity; no measurable effect is not proof of zero effect. |
| [Agent Retrieval Bench, July 2026](https://arxiv.org/abs/2607.24882) | Evaluates workflow-specific retrieval, including code-to-test and edit-to-impact, with frozen repository states and no-answer cases. | Retrieval quality is a component metric, not equivalent to better end-to-end software changes. |

These are research reports with different methods, not a pooled meta-analysis. The appropriate conclusion is to evaluate context by task and model, measure its overhead, and include a no-extra-context control.

The older [Lost in the Middle study](https://arxiv.org/abs/2307.03172) shows position sensitivity in the models and tasks it studied. It is a reason to test retrieval and context budgets; it is not evidence that larger windows inherently worsen Astra or that AIGX's syntax is optimal for it.

### AIGX's benchmark is useful but insufficient for this decision

The checked-in [BENCHMARK.md](../../BENCHMARK.md) reports a controlled study on one TypeScript application, with Haiku 4.5 and Sonnet 4.6 agentic runs and an earlier Gemini setting. It acknowledges close results and a statistical tie among leading formats. It contains no Astra/Luna evaluation.

I did not find the claimed executable agent benchmark harness or raw per-run datasets in this checkout. The conformance suite tests validators, not model performance. The benchmark's reproducibility section invites contact rather than providing a complete runnable experiment here.

Before making new comparative claims, publish the task generator, frozen starting revisions, prompts, model identifiers, settings, traces or redacted artifacts, scoring code, and per-run results. “n=60” alone does not establish statistical power. Repeatedly searching challenger variants also calls for held-out confirmation. Failure to reject a difference is not proof of equivalence. The repository's reported architecture-violation metric should be shown separately from its composite score; AIGX does not lead every metric in every reported setting.

### Integrate with adjacent systems

| System | Existing responsibility | AIGX's distinct contribution |
|---|---|---|
| [Agent Trace](https://agent-trace.dev/) | RFC 0.1.0 records revision-bound code attribution, contributor type, model identity, ranges, and related resources. | Link contribution records to current constraints, decisions, and verification. Pin the adapter version; this is an evolving RFC. |
| [Git AI](https://github.com/git-ai-project/git-ai/blob/main/specs/git_ai_standard_v3.0.0.md) | Defines authorship logs in `refs/notes/ai`, with line attribution and model/session metadata, including history-rewrite behavior. | Import attribution instead of implementing another complete AI-blame engine. Test synchronization and compatibility before adoption. |
| [SCIP](https://sourcegraph.com/docs/code-navigation/writing-an-indexer) | Represents documents, symbols, and occurrences for precise code navigation. | Use its structure as derived evidence for impact and retrieval, keeping authored intent separate. |
| [Aider repository maps](https://aider.chat/docs/repomap.html) | Select relevant structural context under a token budget using a dependency graph. | Add applicable project rules, rationale, freshness, and verification to selected code context. |

AIGX should specialize in reliable context selection and maintenance. Generic line attribution, generic search, and full language semantics already have substantial implementation costs and existing projects.

## 5. Proposed architecture

```mermaid
flowchart TD
    T[Task and candidate edit targets] --> R[Context resolver]
    A[Authored AIGX rules and decisions] --> R
    G[Derived symbols and dependency edges] --> R
    P[Recorded contributions and model settings] --> R
    E[Verification evidence tied to revisions] --> R
    R --> C[Small context packet with sources and gaps]
    C --> M[Coding agent]
    M --> D[Code change]
    D --> V[Targeted verification]
    V --> E
    D --> I[Invalidate affected facts]
    I --> G
    D --> Q[Candidate knowledge update]
    Q --> A
```

The last arrow represents a review/promotion step, not automatic conversion of every model-generated summary into binding policy.

Maintain four categories with different lifecycles:

1. **Authored policy and intent:** requirements, invariants, decisions, ownership, compatibility constraints. Committed, reviewed, relatively sparse.
2. **Derived facts:** imports, references, signatures, symbol locations, test associations. Generated, revision-bound, replaceable.
3. **Observed events and evidence:** who or what changed code, tool executions, test outcomes, runtime versions. Append-only records with clear sources.
4. **Working hypotheses:** candidate explanations, suspected dependencies, possible documentation fixes. Non-authoritative until supported and accepted.

A current implementation can violate intended policy. Therefore “the code wins” is not a sufficient conflict rule. A resolver must distinguish what the code currently does from what it is required to do, then surface the disagreement.

### Storage proposal

Retain `.aigx/*.aigx` for existing rules and boundaries. Store experimental extension records under a separately versioned subtree such as `.aigx/extensions/context-v0/`; do not imply that old readers interpret them. Keep raw transcripts and rebuildable indexes outside the committed policy corpus, using a per-worktree local cache. A mature implementation may use SQLite, but a first prototype can use stdlib JSON files and in-memory maps.

Authoritative committed records should remain readable in ordinary Git review. An optional shared service can synchronize approved records and evidence pointers later. Local operation, offline retrieval, and export should remain possible.

Use atomic writes, content hashes, independent record IDs, and schema versions. Avoid one global JSONL file that every agent edits simultaneously. Separate event files or a transactional event store make concurrent writes easier to manage.

## 6. Capturing which model built each part

### Record contributions rather than assigning one model to a file

A file can contain code generated by Luna, redesigned by Astra, modified by a human, and formatted by a tool. Record each contribution with its role: generated, modified, reviewed, or verified. Reviewing code does not transfer authorship; executing tests does not make the test runner the author.

Capture these fields where available:

| Field group | Suggested values |
|---|---|
| Identity | provider, requested model, reported model, snapshot/version when exposed |
| Configuration | requested reasoning effort, reported effective effort when available, source of each setting |
| Execution | harness name/version, session, turn, invocation, parent invocation |
| Code state | repository identity, base commit, resulting commit or working-tree fingerprint, before/after blob hashes |
| Scope | change ID, file path, optional symbol ID, revision-bound ranges |
| Purpose | concise task/intent summary and linked accepted decision |
| Outcome | verification IDs, review records, known limitations |
| Evidence quality | runtime-observed, user-declared, imported-declared, inferred, or unknown |

“GPT-6 Astra High” should be represented as a model identifier and a separate effort value, not a new model name. The official model documentation distinguishes `gpt-6-astra` from `reasoning.effort`. [GPT-6 Astra model documentation](https://developers.openai.com/api/docs/models/gpt-6-astra)

A record might contain this **illustrative proposal**, not attribution for an existing file:

```json
{
  "schema": "aigx.contribution/0.1-draft",
  "id": "example-change-017",
  "operation": "modified",
  "actor": {
    "type": "ai",
    "provider": "openai",
    "requested_model": "gpt-6-astra",
    "reported_model": null,
    "requested_reasoning_effort": "high",
    "reported_reasoning_effort": null,
    "identity_source": "harness-request",
    "harness": "codex",
    "harness_version": null
  },
  "target": {
    "path": "src/booking/reserve.ts",
    "symbol": "reserveSlot",
    "base_commit": null,
    "before_blob": null,
    "after_blob": null
  },
  "intent": "Prevent two simultaneous reservations from succeeding",
  "decision_ids": ["example-decision-atomic-reservation"],
  "verification_ids": [],
  "attribution_status": "declared",
  "known_gaps": ["No runtime attestation or verification attached"]
}
```

Production records need real anchors, and an accepted contribution cannot claim exact attribution while those anchors are missing. Null is useful: it preserves the distinction between unknown and absent.

### Capture at the harness boundary

For a custom runtime, capture actual requests and supported response metadata directly. For Codex integration, current documented hooks expose the active model slug, and pre/post-tool hooks cover many local edits. The docs also warn that transcript format is unstable and hook coverage is incomplete. Build a version-tested adapter; hooks alone cannot guarantee observation of every edit. [Codex hooks](https://learn.chatgpt.com/docs/hooks)

For an application built on the Codex App Server, model discovery and per-turn model/effort configuration provide another integration point. A configured effort records what was requested, not independent proof of an internal execution detail. [Codex App Server](https://learn.chatgpt.com/docs/app-server)

If settings change during a task, record distinct invocations or spans. Capture identity before the edit; do not apply the final selected model retroactively to the entire session. Parent and child agents need distinct contributor identities even when they share a session identifier.

For old repositories, progressively import commit trailers, supported trace formats, and any available runtime exports. Record exactly where each assertion came from. Missing data remains unknown. Do not claim that a normal `git blame` result reveals an AI model.

### Preserve attribution across edits

Use a commit plus file/range as an initial anchor. Add blob hashes to detect mismatch and optional symbol identifiers for navigation. Paths, line numbers, and symbol names all change, so none is a universal permanent identity. A content hash detects equality; it does not prove authorship or semantic equivalence.

Handle rename, partial rewrite, split, merge, squash, rebase, cherry-pick, revert, code generation, and human edits explicitly. Prefer an established attribution adapter for line remapping. Record uncertainty when mapping is ambiguous instead of inventing precise percentages.

Attribution is diagnostic information. It should not determine whether code is trusted. Prioritize verification using behavioral risk, missing evidence, changed dependencies, and incident history—not a model prestige score.

## 7. The context that will help maintenance most

### Decisions and rejected approaches

For a significant choice, store the problem, selected option, decisive constraint, alternatives rejected, tradeoffs, conditions for reconsideration, and linked tests/code. This is an engineering rationale, not a transcript of private model reasoning.

Example: “We reserve a slot atomically because read-then-write races under concurrent requests. A process-local mutex is insufficient with multiple workers. Reconsider only if the storage layer changes.” That tells a future model why a superficially simpler rewrite could reintroduce the defect.

Negative results are useful when scoped: “This approach failed under these conditions” is maintainable; “never use this technique” is usually overbroad. Give negative knowledge an expiry/review trigger and keep unsuccessful experiments from becoming permanent prohibitions.

### Contracts and verification

Link an important invariant to both its rationale and evidence. A booking invariant might reference a concurrency test, a database constraint, and a compatibility requirement. A test run record should include:

- code/tree fingerprint and relevant dependency/configuration fingerprints;
- test identity or reviewed command reference;
- start time, environment/runtime versions, outcome, and report digest;
- verification scope and any skipped cases.

Distinguish `passed`, `failed`, `not_run`, and `inconclusive`. Also distinguish “no relevant source changed” from “the invariant was freshly tested.” Tests are scoped evidence, not a proof of complete correctness.

Keep commands in reviewed tool/CI configuration and refer to them by ID from context. Retrieving an untrusted record must not execute its text as a shell command.

### Product context

Code structure cannot reveal the whole product contract. Preserve the user problem, acceptance criteria, terminology, permission boundaries, target platforms, performance constraints, compatibility promises, and deliberate non-goals. Attach these to features or requirements, then to the code and tests that implement them.

For new software, begin with those decisions before generating a detailed per-file index. For existing software, derive basic structure automatically and ask humans or agents to supply the missing rationale only where it matters.

## 8. Keeping knowledge current

Maintain separate dimensions for **authority**, **freshness**, and **verification**. A recent AI summary can be unreviewed; an older accepted decision can remain valid; a fresh passing unit test may cover only one part of a requirement. One numeric confidence score hides these differences.

Suggested record lifecycle:

`proposed -> accepted -> needs-review -> accepted or superseded -> archived`

Keep a stable logical ID but add revision IDs or content digests. Do not overwrite a rule's historical meaning without preserving the version used by past runs. A changed rule can retain identity, while a replaced rule links to its successor.

Track the source anchors on which a claim depends. When a referenced file, API signature, requirement, configuration, or dependency changes, invalidate only the affected claims. A changed hash means “needs reconsideration,” not “false.” Revalidate by deterministic extraction, a relevant test, or review as appropriate. If no suitable anchor exists, mark freshness as unknown and use scheduled/manual review rather than pretending a timestamp proves validity.

For a change from commit A to B:

1. Identify changed files and symbols.
2. Find context records and tests whose declared dependencies intersect those changes.
3. Retain unaffected evidence with its original scope; mark affected evidence stale.
4. Recompute derived structure and generate a small documentation update candidate.
5. Validate references and compare the candidate against code, policy, and tests.
6. Accept supported updates; surface unresolved policy/implementation contradictions.

Do not silently weaken an invariant because newly generated code violates it. An agent that changes both the implementation and its stated requirements can otherwise conceal its own regression.

## 9. Delivering context without slowing Astra down

### Proposed read interface

Start with one batched primitive:

```text
aigx context <path...> --task "..." --budget-tokens 3000 --json
```

This command is proposed, not currently available. A corresponding MCP tool could accept target paths, task text, optional symbols, and a budget. Its response should include:

- packet ID, repository/worktree fingerprint, and resolver version;
- relevant root/package boundaries and expanded rule text;
- selected decisions, contracts, structural neighbors, and evidence summaries;
- source references, freshness and authority labels for every item;
- unresolved conflicts, missing information, omitted optional items, and budget usage.

Additional operations can expose `explain`, `impact`, `history`, and `verify-status`. Keep read operations separate from knowledge writes and test execution. An audit query can expand full provenance; routine implementation packets should include it only when useful.

### Selection algorithm

1. Validate target paths and resolve physical containment in the authorized repository.
2. Select root plus nearest applicable package scope, respecting explicit ignore/scope configuration.
3. Load applicable constraints and critical conflicts first.
4. Rank optional decisions and facts using target overlap, task relevance, dependency distance, authority, and freshness.
5. Add only useful caller/callee/test neighbors, with evidence references.
6. Deduplicate shared rules across all targets and return a deterministic packet.
7. Report what was omitted and offer expansion handles.

Do not silently omit a mandatory constraint to meet a budget. If required content does not fit, return a visible incomplete-packet state and split the target set or request a larger budget. An initial 1,000–4,000 token range is a tuning hypothesis, not an established optimum.

Support file, symbol, feature, and change scopes. Start at file granularity where AIGX is already strong; introduce symbol-level precision only for code where it saves meaningful work. Reflection, dependency injection, plugins, and generated code make static impact incomplete. Label those gaps.

### Indexing and latency

Build a path-to-boundary map and rule-ID map once, then update changed entries. Cache by repository identity, worktree, code fingerprints, AIGX fingerprints, query, and resolver version. Commit SHA alone is insufficient for uncommitted edits. Watchers can improve responsiveness, but verify fingerprints at use time so a missed event does not silently serve stale facts.

A context packet built on one tree should carry that identity through the edit and verification loop. If concurrent work changes its relevant inputs, refresh affected context before relying on it.

For custom API clients, use stable serialization and keep reusable instructions ahead of changing task content. Cache reuse depends on matching prefixes and eligible cache boundaries; fewer tokens and better cache use are distinct optimizations. AIGX cannot promise to control the desktop app's internal prompt caching. [OpenAI prompt caching](https://developers.openai.com/api/docs/guides/prompt-caching)

### Integration choices

| Integration | Initial value | Practical limit |
|---|---|---|
| Short AGENTS.md pointer and CLI | Lowest adoption cost; works without a daemon | Agent still has to retrieve context when needed |
| MCP context tool | Structured, batched retrieval | Registering a tool does not make clients call it automatically |
| Supported host hooks | Observe known edit targets, attach context, record changes | Host/version dependent; some edits bypass tool hooks |
| IDE support | Inspect boundaries, provenance, and stale records visually | Editor UI alone does not guarantee prompt injection |
| Custom harness/App Server client | Direct capture of requests, events, snapshots | More integration and maintenance work |

Prototype an explicit CLI/MCP path first. Add Codex-specific adapters outside the portable core and capability-test them. Record whether context was requested, returned, and acknowledged separately; tool delivery does not prove the model used it correctly.

Timing matters: by the time a pre-tool hook sees a pending patch, the model has already proposed that patch. Adding context there does not guarantee that the pending edit will be reconsidered. Prefer retrieval during target discovery or file reading. If a later hook detects a material policy conflict, the host needs an explicit defer/replan mechanism within its authorized workflow. Do not describe pre-tool injection alone as prevention of an already-generated incorrect patch.

## 10. Safety and privacy as data-model requirements

The repository already treats genomes as untrusted input in its security considerations. Carry that principle into the extensions. Repository content cannot promote itself above user or host policy by calling itself “authoritative.” Raw comments, imported conversations, and model proposals remain quoted data unless accepted as project guidance within the applicable authority boundary.

Do not put secrets, entire conversations, personal data, or hidden reasoning into committed context by default. Store concise engineering rationales and optional access-controlled references. Apply redaction before persistence/export; support retention and deletion for external records. A signed event proves something about its signer and integrity, not that its engineering claim is correct.

Threat cases to test include a malicious record requesting credential access, a stale record directing a forbidden import, sibling-package policy contamination, escaped paths and symlinks, forged test results, and a generated “fix” that deletes the failing requirement. These are directly relevant because this system's output guides an agent with code-editing privileges.

## 11. How to establish actual value

The evaluation should ask whether an agent produces a correct, maintainable change faster, not whether the metadata looks comprehensive. Follow an explicit objective, representative dataset, defined metrics, and repeated comparison; this is consistent with [OpenAI's evaluation guidance](https://developers.openai.com/api/docs/guides/evaluation-best-practices).

### Experimental arms

Compare at minimum:

1. Repository with its ordinary documentation and no extra context layer.
2. Lean, human-reviewed AGENTS.md.
3. Current AIGX with ordinary resolution.
4. Corrected, batched AIGX context resolution.
5. The same resolver with decisions and fresh verification evidence.
6. The same information plus model provenance visible to the agent.

Arm 6 isolates whether seeing model labels helps or introduces anchoring. Preserve equivalent essential knowledge when comparing presentation formats. Separately test information additions, retrieval strategy, and host integration; do not mix them into one unexplained gain.

### Tasks and models

Use real maintenance tasks from several repositories and languages, including unfamiliar-code bug fixes, cross-module features, API migrations, concurrency defects, permission checks, renamed symbols, stale documentation, and interrupted-task handoffs. Include simple edits to expose context overhead.

Evaluate Astra at a fixed recorded effort, then compare supported alternatives such as Luna on matched tasks. Discover valid model/effort combinations at runtime rather than hard-coding one cross-provider enumeration. Freeze repository baselines and capture harness versions, tool availability, token limits, prompts, and timestamps.

A pilot of 30–50 tasks across at least three repositories, with repeated runs on a subset, can estimate variance and find instrument bugs. It is not enough to promise small effects. Size the confirmatory study from pilot variance and a predeclared minimum useful effect. Split development and held-out tasks by repository/task family where possible; avoid leaking future patches or test answers into retrieved context.

### Measurements

| Dimension | Measure |
|---|---|
| Correctness | Hidden acceptance and regression test success; failures by class |
| Boundary compliance | Forbidden dependencies, permission invariants, contract violations |
| Efficiency | End-to-end wall time, p50/p95, input/output/cached tokens, cost per accepted solution |
| Retrieval | Relevant-record precision/recall, stale-record rate, correct abstention, repeated reads |
| Maintenance | Human review time, follow-up patch size, delayed regression/rework |
| Context operations | Cold/warm resolve latency, indexing cost, storage growth, invalidation accuracy |
| Attribution | Coverage, unknown rate, and accuracy on instrumented mixed-author histories |
| Adoption burden | Setup time, manual metadata edits, context-update churn, false alarms |

Report unsuccessful runs and infrastructure failures separately; do not drop inconvenient observations. Pair comparisons on the same tasks, report uncertainty, and account for repository/task clustering. Repeated runs of one task are not independent repositories. Use blinded human review where practical and do not score maintainability only through another model's opinion.

Candidate launch targets might be unchanged or improved correctness plus a material reduction in time/cost per accepted task, no sibling-scope leakage in deterministic tests, and negligible manual upkeep on routine changes. Numeric latency or percentage targets should be set after baseline measurement. No performance improvement is claimed in this report.

## 12. Delivery sequence and acceptance gates

### Phase A: establish trustworthy primitives

Fix MCP framing, path handling, applicable-genome resolution, and rule-scope validation. Resolve the two conflicting specification-authority statements and stale roadmap status. Add fixtures for the reproduced cases and run them across Python, Node, Rust, the library, and editor implementations as applicable. Share golden input/output fixtures even if the zero-dependency implementations remain separate.

Acceptance: valid client handshake; invalid paths rejected; sibling rules cannot satisfy local checks; root plus nearest scope resolves deterministically; old valid 1.1 fixtures remain valid.

### Phase B: ship a useful context packet

Add batch lookup, expanded rules, source locations, deterministic output, explicit missing/ambiguous states, and a content-aware cache. Benchmark many-file and many-package repositories with cold and warm runs. Start with CLI and MCP, with a short Codex integration document.

Acceptance: the packet contains applicable guidance with fewer redundant reads; cache invalidation respects dirty worktrees; budget truncation cannot silently remove mandatory rules; a task can complete without a graph service.

### Phase C: add contribution capture

Implement one versioned runtime adapter and an import adapter for an existing attribution format. Capture model and effort separately, before/after code anchors, and unknown states. Expose history queries. Retain commit trailers as declared historical evidence.

Acceptance: a scripted sequence involving Luna, Astra, human edits, rename, rebase, and squash produces explainable attribution without assigning unknown lines to a model. Real model calls are not needed to test the bookkeeping; recorded adapter events suffice.

### Phase D: link decisions and evidence

Introduce optional decision and verification records, dependency-based invalidation, and reviewed knowledge updates. Demonstrate the feature on a real bug that otherwise tends to recur. Add a compact task-handoff packet with current goal, changed artifacts, pending work, and verification state.

Acceptance: an agent can recover the rationale and correct validation path; a changed dependency invalidates relevant evidence; an unreviewed model summary cannot silently become binding policy.

### Phase E: confirm outcomes and standardize

Run the comparative evaluation, remove extensions that add cost without benefit, publish reproducible results, and only then standardize the successful record shapes. Treat the versioned experimental extension as a proposal until readers and validators support it. Breaking core changes require coordinated schema/spec/grammar/conformance updates.

The first compelling demo should be a maintenance task completed with a correct boundary, a useful decision, and fresh evidence. A provenance dashboard alone will demonstrate traceability but not the main productivity hypothesis.

## 13. Design choices to defer or reject

- A mandatory author/model label on every source file: inaccurate for mixed contributions and noisy to maintain.
- Automatically generated prose for every function: duplicates discoverable code and creates substantial freshness work.
- A “trust score” based on model brand or reasoning effort: confuses provenance with correctness.
- A full conversation archive in Git: high noise, privacy cost, and poor default retrieval.
- Requiring a vector database or graph server to use basic AIGX: unnecessary adoption burden.
- Always loading all root/package history: defeats selective context.
- Automatically updating every rule to match current generated code: can erase intended requirements.
- Assuming XML-style syntax itself improves Astra: currently untested.
- Promising complete deterministic impact analysis for dynamic code: static tools have coverage limits.

## 14. Concrete next implementation brief

Implement Phase A and a narrow Phase B vertical slice first. The slice should accept multiple paths, select root plus nearest scope, expand referenced rules, identify their sources, and return a revision-bound JSON packet. Preserve existing 1.1 inputs and the existing resolve interface. Use an explicit experimental command or output version for the new packet.

The first extension after that should record contributions with model/effort identity and honest unknowns, then attach one decision and one verification record. This is enough to test the user's central idea without committing to a large new standard prematurely.

The desired question AIGX should answer is: **“What does this agent need to know to make this change correctly, and what evidence shows that knowledge still applies?”**

## Appendix: reproducing the baseline findings

Run the existing checks from the repository root:

```text
python tools/aigx-lint/aigx_lint.py --root . --format json
python tests/conformance/run.py
python -m unittest discover -s tests -p test_aigx_export.py -v
cargo check --manifest-path crates/aigx/Cargo.toml --locked
```

For wrong-target normalization:

```text
python tools/aigx-lint/aigx_lint.py --root . --resolve ../SPEC.md --format json
```

Expected safe behavior: reject the parent-relative input. Observed: resolves the root `SPEC.md` entry.

For MCP, send one newline-delimited initialize request with protocol `2024-11-05` to the bridge's stdin, then close stdin. Observed exit code 0 with no response. The inspected implementation expects header framing instead of the specified line-delimited JSON.

For scope, create root, `packages/a/.aigx`, and `packages/b/.aigx` genomes. Each contains protocol, architecture rules, and a file entry whose repo-relative source path exists. Give package A an `<check>B-only</check>` reference and define `B-only` only in package B. Python and Node lint both report success; applicable-scope validation should fail. Then give root and package A different roles for `packages/a/src/a.ts`; both resolvers return the root role, omitting the nearer entry.

Temporary fixture paths in the JSON evidence are execution locations, not persistent repository files. The probes did not modify production code, install hooks, or publish anything. The saved evidence and this report are the only intended additions from this research task.
