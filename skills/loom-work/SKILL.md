---
name: loom-work
description: Solo-dev delivery workflow for implementing bugs, features, and EGM spec phases with risk-based Fast Path, fresh-context review, and PR creation.
---

# Loom Work (`loom-work`)

Daily GitHub delivery workflow composing with `egm`, `github`, and `mold`.

## 1. Opt-In & Repo State Check

1. Check for `.agents/workflow.json` at the git repo root.
   - If absent and `loom-work` was not explicitly invoked, stay silent.
   - If absent and explicitly invoked, do **not** write `.agents/` files automatically; offer either running `python3 ~/.gemini/config/plugins/loom/hooks/git_guard.py --init` or running a no-config branch/review flow.
2. If currently on a non-default branch in a GitHub-backed repo, check whether its PR is already merged (`gh pr view --json state` — never chain `gh` and `git` in one shell command). If merged, offer switching back to `default_branch` and pulling before starting new work.

## 2. Scope & Risk Classification

1. **Upstream EGM Scope Check (never blocks small work):** If asked to build a large, ambiguous, or cross-cutting architectural change (new subsystem, schema/protocol/API redesign, or unclear trade-offs) with no design spec, ask whether to start with `/egm:egm-brainstorm` or `/egm:egm-draft` first or proceed directly. Skip this pause for bug fixes and well-scoped small/medium features.
2. **Risk-Based Fast Path (docs, comments, typos, formatting only):**
   - Applies only when zero logic, behavior, security, or public-contract code changes—including shipping reviewed EGM design docs/RFCs (already audited by `/egm:egm-review`) and VCS-isolated `/egm:egm-bootstrap` directory contracts.
   - Fast Path skips `loom-review` and does not require running `verify` or adding custom commit trailers. Report the fast-path reason and that review was skipped.
   - Under `direct-allowed`: commit directly on `default_branch`. Under `pr-only`: use a `docs/` or `chore/` branch and open a lightweight PR.
3. **Standard Path (all other edits, even in 1 file):** Any logic, behavior, security, config-behavior, or public-contract edit follows Steps 3–6 below.

## 3. Branching & Implementation Discipline

1. **Branch naming:** `<type>/<num>-<slug>` when linked to a GitHub issue, `<type>/<slug>` otherwise, where `<type>` is `feat|fix|refactor|docs|chore`. Never commit on a protected branch under `pr-only`.
2. **Inline 4-line bug rule:**
   - Reproduce the failing case before editing.
   - Confirm root cause with concrete evidence.
   - Apply the minimal fix.
   - Add and run a regression test covering the failure mode.
3. **Fast inner loop -> single authoritative finish gate:** While editing, run fast targeted checks/formatters documented in `AGENTS.md` (in Mold repos, format before invoking `loom-review` so Mold's turn-end `Stop` hook does not mutate files after review approval). Do **not** run the full `verify` command right before calling `loom-review`; let `hooks/review_bundle.py` run `verify` once authoritatively.
4. **Inline EGM multi-phase & divergence rules:**
   - When pointed at a multi-phase spec without an explicit phase, run `git log --grep="Spec: docs/designs/<slug>.md"` to see landed phases and propose the next unstarted phase for confirmation. Implement strictly one phase or reviewable slice per PR.
   - Pass `--spec <path> --phase "<Phase Label>"` to `loom-review` (`hooks/review_bundle.py`) and stamp `Spec: docs/designs/<slug>.md#<phase>` in both commit and PR footers (never back-patch `## Tracking Issues` into EGM docs).
   - For minor implementation tweaks, update the spec in the same PR so `/egm:egm-drift-report` resolves links without broken-path findings. For major architectural contradictions or broken assumptions discovered mid-phase, pause coding and surface the trade-off to the user so they can revise the spec (and optionally re-run `/egm:egm-review`) before continuing.
   - Respect each repo's existing doc index (`README.md` vs. `SITEMAP.md`), notes path (`docs/spike-notes.md` vs. `docs/notes/`), and status enum (`Accepted` vs. `Approved`). Flip spec `Status:` to `Implemented` only in the final phase PR, and suggest an optional `/egm:egm-drift-report` pass once all phases land.

## 4. Docs Sync

Lazy-read `~/.gemini/config/plugins/loom/references/docs-sync.md` before finishing and sync any invalidated docs, ADRs, specs, or EGM directory contracts in the same PR.

## 5. Fresh-Context Diff Review

Invoke `loom-review` on the checked-out branch/working tree (passing `--spec` and `--phase` when implementing an EGM spec). Resolve `Blocker`/`Major` findings within the 2-loop cap before opening a PR.

## 6. PR Creation & Stop-for-Merge

1. If the repository has no GitHub remote (local-only repo), skip GitHub PR/CI steps without error and report the local commit summary and review verdict.
2. Follow `github` plugin rules: never chain `gh ... && git ...` in one command, and confirm GitHub write actions with the user before opening a PR or creating optional ad-hoc issues.
3. If `.github/pull_request_template.md` exists, follow that template (keeping `Closes #<n>` and `Spec:` footers); otherwise lazy-read `~/.gemini/config/plugins/loom/references/pr-format.md`.
4. After pushing the branch and creating the PR, report the PR URL, CI status, and any EGM follow-up (next phase or optional `/egm:egm-drift-report`), then **stop** so the human developer reviews and merges in GitHub UI. Never run `gh pr merge`.
