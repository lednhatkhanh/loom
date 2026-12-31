---
name: loom-review
description: >-
  Deterministic verification and diff bundling followed by fresh-context code diff review
  with severity normalization and a 2-loop fix cap. Use automatically before opening a PR
  in Loom repos, or whenever the user asks to review local changes, a branch, or a diff
  before merging (even without naming Loom).
---

# Loom Review (`loom-review`)

Zero-command deterministic bundling plus fresh-context diff review on the checked-out branch or working tree. Activates automatically before PR creation in opted-in repos and on natural review requests (e.g., *"review my diff"*, *"check this branch before PR"*) in any repo, writing zero `.agents/` files.

## 1. Pre-Checks

1. **Subagent availability (fail closed):** Confirm `invoke_subagent` is available. If unavailable, halt immediately and notify the user—never fall back to same-context self-review.
2. **Design-doc-only check (standalone invocation):** If the diff touches only design docs under `docs/designs/`, tell the user that `/egm:egm-review <path>` (or `/egm:egm-review-loop`) is designed for prose spec critique, while still allowing a diff check if they request it.

## 2. Deterministic Evidence Bundle

Run `hooks/review_bundle.py` (never assemble patches manually):

```bash
python3 ~/.gemini/config/plugins/loom/hooks/review_bundle.py \
  --cwd <repo_root> \
  [--out <artifactDir_outside_repo>] \
  [--base <ref>] \
  [--spec <path>] \
  [--phase "<Phase Label>"]
```

Read the printed `<artifactDir>/review-index.md` path:
- If `verify` exited non-zero or timed out, **forbid `APPROVE`** until fixed and re-bundled.
- If `Verification: NOT RUN` appears, **block `APPROVE`** unless the user explicitly waives verification in chat (handled directly here—no CLI flags or manifest fields).

## 3. Resolve Reviewer Overrides (`AGENTS.md`)

Scan `AGENTS.md` (if present) outside fenced code blocks for line-anchored directives:
- `^loom-reviewer:\s*replace\s+(\S+)\s*$`
- `^loom-reviewer:\s*augment\s+(\S+)\s*$`

If conflicting directives exist (e.g., both `replace` and `augment`, or multiple `replace` lines), report the conflict to the user and halt.

## 4. Dispatch Fresh-Context Reviewers

- **Default:** Invoke `loom-reviewer` via `invoke_subagent` with `<artifactDir>/review-index.md` (and `--spec`/`--phase` context). Isolation: **tool-enforced read-only** (`[read_file, send_message]`).
- **`replace <agent>`:** Invoke `<agent>` instead of `loom-reviewer`, passing `<artifactDir>/review-index.md` and active `--spec`/`--phase`. Isolation: **prompt-level read-only** (agent retains its declared tools).
- **`augment <agent>`:** Invoke `loom-reviewer` and `<agent>` in parallel, passing `<artifactDir>/review-index.md`. State tool-enforced vs. prompt-level isolation distinctly.

**Failure invariant:** Forbid `APPROVE` if any dispatched reviewer errors, times out, returns unparseable output, or names an unregistered agent.

## 5. Normalize Findings & Fix-Loop Cap (`max_fix_loops = 2`)

1. Normalize severities across all reviewers: `Critical -> Blocker`, `Recommended -> Major`, `Hygiene -> Nit`.
2. Print one concise verdict line per reviewer, including isolation mode:
   `<agent> (tool-enforced|prompt-level read-only): APPROVE | CHANGES REQUESTED — Blocker: N | Major: N | Nit: N`
3. Enforce a skill-prompt cap of `max_fix_loops = 2` (display `Fix loop 1/2` and `Fix loop 2/2`):
   - Every `Blocker` or `Major` finding must either be fixed in code (followed by re-running `hooks/review_bundle.py` and re-dispatching the reviewer) OR explicitly escalated to the user with checkable code/spec evidence (matching EGM's `egm-resolve` discipline—never silently dropped or retried without addressing the cited finding).
   - Escalate any residual findings after pass 2 to the user and stop.
