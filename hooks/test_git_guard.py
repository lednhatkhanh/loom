#!/usr/bin/env python3
"""Unit tests for hooks/git_guard.py (Python 3.9+ stdlib unittest)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOK_PATH = Path(__file__).resolve().parent / "git_guard.py"
sys.path.insert(0, str(HOOK_PATH.parent))

import git_guard  # noqa: E402


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def _init_repo(root: Path, branch: str = "main", workflow_cfg=None) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    _git(root, "init", "-b", branch)
    _git(root, "config", "user.name", "Test User")
    _git(root, "config", "user.email", "test@example.com")
    (root / "README.md").write_text("# Test\n", encoding="utf-8")
    _git(root, "add", "README.md")
    _git(root, "commit", "-m", "initial")
    if workflow_cfg is not None:
        agents = root / ".agents"
        agents.mkdir(exist_ok=True)
        if isinstance(workflow_cfg, str):
            (agents / "workflow.json").write_text(workflow_cfg, encoding="utf-8")
        else:
            (agents / "workflow.json").write_text(json.dumps(workflow_cfg), encoding="utf-8")
    return root


class GitGuardTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _pr_only_repo(self) -> Path:
        return _init_repo(
            self.base / "repo-pr",
            "main",
            {
                "schema_version": 1,
                "branch_policy": "pr-only",
                "protected_branches": ["main", "master"],
                "default_branch": "main",
                "verify": None,
            },
        )

    def _direct_repo(self) -> Path:
        return _init_repo(
            self.base / "repo-direct",
            "main",
            {
                "schema_version": 1,
                "branch_policy": "direct-allowed",
                "protected_branches": ["main", "master"],
                "default_branch": "main",
                "verify": None,
            },
        )

    def test_non_git_and_non_opted_in_allow(self) -> None:
        repo = _init_repo(self.base / "plain", "main", workflow_cfg=None)
        self.assertEqual(git_guard.evaluate_command("ls -la", str(repo))["decision"], "allow")
        self.assertEqual(git_guard.evaluate_command("git push --force origin main", str(repo))["decision"], "allow")

    def test_pr_only_commit_and_push_protected(self) -> None:
        repo = self._pr_only_repo()
        res = git_guard.evaluate_command("git commit -m 'msg'", str(repo))
        self.assertEqual(res["decision"], "deny")
        self.assertIn("[loom:commit-protected]", res["reason"])

        res = git_guard.evaluate_command("git push", str(repo))
        self.assertEqual(res["decision"], "deny")
        self.assertIn("[loom:push-protected]", res["reason"])

        res = git_guard.evaluate_command("git push origin HEAD:main", str(repo))
        self.assertEqual(res["decision"], "deny")
        self.assertIn("[loom:push-protected]", res["reason"])

        # Dry run allowed
        self.assertEqual(git_guard.evaluate_command("git push -fn origin main", str(repo))["decision"], "allow")
        self.assertEqual(git_guard.evaluate_command("git push --dry-run origin main", str(repo))["decision"], "allow")

        # Feature branch allowed (including force-with-lease)
        _git(repo, "checkout", "-b", "feat/demo")
        self.assertEqual(git_guard.evaluate_command("git commit -m 'ok'", str(repo))["decision"], "allow")
        self.assertEqual(git_guard.evaluate_command("git push --force-with-lease origin feat/demo", str(repo))["decision"], "allow")
        self.assertEqual(git_guard.evaluate_command("git push -f origin feat/demo", str(repo))["decision"], "allow")

    def test_direct_allowed_vs_force_and_delete(self) -> None:
        repo = self._direct_repo()
        self.assertEqual(git_guard.evaluate_command("git commit -m 'ok'", str(repo))["decision"], "allow")
        self.assertEqual(git_guard.evaluate_command("git push origin main", str(repo))["decision"], "allow")

        for cmd, rule in [
            ("git push -fu origin main", "loom:force-push-protected"),
            ("git push --force-with-lease origin main", "loom:force-push-protected"),
            ("git push origin +HEAD:main", "loom:force-push-protected"),
            ("git push origin --delete main", "loom:delete-protected"),
            ("git push -d origin main", "loom:delete-protected"),
            ("git push origin :main", "loom:delete-protected"),
            ("git push --all", "loom:push-all-mirror"),
            ("git push --mirror", "loom:push-all-mirror"),
            ("git branch -D main", "loom:delete-protected-branch"),
            ("git branch -f main", "loom:delete-protected-branch"),
        ]:
            res = git_guard.evaluate_command(cmd, str(repo))
            self.assertEqual(res["decision"], "deny", f"Expected deny for: {cmd}")
            self.assertIn(f"[{rule}]", res["reason"], f"Wrong rule for: {cmd}")

    def test_chained_branch_switch_and_checkout_create(self) -> None:
        repo = self._pr_only_repo()
        _git(repo, "checkout", "-b", "feat/work")

        res = git_guard.evaluate_command("git checkout main && git push", str(repo))
        self.assertEqual(res["decision"], "deny")
        self.assertIn("[loom:push-protected]", res["reason"])

        res = git_guard.evaluate_command("git switch main && git commit -m 'oops'", str(repo))
        self.assertEqual(res["decision"], "deny")
        self.assertIn("[loom:commit-protected]", res["reason"])

        # Switching away from main via -b allows commit
        _git(repo, "checkout", "main")
        res = git_guard.evaluate_command("git checkout -b feat/new && git commit -m 'ok'", str(repo))
        self.assertEqual(res["decision"], "allow")

    def test_tags_and_gh_merge_and_api_merge(self) -> None:
        repo = self._pr_only_repo()
        for cmd, rule in [
            ("git tag -f v0.1.0", "loom:mutate-tag"),
            ("git tag --force v0.1.0", "loom:mutate-tag"),
            ("git push --tags --force", "loom:mutate-tag"),
            ("git push origin :refs/tags/v0.1.0", "loom:mutate-tag"),
            ("git push origin +refs/tags/v0.1.0", "loom:mutate-tag"),
            ("gh pr merge 1", "loom:pr-merge"),
            ("gh pr merge 1 --squash --auto", "loom:pr-merge"),
            ("gh -R owner/repo pr merge 1 --admin=true", "loom:pr-merge"),
            ("sudo env FOO=1 gh pr merge 42", "loom:pr-merge"),
            ("gh api -X PUT repos/o/r/pulls/1/merge", "loom:api-merge"),
            ("gh api --method=PUT repos/o/r/pulls/1/merge", "loom:api-merge"),
            ("gh api repos/o/r/pulls/1/merge -f merge_method=squash", "loom:api-merge"),
        ]:
            res = git_guard.evaluate_command(cmd, str(repo))
            self.assertEqual(res["decision"], "deny", f"Expected deny for: {cmd}")
            self.assertIn(f"[{rule}]", res["reason"])

        # Read-only GET check on pulls/1/merge is allowed
        res = git_guard.evaluate_command("gh api repos/o/r/pulls/1/merge", str(repo))
        self.assertEqual(res["decision"], "allow")

    def test_local_wipes_ask_and_precedence_deny_over_ask(self) -> None:
        repo = self._pr_only_repo()
        for cmd, rule in [
            ("git reset --hard", "loom:reset-hard"),
            ("git clean -fd", "loom:clean-force"),
            ("git clean -fx", "loom:clean-force"),
            ("git checkout -- .", "loom:discard-worktree"),
            ("git checkout .", "loom:discard-worktree"),
            ("git restore .", "loom:discard-worktree"),
            ("git restore --worktree .", "loom:discard-worktree"),
        ]:
            res = git_guard.evaluate_command(cmd, str(repo))
            self.assertEqual(res["decision"], "ask", f"Expected ask for: {cmd}")
            self.assertIn(f"[{rule}]", res["reason"])

        # Dry-run clean and staged-only restore are allowed
        self.assertEqual(git_guard.evaluate_command("git clean -n -d", str(repo))["decision"], "allow")
        self.assertEqual(git_guard.evaluate_command("git restore --staged .", str(repo))["decision"], "allow")

        # Cross-segment precedence: ask && deny MUST return deny
        res = git_guard.evaluate_command("git reset --hard && git push --force origin main", str(repo))
        self.assertEqual(res["decision"], "deny")
        self.assertIn("[loom:force-push-protected]", res["reason"])

    def test_quoted_strings_heredocs_unclosed_quotes_and_double_dash(self) -> None:
        repo = self._pr_only_repo()
        _git(repo, "checkout", "-b", "feat/quote")

        # Quoted strings mentioning guarded commands are allowed
        self.assertEqual(
            git_guard.evaluate_command('git commit -m "never run git push --force origin main or gh pr merge"', str(repo))["decision"],
            "allow",
        )
        # Heredoc body mentioning guarded commands is ignored
        heredoc = "git commit -F - <<'EOF'\ngit push --force origin main\ngh pr merge 1\nEOF"
        self.assertEqual(git_guard.evaluate_command(heredoc, str(repo))["decision"], "allow")

        # Unclosed quote masks to EOF (no naive regex fallback)
        self.assertEqual(
            git_guard.evaluate_command('git commit -m "unclosed git push --force origin main', str(repo))["decision"],
            "allow",
        )

        # `--` option termination keeps `-f` positional, not a flag
        res = git_guard.evaluate_command("git tag -- -f", str(repo))
        self.assertEqual(res["decision"], "allow")

        # Recursive sh -c unwrap up to depth 3
        res = git_guard.evaluate_command('sh -c "bash -c \'git push origin main\'"', str(repo))
        self.assertEqual(res["decision"], "deny")
        self.assertIn("[loom:push-protected]", res["reason"])

    def test_stdin_hook_cwd_precedence_and_malformed_stdin(self) -> None:
        repo = self._pr_only_repo()
        agents_dir = repo / ".agents"

        # Hook launched from .agents/ with payload["cwd"]
        payload = {
            "toolCall": {"name": "run_command", "args": {"CommandLine": "git push origin main"}},
            "cwd": str(repo),
        }
        proc = subprocess.run(
            [sys.executable, str(HOOK_PATH)],
            input=json.dumps(payload),
            cwd=str(agents_dir),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.assertEqual(proc.returncode, 0)
        out = json.loads(proc.stdout)
        self.assertEqual(out["decision"], "deny")

        # toolCall.args.Cwd overrides top-level payload["cwd"]
        other = _init_repo(self.base / "other-plain", "main", workflow_cfg=None)
        payload2 = {
            "toolCall": {
                "name": "run_command",
                "args": {"CommandLine": "git push origin main", "Cwd": str(repo)},
            },
            "cwd": str(other),
        }
        proc2 = subprocess.run(
            [sys.executable, str(HOOK_PATH)],
            input=json.dumps(payload2),
            cwd=str(other),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.assertEqual(proc2.returncode, 0)
        self.assertEqual(json.loads(proc2.stdout)["decision"], "deny")

        # Malformed stdin JSON fails open with stderr warning
        proc3 = subprocess.run(
            [sys.executable, str(HOOK_PATH)],
            input="{not valid json",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.assertEqual(proc3.returncode, 0)
        self.assertEqual(json.loads(proc3.stdout)["decision"], "allow")
        self.assertIn("warning", proc3.stderr.lower())

    def test_malformed_config_schema_version_and_unknown_keys(self) -> None:
        bad_repo = _init_repo(self.base / "bad-json", "main", workflow_cfg="{broken")
        for ro in ["git status", "git diff", "git log -n 1", "git branch --show-current", "git branch --list", "git ls-files", "git remote -v"]:
            self.assertEqual(git_guard.evaluate_command(ro, str(bad_repo))["decision"], "allow", f"Should allow {ro}")
        res = git_guard.evaluate_command("git push origin feat/x", str(bad_repo))
        self.assertEqual(res["decision"], "deny")
        self.assertIn("[loom:invalid-config]", res["reason"])

        v2_repo = _init_repo(self.base / "v2", "main", workflow_cfg={"schema_version": 2, "branch_policy": "pr-only"})
        res2 = git_guard.evaluate_command("git push origin feat/x", str(v2_repo))
        self.assertEqual(res2["decision"], "deny")
        self.assertIn("[loom:invalid-config]", res2["reason"])

        # Unknown keys in schema_version: 1 are tolerated
        ext_repo = _init_repo(
            self.base / "ext",
            "main",
            {"schema_version": 1, "branch_policy": "direct-allowed", "future_key": {"nested": True}},
        )
        self.assertEqual(git_guard.evaluate_command("git commit -m 'ok'", str(ext_repo))["decision"], "allow")

    def test_posix_shim_missing_and_crashing_script_fail_open(self) -> None:
        # Missing script -> allow + stderr warning
        env = dict(os.environ)
        env["HOME"] = str(self.base / "no-home")
        proc = subprocess.run(
            git_guard.POSIX_SHIM_COMMAND,
            shell=True,
            env=env,
            input="{}",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(json.loads(proc.stdout)["decision"], "allow")
        self.assertIn("[loom] warning:", proc.stderr)

        # Crashing script (syntax error) -> allow + stderr warning
        fake_home = self.base / "crash-home"
        bad_script = fake_home / ".gemini" / "config" / "plugins" / "loom" / "hooks" / "git_guard.py"
        bad_script.parent.mkdir(parents=True, exist_ok=True)
        bad_script.write_text("def broken(:\n", encoding="utf-8")
        env["HOME"] = str(fake_home)
        proc2 = subprocess.run(
            git_guard.POSIX_SHIM_COMMAND,
            shell=True,
            env=env,
            input="{}",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.assertEqual(proc2.returncode, 0)
        self.assertEqual(json.loads(proc2.stdout)["decision"], "allow")
        self.assertIn("[loom] warning:", proc2.stderr)

    def test_check_and_init_with_mold_preservation(self) -> None:
        repo = _init_repo(self.base / "mold-repo", "main", workflow_cfg=None)
        mold_hooks = {
            "pre-tool-safety-guard": {"enabled": False, "PreToolUse": [{"matcher": "run_command", "hooks": []}]},
            "post-edit-mark-dirty": {"PostToolUse": [{"matcher": "edit_file", "hooks": []}]},
            "stop-verify-fast": {"Stop": [{"type": "command", "command": "echo ok"}]},
        }
        (repo / ".agents").mkdir(exist_ok=True)
        (repo / ".agents" / "hooks.json").write_text(json.dumps(mold_hooks, indent=2), encoding="utf-8")

        proc = subprocess.run(
            [sys.executable, str(HOOK_PATH), "--init", "--cwd", str(repo), "--policy", "pr-only"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("defers git checks to Loom", proc.stdout)
        self.assertIn("mold-audit", proc.stdout)
        self.assertIn("/egm:egm-bootstrap", proc.stdout)

        merged = json.loads((repo / ".agents" / "hooks.json").read_text(encoding="utf-8"))
        self.assertIn("loom-git-guard", merged)
        self.assertIn("pre-tool-safety-guard", merged)
        self.assertIn("post-edit-mark-dirty", merged)
        self.assertIn("stop-verify-fast", merged)

        wf = json.loads((repo / ".agents" / "workflow.json").read_text(encoding="utf-8"))
        self.assertEqual(wf["schema_version"], 1)
        self.assertEqual(wf["branch_policy"], "pr-only")
        self.assertIsNone(wf["verify"])

        self.assertIn("*_DRIFT_REPORT.md", (repo / ".gitignore").read_text(encoding="utf-8"))

        # Verify --check exits 0 and prints decision JSON
        chk = subprocess.run(
            [sys.executable, str(HOOK_PATH), "--check", "git push origin main", "--cwd", str(repo)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.assertEqual(chk.returncode, 0)
        self.assertEqual(json.loads(chk.stdout)["decision"], "deny")

    def test_subshells_background_comments_and_flag_edge_cases(self) -> None:
        repo = self._pr_only_repo()
        # Subshells and backgrounding must not bypass deny
        for cmd, rule in [
            ("(git push origin main)", "loom:push-protected"),
            (f"(cd {repo} && git push --force origin main)", "loom:force-push-protected"),
            ("echo ok & git push --force origin main", "loom:force-push-protected"),
            ("git push -ono-ci --force origin main", "loom:force-push-protected"),
            ("git branch -C feat/x main", "loom:delete-protected-branch"),
            ("gh api -fmerge_method=squash repos/o/r/pulls/1/merge", "loom:api-merge"),
            ("env -S 'git push --force origin main'", "loom:force-push-protected"),
            (f"cd -- {repo} && git push origin main", "loom:push-protected"),
            ("git checkout README.md && git commit -m 'still on main'", "loom:commit-protected"),
            ("git checkout -Bmain && git commit -m 'on main'", "loom:commit-protected"),
            ("git switch -Cmain && git commit -m 'on main'", "loom:commit-protected"),
        ]:
            res = git_guard.evaluate_command(cmd, str(repo))
            self.assertEqual(res["decision"], "deny", f"Expected deny for: {cmd}, got {res}")
            self.assertIn(f"[{rule}]", res["reason"], f"Wrong rule for: {cmd}")

        # Worktree discard variants
        for cmd in ["git checkout HEAD .", "git checkout -- ./", "git restore ./"]:
            res = git_guard.evaluate_command(cmd, str(repo))
            self.assertEqual(res["decision"], "ask", f"Expected ask for: {cmd}, got {res}")
            self.assertIn("[loom:discard-worktree]", res["reason"])

        # False-positive regressions: comments, attached value flags, option termination
        _git(repo, "checkout", "-b", "feat/edge")
        for safe in [
            "git push origin feat/edge # main",
            'git tag -m"release fix" v1.0.0',
            "git clean -efoo -n",
            "git reset -- --hard",
            "git push -ofoo origin feat/edge",
        ]:
            res = git_guard.evaluate_command(safe, str(repo))
            self.assertEqual(res["decision"], "allow", f"Expected allow for: {safe}, got {res}")

    def test_init_auto_verify_and_update_agents_md(self) -> None:
        # Rust repo with --auto-verify and --update-agents-md
        rust_repo = _init_repo(self.base / "rust-auto", "main", workflow_cfg=None)
        (rust_repo / "Cargo.toml").write_text('[package]\nname = "demo"\n', encoding="utf-8")
        (rust_repo / "AGENTS.md").write_text("# Existing Guidelines\n", encoding="utf-8")

        proc = subprocess.run(
            [
                sys.executable,
                str(HOOK_PATH),
                "--init",
                "--cwd",
                str(rust_repo),
                "--auto-verify",
                "--update-agents-md",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        wf = json.loads((rust_repo / ".agents" / "workflow.json").read_text(encoding="utf-8"))
        self.assertIn("cargo clippy", wf["verify"])
        agents_text = (rust_repo / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("# Existing Guidelines", agents_text)
        self.assertIn("## Loom Workflow", agents_text)
        self.assertIn("Do not wait for the user to name a Loom skill", agents_text)

        # Idempotent second run does not duplicate the section
        proc2 = subprocess.run(
            [
                sys.executable,
                str(HOOK_PATH),
                "--init",
                "--cwd",
                str(rust_repo),
                "--auto-verify",
                "--update-agents-md",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.assertEqual(proc2.returncode, 0, proc2.stderr)
        self.assertEqual((rust_repo / "AGENTS.md").read_text(encoding="utf-8").count("## Loom Workflow"), 1)

        # Moon monorepo auto-detects moon run :verify-fast; explicit --verify overrides
        moon_repo = _init_repo(self.base / "moon-auto", "main", workflow_cfg=None)
        (moon_repo / ".moon").mkdir()
        (moon_repo / ".moon" / "workspace.yml").write_text("projects: []\n", encoding="utf-8")
        self.assertEqual(git_guard._detect_verify_command(str(moon_repo)), "moon run :verify-fast")

        custom_repo = _init_repo(self.base / "custom-verify", "main", workflow_cfg=None)
        (custom_repo / "AGENTS.md").write_text("x" * 23950, encoding="utf-8")
        proc3 = subprocess.run(
            [
                sys.executable,
                str(HOOK_PATH),
                "--init",
                "--cwd",
                str(custom_repo),
                "--verify",
                "make check",
                "--update-agents-md",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.assertEqual(proc3.returncode, 0)
        self.assertIn("24000-byte", proc3.stderr)
        self.assertEqual(
            json.loads((custom_repo / ".agents" / "workflow.json").read_text(encoding="utf-8"))["verify"],
            "make check",
        )
        self.assertNotIn("## Loom Workflow", (custom_repo / "AGENTS.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
