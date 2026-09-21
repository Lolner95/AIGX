# Optional Codex patch capture

`capture.mjs` consumes a Codex hook JSON event on stdin. Configure it for `PreToolUse` and
`PostToolUse` with matcher `apply_patch`. Use an absolute path to this checkout:

```json
{
  "hooks": {
    "PreToolUse": [{"matcher": "apply_patch", "hooks": [{"type": "command", "command": "node C:/Projects/AIGX/tools/aigx-codex/capture.mjs", "timeout": 10}]}],
    "PostToolUse": [{"matcher": "apply_patch", "hooks": [{"type": "command", "command": "node C:/Projects/AIGX/tools/aigx-codex/capture.mjs", "timeout": 10}]}]
  }
}
```

This is a configuration example, not an installer. Confirm your host's hook configuration and
payload format against the [official hook documentation](https://learn.chatgpt.com/docs/hooks).
The adapter expects `hook_event_name`, `tool_name`, `tool_use_id`, `cwd`, and pre-event
`tool_input` containing patch text in `command` (also accepts legacy string, `patch`, or `input`). It records optional `model`,
`session_id`, and `turn_id`; it never guesses reasoning effort.

Pre-events store before hashes in a worktree-local Git administrative directory. A matching
post-event computes changed paths and publishes an immutable contribution in the root genome.
Unchanged or unmatched post-events create no record. Each record states its limited coverage.
Overlapping concurrent writes can confound attribution; the receipt shows observed differences,
not exclusive authorship. It does not recover provenance through rebases or map current line ownership.

This observer does not alter patches or inject context. It writes no stdout. Failures go to stderr
with exit 1. Stale pre-event checkpoints can remain after interrupted tools; the Git-local directory
can be cleaned when no captured tools are running. Do not treat missing records as human authorship.
