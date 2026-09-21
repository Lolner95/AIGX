# Recorded experiments — 21 September 2026

These directories contain frozen model submissions, including intentionally preserved failures.
They are benchmark artifacts, not executable project tooling. Do not import or repair them as
part of routine maintenance; changes would invalidate the recorded results.

| Directory | Purpose |
|---|---|
| `2026-09-21-preliminary-smoke` | Two preliminary Luna routing generations; excluded from the main comparison |
| `2026-09-21-context-v0` | Original 24-generation coding pilot and synthetic scaling measurements |
| `2026-09-21-luna-scheduler-followup` | Separately labeled paired follow-up after a guard rejection; does not replace the original sample |
| `2026-09-21-maintenance-v0` | Six infrastructure-invalid agentic attempts, calibration results and grader-correction audit |
| `2026-09-21-repair-v0` | Six supplied-source repairs of the actual pre-fix Python tools |
| `harness-snapshots` | Exact original runner/grader versions where later audit improvements changed the working harness |

Each experiment includes its manifest and per-run results. Original numeric summaries alone are
insufficient: consult infrastructure classifications, corrections and the
[interpretation report](../../docs/research/2026-09-21-implementation-and-benchmarks.md).

One original Luna coding response was rejected by the guard before its source was saved. Its
correctness cannot be recovered. One Terra repair response failed compilation on the first returned
file before the runner saved its second file; the invalid first file is retained. Future runners save
the full response and every returned file before validation. Neither archival limitation is filled
with invented source or silently replaced by a new generation.
