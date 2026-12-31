# Loom — Solo-Dev Antigravity Workflow Plugin

*   **Author:** Khanh Le
*   **Status:** Implemented
*   **Date:** 2026-12-26

--------------------------------------------------------------------------------

## Overview

**Loom** (`/Users/klausle/workspace/loom`, symlinked to `~/.gemini/config/plugins/loom`) is a standalone, language- and framework-agnostic Antigravity plugin for a solo developer maintaining software repositories on GitHub (including libraries and CLIs such as `vein`, `mold`, `kiln`, and `hagane`, alongside web apps and small experiments).

Loom composes with three already-installed Antigravity plugins without wrapping or replacing them:

*   **`egm`** owns ideation (`/egm:egm-brainstorm`), design drafting (`/egm:egm-draft`), Goldfish (zero-context) document reviews (`/egm:egm-review`, `/egm:egm-review-loop`, `/egm:egm-resolve`), Peanuts/Hay directory contract maps (leaf package `README.md`/`EGM.md` files rolled up into parent repository blueprints via `/egm:egm-bootstrap`), and spec/README drift reports (`/egm:egm-drift-report`).
*   **`github`** owns `gh` CLI transport, authentication, write-action confirmation, and the rule against chaining `gh` and `git` commands.
*   **`mold`** owns stack scaffolding, stack auditing (`mold-auditor`), and infra, database, and Docker hooks for supported stacks.

Loom provides the daily delivery layer between those plugins using **14 repository files total**: **5 manifest/repository files** (`plugin.json`, `README.md`, `LICENSE`, `THIRD_PARTY_NOTICES.md`, `.gitignore`), **2 global opt-in skills** (`loom-work`, `loom-review`), **1 tool-enforced read-only fresh-context diff reviewer** (`agents/loom-reviewer.md`), **2 zero-dependency Python 3.9+ stdlib scripts with 2 unit test suites** (`hooks/git_guard.py` and `hooks/review_bundle.py`), and **2 reference files** (`references/pr-format.md`, repo-agnostic `references/docs-sync.md`). Non-opted-in repositories remain untouched because Loom ships zero global `rules/AGENTS.md` and zero global `hooks.json`.

## The Problem

A solo developer working with Antigravity across multiple repositories faces five operational failures:

