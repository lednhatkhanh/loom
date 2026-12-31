# Loom

Standalone, language- and framework-agnostic Antigravity delivery workflow plugin for solo developers maintaining repositories on GitHub.

Loom ships **zero global `rules/AGENTS.md`** and **zero global `hooks.json`**. Non-opted-in repositories remain untouched.

## Four-Plugin Composition

| Plugin | Owns | Handoff |
| :--- | :--- | :--- |
| **`egm`** | Ideation (`/egm:egm-brainstorm`), design specs (`/egm:egm-draft`), Goldfish document reviews (`/egm:egm-review`, `/egm:egm-review-loop`, `/egm:egm-resolve`), Peanuts/Hay directory contracts (`/egm:egm-bootstrap`), and drift reports (`/egm:egm-drift-report`). | Produces approved specs and directory contracts; `loom-work` ships doc-only EGM outputs via Fast Path, executes specs one phase per PR, marks `Implemented` on the final phase PR, and suggests `/egm:egm-drift-report`. |
| **`github`** | `gh` CLI transport, authentication, write-action confirmation, and no `gh && git` chaining. | `loom-work` uses `gh` under these rules and skips PR/CI steps in local-only repos. |
| **`mold`** | Stack scaffolding, `mold-auditor`, and infra/DB/Docker hooks. | Runs alongside Loom. See Coexistence with `mold` below. |
| **`loom`** | `.agents/workflow.json`, `"loom-git-guard"`, `hooks/review_bundle.py`, `agents/loom-reviewer.md`, `loom-work`, `loom-review`, PR format, and doc-sync invariants. | Never wraps `/egm:egm-*`, reserves "Goldfish" for EGM document review, and leaves release checklists in repo `AGENTS.md` / CI. |

## Install

Symlink the repository into Antigravity's global plugin directory:

```bash
ln -s /Users/klausle/workspace/loom ~/.gemini/config/plugins/loom
```

Reload Antigravity or start a new session to discover `loom-work`, `loom-review`, and `loom-reviewer`.

## Opt-In a Repository

Run the deterministic initializer from any GitHub repository:

```bash
python3 ~/.gemini/config/plugins/loom/hooks/git_guard.py --init
```

Optional flags:
- `--cwd <dir>` — target another repository path
- `--policy pr-only|direct-allowed` — branch policy for starter `.agents/workflow.json` (default: `pr-only`)

This merges `"loom-git-guard"` into `.agents/hooks.json` without removing existing `Stop`, `PostToolUse`, or other `PreToolUse` entries, creates starter `.agents/workflow.json` (`schema_version: 1`) if absent, appends `*_DRIFT_REPORT.md` to `.gitignore`, and prints the `<= 3`-line `AGENTS.md` pointer plus a read-only solo-safe GitHub ruleset check command.

## Machine-Read Config (`.agents/workflow.json`)

```json
{
  "schema_version": 1,
  "branch_policy": "pr-only",
  "protected_branches": ["main", "master"],
  "default_branch": "main",
  "verify": null
}
```

- `verify` is an optional single executable shell command string (e.g., `"./scripts/check.sh && ./scripts/security-check.sh"`) executed once authoritatively by `hooks/review_bundle.py`.
- Keep prose conventions, fast inner-loop test recipes, release checklists, and reviewer overrides in `AGENTS.md`.

## Repo Reviewer Overrides (`AGENTS.md`)

Add a standalone line outside fenced code blocks in `AGENTS.md`:

```markdown
loom-reviewer: replace vein-reviewer
```

or:

```markdown
loom-reviewer: augment <agent-name>
```

- `replace <agent>` runs the repository's own full-coverage reviewer instead of `loom-reviewer` while still using `hooks/review_bundle.py`.
- `augment <agent>` runs an auxiliary reviewer in parallel alongside `loom-reviewer`.

## Solo-Safe GitHub Rulesets

Because `loom-git-guard` blocks `gh pr merge` and direct protected-branch pushes under `pr-only`, configure GitHub branch rulesets for solo repositories with:

- Require a pull request before merging with **`required_approving_review_count = 0`** (avoids solo self-approval deadlocks)
- Require status checks to pass
- Require linear history
- Disable admin bypass where practical

## Coexistence with `mold`

Loom and Mold complement each other cleanly:
- **Hooks:** `mold init`, `mold add safety-hooks`, and `mold upgrade` merge non-destructively into `.agents/hooks.json`, preserving `"loom-git-guard"`.
- **No duplicate git prompts:** When `.agents/workflow.json` exists, Mold's `pre-tool-safety-guard` automatically defers git checks to Loom (including across `cd` and `git -C`) while keeping Terraform, Drizzle, SQLx, and Docker volume destruction guards active.
- **Turn-end fast checks vs. pre-PR finish gate:** Mold's `Stop` hook (`stop-verify-fast`) runs fast formatting/checks at turn end (`verify:fast`), while `.agents/workflow.json`'s `verify` runs the single authoritative pre-PR finish gate inside `loom-review`. Run fast formatting before `loom-review` if edits touched code so turn-end formatting does not mutate files after review approval.
- **Review vs. stack audit:** Keep `mold-auditor` on demand via `mold-audit` (whole-repository stack audit) and use `loom-review` for per-PR diff reviews.

## Debugging Guardrail Decisions

Test any command against a repository's `.agents/workflow.json` without running it:

```bash
python3 ~/.gemini/config/plugins/loom/hooks/git_guard.py --check "git push origin main" --cwd /path/to/repo
```

## Per-Repo Uninstall (3 Steps)

1. Remove `"loom-git-guard"` from `.agents/hooks.json` (delete the file only if `{}`).
2. Delete `.agents/workflow.json`.
3. Remove the `<= 3`-line Loom pointer from `AGENTS.md`.