1.  **External skill-pack bloat and global prompt eviction:** Installing broad full-pack collections (such as [mattpocock/skills](https://github.com/mattpocock/skills), 27 skills: 20 Engineering and 7 Productivity) loads unused skills into Antigravity's global prompt budget—which already evicts skills in this environment—overlaps with `egm`, and still lacks per-repo Antigravity hooks and EGM integration.
2.  **Unverified first-pass agent code without deterministic evidence:** First-pass agent edits miss edge cases, skip slow checks, or produce large diffs. Letting the same-context implementer agent assemble its own review patch risks picking the wrong base ref, omitting untracked files, or missing diff tails when `read_file` requires multi-turn `ByteOffset` pagination past 800 lines / 46,080 bytes.
3.  **Per-repo hook and workflow copy-paste drift:** Copying scripts like `vein`'s `guard-git-main.py` and workflow prose into every repository causes documentation drift (visible between `vein/.agents/workflow.md` and `vein/AGENTS.md`), leaks repo-specific handles (`@lednhatkhanh`), and leaves parsing bugs unfixed across older repos.
4.  **Issue-tracking and release-process mismatch:** Forcing approved EGM specifications into GitHub issue trees and back-patching tracking tables adds manual issue-tracking overhead when EGM already outputs phased implementation plans. Generic cross-stack SemVer release skills do not fit continuous-deploy web apps or stack-specific library releases already documented in repo `AGENTS.md` files and CI.
5.  **Solo safety deadlocks and hook collisions:** Blanket git blocks disrupt quick experiments and feature-branch rebases, while pairing a `gh pr merge` block with a GitHub ruleset requiring `>= 1` approval deadlocks solo merges. In addition, `mold add safety-hooks` can overwrite `.agents/hooks.json` when `pre-tool-safety-guard` is absent, and enabling `pre-tool-safety-guard` alongside Loom duplicates `ask` prompts.

## Goals

*   **Zero interference in non-opted-in repositories:** Ship zero global `rules/AGENTS.md` and zero global `hooks.json`. One-time opt-in runs deterministically through `python3 hooks/git_guard.py --init`.
*   **Minimal global skill footprint:** Expose 2 global skills (`loom-work`, `loom-review`) with 1-line descriptions and 1 tool-enforced read-only diff reviewer agent (`agents/loom-reviewer.md`, `tools: [read_file, send_message]`).
*   **Script-generated, untruncated review evidence:** Use `hooks/review_bundle.py` as the single authoritative runner of the repo's configured `verify` command, capturing tracked diffs, untracked files, and file-boundary chunks under `read_file` limits into `review-index.md`.
*   **Reliable fresh-context diff review:** Require `agents/loom-reviewer.md` to emit 4 explicit checklist lines (`Correctness/Security`, `Tests`, `Spec/ADR`, `Docs Sync`), enforce a skill-prompt cap of 2 fix-and-re-review loops, halt if `invoke_subagent` is unavailable or any dispatched reviewer fails, and support `AGENTS.md`-declared `replace` and `augment` modes with severity normalization (`Critical/Recommended/Hygiene` -> `Blocker/Major/Nit`).
*   **Consumer-based config split:** Restrict `.agents/workflow.json` (`schema_version: 1`) to machine-read fields consumed by Loom's Python scripts (`branch_policy`, `protected_branches`, optional `default_branch`, optional `verify` command string). Keep prose conventions (docs layout, fast inner-loop test hints, release checklists, style, repo reviewer overrides) in `AGENTS.md`.
*   **Direct multi-phase EGM execution without forced issue trees:** Implement one EGM phase or reviewable slice per PR, scope review to the active phase, stamp `Spec: docs/designs/<slug>.md#<phase>` in PR and commit footers, and respect each repo's existing doc paths and status names.
*   **Risk-based Fast Path and concise inline habits:** Skip fresh-context diff review only for docs, comments, typos, and formatting changes; review every logic, behavior, or security edit even in 1 file. Inline concise bug-reproduction and EGM phase-per-PR rules in `loom-work`.
*   **Reusable local git/GitHub pre-execution guardrail:** Consolidate `PreToolUse` safety rules into zero-dependency Python 3.9+ `hooks/git_guard.py`, paired with solo-safe GitHub rulesets (`required approvals = 0`) as the remote server-side enforcement boundary.
*   **Clean `mold` coexistence:** Update `mold add safety-hooks` to merge hooks non-destructively (preserving `"loom-git-guard"`), update `mold hook pre-tool` to defer git checks to Loom when `.agents/workflow.json` is present while keeping infra/DB/Docker guards active, and keep `mold-auditor` on demand via `mold-audit`.

## Non-Goals

*   **Global onboarding skill:** One-time repository setup runs via `python3 hooks/git_guard.py --init` rather than consuming a permanent global skill slot.
*   **Dedicated planning skill and forced issue-tree synchronization:** Approved EGM specs are implemented directly phase by phase without back-patching tracking tables; ad-hoc issue creation stays outside Loom via the `github` plugin.
*   **Cross-stack release skill or release config:** Release procedures remain in each repository's `AGENTS.md`, linked release doc, or CI.
*   **Multi-agent code/spec reviewer split or external rubric file:** Code and spec conformance checks stay consolidated in one self-contained `agents/loom-reviewer.md`.
*   **Standalone methodology reference essays (TDD, debugging, slicing):** Replaced by concise inline rules in `loom-work` and test checks inside `agents/loom-reviewer.md`.
*   **Diagnostic subcommands or debug environment flags in `git_guard.py`:** Debugging uses `--check "<cmd>"` and `hooks/test_git_guard.py`.
*   **Confirmation prompts on non-protected feature-branch `--force-with-lease`:** Avoids repeated confirmation prompts during solo rebases.
*   **Automatic GitHub label provisioning during init:** Unneeded without mandatory issue trees.
*   **Wrapping `/egm:egm-*` commands or installing full third-party skill packs:** EGM remains unwrapped; only targeted PR formatting patterns are adapted.
*   **Adversarial shell sandboxing in `git_guard.py`:** Deliberate shell evasion is bounded by remote GitHub rulesets, not local string parsing.
*   **Merging into `mold`, non-Antigravity harnesses, non-GitHub trackers, or plugin-owned `Stop` hooks:** Loom stays Antigravity-only, GitHub-only, and separate from stack scaffolding plugins.

## Open Questions

None.

## Critical User Journeys (CUJs)

### CUJ 1: Deterministic Opt-In Setup (`git_guard.py --init`)

*   **Given:** A local GitHub repository (Next.js, Rust, Go, Blood, or another stack, optionally containing `mold` or repo-local hooks) without Loom enabled.
*   **When:** The developer runs `python3 ~/.gemini/config/plugins/loom/hooks/git_guard.py --init`.
*   **Then:** The script merges `"loom-git-guard"` into `.agents/hooks.json` without removing existing `Stop`, `PostToolUse`, or other `PreToolUse` entries, warns about `mold` hook interactions if detected, creates starter `.agents/workflow.json` (`schema_version: 1`) if absent, appends `*_DRIFT_REPORT.md` to `.gitignore`, and prints the `<= 3`-line `AGENTS.md` pointer plus a read-only solo-safe GitHub ruleset check command (`required approvals = 0` for `pr-only`). Non-opted-in repos stay untouched.

### CUJ 2: Risk-Based Fast Path vs. Standard Delivery (`loom-work`)

*   **Given:** An opted-in repository and an incoming bug fix, docs update, or small feature.
*   **When:** The developer invokes `loom-work`.
*   **Then:**
    *   `loom-work` checks whether the current non-default branch's PR is already merged and offers switching back to `default_branch`.
    *   For docs, comments, typos, and formatting changes only, it takes the Fast Path (committing directly on `default_branch` under `direct-allowed`, or opening a lightweight PR under `pr-only`, reporting the fast-path reason and that review was skipped).
    *   For any logic, behavior, security, or public-contract edit—even in 1 file—it creates/uses a feature branch, follows the inline 4-line bug-reproduction rule for bugs, runs fast inner-loop checks while editing, invokes `loom-review` (which executes the authoritative `verify` gate), formats a bulleted PR summary (honoring `.github/pull_request_template.md` if present, else `references/pr-format.md`; no `gh && git` chaining; write-action confirmation per `github` plugin), and stops after reporting the PR URL and CI status for human merge. In local-only repos without a GitHub remote, it skips GitHub PR/CI steps without error.

### CUJ 3: Direct Multi-Phase EGM Spec Implementation (`loom-work` + `loom-review`)

*   **Given:** An opted-in repository with an approved/accepted EGM design document at `docs/designs/<slug>.md` spanning multiple implementation phases.
*   **When:** The developer invokes `loom-work` on a single phase of that spec.
*   **Then:** Without creating GitHub issue trees or editing tracking tables into the spec, `loom-work` scopes the branch and PR to that single phase, passes the active phase label into `hooks/review_bundle.py` so `loom-reviewer` checks only that phase plus cross-phase invariants (never flagging future unstarted phases as Blockers), syncs invalidated docs/ADRs/EGM directory contracts in the same PR via `references/docs-sync.md`, stamps `Spec: docs/designs/<slug>.md#<phase>` in both commit and PR footers, updates the spec's status to `Implemented` only in the final phase PR (preserving repo-specific doc paths and status labels), and suggests an optional `/egm:egm-drift-report` pass after the final phase lands.

### CUJ 4: Deterministic Bundling & Fresh-Context Diff Review (`loom-review` + `review_bundle.py`)

*   **Given:** A checked-out branch or working tree ready for review (invoked from `loom-work` or standalone via `loom-review`).
*   **When:** `loom-review` runs.
*   **Then:** It verifies `invoke_subagent` is available (halting instead of self-reviewing if absent), runs `hooks/review_bundle.py` (which executes configured `verify` once, writes `review-index.md` with exact file/byte/line counts and untracked files, and writes file-boundary chunks under `read_file` limits; if `verify` is unset, it prints `Verification: NOT RUN` and `loom-review` blocks `APPROVE` unless the user explicitly waives it). It then dispatches `agents/loom-reviewer.md` (or the `AGENTS.md`-declared `replace`/`augment` repo reviewer, normalizing `Critical/Recommended/Hygiene` to `Blocker/Major/Nit`), forbids `APPROVE` if any reviewer fails or times out, and caps fix loops at 2.

### CUJ 5: `PreToolUse` Git/GitHub Pre-Execution Guardrail (`hooks/git_guard.py`)

*   **Given:** An opted-in repository with `"loom-git-guard"` in `.agents/hooks.json`.
*   **When:** An agent runs a command via `run_command`.
*   **Then:**
    *   Non-`git`/non-`gh` commands, dry-runs, quoted commit/PR messages, and non-protected feature-branch `--force-with-lease` return `allow`.
    *   Protected-branch `git commit`/`git push` (in `pr-only`), force-push/delete on protected branches, `--all`/`--mirror`, `git branch -D/-f <protected>`, tag force/delete, any `gh pr merge`, mutating `gh api .../merge`, and chained branch-switch-to-protected + commit/push return `deny` with `[loom:<rule>]`, resolved config path, and safe alternative.
    *   Unrecoverable local wipes (`git reset --hard`, `git clean -f`, `git checkout -- .`, `git restore .`) return `ask`.
    *   If `.agents/workflow.json` is malformed JSON or has `schema_version > 1`, read-only `git` commands (`status`, `diff`, `log`, `show`, `rev-parse`, `ls-files`, `remote -v`, read-only `branch`) return `allow` while mutating commands return `deny` (`[loom:invalid-config]`).
    *   If `~/.gemini/config/plugins/loom` or `python3` is missing, or `git_guard.py` exits non-zero / produces empty output, the POSIX shim writes a warning to `stderr` and returns `{"decision":"allow"}`.

## Technical Plan (Architecture)

### 1. System Topology & Four-Plugin Composition

Loom lives in a standalone git repository (`/Users/klausle/workspace/loom`) symlinked into Antigravity's plugin root (`~/.gemini/config/plugins/loom`). It ships zero global `rules/AGENTS.md` and zero global `hooks.json`. Opted-in repositories contain only `.agents/workflow.json`, a fail-open hook entry in `.agents/hooks.json`, and a `<= 3`-line Loom pointer in `AGENTS.md`.

```text
~/.gemini/config/plugins/
├── egm/        -> Design ideation, specs, Goldfish document reviews, directory contract maps, drift reports
├── github/     -> gh CLI transport, auth, write confirmation, no gh/git chaining
├── mold/       -> Stack scaffolding, mold-auditor, infra/DB/Docker hooks
└── loom/  ---> /Users/klausle/workspace/loom   (14 repository files)
    ├── plugin.json                        # Antigravity manifest (name: "loom", 2 suggestedPrompts)
    ├── README.md                          # Install symlink, --init command, mold warning, uninstall
    ├── LICENSE                            # MIT license for Loom original content
    ├── THIRD_PARTY_NOTICES.md             # Verbatim MIT notice for mattpocock/skills PR format
    ├── .gitignore                         # __pycache__/, *.pyc, .DS_Store, *_DRIFT_REPORT.md
    ├── skills/
    │   ├── loom-work/SKILL.md             # Risk-based delivery loop + inline bug & EGM phase rules
    │   └── loom-review/SKILL.md           # Deterministic bundle + fresh-context diff review
    ├── agents/
    │   └── loom-reviewer.md               # tools: [read_file, send_message], inline rubric (4 lines)
    ├── references/
    │   ├── pr-format.md                   # Bulleted PR template (diagrams only when topology/state changed)
    │   └── docs-sync.md                   # Repo-agnostic doc/ADR/spec/contract sync invariants
    └── hooks/
        ├── git_guard.py                   # Zero-dependency Python 3.9+ hook, --init, and --check
        ├── test_git_guard.py              # unittest suite for git_guard.py
        ├── review_bundle.py               # Zero-dependency Python 3.9+ verify + diff bundler
        └── test_review_bundle.py          # unittest suite for review_bundle.py
```

| Plugin | Owns | Handoff Edge |
| :--- | :--- | :--- |
| **`egm`** | Problem ideation (`/egm:egm-brainstorm`), design specs (`/egm:egm-draft` -> `docs/designs/<slug>.md`), **Goldfish document review & resolution** (`/egm:egm-review`, `/egm:egm-review-loop`, `/egm:egm-resolve`), Peanuts/Hay directory contract maps (`/egm:egm-bootstrap` -> `README.md` or `EGM.md`), and spec/README drift reports (`/egm:egm-drift-report`). | Produces approved/accepted specs, RFCs, and directory contracts (with VCS isolation); `loom-work` ships doc-only EGM outputs via Fast Path, executes specs one phase per PR, flips status to `Implemented` on the final phase PR, and suggests `/egm:egm-drift-report` for full-spec verification. |
| **`github`** | `gh` CLI transport, authentication, write-action confirmation, and forbidding `gh ... && git ...` chaining. | `loom-work` uses `gh` under these rules for PR creation and skips PR steps in local-only repos. |
| **`mold`** | Stack scaffolding, whole-repository stack auditing (`mold-auditor` via `mold-audit`), and infra/DB/Docker hooks (`terraform destroy`, `drizzle-kit`, `sqlx`, `docker compose down -v`). | Coexists cleanly alongside Loom: `mold add safety-hooks` and `mold upgrade` preserve `"loom-git-guard"`, and `mold hook pre-tool` defers git checks to Loom whenever `.agents/workflow.json` is present. |
| **`loom`** | `.agents/workflow.json`, `"loom-git-guard"`, `review_bundle.py`, **fresh-context diff review** (`loom-reviewer`), delivery loop, PR format, and repo-agnostic doc sync. | Never wraps `/egm:egm-*`, reserves the term "Goldfish" for EGM document review, and leaves release procedures to repo `AGENTS.md` / CI. |

### 2. Consumer-Based Config Split (`.agents/workflow.json` vs. `AGENTS.md`)

Configuration is partitioned by **who reads each field** so no value exists in two places:

*   **`.agents/workflow.json` (`schema_version: 1`)** holds only machine-read fields consumed by `hooks/git_guard.py` and `hooks/review_bundle.py`.
*   **`AGENTS.md`** holds all LLM-read prose (docs layout, fast inner-loop test recipes, release checklists, style conventions, and optional repo reviewer override lines).

```json
{
  "schema_version": 1,
  "branch_policy": "pr-only",
  "protected_branches": ["main", "master"],
  "default_branch": "main",
  "verify": null
}
```

**Schema & Resolution Rules:**

*   **Required keys:** `schema_version` (integer `1`) and `branch_policy` (`"pr-only"` | `"direct-allowed"`). If `branch_policy` is omitted in an otherwise valid v1 file, `git_guard.py` defaults to `"pr-only"`.
*   **`protected_branches`:** Optional array of branch names; defaults to `[default_branch]`.
*   **`default_branch`:** Optional string. Resolved in order: `workflow.json.default_branch` -> `git symbolic-ref --short refs/remotes/origin/HEAD` (stripped of `origin/`) -> `protected_branches[0]` -> `"main"`. For diff base comparisons, `review_bundle.py` uses `origin/<default_branch>` when that remote-tracking ref exists, else `<default_branch>` (unless `--base` is passed).
*   **`verify`:** Optional single executable shell command string (or `null`), executed only by `hooks/review_bundle.py` (ignored by `git_guard.py`). Fast inner-loop or parameterized commands (such as `./scripts/check.sh fast pkg/vein/<pkg>`) belong in `AGENTS.md`, not `.agents/workflow.json`. When `verify` is `null` or omitted, `review_bundle.py` prints `Verification: NOT RUN` in `review-index.md` and `loom-review` blocks `APPROVE` unless the user explicitly waives verification.
*   **Forward compatibility & malformed config:** Unknown top-level keys are ignored in `schema_version: 1` so future additions never trigger `[loom:invalid-config]` lockouts. Malformed JSON or `schema_version > 1` causes `git_guard.py` to deny mutating `git`/`gh` commands with `[loom:invalid-config]` while allowing read-only `git` commands (`status`, `diff`, `log`, `show`, `rev-parse`, `ls-files`, `remote -v`, and read-only `branch`: bare, `--list`, `--show-current`, `-a`, `-v`).
*   **`AGENTS.md` pointer & reviewer override syntax:** `--init` prints a `<= 3`-line pointer linking `.agents/workflow.json` (well under `mold-auditor`'s `24,000`-byte cap). The finish-gate `verify` command string must not be duplicated inside `AGENTS.md` when configured in `.agents/workflow.json`. Repos using custom reviewers add a standalone line outside fenced code blocks in `AGENTS.md`: `loom-reviewer: replace <agent>` or `loom-reviewer: augment <agent>` (matched line-anchored; if multiple directives conflict, the first matching directive wins or `loom-review` reports the conflict and halts).

### 3. Delivery Flow & Skill Contracts (`loom-work` + `loom-review`)

```mermaid
flowchart TD
    Start["Task in repo"] --> OptIn{".agents/workflow.json present?"}
    OptIn -->|"No (explicit loom-review)"| AdHoc["Zero-config read-only loom-review"]
    OptIn -->|"No (loom-work)"| Silent["Offer --init or no-config flow (no .agents edits)"]
    OptIn -->|"Yes"| Merged{"Current branch PR already merged?"}
    Merged -->|"Yes"| SwitchBase["Offer switch back to default_branch & pull"]
    Merged -->|"No"| Risk{"Change risk classification"}
    SwitchBase --> Risk

    Risk -->|"Docs, comments, typos, formatting only"| Fast["Fast Path (review skipped; reason reported)"]
    Fast -->|"direct-allowed"| DirectCommit["Commit on default_branch"]
    Fast -->|"pr-only"| LightPR["Branch -> lightweight PR"]

    Risk -->|"Large/ambiguous architecture with no spec"| EgmCheck{"Use /egm:egm-brainstorm or /egm:egm-draft first?"}
    EgmCheck -->|"Yes"| EgmHandoff["Hand off to EGM before coding"]
    EgmCheck -->|"No (proceed directly)"| Std

    Risk -->|"Logic, behavior, security, contract, or EGM phase"| Std["Standard Path: branch {type}/{slug} or {type}/{num}-{slug}"]
    Std --> Impl["Implement (fast inner-loop checks + bug & EGM phase rules)"]
    Impl --> Review["loom-review (review_bundle.py verify + fresh-context reviewer, max 2 fix loops)"]
    Review --> LocalOnly{"GitHub remote present?"}
    LocalOnly -->|"No"| DoneLocal["Stop with local summary & review verdict"]
    LocalOnly -->|"Yes"| PR["PR template / references/pr-format.md + doc sync -> Stop for human merge"]
```

**`skills/loom-work/SKILL.md` contract:**

*   **Merged-PR check on start:** Before starting edits, inspect whether the current non-default branch already has a merged PR (via `gh` when a GitHub remote exists) and offer switching back to `default_branch`.
*   **Upstream EGM scope check (never blocks small work):** If asked to build a large, ambiguous, or cross-cutting architectural change (new subsystem, schema/protocol/API redesign, or unclear trade-offs) with no design spec, ask whether to start with `/egm:egm-brainstorm` or `/egm:egm-draft` first or proceed directly. Skip this pause for bug fixes and well-scoped small/medium features.
*   **Risk-based Fast Path:** Only docs, comments, typos, and formatting changes skip `loom-reviewer` (reporting the fast-path reason and that review was skipped)—including shipping finalized EGM design docs/RFCs (already reviewed by `/egm:egm-review`) and generated Peanuts/Hay contracts from `/egm:egm-bootstrap` (which enforces VCS isolation and runs its own verification pass). Fast Path does not require running `verify` or adding custom commit trailers. Any logic, behavior, security, or public-contract edit—even in 1 file—takes the Standard Path and runs `loom-review`.
*   **Branch naming:** `<type>/<num>-<slug>` when linked to an issue, `<type>/<slug>` otherwise, where `<type>` is `feat|fix|refactor|docs|chore`.
*   **Inline 4-line bug discipline:** (1) reproduce the failing case before editing, (2) confirm root cause with evidence, (3) apply the minimal fix, and (4) add/run a regression test covering the failure mode.
*   **Fast inner loop -> single authoritative finish gate:** During implementation, run fast targeted checks documented in `AGENTS.md`. Do not run the full `verify` command right before invoking `loom-review`; let `hooks/review_bundle.py` run `verify` once as the authoritative gate.
*   **Inline EGM multi-phase & divergence rules:**
    1.  When pointed at a multi-phase spec without an explicit phase, inspect `git log --grep="Spec: docs/designs/<slug>.md"` to see landed phases and propose the next unstarted phase for confirmation, implementing one phase or reviewable slice per PR.
    2.  Pass `--spec <path> --phase "<Phase Label>"` to `hooks/review_bundle.py` and stamp `Spec: docs/designs/<slug>.md#<phase>` in both commit and PR footers (never back-patching `## Tracking Issues` into EGM docs).
    3.  For minor implementation tweaks, update the spec in the same PR so `/egm:egm-drift-report` resolves links without broken-path findings; for major architectural contradictions or broken assumptions discovered mid-phase, pause coding and surface the trade-off to the user so they can revise the spec (and optionally re-run `/egm:egm-review`) before continuing.
    4.  Respect each repo's existing doc index (`README.md` vs. `SITEMAP.md`), notes path (`docs/spike-notes.md` vs. `docs/notes/`), and status enum (`Accepted` vs. `Approved`), flipping status to `Implemented` only in the final phase PR and suggesting an optional `/egm:egm-drift-report` pass once all phases land.
*   **PR format precedence:** If the repository defines `.github/pull_request_template.md`, follow that template (keeping `Spec:` / `Closes #` footers); otherwise load `references/pr-format.md`.
*   **`github` plugin constraints & local-only repos:** Never chain `gh ... && git ...` in one shell command; confirm GitHub write actions before opening PRs or creating optional ad-hoc issues. In local-only repos with no GitHub remote, skip GitHub PR/CI steps without error.
*   **Standalone unopted-in behavior:** When invoked explicitly in a repo without `.agents/workflow.json`, `loom-work` does not write `.agents/` files automatically; it offers either running `git_guard.py --init` or executing a no-config branch/review flow. `loom-review` runs read-only against `AGENTS.md` and the resolved git default branch with zero `.agents/` writes.
*   **Stop-for-merge invariant:** Always stop after reporting the PR URL and CI status so the developer inspects and merges in GitHub UI.

### 4. Deterministic Evidence Bundling (`hooks/review_bundle.py`)

`hooks/review_bundle.py` is a zero-dependency Python 3.9+ stdlib script executed by `loom-review` before spawning any reviewer subagent so evidence gathering does not rely on the same-context implementer agent.

**CLI interface:**

```text
python3 ~/.gemini/config/plugins/loom/hooks/review_bundle.py \
  [--out <artifactDir>] \
  [--cwd <dir>] \
  [--base <ref>] \
  [--spec <path>] \
  [--phase "<label>"] \
  [--verify-timeout <seconds>]
```

**Deterministic execution steps:**

1.  **Resolve repo, output dir, & config:** Determine git root from `--cwd` (or current directory), load `.agents/workflow.json` if present (zero-config fallback when absent), and resolve base ref as `--base` if supplied, else `origin/<default_branch>` if that remote-tracking ref exists, else `<default_branch>`. Validate that `--out` (defaulting to `tempfile.mkdtemp(prefix="loom-review-")` if omitted) resides outside the git working tree; run `mkdir -p` and delete any stale `review-chunk-*.patch` files from prior fix loops before writing.
2.  **Authoritative `verify` execution:** If `verify` is configured (non-empty string), execute it once via `subprocess.run(..., shell=True, cwd=repo_root, timeout=verify_timeout)` (default `verify_timeout = 600` seconds), merging `stdout` and `stderr` and capping the recorded output tail at 100 lines / 8 KB. Always exit `0` from `review_bundle.py` after recording the command, exit code (including non-zero or timeout), duration, and output tail into `review-index.md`. If `verify` is `null` or omitted, write `Verification: NOT RUN (no verify command configured)` into `review-index.md`. Never write `os.environ` values into generated artifacts.
3.  **Diff & untracked capture:** Handle unborn `HEAD` and empty diffs without crashing. Collect `git diff --merge-base <base>` (or `git diff` against the empty tree on unborn `HEAD`), `git diff --stat`, and branch commit subjects relative to `<base>`. For untracked non-ignored files (`git ls-files --others --exclude-standard`):
    *   Skip sensitive untracked filenames matching `.env*`, `*.pem`, or `*.key` and list them under `Skipped Files` in `review-index.md`.
    *   Skip untracked transient EGM scratch files in the repo root (`concepts_brief.md`, `design_draft.md`, `zoom_out_report.md`, `comprehension_report.md`, `critic_report.md`, `intermediate_zoom_out_report.md`, `implementation_readiness_report.md`, `consolidated_review_report.md`, `goldfish_review_report.md`, `*_DRIFT_REPORT.md`) and list any skipped files explicitly in `review-index.md` (tracked files are never skipped).
    *   Generate new-file patches using `git diff --no-index -- /dev/null <file>` so binary files are detected natively by git without UTF-8 decode errors.
4.  **File-boundary chunking:** Group per-file diffs into `<artifactDir>/review-chunk-01.patch`, `review-chunk-02.patch`, ... keeping each multi-file chunk at `<= 700` lines and `<= 40 KB (40,960 bytes)` aligned on file boundaries (avoiding unnecessary multi-turn `read_file` pagination). Do not split single oversized files with custom part headers; place an oversized single file in its own chunk and rely on Antigravity `read_file`'s native `ByteOffset` pagination.
5.  **Manifest generation:** Write `<artifactDir>/review-index.md` containing:
    *   Base ref, active `--spec` path and `--phase` scope (if provided).
    *   Verification status block (exact command, exit code, duration, output tail, or `Verification: NOT RUN`).
    *   File-path manifest listing `AGENTS.md` (if present), linked `--spec`, bounded ADR files (`docs/DECISIONS.md`, `docs/adr/README.md`, or up to 5 files under `docs/adr/`/`docs/adrs/`), existing directory contracts (`EGM.md`, or `README.md` containing `## Interface` or `## Subdirectories` headings) in touched directories and ancestors up to repo root, any skipped sensitive/EGM scratch files, and all changed/untracked files.
    *   Total changed files/lines/bytes and the ordered list of `review-chunk-NN.patch` files with exact line and byte counts.

### 5. Fresh-Context Diff Review (`loom-review`, `agents/loom-reviewer.md`, Repo Reviewer Contract)

```mermaid
sequenceDiagram
    participant Caller as loom-work / User
    participant Rev as loom-review Skill
    participant Bundle as hooks/review_bundle.py
    participant Art as {artifactDir}/review-index.md + chunks
    participant Sub as loom-reviewer (read_file, send_message)
    participant Repo as Repo Reviewer (replace / augment)

    Caller->>Rev: Invoke review (base, optional spec/phase)
    Rev->>Rev: Confirm invoke_subagent available (halt if absent)
    Rev->>Bundle: Build deterministic manifest, run verify once, chunk diffs
    Bundle-->>Art: Write review-index.md + review-chunk-NN.patch
    alt AGENTS.md declares "loom-reviewer: replace {agent}"
        Rev->>Repo: Pass review-index.md + spec/phase scope
        Repo-->>Rev: Findings (normalized to Blocker / Major / Nit)
    else Default (plus optional "augment {agent}" in parallel)
        Rev->>Sub: Read review-index.md and every listed chunk
        opt AGENTS.md declares "loom-reviewer: augment {agent}"
            Rev->>Repo: Run narrow audit in parallel
            Repo-->>Rev: Normalized findings
        end
        Sub-->>Rev: 4 checklist lines + structured findings
    end
    Rev->>Rev: Verdict line per reviewer (max 2 fix loops; escalate residuals)
```

**`agents/loom-reviewer.md` contract:**

*   Frontmatter: `name: loom-reviewer`, `description` (1-line summary), `subagent: true`, `mainAgent: false`, `tools: [read_file, send_message]`.
*   Inline rubric (no separate `review-rubric.md`) covering correctness/edge cases, security boundaries, dead code/unused additions, behavioral/failure-mode/regression tests (without requiring test-first ordering or mock-heavy unit tests), spec/ADR conformance (scoped to active `--phase` plus cross-phase invariants when set), and doc sync (including any listed EGM directory contracts).
*   Prompt rule: read `<artifactDir>/review-index.md` and every listed chunk (using `ByteOffset` pagination on any oversized single-file chunk) before issuing a verdict; report `Verification: NOT RUN` or failing `verify` exit codes in the verdict rather than approving unverified changes.
*   Emit 4 explicit pass/fail lines (`Correctness/Security`, `Tests`, `Spec/ADR`, `Docs Sync`) followed by structured findings (`Blocker | Major | Nit`, `Location: path:line`, `Finding`, `Required Fix`).
*   Untouched external callers are outside `read_file` discovery; deterministic compile/typecheck/tests own repo-wide caller safety, and the reviewer flags `"unverified external callers"` whenever a public signature changes without covering tests or caller references.

**Harness, failure, waiver, and loop-cap invariants:**

*   If standalone `loom-review` sees a diff touching only design docs under `docs/designs/`, recommend `/egm:egm-review <path>` (or `/egm:egm-review-loop`) for prose spec critique, while still allowing a diff check if requested.
*   If `invoke_subagent` is unavailable, `loom-review` halts and notifies the user instead of running a same-context self-review.
*   `Verification: NOT RUN` waiver gating is handled inside `loom-review` (with zero CLI flags or manifest fields): `loom-review` blocks `APPROVE` unless the user explicitly waives verification in chat.
*   Forbid `APPROVE` if `verify` exited non-zero or if any dispatched reviewer errors, times out, returns unparseable output, or names a missing agent.
*   Enforce a skill-prompt cap of `max_fix_loops = 2` inside `loom-review` (displayed as `Fix loop 1/2` / `Fix loop 2/2`). Each `Blocker`/`Major` finding must either be fixed or explicitly escalated to the user with checkable code/spec evidence (matching EGM's `egm-resolve` discipline—never silently dropped or retried without addressing the cited finding), and any residual findings after pass 2 escalate to the user.

**Repo reviewer `replace` / `augment` contract (declared in `AGENTS.md`):**

*   **`loom-reviewer: replace <agent>`** (for repo reviewers covering correctness, security, tests, spec conformance, and doc sync, such as `vein-reviewer`): runs instead of `loom-reviewer` so reviews avoid duplicate diff ingestion. `loom-review` still runs `review_bundle.py` first and passes `<artifactDir>/review-index.md`.
*   **`loom-reviewer: augment <agent>`** (for narrow diff-scoped auxiliary reviewers): runs in parallel alongside `loom-reviewer`. (Whole-repository auditors such as `mold-auditor` stay on demand via `mold-audit`.)
*   **Severity normalization:** Map `Critical -> Blocker`, `Recommended -> Major`, `Hygiene -> Nit` into one concise verdict line per dispatched reviewer (`<agent>: APPROVE | CHANGES REQUESTED — Blocker: N | Major: N | Nit: N`).
*   **Precedence:** Approved spec, repo `AGENTS.md`/ADRs, and repo reviewers outrank Loom's generic rubric.
*   **Tool-isolation boundary:** Tool-enforced read-only isolation (`[read_file, send_message]`) applies to `loom-reviewer`. Repo reviewers (`vein-reviewer`, custom `augment` agents) retain their own declared tools (prompt-level read-only), and `loom-review` distinguishes tool-enforced from prompt-level isolation in its status line.

### 6. `PreToolUse` Git/GitHub Pre-Execution Guardrail (`hooks/git_guard.py`)

`git_guard.py` is a local pre-execution guardrail against common agent mistakes; remote GitHub rulesets (`required approvals = 0` for solo `pr-only` repos, with admin bypass disabled) serve as the remote server-side enforcement boundary.

**Fail-open cushioned POSIX shim in `.agents/hooks.json`:**

```json
{
  "loom-git-guard": {
    "PreToolUse": [
      {
        "matcher": "run_command",
        "hooks": [
          {
            "type": "command",
            "command": "sh -c 'H=\"$HOME/.gemini/config/plugins/loom/hooks/git_guard.py\"; if [ -f \"$H\" ] && command -v python3 >/dev/null 2>&1; then OUT=\"$(python3 \"$H\")\"; RC=$?; if [ $RC -eq 0 ] && [ -n \"$OUT\" ]; then printf \"%s\\n\" \"$OUT\"; else printf \"[loom] warning: git_guard.py exited %d; allowing command\\n\" \"$RC\" >&2; printf \"{\\\"decision\\\":\\\"allow\\\"}\\n\"; fi; else printf \"[loom] warning: git_guard.py or python3 missing; allowing command\\n\" >&2; printf \"{\\\"decision\\\":\\\"allow\\\"}\\n\"; fi'",
            "timeout": 5
          }
        ]
      }
    ]
  }
}
```

**Hook Wire Schema & Execution Contract:**

*   **`stdin` JSON payload (Antigravity `PreToolUse`):** Ignore non-`run_command` tool calls (`toolCall.name != "run_command"` -> `allow`). Extract the shell command from `toolCall.args.CommandLine` (fallback `toolCall.args.command`). Extract initial working directory from `toolCall.args.Cwd` / `toolCall.args.cwd` when present, falling back to top-level `payload["cwd"]` (never assuming `os.getcwd()` is the repo root, since Antigravity may launch hooks with `cwd=.agents/`).
*   **`stdout` JSON payload:** Emit `{"decision":"allow"}` on allow, or `{"decision":"ask"|"deny","reason":"[loom:<rule-id>] ... (config: <path>). Safe alternative: ..."}` on ask/deny.
*   **Exit codes & exception safety:** Exit `0` in `stdin` hook mode and in `--check "<cmd>"` mode whenever valid decision JSON is printed (exit non-zero only on CLI usage error). Wrap `main()` in a top-level exception handler that logs a warning to `stderr` and fails open (`{"decision":"allow"}`, exit `0`). Apply a 2-second timeout on every `git` subprocess call.

**Parsing pipeline (reusing `mold/src/commands/hook.rs` and `vein`'s `guard-git-main.py` patterns with identified bugs fixed):**

1.  Read hook payload JSON from `stdin`. If hook `stdin` itself is malformed JSON, emit a `stderr` warning and fail open (`allow`) so harness payload changes do not block all shell commands.
2.  Fast-path `allow` if the raw command contains neither `git` nor `gh`.
3.  Recursively extract `sh -c`, `bash -c`, and `zsh -c` scripts up to depth 3, split segments on top-level `;`, `&&`, `||`, `|`, and newlines (quote- and heredoc-aware), tokenize with quote-masking (on an unclosed quote, mask from the opening quote to EOF and tokenize the unquoted prefix—never falling back to naive regex), honor `--` option termination so subsequent arguments stay positional, and strip leading env assignments plus `env`, `command`, and `sudo` wrappers.
4.  Evaluate **every** parsed segment and apply severity precedence **`deny > ask > allow`** across the full command (so `git reset --hard && git push --force origin main` returns `deny`, never short-circuiting on `ask`).
5.  Only after confirming a parsed segment invokes `git` or `gh`, resolve repo root via `git rev-parse --show-toplevel` (2s timeout, cached per `cwd` within the invocation).
6.  Track `cd <dir>` and `git checkout/switch <branch>` across chained segments so `git checkout main && git push` or `git switch main && git commit` checks against the target branch rather than stale pre-command `HEAD`.
7.  Handle `git` global flags (`-C`, `-c`, `--git-dir`, `--work-tree`, `--namespace`), `git push` value flags (`-o`, `--push-option`, `--repo`, `--receive-pack`, `--exec`), combined short flags (`-fu`, `-fn`), refspec normalization (zero hardcoded usernames or `main`-only text), and `gh` global flags (`-R`/`--repo`).
8.  Load `<repo-root>/.agents/workflow.json`:
    *   If missing: return `allow` (non-opted-in repo).
    *   If malformed JSON or `schema_version > 1`: return `allow` for read-only `git` commands (`status`, `diff`, `log`, `show`, `rev-parse`, `ls-files`, `remote -v`, and read-only `branch`) and `deny` (`[loom:invalid-config]`) for mutating commands.

**Command-vs-Policy Truth Table:**

| Command Pattern | `pr-only` | `direct-allowed` | Rule ID |
| :--- | :--- | :--- | :--- |
| Non-`git`/non-`gh` command | `allow` | `allow` | — |
| Read-only `git` (`status`, `diff`, `log`, `show`, `rev-parse`, `ls-files`, `remote -v`, read-only `branch`) even on malformed config | `allow` | `allow` | — |
| `git push --dry-run` / `-n` / `-fn`, `git clean -n` / `--dry-run` | `allow` | `allow` | — |
| Quoted strings in commit messages or PR bodies mentioning guarded commands | `allow` | `allow` | — |
| `git push --force-with-lease` / `-f` on non-protected feature branch | `allow` | `allow` | — |
| `git commit` while effective `HEAD` is protected branch (incl. chained `git checkout/switch <protected> && git commit`) | `deny` | `allow` | `loom:commit-protected` |
| `git push` (normal) targeting protected branch (bare on effective protected, explicit refspec, `HEAD:<protected>`, chained switch) | `deny` | `allow` | `loom:push-protected` |
| `git push` force (`-f`/`--force`/`--force-with-lease`/`--force-if-includes`/`+refspec`) targeting protected branch | `deny` | `deny` | `loom:force-push-protected` |
| `git push --delete <protected>`, `-d <protected>`, or `:<protected>` | `deny` | `deny` | `loom:delete-protected` |
| `git push --all` or `git push --mirror` | `deny` | `deny` | `loom:push-all-mirror` |
| `git branch -D <protected>` or `git branch -f <protected>` | `deny` | `deny` | `loom:delete-protected-branch` |
| `git tag -f` / `--force` / `git push --tags --force` / `git push <remote> :refs/tags/*` / `+refs/tags/*` | `deny` | `deny` | `loom:mutate-tag` |
| `gh pr merge` (all invocations, incl. `--admin`, `--squash`, `--auto`, `-R`/`--repo`, wrappers) | `deny` | `deny` | `loom:pr-merge` |
| Mutating `gh api ...pulls/<n>/merge` (`-X PUT`, `--method PUT`, `-f`/`-F`/`--input`, or any non-`GET` method) | `deny` | `deny` | `loom:api-merge` |
| `git reset --hard` | `ask` | `ask` | `loom:reset-hard` |
| `git clean` with `-f` / `--force` (incl. combined `-fd`, `-fx`) | `ask` | `ask` | `loom:clean-force` |
| `git checkout -- .` / `git checkout .` / `git restore .` / `git restore --worktree .` | `ask` | `ask` | `loom:discard-worktree` |

**CLI modes:**

*   Default (`stdin`): Antigravity `PreToolUse` hook mode, outputting decision JSON and exiting `0`.
*   `--init [--cwd <dir>] [--policy pr-only|direct-allowed]`: merges `"loom-git-guard"` into `.agents/hooks.json` (preserving `Stop`, `PostToolUse`, and all other `PreToolUse` entries), creates starter `.agents/workflow.json` if absent, appends `*_DRIFT_REPORT.md` to `.gitignore`, notes Mold coexistence when Mold hooks/auditor are detected, prints the `<= 3`-line `AGENTS.md` pointer plus a read-only solo-safe GitHub ruleset check command (`required approvals = 0`; 403/404 treated as informational), and prints a 1-line tip mentioning `/egm:egm-bootstrap` (with `target_filename="EGM.md"` option) when no `docs/designs/` directory is detected.
*   `--check "<cmd>" [--cwd <dir>]`: prints the exact decision JSON and exits `0` (non-zero only on CLI usage error).

### 7. Complementary Coexistence with `mold`

*   **Non-destructive hook merge (`mold/src/commands/add.rs`, `scaffold.rs`, & `scaffold/templates.rs`):** `merge_managed_hooks` is shared across `mold init`, `mold upgrade`, and `mold add safety-hooks`, so adding or refreshing Mold hooks in a Loom-opted-in repo preserves `"loom-git-guard"` and all custom hooks.
*   **Automatic git deferral (`mold/src/commands/hook.rs`):** `mold hook pre-tool` resolves `toolCall.args.Cwd` / `payload["cwd"]` (and tracks `cd` / `git -C` per segment), walking ancestors (stopping at `.git`) to check for `.agents/workflow.json`. When present, Mold defers `git push --force` and `git reset --hard` to Loom while keeping Terraform, Drizzle, SQLx, and Docker volume destruction guards active; standalone Mold repos without Loom retain full git protection.
*   **Clean reviewer boundary:** `mold-auditor` is a whole-repository standards auditor (`mold audit --project . --json`) kept on demand via `mold-audit`, while `loom-review` handles per-PR diff reviews.

## Alternatives Considered

### Alternative A: Dedicated Planning Skill and Issue-Tree Synchronization

*   **Pros:** Provides an explicit GitHub issue board and `Depends on: #<n>` graph for every phase of an EGM specification.
*   **Cons:** Overlaps with `/plan` (Antigravity's built-in planning command) and EGM's phased `## Detailed Implementation Plan`, adds manual issue-tracking overhead when implementing specs directly, and injects custom tracking tables into EGM-managed documents.
*   **Reason for Rejection:** Approved EGM specs are implemented directly phase by phase; stamping `Spec: docs/designs/<slug>.md#<phase>` in commit and PR footers provides git-history traceability without forcing issue trees.

### Alternative B: Cross-Stack SemVer Release Skill and Config

*   **Pros:** Centralizes a SemVer bump-PR and annotated-tag checklist inside Loom.
*   **Cons:** Occupies a permanent global skill slot that stays idle in continuous-deploy web apps and cannot express stack-specific release mechanics (such as `vein`'s Blood `pub const VEIN_VERSION`, Go `go-release`, or Rust/JS workspace lockfiles).
*   **Reason for Rejection:** Agents follow stack-specific release steps kept in each library repo's `AGENTS.md`, linked release doc, or CI workflow.

### Alternative C: Global Onboarding Skill vs. Single `/loom` Router Skill

*   **Pros:** A global `loom-init` skill gives an explicit slash command for repo setup; collapsing everything into one `/loom` router saves an extra global prompt slot.
*   **Cons:** Onboarding runs roughly once per repo lifetime yet consumes global prompt budget in every session, and LLM-driven JSON editing is more error-prone than deterministic Python. Collapsing to one `/loom` router saves only one slot while blurring the trigger boundary between "implement and ship" (`loom-work`) and "review-only" (`loom-review`).
*   **Reason for Rejection:** Two global skills (`loom-work`, `loom-review`) plus deterministic `python3 hooks/git_guard.py --init` balances skill budget savings with unambiguous trigger intent.

### Alternative D: Two Separate Reviewer Agents (Code + Spec) or Parameterized 2-Lens Dispatch

*   **Pros:** Separates code critique from spec-conformance critique into isolated subagent contexts.
*   **Cons:** Doubles prompt/file maintenance and duplicates diff ingestion across two fresh-context subagents, and introduces an arbitrary LOC threshold plus cross-axis tiebreaking rules.
*   **Reason for Rejection:** One self-contained `agents/loom-reviewer.md` with 4 mandatory checklist lines (`Correctness/Security`, `Tests`, `Spec/ADR`, `Docs Sync`) paired with one-phase-per-PR scoping handles both axes without duplicate diff ingestion.

### Alternative E: Additive-Only Repo Reviewers Without `replace` Mode

*   **Pros:** Uses one uniform dispatch path where Loom's reviewer always runs.
*   **Cons:** Doubles reviewer token usage by running overlapping reviews in repos like `vein`, whose `vein-reviewer` already audits EGM specs, ADRs, security boundaries, tests, and doc sync.
*   **Reason for Rejection:** Supporting `loom-reviewer: replace <agent>` alongside `augment <agent>` in `AGENTS.md` eliminates duplicate diff ingestion while keeping narrow auditors available.

### Alternative F: Zero-Config Hook Args, Monolithic `workflow.json`, or Hook-Only JSON Without `review_bundle.py`

*   **Pros:** Hook CLI args eliminate `.agents/workflow.json`; a multi-section JSON puts all repo settings in one structured file; hook-only JSON avoids writing `hooks/review_bundle.py`.
*   **Cons:** Hook CLI args cannot hold machine-executed `verify` commands; a multi-section JSON duplicates `AGENTS.md` prose and causes drift (observed between `vein/.agents/workflow.md` and `vein/AGENTS.md`); omitting `review_bundle.py` leaves the same-context implementer agent curating patches that can miss untracked files or `read_file` pagination boundaries.
*   **Reason for Rejection:** Restricting `.agents/workflow.json` to script-read fields (`schema_version`, `branch_policy`, `protected_branches`, optional `default_branch`, optional `verify`) paired with `hooks/review_bundle.py` removes dual-config drift while ensuring script-generated, untruncated review evidence.

### Alternative G: File-Count-Based Fast Path (`<= 2 files`) Review Bypass

*   **Pros:** Simple numeric threshold that is easy to evaluate at a glance.
*   **Cons:** Skips fresh-context review on high-risk 1-file auth, SQL, crypto, or concurrency edits while requiring full review on low-risk multi-file documentation or comment typo fixes.
*   **Reason for Rejection:** Gating review bypass on change type (docs, comments, typos, formatting only) ensures every logic, behavior, or security edit receives fresh-context review regardless of file count.

### Alternative H: Standalone Methodology Reference Files (TDD, Debugging, Slicing, Review Rubric)

*   **Pros:** Separates methodology advice into modular reference essays.
*   **Cons:** Adds extra `read_file` tool calls for short checklists, encourages test-first mock churn, and duplicates rules needed inside `loom-work` or `agents/loom-reviewer.md`.
*   **Reason for Rejection:** Inlining the 4-line bug-reproduction rule, EGM phase-per-PR rule, and reviewer rubric keeps only `references/pr-format.md` and repo-agnostic `references/docs-sync.md` as separate files.

### Alternative I: Feature-Branch `--force-with-lease` `ask` Prompts and Extra Guardrail Diagnostics

*   **Pros:** Adds confirmation prompts on feature-branch force pushes and extra CLI diagnostic flags.
*   **Cons:** Prompts on non-protected solo feature-branch rebases cause repeated confirmation prompts, and extra diagnostic subcommands expand maintenance surface beyond what `--check` and `hooks/test_git_guard.py` cover.
*   **Reason for Rejection:** Reserving `ask` prompts for unrecoverable local wipes (`reset --hard`, `clean -f`, `checkout -- .`, `restore .`) and keeping CLI modes minimal keeps `git_guard.py` focused and predictable.

### Alternative J: Installing Full or Selective `mattpocock/skills`, Wrapping `/egm:egm-*`, or Merging into `mold`

*   **Pros:** Reuses upstream packs without adapting, offers one `/loom-*` command namespace, or consolidates personal plugins into one repo.
*   **Cons:** Full-pack installation of [mattpocock/skills](https://github.com/mattpocock/skills) loads 27 skills (20 Engineering, 7 Productivity) into Antigravity's already-evicting global skill budget. Even selective installation of 2–3 skills (`code-review`, `pr`, `implement`) via `skills.sh` still lacks Antigravity `PreToolUse` git guardrails, deterministic `review_bundle.py` verification/chunking, `replace`/`augment` repo-reviewer overrides, and EGM phase/contract integration (and `code-review` duplicates diff ingestion across two parallel subagents). Core `egm` skills set `disable-model-invocation: true`, blocking wrapper skills. Merging into `mold` drags Next.js/Rust/Terraform skills and Cargo build requirements into Go, Blood, and non-Mold repositories.
*   **Reason for Rejection:** Keeping Loom standalone with 2 focused skills, adapted PR formatting, and unwrapped EGM integration preserves single-purpose plugins and keeps global prompt usage minimal.

### Alternative K: Compiled Rust/Blood CLI Binary or Pure POSIX Shell for Hook Scripts

*   **Pros:** Lower per-invocation startup latency (Rust/Blood) or zero Python dependency (POSIX shell).
*   **Cons:** Blood (`v0.0.23`) is pre-1.0 with evolving toolchain APIs; Rust Cargo auto-rebuild risks exceeding the 5-second `PreToolUse` timeout on first run or after edits; POSIX shell string matching is unsafe for JSON payloads, quote-masking, refspecs, and option termination.
*   **Reason for Rejection:** Zero-dependency Python 3.9+ stdlib runs on macOS `/usr/bin/python3` with zero build step and stays directly editable through the plugin symlink.

## Non-Functional Requirements

*   **Security & Isolation:**
    *   `agents/loom-reviewer.md` enforces read-only isolation at the tool layer (`tools: [read_file, send_message]`). Repo overrides (such as `vein-reviewer`) retain their own declared tools (prompt-level read-only), and `loom-review` distinguishes tool-enforced from prompt-level isolation.
    *   Remote GitHub rulesets (`required approvals = 0`, required PRs, CI checks, linear history, admin bypass disabled) serve as the remote server-side enforcement boundary; `hooks/git_guard.py` is a local pre-execution guardrail, not an adversarial sandbox.
    *   `hooks/git_guard.py` fails open (`allow`) with a `stderr` warning when `~/.gemini/config/plugins/loom` or `python3` is missing, when hook `stdin` JSON is malformed, or when the script exits non-zero / raises an uncaught exception. Once running, malformed `.agents/workflow.json` or `schema_version > 1` allows read-only `git` commands (`status`, `diff`, `log`, `show`, `rev-parse`, `ls-files`, `remote -v`, read-only `branch`) while denying mutating commands (`[loom:invalid-config]`).
    *   `hooks/review_bundle.py` never writes `os.environ` values into generated artifacts, skips untracked `.env*`, `*.pem`, and `*.key` filenames (listing skipped files in `review-index.md`), and relies on `.gitignore` and clean `verify` command output rather than regex secret redaction.
*   **Performance & Token Economics:**
    *   Ambient global metadata stays at **2 skills + 1 agent** with concise 1-line descriptions.
    *   Target macOS latency for `hooks/git_guard.py`: `< 250ms` wall-clock end-to-end on `git`/`gh` commands (caching `git rev-parse` per `cwd` within one invocation, inside the 5-second `PreToolUse` timeout).
    *   `hooks/review_bundle.py` runs `verify` once authoritatively per review pass and groups diffs into file-boundary chunks at `<= 700` lines / `40 KB (40,960 bytes)` so reviewers avoid unnecessary multi-turn pagination.
    *   Single-pass `loom-reviewer` and `replace` mode for `vein-reviewer` avoid duplicate diff ingestion compared to running two overlapping reviewers.
*   **Compatibility, Upgrades, & Rollback:**
    *   Both `hooks/git_guard.py` and `hooks/review_bundle.py` use Python 3.9+ stdlib only (macOS `/usr/bin/python3` compatible, zero pip packages, zero compile step).
    *   Because `~/.gemini/config/plugins/loom` is a live symlink shared by all opted-in repos, `schema_version: 1` ignores unknown keys to stay backward-compatible, and both `hooks/test_git_guard.py` and `hooks/test_review_bundle.py` must pass before committing edits to live scripts.
    *   Per-repo opt-in is reversible: remove `"loom-git-guard"` from `.agents/hooks.json` (deleting the file only if `{}`), delete `.agents/workflow.json`, and remove the `<= 3`-line Loom pointer from `AGENTS.md`.

## Risks & Mitigations

| Risk / Limit | Impact | Mitigation |
| :--- | :--- | :--- |
| Live-symlink edit breakage in `hooks/git_guard.py` | Uncommitted syntax error breaks `PreToolUse` hook across all opted-in repos simultaneously. | POSIX shim captures exit code/output and fails open (`allow`) with a `stderr` warning; optionally point `~/.gemini/config/plugins/loom` at a clean `main` git worktree. |
| LLM Fast Path misclassification | Doc-only bypass skips `loom-reviewer` on an edit with hidden behavioral impact (e.g., doc-test or CI config). | Gate Fast Path on change type (docs, comments, typos, formatting only), report skipped review explicitly, and preserve human PR review before merge. |
| Upstream harness or sibling-plugin drift | Changes to Antigravity `PreToolUse` JSON schema, `read_file` limits, or EGM scratch filenames degrade behavior. | Fail open on malformed hook `stdin` JSON; rely on `read_file` native pagination for oversized single files; scope EGM scratch exclusions to an exact repo-root list. |
| Large diff / lockfile reviewer token ceiling | Very large diffs or lockfile updates produce many chunks and strain reviewer context windows. | Scope EGM work to one phase per PR; rely on `review-index.md` chunk byte/line counts so reviewers and humans can spot oversized diffs early. |
| Mold `Stop` hook auto-formatting after review approval | Mold's `stop-verify-fast` formats touched files at turn end (`NO_TOOL_CALL`), which can mutate files after `loom-review` approved the diff if formatting ran late. | Run fast formatting before `loom-review` inside `loom-work`, keeping Mold `Stop` on turn-end fast checks and `.agents/workflow.json` `verify` on the authoritative pre-PR gate. |

## Additional Resources

*   Installed `egm` plugin: `~/.gemini/config/plugins/egm/` (`docs/getting_started.md`, `skills/egm-bootstrap/SKILL.md`, `skills/egm-brainstorm/SKILL.md`, `skills/egm-draft/references/design_doc.md`, `skills/egm-review/SKILL.md`, `skills/egm-review-loop/SKILL.md`, `skills/egm-resolve/SKILL.md`, `skills/egm-drift-report/SKILL.md`)
*   Installed `github` plugin: `~/.gemini/config/plugins/github/skills/github/SKILL.md`
*   Existing `mold` plugin reference: `/Users/klausle/workspace/mold/` (`plugin.json`, `src/commands/hook.rs`, `src/commands/add.rs`, `skills/mold-init/resources/templates/hooks.json.tmpl`)
*   Existing `vein` initial target source: `/Users/klausle/workspace/vein/` (`AGENTS.md`, `ROADMAP.md`, `cmd/vein-cli/main.blood`, `.github/workflows/release.yml`, `.github/pull_request_template.md`, `docs/designs/README.md`, `.agents/workflow.md`, `.agents/hooks.json`, `.agents/hooks/guard-git-main.py`, `.agents/skills/vein-workflow/SKILL.md`, `.agents/skills/vein-dev/SKILL.md`, `.agents/agents/vein-reviewer.md`)
*   Adapted PR format inspiration (MIT): [mattpocock/skills](https://github.com/mattpocock/skills)

## Future Improvements

*   **Optional parameterized `Lens: code | spec` dispatch:** Reintroduce parallel 2-lens dispatch using the single `agents/loom-reviewer.md` file only if single-pass review misses spec drift in practice.
*   **Optional call-site grep enrichment:** Extend `hooks/review_bundle.py` to bundle call-site references for modified public symbols when `read_file`-only external-caller blindness causes real misses.

--------------------------------------------------------------------------------

## Detailed Implementation Plan

Implementation proceeds in two ordered phases: **Phase 1** builds and verifies the 14-file standalone Loom plugin at `/Users/klausle/workspace/loom/` and symlinks it into `~/.gemini/config/plugins/loom`; **Phase 2** updates `/Users/klausle/workspace/mold/` so Mold and Loom coexist cleanly without hook overwrites or duplicate git prompts.

### Target Files to Create/Modify

#### Phase 1: Standalone Loom Plugin (`/Users/klausle/workspace/loom/` — 14 files + 1 symlink; zero global `rules/AGENTS.md` or `hooks.json`)

##### 1. `/Users/klausle/workspace/loom/plugin.json` (Create)

*   **Type / Scope:** Antigravity Plugin Manifest
*   **Proposed Changes:** Define valid Antigravity top-level fields only (omitting `$schema` and unknown fields): `name: "loom"`, `displayName: "Loom"`, `version: "0.1.0"`, `description`, `author: {"name": "Khanh Le", "url": "https://github.com/lednhatkhanh"}`, `repository: "https://github.com/lednhatkhanh/loom"`, and 2 `suggestedPrompts` covering `loom-work` and `loom-review`.

##### 2. `/Users/klausle/workspace/loom/README.md` (Create)

*   **Type / Scope:** User Documentation (not loaded into agent context)
*   **Proposed Changes:** Document installation (`ln -s /Users/klausle/workspace/loom ~/.gemini/config/plugins/loom`), the four-plugin ownership table (`egm`, `github`, `mold`, `loom`), the one-time opt-in command (`python3 ~/.gemini/config/plugins/loom/hooks/git_guard.py --init`), `AGENTS.md` `loom-reviewer: replace|augment <agent>` syntax, clean Mold coexistence (non-destructive hook merge, automatic git deferral, turn-end vs. pre-PR verify split), solo-safe GitHub ruleset setup (`required approvals = 0`), and the 3-step per-repo uninstall path.

##### 3. `/Users/klausle/workspace/loom/LICENSE` (Create)

*   **Type / Scope:** Repository License
*   **Proposed Changes:** Add the MIT license for Loom's original content (`Khanh Le`).

##### 4. `/Users/klausle/workspace/loom/THIRD_PARTY_NOTICES.md` (Create)

*   **Type / Scope:** Third-Party License Attribution
*   **Proposed Changes:** Include the verbatim MIT copyright (`Copyright (c) 2026 Matt Pocock`) and permission notice from [mattpocock/skills](https://github.com/mattpocock/skills), scoping attribution to the retained adapted file (`references/pr-format.md`, adapted from `skills/engineering/pr/SKILL.md`, commit `558baad362af1352fb24c7998d758ba15ed8d581`, `2026-12-28`). Keep skill files free of per-file license blocks.

##### 5. `/Users/klausle/workspace/loom/.gitignore` (Create)

*   **Type / Scope:** Git Ignore Rules
*   **Proposed Changes:** Ignore Python bytecode (`__pycache__/`, `*.pyc`), OS metadata (`.DS_Store`), and ad-hoc EGM drift reports (`*_DRIFT_REPORT.md`).

##### 6. `/Users/klausle/workspace/loom/hooks/git_guard.py` (Create)

*   **Type / Scope:** Zero-Dependency Python 3.9+ `PreToolUse` Guardrail & Init Script (stdlib only)
*   **Proposed Changes:** Implement Technical Plan Section 6 with three CLI modes:
    *   **Hook wire schema & safety:** Ignore non-`run_command` tool calls (`toolCall.name != "run_command"` -> `allow`). Extract command from `toolCall.args.CommandLine` (fallback `toolCall.args.command`) and `cwd` from `toolCall.args.Cwd` / `toolCall.args.cwd` (fallback `payload["cwd"]`). Emit `{"decision":"allow"}` or `{"decision":"ask"|"deny","reason":"[loom:<rule-id>] ..."}` and exit `0`. Fail open (`allow`) with a `stderr` warning on malformed `stdin` JSON or uncaught exceptions; enforce 2-second timeouts on `git` subprocess calls.
    *   **Parsing & precedence:** Fast-path `allow` when neither `git` nor `gh` appears. Recursively extract `sh -c`/`bash -c`/`zsh -c` up to depth 3; split segments with quote/heredoc awareness; tokenize with quote-masking (mask unclosed quotes to EOF and tokenize the unquoted prefix); honor `--` option termination; strip leading env assignments and `env`/`command`/`sudo` wrappers; handle `git` global flags (`-C`, `-c`, `--git-dir`, `--work-tree`, `--namespace`), `git push` value flags, combined short flags (`-fu`, `-fn`), and `gh -R`/`--repo`; track `cd <dir>` and `git checkout/switch <branch>` across chained segments; evaluate all segments with `deny > ask > allow` precedence.
    *   **Config & rules:** Cache `git rev-parse --show-toplevel` per `cwd` after confirming a `git`/`gh` segment. Load `<repo-root>/.agents/workflow.json` (`allow` if absent; ignore unknown keys in `schema_version: 1`; default omitted `branch_policy` to `"pr-only"`; allow read-only `git` commands `status`/`diff`/`log`/`show`/`rev-parse`/`ls-files`/`remote -v`/read-only `branch` and deny mutating commands with `[loom:invalid-config]` on malformed JSON or `schema_version > 1`). Enforce every row of Section 6's Truth Table (including unconditional `gh pr merge` `deny`, mutating `gh api ...pulls/<n>/merge` `deny`, `git push -d`, and tag force/delete), emitting parameterized repo-agnostic messages containing `[loom:<rule-id>]`, resolved config path, and safe alternative.
    *   **`--init [--cwd <dir>] [--policy pr-only|direct-allowed]`:** Merge `"loom-git-guard"` (using the cushioned `stderr`-warning fail-open POSIX shim) into `.agents/hooks.json` preserving all existing entries (`Stop`, `PostToolUse`, other `PreToolUse` hooks); write starter `.agents/workflow.json` (`schema_version: 1`, `"verify": null`) if absent; append `*_DRIFT_REPORT.md` to `.gitignore`; note Mold coexistence when Mold hooks are detected (keeping `mold-auditor` on demand via `mold-audit`); print the `<= 3`-line `AGENTS.md` pointer plus a read-only solo-safe GitHub ruleset check command (`required approvals = 0`; 403/404 treated as informational); print a 1-line tip mentioning `/egm:egm-bootstrap` (with `target_filename="EGM.md"` option) when no `docs/designs/` directory exists.
    *   **`--check "<cmd>" [--cwd <dir>]`:** Print exact decision JSON and exit `0` (non-zero only on CLI usage error).

##### 7. `/Users/klausle/workspace/loom/hooks/test_git_guard.py` (Create)

*   **Type / Scope:** `unittest` Suite (Python 3.9+ stdlib, `tempfile.TemporaryDirectory`)
*   **Proposed Changes:** Verify every Truth Table rule and edge case:
    *   Both `pr-only` and `direct-allowed` policies across protected-branch commit/push, force-push, `-d`/`--delete`, `--all`/`--mirror`, `git branch -D/-f`, tag force/delete, chained `git checkout/switch main && git commit/push`, and local wipes (`ask`).
    *   Unconditional `gh pr merge` (`deny`, incl. `--squash`, `--auto`, `--admin`, `-R owner/repo`), mutating `gh api -X PUT ...pulls/1/merge` (`deny`), and read-only `gh api ...pulls/1/merge` (`allow`).
    *   Cross-segment `deny > ask > allow` precedence (`git reset --hard && git push --force origin main` -> `deny`), `--` option termination, combined `-fu`/`-fn`, unclosed quotes, quoted commit/PR bodies (`allow`), and non-protected feature-branch `--force-with-lease` (`allow`).
    *   `toolCall.args.Cwd` precedence over `payload["cwd"]` and invocation with `cwd=.agents/`.
    *   Malformed `.agents/workflow.json` allowing read-only `git` commands (`status`, `diff`, `branch --show-current`, `ls-files`) while denying `git push`; `schema_version: 2` deny; unknown-key tolerance in `schema_version: 1`.
    *   Fail-open with `stderr` warning on malformed hook `stdin`, missing script in POSIX shim, and crashing script (non-zero exit / empty output) in POSIX shim.
    *   `--check` exit `0` + JSON output, and `--init` non-destructive merge preserving `Stop`, `PostToolUse`, and `mold` `PreToolUse` entries while printing the `mold` warning.

##### 8. `/Users/klausle/workspace/loom/hooks/review_bundle.py` (Create)

*   **Type / Scope:** Zero-Dependency Python 3.9+ Deterministic Review Bundler (stdlib only)
*   **Proposed Changes:** Implement Technical Plan Section 4 (`[--out <artifactDir>]`, `[--cwd <dir>]`, `[--base <ref>]`, `[--spec <path>]`, `[--phase "<label>"]`, `[--verify-timeout <seconds>]`):
    *   Resolve repo root from `--cwd` (or current directory), load `.agents/workflow.json` if present (zero-config fallback when absent), and resolve base ref as `--base`, else `origin/<default_branch>` when that ref exists, else `<default_branch>`.
    *   Validate `--out` is outside the git working tree (default `tempfile.mkdtemp(prefix="loom-review-")`), run `mkdir -p`, and delete stale `review-chunk-*.patch` files before writing.
    *   Execute configured `verify` string once via `subprocess.run(..., shell=True, cwd=repo_root, timeout=verify_timeout)` (default 600s), merging stdout/stderr and capping the output tail at 100 lines / 8 KB. Always exit `0` after recording command, exit code, duration, and output tail (or `Verification: NOT RUN (no verify command configured)` when omitted) into `review-index.md`.
    *   Handle empty diffs and unborn `HEAD`; collect `git diff --merge-base <base>`, `git diff --stat`, and branch commit subjects; generate untracked non-ignored file patches via `git diff --no-index -- /dev/null <file>` (native binary handling). Skip untracked `.env*`, `*.pem`, `*.key` files and the exact 10-entry repo-root EGM scratch allowlist from Section 4 (`concepts_brief.md`, `design_draft.md`, `zoom_out_report.md`, `comprehension_report.md`, `critic_report.md`, `intermediate_zoom_out_report.md`, `implementation_readiness_report.md`, `consolidated_review_report.md`, `goldfish_review_report.md`, `*_DRIFT_REPORT.md`), recording skipped files in `review-index.md` (never skipping tracked files).
    *   Group per-file diffs into file-boundary chunks `review-chunk-01.patch`, ... capped at `<= 700` lines and `<= 40 KB (40,960 bytes)` (leaving single oversized files intact in their own chunk for native `read_file` pagination).
    *   Write `<artifactDir>/review-index.md` with base ref, active `--spec`/`--phase`, verification block, file-path manifest (`AGENTS.md`, linked `--spec`, bounded ADRs under `docs/DECISIONS.md` / `docs/adr/` / `docs/adrs/`, touched/ancestor `EGM.md` or EGM-headed `README.md` contracts, skipped sensitive/scratch files, and changed/untracked files), total line/byte counts, and ordered chunk list. Do not write `os.environ` values into generated artifacts.

##### 9. `/Users/klausle/workspace/loom/hooks/test_review_bundle.py` (Create)

*   **Type / Scope:** `unittest` Suite (Python 3.9+ stdlib, `tempfile.TemporaryDirectory`)
*   **Proposed Changes:** Verify `review_bundle.py` end-to-end:
    *   Zero-config repo fallback, `origin/<default_branch>` vs. local `<default_branch>` resolution, empty diffs, and unborn `HEAD`.
    *   `--out` rejection when inside repo root, default temp directory creation, and stale `review-chunk-*.patch` cleanup across consecutive runs.
    *   `verify` execution (passing exit `0`, failing non-zero exit recorded with `review_bundle.py` exiting `0`, output tail cap, and `Verification: NOT RUN` when omitted).
    *   Untracked text and binary new-file inclusion via `git diff --no-index`, untracked `.env*`/`*.pem`/`*.key` and exact 10-entry repo-root EGM scratch exclusion with manifest notice (while still including tracked files and non-matching `security_report.md`).
    *   Bounded ADR discovery, touched/ancestor EGM-headed `README.md` / `EGM.md` discovery (ignoring non-EGM READMEs), file-boundary chunking capped at `<= 700` lines / `40,960` bytes, single oversized file placed in its own chunk, and `--spec`/`--phase` rendering in `review-index.md`.

##### 10. `/Users/klausle/workspace/loom/references/pr-format.md` (Create)

*   **Type / Scope:** Lazy-Loaded PR Format Reference
*   **Proposed Changes:** Define the bulleted PR template (used when `.github/pull_request_template.md` is absent): `## Summary` (max 3 bullets by default; diagram only when state, flow, or topology changed), `## Evidence` (exact verification command and output or screenshot), `## Merge Danger` (1–2 lines stating reversibility and blast radius), and closing/traceability footer (`Closes #<n>` and/or `Spec: docs/designs/<slug>.md#<phase>`). Include a 1-line MIT provenance header referencing `THIRD_PARTY_NOTICES.md`.

##### 11. `/Users/klausle/workspace/loom/references/docs-sync.md` (Create)

*   **Type / Scope:** Lazy-Loaded Repo-Agnostic Doc Sync Reference
*   **Proposed Changes:** State repo-agnostic doc-sync invariants as concise rules:
    *   Update whichever existing docs, ADRs, specs, or EGM Peanuts/Hay directory contracts (`README.md` or `EGM.md` `Interface`/`Invariants`/`Side Effects` sections) a change invalidates in the same PR.
    *   Suggest running `/egm:egm-bootstrap <subtree>` when a PR introduces a new multi-directory subsystem in an EGM-bootstrapped repo.
    *   Update explicit file-path links inside specs/READMEs on moves or renames so `/egm:egm-drift-report` (which audits both `docs/designs/` and directory `README.md`/`EGM.md` sets) resolves file links without broken-path findings.
    *   Respect each repo's existing conventions (`docs/designs/README.md` vs. `SITEMAP.md`, `Accepted` vs. `Approved`, `docs/spike-notes.md` vs. `docs/notes/`, `docs/adr/` vs. `docs/DECISIONS.md`) without creating duplicate directories.
    *   Keep non-spec/non-RFC notes out of `docs/designs/` so `/egm:egm-drift-report` does not flag them as drifted designs.
    *   Never maintain duplicate task checkboxes in markdown; mark an EGM spec `Status: Implemented` only in the final phase PR and suggest an optional `/egm:egm-drift-report` audit once all phases land.

##### 12. `/Users/klausle/workspace/loom/agents/loom-reviewer.md` (Create)

*   **Type / Scope:** Tool-Enforced Read-Only Antigravity Subagent Definition
*   **Proposed Changes:**
    *   Frontmatter: `name: loom-reviewer`, `description` (1-line summary), `subagent: true`, `mainAgent: false`, `tools: [read_file, send_message]`.
    *   Inline rubric (~45–60 lines, no separate `review-rubric.md`): require reading `<artifactDir>/review-index.md` and every listed chunk (paginating oversized single-file chunks with `ByteOffset`); report `Verification: NOT RUN` or failing `verify` exit codes instead of approving unverified code.
    *   Emit 4 explicit pass/fail lines (`Correctness/Security`, `Tests`, `Spec/ADR`, `Docs Sync`—checking listed EGM directory contracts when public boundaries, invariants, or side effects change) plus structured findings (`Blocker | Major | Nit`, `Location: path:line`, `Finding`, `Required Fix`).
    *   Evaluate only the active `--phase` plus cross-phase invariants when `--phase` is set, flag `"unverified external callers"` on public signature changes lacking tests, and defer to approved specs and repo `AGENTS.md`/ADRs over generic heuristics.

##### 13. `/Users/klausle/workspace/loom/skills/loom-work/SKILL.md` (Create)

*   **Type / Scope:** Global Opt-In Antigravity Skill (1-line description)
*   **Proposed Changes:**
    *   Check `.agents/workflow.json` (silent unless explicitly invoked; on explicit unopted-in invocation offer `git_guard.py --init` or a no-config branch/review flow without editing `.agents/`).
    *   On start, check if the current non-default branch's PR is already merged and offer switching back to `default_branch`.
    *   Include an upstream EGM scope check: for large/ambiguous architectural work with no spec, ask whether to start with `/egm:egm-brainstorm` or `/egm:egm-draft` first—skipping this pause for bug fixes and well-scoped features.
    *   Apply risk-based Fast Path: docs, comments, typos, and formatting only (including reviewed EGM design docs/RFCs and VCS-isolated `/egm:egm-bootstrap` outputs) skip review and report the fast-path reason without requiring `verify` or custom trailers; every logic, behavior, security, or contract edit runs `loom-review` even in 1 file.
    *   Define branch naming (`<type>/<num>-<slug>` or `<type>/<slug>`), inline 4-line bug-reproduction rule, and fast inner-loop editing (letting `loom-review` execute the authoritative `verify` gate once).
    *   Inline EGM multi-phase & divergence rules: inspect `git log --grep="Spec: docs/designs/<slug>.md"` to propose the next phase, one phase per PR, `--spec`/`--phase`, `Spec:` footer in commit and PR messages, update spec in-PR for minor tweaks vs. pause and surface trade-offs on major contradictions, respect existing repo conventions, and suggest optional `/egm:egm-drift-report` after the final phase PR.
    *   Honor `.github/pull_request_template.md` when present (else lazy-load `references/pr-format.md`) and lazy-load `references/docs-sync.md`; enforce `github` plugin rules (no `gh && git` chaining, write-action confirmation); skip GitHub PR/CI steps without error in local-only repos; stop after reporting PR URL and CI status.

##### 14. `/Users/klausle/workspace/loom/skills/loom-review/SKILL.md` (Create)

*   **Type / Scope:** Global Opt-In Antigravity Skill (1-line description)
*   **Proposed Changes:**
    *   Support explicit zero-config read-only invocation on the checked-out branch/working tree of non-opted-in repos.
    *   If a standalone diff touches only design docs under `docs/designs/`, recommend `/egm:egm-review <path>` (or `/egm:egm-review-loop`) for prose critique while still allowing a diff check if requested.
    *   Verify `invoke_subagent` availability (halt instead of self-reviewing if absent), run `hooks/review_bundle.py`, and parse line-anchored `loom-reviewer: replace <agent>` / `augment <agent>` directives outside fenced code blocks in `AGENTS.md` (first directive wins or report conflict).
    *   Handle `Verification: NOT RUN` waivers directly in chat (blocking `APPROVE` unless explicitly waived), forbid `APPROVE` if `verify` exited non-zero or if any reviewer fails, times out, or names a missing agent.
    *   Dispatch reviewer(s) with `<artifactDir>/review-index.md`, normalize `Critical/Recommended/Hygiene` -> `Blocker/Major/Nit`, print 1 concise verdict line per reviewer, explicitly distinguish tool-enforced from prompt-level read-only isolation, and enforce a skill-prompt cap of `max_fix_loops = 2` (`Fix loop 1/2` / `Fix loop 2/2`, requiring every `Blocker`/`Major` to be fixed or explicitly escalated with checkable code/spec evidence, escalating any residuals after pass 2).

##### 15. `~/.gemini/config/plugins/loom` (Create Symlink)

*   **Type / Scope:** Local Antigravity Plugin Installation
*   **Proposed Changes:** Create symlink `~/.gemini/config/plugins/loom -> /Users/klausle/workspace/loom` so Antigravity discovers both skills and `loom-reviewer` on the next Antigravity session or reload.

#### Phase 2: Complementary `mold` Coexistence Updates (`/Users/klausle/workspace/mold/`)

##### 16. `/Users/klausle/workspace/mold/src/commands/scaffold/templates.rs`, `scaffold.rs`, `upgrade.rs`, & `add.rs` (Modify)

*   **Type / Scope:** Shared Non-Destructive `.agents/hooks.json` Merger
*   **Proposed Changes:** Move `merge_managed_hooks` into `scaffold/templates.rs`, re-export from `scaffold.rs`, reuse it in `upgrade.rs` and `add.rs` (`Capability::SafetyHooks`) so `mold add safety-hooks` preserves `"loom-git-guard"` and all custom hooks, and add a unit test covering Loom hook preservation.

##### 17. `/Users/klausle/workspace/mold/src/commands/hook.rs` & `skills/mold-init/SKILL.md` (Modify)

*   **Type / Scope:** Loom-Aware `pre-tool-safety-guard` Git Deferral
*   **Proposed Changes:** Read `toolCall.args.Cwd` / `payload["cwd"]` in `handle_pre_tool`, walk ancestors (stopping at `.git`) to detect `.agents/workflow.json`, defer `git` checks to Loom when present while keeping Terraform, Drizzle, SQLx, and Docker volume destruction guards active, add unit tests, and document the coexistence rule in `skills/mold-init/SKILL.md`.

### Verification Plan

*   **Manifest & Skill Collision Checks:** Run `python3 -m json.tool` on `plugin.json`. Verify zero global skill collisions across `~/.gemini/config/plugins/*/skills/` and `~/.gemini/config/skills/` via `/Users/klausle/workspace/mold/bin/mold check-skills`. Confirm Antigravity discovers `loom` with 2 skills, 1 agent, 0 global rules, and 0 global hooks.
*   **Loom Unit Tests (Python 3.9+ stdlib):** Run `python3 -m unittest discover -s /Users/klausle/workspace/loom/hooks -p 'test_*.py' -v` and verify 0 failures across both `test_git_guard.py` and `test_review_bundle.py`.
*   **Mold Rust Tests, Clippy, & Release Binary:** Run `cargo test`, `cargo clippy --all-targets -- -D warnings`, and rebuild `target/release/mold` in `/Users/klausle/workspace/mold/`, verifying both new unit tests (`add_safety_hooks_preserves_loom_git_guard_and_custom_hooks` and `pre_tool_defers_git_to_loom_when_workflow_json_exists_but_keeps_infra_db_docker_guards`).
*   **Guardrail Latency & Coexistence Smoke Tests:** Verify `git_guard.py --check` stays `< 250ms` on macOS, and verify `mold add safety-hooks` followed by `git_guard.py --init` (and reverse order) preserves all hooks cleanly with zero duplicate git prompts.

--------------------------------------------------------------------------------

<!-- Provenance: Indicates initial structural drafting via EGM. -->

*Drafted with EGM*
