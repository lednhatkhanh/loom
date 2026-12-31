#!/usr/bin/env python3
"""Loom PreToolUse git/GitHub pre-execution guardrail, repo initializer, and checker.

Zero-dependency Python 3.9+ stdlib script with three modes:
  - Default (stdin): Antigravity PreToolUse hook emitting JSON decision and exiting 0.
  - --init: Non-destructively opt a repository into Loom.
  - --check "<cmd>": Print exact decision JSON for a command and exit 0.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

POSIX_SHIM_COMMAND = (
    'sh -c \'H="$HOME/.gemini/config/plugins/loom/hooks/git_guard.py"; '
    'if [ -f "$H" ] && command -v python3 >/dev/null 2>&1; then '
    'OUT="$(python3 "$H")"; RC=$?; '
    'if [ $RC -eq 0 ] && [ -n "$OUT" ]; then printf "%s\\n" "$OUT"; '
    'else printf "[loom] warning: git_guard.py exited %d; allowing command\\n" "$RC" >&2; '
    'printf "{\\"decision\\":\\"allow\\"}\\n"; fi; '
    'else printf "[loom] warning: git_guard.py or python3 missing; allowing command\\n" >&2; '
    'printf "{\\"decision\\":\\"allow\\"}\\n"; fi\''
)

SEVERITY_RANK = {"allow": 0, "ask": 1, "deny": 2}
GIT_SUBPROCESS_TIMEOUT = 2.0
MAX_SHELL_UNWRAP_DEPTH = 3

GIT_GLOBAL_VALUE_FLAGS = {
    "-C",
    "-c",
    "--git-dir",
    "--work-tree",
    "--namespace",
    "--config-env",
    "--super-prefix",
}
GIT_PUSH_VALUE_FLAGS = {
    "-o",
    "--push-option",
    "--repo",
    "--receive-pack",
    "--exec",
    "--recurse-submodules",
}
GH_GLOBAL_VALUE_FLAGS = {"-R", "--repo", "--hostname"}
GH_API_VALUE_FLAGS = {
    "-H",
    "--header",
    "-X",
    "--method",
    "-f",
    "--raw-field",
    "-F",
    "--field",
    "--input",
    "-q",
    "--jq",
    "-t",
    "--template",
    "--cache",
    "--preview",
    "-p",
    "--hostname",
    "-R",
    "--repo",
}
GH_API_MUTATING_DATA_FLAGS = {"-f", "--raw-field", "-F", "--field", "--input"}

READ_ONLY_GIT_SUBCOMMANDS = {
    "status",
    "diff",
    "log",
    "show",
    "rev-parse",
    "ls-files",
}
BRANCH_MUTATING_FLAGS = {
    "-d",
    "-D",
    "--delete",
    "-m",
    "-M",
    "--move",
    "-c",
    "-C",
    "--copy",
    "-f",
    "--force",
    "-u",
    "--set-upstream-to",
    "--unset-upstream",
    "--edit-description",
}
BRANCH_READ_ONLY_LIST_FLAGS = {
    "-l",
    "--list",
    "-a",
    "--all",
    "-r",
    "--remotes",
    "-v",
    "-vv",
    "--verbose",
    "--show-current",
}
REMOTE_READ_ONLY_SUBS = {"show", "get-url"}

PULLS_MERGE_RE = re.compile(r"(?:^|/)pulls/\d+/merge(?:\?.*)?$")
ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=.*$")


def _run_git(args: Sequence[str], cwd: str) -> Optional[str]:
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=cwd or None,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=GIT_SUBPROCESS_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.strip()


class GuardContext:
    """Caches git root, config, and tracked branch/cwd state across segments."""

    def __init__(self, initial_cwd: str) -> None:
        self.current_cwd = initial_cwd or os.getcwd()
        self._repo_root_cache: Dict[str, Optional[str]] = {}
        self._config_cache: Dict[str, Tuple[str, Optional[Dict[str, Any]]]] = {}
        self._default_branch_cache: Dict[str, str] = {}
        self._head_branch_cache: Dict[str, Optional[str]] = {}
        self.effective_branch_by_repo: Dict[str, Optional[str]] = {}

    def resolve_repo_root(self, cwd: str) -> Optional[str]:
        norm = os.path.abspath(cwd) if cwd else os.getcwd()
        if norm not in self._repo_root_cache:
            if not os.path.isdir(norm):
                self._repo_root_cache[norm] = None
            else:
                self._repo_root_cache[norm] = _run_git(["rev-parse", "--show-toplevel"], norm)
        return self._repo_root_cache[norm]

    def load_workflow_config(self, repo_root: str) -> Tuple[str, Optional[Dict[str, Any]]]:
        """Return (status, config) where status is 'absent' | 'ok' | 'invalid'."""
        if repo_root in self._config_cache:
            return self._config_cache[repo_root]
        cfg_path = os.path.join(repo_root, ".agents", "workflow.json")
        if not os.path.exists(cfg_path):
            res: Tuple[str, Optional[Dict[str, Any]]] = ("absent", None)
            self._config_cache[repo_root] = res
            return res
        try:
            raw = Path(cfg_path).read_text(encoding="utf-8")
            data = json.loads(raw)
        except (OSError, ValueError):
            res = ("invalid", None)
            self._config_cache[repo_root] = res
            return res
        if not isinstance(data, dict):
            res = ("invalid", None)
            self._config_cache[repo_root] = res
            return res
        schema_version = data.get("schema_version")
        if not isinstance(schema_version, int) or isinstance(schema_version, bool) or schema_version != 1:
            res = ("invalid", None)
            self._config_cache[repo_root] = res
            return res
        policy = data.get("branch_policy")
        if policy is not None and policy not in ("pr-only", "direct-allowed"):
            res = ("invalid", None)
            self._config_cache[repo_root] = res
            return res
        protected = data.get("protected_branches")
        if protected is not None and (
            not isinstance(protected, list) or not all(isinstance(b, str) and b for b in protected)
        ):
            res = ("invalid", None)
            self._config_cache[repo_root] = res
            return res
        default_branch = data.get("default_branch")
        if default_branch is not None and (not isinstance(default_branch, str) or not default_branch):
            res = ("invalid", None)
            self._config_cache[repo_root] = res
            return res
        res = ("ok", data)
        self._config_cache[repo_root] = res
        return res

    def resolve_default_branch(self, repo_root: str, cfg: Dict[str, Any]) -> str:
        if repo_root in self._default_branch_cache:
            return self._default_branch_cache[repo_root]
        if cfg.get("default_branch"):
            branch = str(cfg["default_branch"])
        else:
            sym = _run_git(["symbolic-ref", "--short", "refs/remotes/origin/HEAD"], repo_root)
            if sym and sym.startswith("origin/"):
                branch = sym[len("origin/") :]
            elif sym:
                branch = sym
            elif cfg.get("protected_branches"):
                branch = str(cfg["protected_branches"][0])
            else:
                branch = "main"
        self._default_branch_cache[repo_root] = branch
        return branch

    def resolve_protected_branches(self, repo_root: str, cfg: Dict[str, Any]) -> List[str]:
        protected = cfg.get("protected_branches")
        if protected:
            return list(protected)
        return [self.resolve_default_branch(repo_root, cfg)]

    def current_branch(self, repo_root: str) -> Optional[str]:
        if repo_root in self.effective_branch_by_repo:
            return self.effective_branch_by_repo[repo_root]
        if repo_root not in self._head_branch_cache:
            br = _run_git(["symbolic-ref", "--short", "HEAD"], repo_root)
            self._head_branch_cache[repo_root] = br or None
        return self._head_branch_cache[repo_root]


def split_shell_segments(cmd: str) -> List[str]:
    """Split shell command on top-level ;, &&, ||, |, &, (, ), and newlines (quote/heredoc/comment aware)."""
    segments: List[str] = []
    cur: List[str] = []
    quote: Optional[str] = None
    escape = False
    pending_heredocs: List[Tuple[str, bool]] = []
    i = 0
    n = len(cmd)

    def flush() -> None:
        seg = "".join(cur).strip()
        if seg:
            segments.append(seg)
        cur.clear()

    def skip_heredoc_bodies(pos: int) -> int:
        nonlocal pending_heredocs
        while pending_heredocs and pos < n:
            delim, strip_tabs = pending_heredocs.pop(0)
            while pos < n:
                nl = cmd.find("\n", pos)
                if nl == -1:
                    line = cmd[pos:]
                    pos = n
                else:
                    line = cmd[pos:nl]
                    pos = nl + 1
                check = line.lstrip("\t") if strip_tabs else line
                if check == delim:
                    break
        pending_heredocs = []
        return pos

    while i < n:
        ch = cmd[i]
        if escape:
            cur.append(ch)
            escape = False
            i += 1
            continue
        if quote:
            cur.append(ch)
            if ch == "\\" and quote == '"':
                escape = True
            elif ch == quote:
                quote = None
            i += 1
            continue
        if ch == "\\":
            cur.append(ch)
            escape = True
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            cur.append(ch)
            i += 1
            continue

        # Strip unquoted shell comments when `#` starts a word
        if ch == "#" and (not cur or cur[-1] in (" ", "\t", "\r", "\n")):
            nl = cmd.find("\n", i)
            if nl == -1:
                i = n
            else:
                i = nl
            continue

        # Detect heredoc operator << or <<- (not <<< here-string)
        if ch == "<" and i + 1 < n and cmd[i + 1] == "<" and (i + 2 >= n or cmd[i + 2] != "<"):
            cur.append("<<")
            i += 2
            strip_tabs = False
            if i < n and cmd[i] == "-":
                strip_tabs = True
                cur.append("-")
                i += 1
            while i < n and cmd[i] in (" ", "\t"):
                cur.append(cmd[i])
                i += 1
            delim_chars: List[str] = []
            dquote: Optional[str] = None
            while i < n and cmd[i] not in (" ", "\t", "\n", ";", "&", "|", "<", ">", "(", ")"):
                c = cmd[i]
                cur.append(c)
                if dquote:
                    if c == dquote:
                        dquote = None
                    else:
                        delim_chars.append(c)
                elif c in ("'", '"'):
                    dquote = c
                elif c == "\\" and i + 1 < n:
                    i += 1
                    cur.append(cmd[i])
                    delim_chars.append(cmd[i])
                else:
                    delim_chars.append(c)
                i += 1
            delim = "".join(delim_chars)
            if delim:
                pending_heredocs.append((delim, strip_tabs))
            continue

        if ch == "\n":
            flush()
            i += 1
            if pending_heredocs:
                i = skip_heredoc_bodies(i)
            continue

        if ch in (";", "(", ")"):
            flush()
            i += 1
            continue
        if ch == "&":
            # Keep redirections `>&`, `<&`, `&>`, `&>>` intact
            prev_ch = cmd[i - 1] if i > 0 else ""
            next_ch = cmd[i + 1] if i + 1 < n else ""
            if prev_ch in (">", "<") or next_ch == ">":
                cur.append(ch)
                i += 1
                continue
            flush()
            i += 2 if next_ch == "&" else 1
            continue
        if ch == "|":
            flush()
            i += 2 if (i + 1 < n and cmd[i + 1] == "|") else 1
            continue

        cur.append(ch)
        i += 1

    flush()
    return segments


def tokenize_segment(segment: str) -> List[str]:
    """Quote-masking shell tokenizer; on unclosed quotes, masks quote to EOF without regex fallback."""
    tokens: List[str] = []
    cur: List[str] = []
    in_token = False
    quote: Optional[str] = None
    escape = False
    i = 0
    n = len(segment)

    while i < n:
        ch = segment[i]
        if escape:
            cur.append(ch)
            in_token = True
            escape = False
            i += 1
            continue
        if quote:
            if quote == '"':
                if ch == "\\" and i + 1 < n and segment[i + 1] in ('"', "\\", "$", "`", "\n"):
                    cur.append(segment[i + 1])
                    i += 2
                    continue
                if ch == '"':
                    quote = None
                    i += 1
                    continue
                cur.append(ch)
                i += 1
                continue
            if ch == "'":
                quote = None
                i += 1
                continue
            cur.append(ch)
            i += 1
            continue

        if ch in (" ", "\t", "\r", "\n"):
            if in_token:
                tokens.append("".join(cur))
                cur = []
                in_token = False
            i += 1
            continue
        if ch == "\\" and i + 1 < n:
            escape = True
            in_token = True
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            in_token = True
            i += 1
            continue
        cur.append(ch)
        in_token = True
        i += 1

    if in_token:
        tokens.append("".join(cur))
    return tokens


def strip_wrappers(tokens: List[str]) -> Tuple[List[str], Optional[str]]:
    """Strip leading env assignments and env/command/sudo wrappers; return (tokens, optional env_cwd)."""
    idx = 0
    env_cwd: Optional[str] = None
    toks = list(tokens)
    while idx < len(toks):
        tok = toks[idx]
        if ENV_ASSIGN_RE.match(tok):
            idx += 1
            continue
        base = os.path.basename(tok)
        if base == "env":
            idx += 1
            while idx < len(toks):
                t = toks[idx]
                if t == "--":
                    idx += 1
                    break
                if t in ("-u", "--unset"):
                    idx += 2
                    continue
                if t in ("-C", "--chdir"):
                    if idx + 1 < len(toks):
                        env_cwd = toks[idx + 1]
                    idx += 2
                    continue
                if t.startswith("--chdir="):
                    env_cwd = t.split("=", 1)[1]
                    idx += 1
                    continue
                if t.startswith("-C") and len(t) > 2:
                    env_cwd = t[2:]
                    idx += 1
                    continue
                if t in ("-S", "--split-string"):
                    if idx + 1 < len(toks):
                        expanded = tokenize_segment(toks[idx + 1])
                        toks = toks[:idx] + expanded + toks[idx + 2 :]
                        continue
                    idx += 1
                    break
                if t.startswith("--split-string="):
                    expanded = tokenize_segment(t.split("=", 1)[1])
                    toks = toks[:idx] + expanded + toks[idx + 1 :]
                    continue
                if t.startswith("-"):
                    idx += 1
                    continue
                if ENV_ASSIGN_RE.match(t):
                    idx += 1
                    continue
                break
            continue
        if base == "command":
            idx += 1
            while idx < len(toks):
                t = toks[idx]
                if t == "--":
                    idx += 1
                    break
                if t.startswith("-"):
                    idx += 1
                    continue
                break
            continue
        if base == "sudo":
            idx += 1
            while idx < len(toks):
                t = toks[idx]
                if t == "--":
                    idx += 1
                    break
                if t in ("-u", "-g", "-h", "-p", "-r", "-t", "-C", "-T"):
                    idx += 2
                    continue
                if t.startswith("-"):
                    idx += 1
                    continue
                if ENV_ASSIGN_RE.match(t):
                    idx += 1
                    continue
                break
            continue
        break
    return toks[idx:], env_cwd


def extract_nested_shell_script(tokens: List[str]) -> Optional[str]:
    """Extract script string from sh/bash/zsh -c <script>."""
    if not tokens:
        return None
    base = os.path.basename(tokens[0])
    if base not in ("sh", "bash", "zsh"):
        return None
    i = 1
    while i < len(tokens):
        tok = tokens[i]
        if tok == "--":
            return None
        if tok == "-c":
            return tokens[i + 1] if i + 1 < len(tokens) else None
        if tok.startswith("-") and not tok.startswith("--") and "c" in tok[1:]:
            return tokens[i + 1] if i + 1 < len(tokens) else None
        if tok in ("-o", "+o"):
            i += 2
            continue
        if tok.startswith("-") or tok.startswith("+"):
            i += 1
            continue
        return None
    return None


def _resolve_git_dir_parent(git_dir: str) -> str:
    norm = os.path.normpath(git_dir)
    if os.path.basename(norm) == ".git":
        return os.path.dirname(norm) or "."
    return norm


def parse_git_invocation(tokens: List[str]) -> Tuple[Optional[str], Optional[str], List[str]]:
    """Return (override_cwd, subcommand, sub_args) for a git command."""
    override_cwd: Optional[str] = None
    work_tree: Optional[str] = None
    git_dir: Optional[str] = None
    i = 1
    n = len(tokens)
    while i < n:
        tok = tokens[i]
        if tok == "--":
            i += 1
            break
        if tok in GIT_GLOBAL_VALUE_FLAGS:
            val = tokens[i + 1] if i + 1 < n else ""
            if tok == "-C" and val:
                override_cwd = os.path.normpath(os.path.join(override_cwd, val)) if override_cwd else val
            elif tok == "--work-tree" and val:
                work_tree = val
            elif tok == "--git-dir" and val:
                git_dir = val
            i += 2
            continue
        if tok.startswith("-C") and len(tok) > 2:
            val = tok[2:]
            override_cwd = os.path.normpath(os.path.join(override_cwd, val)) if override_cwd else val
            i += 1
            continue
        if tok.startswith("--work-tree="):
            work_tree = tok.split("=", 1)[1]
            i += 1
            continue
        if tok.startswith("--git-dir="):
            git_dir = tok.split("=", 1)[1]
            i += 1
            continue
        matched_eq = False
        for flag in GIT_GLOBAL_VALUE_FLAGS:
            if flag.startswith("--") and tok.startswith(flag + "="):
                matched_eq = True
                break
        if matched_eq:
            i += 1
            continue
        if tok.startswith("-"):
            i += 1
            continue
        effective_override = work_tree or (_resolve_git_dir_parent(git_dir) if git_dir else None) or override_cwd
        return effective_override, tok, tokens[i + 1 :]
    effective_override = work_tree or (_resolve_git_dir_parent(git_dir) if git_dir else None) or override_cwd
    if i < n:
        return effective_override, tokens[i], tokens[i + 1 :]
    return effective_override, None, []


def is_read_only_git_command(subcmd: str, sub_args: List[str]) -> bool:
    if subcmd in READ_ONLY_GIT_SUBCOMMANDS:
        return True
    if subcmd == "remote":
        if not sub_args:
            return True
        non_flag = [a for a in sub_args if not a.startswith("-")]
        if not non_flag:
            return all(a in ("-v", "--verbose") for a in sub_args)
        return non_flag[0] in REMOTE_READ_ONLY_SUBS
    if subcmd == "branch":
        end_opts = False
        positionals: List[str] = []
        has_list_flag = False
        for arg in sub_args:
            if not end_opts and arg == "--":
                end_opts = True
                continue
            if not end_opts and arg.startswith("-"):
                if arg in BRANCH_MUTATING_FLAGS or any(
                    arg.startswith(p + "=") for p in ("--set-upstream-to",)
                ):
                    return False
                if not arg.startswith("--"):
                    for ch in arg[1:]:
                        if f"-{ch}" in BRANCH_MUTATING_FLAGS:
                            return False
                        if ch in ("l", "a", "r", "v"):
                            has_list_flag = True
                elif arg in BRANCH_READ_ONLY_LIST_FLAGS:
                    has_list_flag = True
                continue
            positionals.append(arg)
        if not positionals:
            return True
        return has_list_flag
    return False


def format_reason(rule_id: str, message: str, config_path: str, alternative: str) -> str:
    return f"[{rule_id}] {message} (config: {config_path}). Safe alternative: {alternative}"


def _normalize_branch_ref(ref: str) -> str:
    if ref.startswith("refs/heads/"):
        return ref[len("refs/heads/") :]
    return ref


def _is_root_worktree_pathspec(tok: str) -> bool:
    return tok in (".", "./", ":/") or tok.rstrip("/") == "."


def _check_git_push(
    sub_args: List[str],
    policy: str,
    protected: List[str],
    effective_branch: Optional[str],
    cfg_path: str,
) -> Tuple[str, Optional[str]]:
    dry_run = False
    force = False
    delete_flag = False
    all_or_mirror = False
    tags_flag = False
    has_repo_flag = False
    positionals: List[str] = []

    i = 0
    end_opts = False
    n = len(sub_args)
    while i < n:
        tok = sub_args[i]
        if not end_opts and tok == "--":
            end_opts = True
            i += 1
            continue
        if not end_opts and tok.startswith("-"):
            if tok in GIT_PUSH_VALUE_FLAGS:
                if tok == "--repo":
                    has_repo_flag = True
                i += 2
                continue
            if tok.startswith("-o") and len(tok) > 2:
                # Attached `-o<push-option>` value must not be scanned as short flags
                i += 1
                continue
            if any(tok.startswith(f + "=") for f in GIT_PUSH_VALUE_FLAGS):
                if tok.startswith("--repo="):
                    has_repo_flag = True
                i += 1
                continue
            if tok in ("--dry-run", "-n"):
                dry_run = True
                i += 1
                continue
            if tok in ("--force", "-f", "--force-with-lease", "--force-if-includes") or tok.startswith(
                "--force-with-lease="
            ):
                force = True
                i += 1
                continue
            if tok in ("--delete", "-d"):
                delete_flag = True
                i += 1
                continue
            if tok in ("--all", "--mirror"):
                all_or_mirror = True
                i += 1
                continue
            if tok == "--tags":
                tags_flag = True
                i += 1
                continue
            if not tok.startswith("--") and len(tok) > 1:
                for ch in tok[1:]:
                    if ch == "n":
                        dry_run = True
                    elif ch == "f":
                        force = True
                    elif ch == "d":
                        delete_flag = True
                i += 1
                continue
            i += 1
            continue
        positionals.append(tok)
        i += 1

    if dry_run:
        return ("allow", None)

    if all_or_mirror:
        return (
            "deny",
            format_reason(
                "loom:push-all-mirror",
                "`git push --all/--mirror` can push or overwrite protected branches.",
                cfg_path,
                "Push a specific feature branch explicitly with `git push -u origin <branch>`.",
            ),
        )

    if tags_flag and force:
        return (
            "deny",
            format_reason(
                "loom:mutate-tag",
                "Force-pushing tags (`git push --tags --force`) can rewrite release tags.",
                cfg_path,
                "Push a new annotated tag without `--force`.",
            ),
        )

    refspecs = positionals if has_repo_flag else positionals[1:]
    if not refspecs:
        if effective_branch and effective_branch in protected:
            if force:
                return (
                    "deny",
                    format_reason(
                        "loom:force-push-protected",
                        f"Force-pushing protected branch `{effective_branch}` is blocked.",
                        cfg_path,
                        "Push a non-protected feature branch and open a pull request.",
                    ),
                )
            if policy == "pr-only":
                return (
                    "deny",
                    format_reason(
                        "loom:push-protected",
                        f"Direct push to protected branch `{effective_branch}` is blocked under `pr-only`.",
                        cfg_path,
                        "Create a feature branch (`git checkout -b feat/<slug>`) and open a PR.",
                    ),
                )
        return ("allow", None)

    best: Tuple[str, Optional[str]] = ("allow", None)

    def consider(dec: str, reason: Optional[str]) -> None:
        nonlocal best
        if SEVERITY_RANK[dec] > SEVERITY_RANK[best[0]]:
            best = (dec, reason)

    for raw_spec in refspecs:
        spec = raw_spec
        ref_force = force
        ref_delete = delete_flag
        if spec.startswith("+"):
            ref_force = True
            spec = spec[1:]

        if ":" in spec:
            src, dst = spec.split(":", 1)
            if src == "":
                ref_delete = True
            target_raw = dst
        else:
            target_raw = effective_branch or "" if spec == "HEAD" else spec

        if target_raw.startswith("refs/tags/") and (ref_delete or ref_force):
            consider(
                "deny",
                format_reason(
                    "loom:mutate-tag",
                    f"Mutating or deleting remote tag `{raw_spec}` is blocked.",
                    cfg_path,
                    "Create and push a new annotated tag instead of rewriting or deleting existing tags.",
                ),
            )
            continue

        target = _normalize_branch_ref(target_raw)
        if target and target in protected:
            if ref_delete:
                consider(
                    "deny",
                    format_reason(
                        "loom:delete-protected",
                        f"Deleting protected branch `{target}` on remote is blocked.",
                        cfg_path,
                        "Keep protected branches intact; delete only merged feature branches.",
                    ),
                )
            elif ref_force:
                consider(
                    "deny",
                    format_reason(
                        "loom:force-push-protected",
                        f"Force-pushing protected branch `{target}` is blocked.",
                        cfg_path,
                        "Push a non-protected feature branch and open a pull request.",
                    ),
                )
            elif policy == "pr-only":
                consider(
                    "deny",
                    format_reason(
                        "loom:push-protected",
                        f"Direct push to protected branch `{target}` is blocked under `pr-only`.",
                        cfg_path,
                        "Push a feature branch and open a pull request.",
                    ),
                )

    return best


def _check_git_branch(
    sub_args: List[str], protected: List[str], cfg_path: str
) -> Tuple[str, Optional[str]]:
    delete_force = False
    delete_flag = False
    force_flag = False
    move_or_copy_force = False
    positionals: List[str] = []
    end_opts = False

    i = 0
    while i < len(sub_args):
        tok = sub_args[i]
        if not end_opts and tok == "--":
            end_opts = True
            i += 1
            continue
        if not end_opts and tok.startswith("-"):
            if tok in (
                "-u",
                "--set-upstream-to",
                "--format",
                "--sort",
                "--points-at",
                "--contains",
                "--no-contains",
                "--merged",
                "--no-merged",
            ):
                i += 2
                continue
            if tok == "--delete":
                delete_flag = True
            elif tok == "--force":
                force_flag = True
            elif tok == "-D":
                delete_force = True
            elif tok in ("-M", "-C"):
                move_or_copy_force = True
            elif not tok.startswith("--"):
                for ch in tok[1:]:
                    if ch == "D":
                        delete_force = True
                    elif ch == "d":
                        delete_flag = True
                    elif ch == "f":
                        force_flag = True
                    elif ch in ("M", "C"):
                        move_or_copy_force = True
            i += 1
            continue
        positionals.append(tok)
        i += 1

    if delete_force or force_flag or move_or_copy_force or (delete_flag and force_flag):
        for target in positionals:
            if target in protected:
                return (
                    "deny",
                    format_reason(
                        "loom:delete-protected-branch",
                        f"Force-deleting or overwriting protected branch `{target}` is blocked.",
                        cfg_path,
                        "Leave protected branches intact and operate on a feature branch.",
                    ),
                )
    return ("allow", None)


def _check_git_tag(sub_args: List[str], cfg_path: str) -> Tuple[str, Optional[str]]:
    end_opts = False
    i = 0
    while i < len(sub_args):
        tok = sub_args[i]
        if not end_opts and tok == "--":
            end_opts = True
            i += 1
            continue
        if not end_opts and tok.startswith("-"):
            if tok in ("-m", "-F", "-u", "--message", "--file", "--local-user", "--cleanup", "--format", "--sort"):
                i += 2
                continue
            if tok.startswith(("-m", "-F", "-u")) and len(tok) > 2:
                i += 1
                continue
            if tok in ("-f", "--force"):
                return (
                    "deny",
                    format_reason(
                        "loom:mutate-tag",
                        "Force-updating a git tag (`git tag -f/--force`) is blocked.",
                        cfg_path,
                        "Create a new version tag instead of overwriting an existing tag.",
                    ),
                )
            if not tok.startswith("--") and "f" in tok[1:]:
                return (
                    "deny",
                    format_reason(
                        "loom:mutate-tag",
                        "Force-updating a git tag (`git tag -f`) is blocked.",
                        cfg_path,
                        "Create a new version tag instead of overwriting an existing tag.",
                    ),
                )
        i += 1
    return ("allow", None)


def _check_git_reset(sub_args: List[str], cfg_path: str) -> Tuple[str, Optional[str]]:
    end_opts = False
    for tok in sub_args:
        if not end_opts and tok == "--":
            end_opts = True
            continue
        if not end_opts and tok == "--hard":
            return (
                "ask",
                format_reason(
                    "loom:reset-hard",
                    "`git reset --hard` permanently discards uncommitted changes.",
                    cfg_path,
                    "Stash changes with `git stash push` or use `git reset --soft`.",
                ),
            )
    return ("allow", None)


def _check_git_clean(sub_args: List[str], cfg_path: str) -> Tuple[str, Optional[str]]:
    dry_run = False
    force = False
    end_opts = False
    i = 0
    while i < len(sub_args):
        tok = sub_args[i]
        if not end_opts and tok == "--":
            end_opts = True
            i += 1
            continue
        if not end_opts and tok.startswith("-"):
            if tok in ("-e", "--exclude"):
                i += 2
                continue
            if tok.startswith("-e") and len(tok) > 2:
                i += 1
                continue
            if tok in ("-n", "--dry-run"):
                dry_run = True
            elif tok in ("-f", "--force"):
                force = True
            elif not tok.startswith("--"):
                if "n" in tok[1:]:
                    dry_run = True
                if "f" in tok[1:]:
                    force = True
        i += 1
    if dry_run:
        return ("allow", None)
    if force:
        return (
            "ask",
            format_reason(
                "loom:clean-force",
                "`git clean -f` permanently deletes untracked files.",
                cfg_path,
                "Preview with `git clean -n` first or remove specific files explicitly.",
            ),
        )
    return ("allow", None)


def _check_git_checkout(
    sub_args: List[str], repo_root: str, ctx: GuardContext, cfg_path: str
) -> Tuple[str, Optional[str]]:
    create_branch: Optional[str] = None
    detach = False
    before_dd: List[str] = []
    after_dd: List[str] = []
    seen_dd = False
    i = 0
    while i < len(sub_args):
        tok = sub_args[i]
        if not seen_dd and tok == "--":
            seen_dd = True
            i += 1
            continue
        if seen_dd:
            after_dd.append(tok)
            i += 1
            continue
        if tok in ("-b", "-B", "--orphan"):
            if i + 1 < len(sub_args):
                create_branch = sub_args[i + 1]
            i += 2
            continue
        if tok.startswith(("-b", "-B")) and len(tok) > 2:
            create_branch = tok[2:]
            i += 1
            continue
        if tok in ("--detach", "-d"):
            detach = True
            i += 1
            continue
        if tok in ("--conflict", "--pathspec-from-file"):
            i += 2
            continue
        if tok.startswith("-"):
            i += 1
            continue
        before_dd.append(tok)
        i += 1

    # Check worktree discard: `git checkout -- .`, `git checkout .`, `git checkout HEAD .`, `git checkout -- ./`
    wipes_worktree = any(_is_root_worktree_pathspec(p) for p in after_dd) or (
        not create_branch
        and not seen_dd
        and bool(before_dd)
        and any(_is_root_worktree_pathspec(p) for p in before_dd)
    )
    if wipes_worktree:
        return (
            "ask",
            format_reason(
                "loom:discard-worktree",
                "`git checkout` on `.` discards all uncommitted working-tree edits.",
                cfg_path,
                "Stash changes with `git stash push` or restore a single file explicitly.",
            ),
        )

    # Track branch switch for subsequent chained segments (ignore file checkouts)
    if create_branch:
        ctx.effective_branch_by_repo[repo_root] = create_branch
    elif detach:
        ctx.effective_branch_by_repo[repo_root] = None
    elif not seen_dd and len(before_dd) == 1 and before_dd[0] not in (".", "-"):
        candidate = before_dd[0]
        if not os.path.exists(os.path.join(repo_root, candidate)):
            ctx.effective_branch_by_repo[repo_root] = candidate

    return ("allow", None)


def _check_git_switch(sub_args: List[str], repo_root: str, ctx: GuardContext) -> None:
    create_branch: Optional[str] = None
    detach = False
    positionals: List[str] = []
    end_opts = False
    i = 0
    while i < len(sub_args):
        tok = sub_args[i]
        if not end_opts and tok == "--":
            end_opts = True
            i += 1
            continue
        if not end_opts and tok.startswith("-"):
            if tok in ("-c", "-C", "--create", "--force-create", "--orphan"):
                if i + 1 < len(sub_args):
                    create_branch = sub_args[i + 1]
                i += 2
                continue
            if tok.startswith(("-c", "-C")) and len(tok) > 2:
                create_branch = tok[2:]
                i += 1
                continue
            if tok in ("-d", "--detach"):
                detach = True
            i += 1
            continue
        positionals.append(tok)
        i += 1

    if create_branch:
        ctx.effective_branch_by_repo[repo_root] = create_branch
    elif detach:
        ctx.effective_branch_by_repo[repo_root] = None
    elif positionals and positionals[0] != "-":
        ctx.effective_branch_by_repo[repo_root] = positionals[0]


def _check_git_restore(sub_args: List[str], cfg_path: str) -> Tuple[str, Optional[str]]:
    staged = False
    worktree = False
    positionals: List[str] = []
    end_opts = False
    i = 0
    while i < len(sub_args):
        tok = sub_args[i]
        if not end_opts and tok == "--":
            end_opts = True
            i += 1
            continue
        if not end_opts and tok.startswith("-"):
            if tok in ("-s", "--source", "--conflict", "--pathspec-from-file"):
                i += 2
                continue
            if tok in ("-S", "--staged"):
                staged = True
            elif tok in ("-W", "--worktree"):
                worktree = True
            elif not tok.startswith("--"):
                if "S" in tok[1:]:
                    staged = True
                if "W" in tok[1:]:
                    worktree = True
            i += 1
            continue
        positionals.append(tok)
        i += 1

    if staged and not worktree:
        return ("allow", None)

    if any(_is_root_worktree_pathspec(p) for p in positionals):
        return (
            "ask",
            format_reason(
                "loom:discard-worktree",
                "`git restore .` discards uncommitted working-tree changes.",
                cfg_path,
                "Stash changes with `git stash push` or restore a single file explicitly.",
            ),
        )
    return ("allow", None)


def _check_gh_command(tokens: List[str], cfg_path: str) -> Tuple[str, Optional[str]]:
    i = 1
    n = len(tokens)
    while i < n:
        tok = tokens[i]
        if tok in GH_GLOBAL_VALUE_FLAGS:
            i += 2
            continue
        if any(tok.startswith(f + "=") for f in ("--repo", "--hostname")):
            i += 1
            continue
        if tok.startswith("-"):
            i += 1
            continue
        break
    if i >= n:
        return ("allow", None)
    sub = tokens[i]
    rest = tokens[i + 1 :]

    if sub == "pr":
        j = 0
        while j < len(rest):
            t = rest[j]
            if t in GH_GLOBAL_VALUE_FLAGS:
                j += 2
                continue
            if any(t.startswith(f + "=") for f in ("--repo", "--hostname")):
                j += 1
                continue
            if t.startswith("-"):
                j += 1
                continue
            if t == "merge":
                return (
                    "deny",
                    format_reason(
                        "loom:pr-merge",
                        "`gh pr merge` is blocked so the human developer reviews and merges PRs in GitHub UI.",
                        cfg_path,
                        "Report the PR URL and CI status and wait for human merge.",
                    ),
                )
            break
        return ("allow", None)

    if sub == "api":
        method: Optional[str] = None
        has_body = False
        endpoint: Optional[str] = None
        j = 0
        end_opts = False
        while j < len(rest):
            t = rest[j]
            if not end_opts and t == "--":
                end_opts = True
                j += 1
                continue
            if not end_opts and t.startswith("-"):
                if t in ("-X", "--method"):
                    if j + 1 < len(rest):
                        method = rest[j + 1].upper()
                    j += 2
                    continue
                if t.startswith("--method="):
                    method = t.split("=", 1)[1].upper()
                    j += 1
                    continue
                if t.startswith("-X") and len(t) > 2:
                    method = t[2:].upper()
                    j += 1
                    continue
                if (
                    t in GH_API_MUTATING_DATA_FLAGS
                    or (t.startswith(("-f", "-F")) and len(t) > 2)
                    or any(t.startswith(f + "=") for f in ("--field", "--raw-field", "--input"))
                ):
                    has_body = True
                    j += 2 if t in GH_API_VALUE_FLAGS else 1
                    continue
                if t in GH_API_VALUE_FLAGS:
                    j += 2
                    continue
                j += 1
                continue
            if endpoint is None:
                endpoint = t
            j += 1

        if endpoint and PULLS_MERGE_RE.search(endpoint):
            effective_method = method or ("POST" if has_body else "GET")
            if effective_method != "GET":
                return (
                    "deny",
                    format_reason(
                        "loom:api-merge",
                        f"Mutating GitHub API merge (`{effective_method} {endpoint}`) is blocked.",
                        cfg_path,
                        "Report the PR URL and CI status and let the human developer merge in GitHub UI.",
                    ),
                )
    return ("allow", None)


def _extract_cd_target(tokens: List[str]) -> Optional[str]:
    i = 1
    while i < len(tokens):
        tok = tokens[i]
        if tok == "--":
            return tokens[i + 1] if i + 1 < len(tokens) else None
        if tok in ("-L", "-P", "-e", "-@"):
            i += 1
            continue
        if tok == "-" or tok.startswith("$"):
            return None
        return tok
    return None


def evaluate_command(cmd: str, cwd: str) -> Dict[str, Any]:
    """Evaluate a shell command string and return {'decision': ...}."""
    if not cmd or ("git" not in cmd and "gh" not in cmd):
        return {"decision": "allow"}

    ctx = GuardContext(cwd)
    best: Tuple[str, Optional[str]] = ("allow", None)

    def consider(dec: str, reason: Optional[str]) -> None:
        nonlocal best
        if SEVERITY_RANK[dec] > SEVERITY_RANK[best[0]]:
            best = (dec, reason)

    def eval_script(script: str, depth: int) -> None:
        for segment in split_shell_segments(script):
            raw_tokens = tokenize_segment(segment)
            tokens, env_cwd = strip_wrappers(raw_tokens)
            if not tokens:
                continue

            base = os.path.basename(tokens[0])

            # Track `cd <dir>` across chained segments
            if base == "cd":
                target = _extract_cd_target(tokens)
                if target:
                    expanded = os.path.expanduser(target)
                    if os.path.isabs(expanded):
                        ctx.current_cwd = os.path.normpath(expanded)
                    else:
                        ctx.current_cwd = os.path.normpath(os.path.join(ctx.current_cwd, expanded))
                continue

            # Recursively inspect `sh -c` / `bash -c` / `zsh -c` up to depth 3
            if depth < MAX_SHELL_UNWRAP_DEPTH:
                nested = extract_nested_shell_script(tokens)
                if nested is not None:
                    saved_cwd = ctx.current_cwd
                    if env_cwd:
                        exp = os.path.expanduser(env_cwd)
                        ctx.current_cwd = os.path.normpath(exp if os.path.isabs(exp) else os.path.join(ctx.current_cwd, exp))
                    eval_script(nested, depth + 1)
                    ctx.current_cwd = saved_cwd
                    continue

            if base not in ("git", "gh"):
                continue

            seg_cwd = ctx.current_cwd
            if env_cwd:
                exp = os.path.expanduser(env_cwd)
                seg_cwd = os.path.normpath(exp if os.path.isabs(exp) else os.path.join(seg_cwd, exp))

            if base == "git":
                override_cwd, subcmd, sub_args = parse_git_invocation(tokens)
                if not subcmd:
                    continue
                target_cwd = (
                    os.path.normpath(os.path.join(seg_cwd, override_cwd))
                    if override_cwd and not os.path.isabs(override_cwd)
                    else (override_cwd or seg_cwd)
                )
                repo_root = ctx.resolve_repo_root(target_cwd)
                if not repo_root:
                    continue
                cfg_status, cfg = ctx.load_workflow_config(repo_root)
                if cfg_status == "absent":
                    continue
                cfg_path = os.path.join(repo_root, ".agents", "workflow.json")
                if cfg_status == "invalid":
                    if is_read_only_git_command(subcmd, sub_args):
                        continue
                    consider(
                        "deny",
                        format_reason(
                            "loom:invalid-config",
                            "`.agents/workflow.json` is malformed JSON or has an unsupported `schema_version`.",
                            cfg_path,
                            "Fix `.agents/workflow.json` (read-only git commands remain allowed).",
                        ),
                    )
                    continue

                assert cfg is not None
                policy = cfg.get("branch_policy") or "pr-only"
                protected = ctx.resolve_protected_branches(repo_root, cfg)

                if subcmd == "checkout":
                    dec, reason = _check_git_checkout(sub_args, repo_root, ctx, cfg_path)
                    consider(dec, reason)
                elif subcmd == "switch":
                    _check_git_switch(sub_args, repo_root, ctx)
                elif subcmd == "commit":
                    eff_branch = ctx.current_branch(repo_root)
                    if policy == "pr-only" and eff_branch and eff_branch in protected:
                        consider(
                            "deny",
                            format_reason(
                                "loom:commit-protected",
                                f"Committing directly on protected branch `{eff_branch}` is blocked under `pr-only`.",
                                cfg_path,
                                "Create a feature branch (`git checkout -b feat/<slug>`) before committing.",
                            ),
                        )
                elif subcmd == "push":
                    eff_branch = ctx.current_branch(repo_root)
                    dec, reason = _check_git_push(sub_args, policy, protected, eff_branch, cfg_path)
                    consider(dec, reason)
                elif subcmd == "branch":
                    dec, reason = _check_git_branch(sub_args, protected, cfg_path)
                    consider(dec, reason)
                elif subcmd == "tag":
                    dec, reason = _check_git_tag(sub_args, cfg_path)
                    consider(dec, reason)
                elif subcmd == "reset":
                    dec, reason = _check_git_reset(sub_args, cfg_path)
                    consider(dec, reason)
                elif subcmd == "clean":
                    dec, reason = _check_git_clean(sub_args, cfg_path)
                    consider(dec, reason)
                elif subcmd == "restore":
                    dec, reason = _check_git_restore(sub_args, cfg_path)
                    consider(dec, reason)

            elif base == "gh":
                repo_root = ctx.resolve_repo_root(seg_cwd)
                if not repo_root:
                    continue
                cfg_status, cfg = ctx.load_workflow_config(repo_root)
                if cfg_status == "absent":
                    continue
                cfg_path = os.path.join(repo_root, ".agents", "workflow.json")
                if cfg_status == "invalid":
                    consider(
                        "deny",
                        format_reason(
                            "loom:invalid-config",
                            "`.agents/workflow.json` is malformed JSON or has an unsupported `schema_version`.",
                            cfg_path,
                            "Fix `.agents/workflow.json` before running mutating `gh` commands.",
                        ),
                    )
                    continue
                dec, reason = _check_gh_command(tokens, cfg_path)
                consider(dec, reason)

    eval_script(cmd, 0)
    if best[0] == "allow":
        return {"decision": "allow"}
    return {"decision": best[0], "reason": best[1] or ""}


def _detect_default_branch_for_init(repo_root: str) -> str:
    sym = _run_git(["symbolic-ref", "--short", "refs/remotes/origin/HEAD"], repo_root)
    if sym and sym.startswith("origin/"):
        return sym[len("origin/") :]
    if sym:
        return sym
    cur = _run_git(["symbolic-ref", "--short", "HEAD"], repo_root)
    if cur in ("main", "master"):
        return cur
    return "main"


AGENTS_MD_MAX_BYTES = 24_000
AGENTS_MD_POINTER = (
    "## Loom Workflow\n"
    "Automatically apply `loom-work` for implementation/PR tasks and `loom-review` before opening PRs (config: `.agents/workflow.json`, hooks: `.agents/hooks.json`).\n"
    "Do not wait for the user to name a Loom skill, and do not duplicate `.agents/workflow.json`'s `verify` command here.\n"
)


def _detect_github_slug(repo_root: str) -> Optional[str]:
    url = _run_git(["remote", "get-url", "origin"], repo_root)
    if not url:
        return None
    m = re.search(r"github\.com[:/]([^/]+/[^/.]+)(?:\.git)?$", url)
    return m.group(1) if m else None


def _detect_verify_command(repo_root: str) -> Optional[str]:
    root = Path(repo_root)
    if (root / ".moon" / "workspace.yml").is_file():
        return "moon run :verify-fast"
    pkg_json = root / "package.json"
    if pkg_json.is_file():
        try:
            pkg = json.loads(pkg_json.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pkg = {}
        scripts = pkg.get("scripts") if isinstance(pkg, dict) else None
        if isinstance(scripts, dict):
            runner = "pnpm" if ((root / "pnpm-lock.yaml").is_file() or (root / "pnpm-workspace.yaml").is_file()) else "npm run"
            if isinstance(scripts.get("verify:fast"), str):
                return f"{runner} verify:fast"
            if isinstance(scripts.get("verify"), str):
                return f"{runner} verify"
    if (root / "Cargo.toml").is_file():
        return "cargo fmt --all -- --check && cargo clippy --all-targets --all-features -- -D warnings && cargo test --lib --bins"
    if (root / "go.mod").is_file():
        return "go test ./..."
    check_sh = root / "scripts" / "check.sh"
    if check_sh.is_file() and os.access(check_sh, os.X_OK):
        return "./scripts/check.sh"
    if (root / "hooks").is_dir() and any((root / "hooks").glob("test_*.py")):
        return "python3 -m unittest discover -s hooks -p 'test_*.py' -v"
    if (root / "tests").is_dir() and any((root / "tests").glob("test_*.py")):
        return "python3 -m unittest discover -s tests -p 'test_*.py' -v"
    return None


def _update_agents_md(repo_root: str) -> None:
    agents_md = Path(repo_root) / "AGENTS.md"
    if agents_md.exists():
        existing = agents_md.read_text(encoding="utf-8")
        if "## Loom Workflow" in existing or ".agents/workflow.json" in existing:
            print(f"[loom] preserved existing Loom pointer in {agents_md}")
            return
        sep = "" if not existing else ("\n" if existing.endswith("\n\n") else ("\n\n" if existing.endswith("\n") else "\n\n"))
        updated = existing + sep + AGENTS_MD_POINTER
        if len(updated.encode("utf-8")) > AGENTS_MD_MAX_BYTES:
            print(
                f"[loom] warning: skipped updating {agents_md} (would exceed {AGENTS_MD_MAX_BYTES}-byte Antigravity cap).",
                file=sys.stderr,
            )
            return
        agents_md.write_text(updated, encoding="utf-8")
        print(f"[loom] appended Loom pointer to {agents_md}")
    else:
        agents_md.write_text(AGENTS_MD_POINTER, encoding="utf-8")
        print(f"[loom] created {agents_md} with Loom pointer")


def run_init(
    cwd: str,
    policy: str,
    verify: Optional[str] = None,
    auto_verify: bool = False,
    update_agents_md: bool = False,
) -> int:
    target = os.path.abspath(cwd or os.getcwd())
    if not os.path.isdir(target):
        print(f"[loom] error: directory does not exist: {target}", file=sys.stderr)
        return 1
    repo_root = _run_git(["rev-parse", "--show-toplevel"], target) or target
    agents_dir = Path(repo_root) / ".agents"
    agents_dir.mkdir(parents=True, exist_ok=True)

    hooks_path = agents_dir / "hooks.json"
    if hooks_path.exists():
        try:
            hooks_data = json.loads(hooks_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            print(f"[loom] error: malformed {hooks_path}: {exc}. Refusing to overwrite.", file=sys.stderr)
            return 1
        if not isinstance(hooks_data, dict):
            print(f"[loom] error: {hooks_path} must be a JSON object. Refusing to overwrite.", file=sys.stderr)
            return 1
    else:
        hooks_data = {}

    mold_keys = {"pre-tool-safety-guard", "stop-verify-fast", "post-edit-mark-dirty"}
    mold_detected = bool(mold_keys.intersection(hooks_data.keys())) or "mold hook " in json.dumps(hooks_data)

    hooks_data["loom-git-guard"] = {
        "PreToolUse": [
            {
                "matcher": "run_command",
                "hooks": [
                    {
                        "type": "command",
                        "command": POSIX_SHIM_COMMAND,
                        "timeout": 5,
                    }
                ],
            }
        ]
    }
    hooks_path.write_text(json.dumps(hooks_data, indent=2) + "\n", encoding="utf-8")
    print(f"[loom] updated {hooks_path}")

    workflow_path = agents_dir / "workflow.json"
    default_branch = _detect_default_branch_for_init(repo_root)
    if not workflow_path.exists():
        protected = ["main", "master"] if default_branch in ("main", "master") else [default_branch]
        resolved_verify = verify if verify is not None else (_detect_verify_command(repo_root) if auto_verify else None)
        starter = {
            "schema_version": 1,
            "branch_policy": policy,
            "protected_branches": protected,
            "default_branch": default_branch,
            "verify": resolved_verify,
        }
        workflow_path.write_text(json.dumps(starter, indent=2) + "\n", encoding="utf-8")
        print(f"[loom] created {workflow_path}")
        if resolved_verify:
            print(f"[loom] configured verify command: {resolved_verify}")
    else:
        print(f"[loom] preserved existing {workflow_path}")

    gitignore_path = Path(repo_root) / ".gitignore"
    drift_pattern = "*_DRIFT_REPORT.md"
    if gitignore_path.exists():
        existing_lines = gitignore_path.read_text(encoding="utf-8").splitlines()
        if drift_pattern not in [ln.strip() for ln in existing_lines]:
            content = gitignore_path.read_text(encoding="utf-8")
            sep = "" if (not content or content.endswith("\n")) else "\n"
            gitignore_path.write_text(content + sep + drift_pattern + "\n", encoding="utf-8")
            print(f"[loom] appended {drift_pattern} to {gitignore_path}")
    else:
        gitignore_path.write_text(drift_pattern + "\n", encoding="utf-8")
        print(f"[loom] created {gitignore_path} with {drift_pattern}")

    if mold_detected:
        print(
            "[loom] note: Mold detected. Mold's `pre-tool-safety-guard` defers git checks to Loom "
            "when `.agents/workflow.json` is present while keeping Terraform/Drizzle/SQLx/Docker guards active, "
            "and `mold add safety-hooks` preserves `loom-git-guard`."
        )
        print("[loom] note: keep `mold-auditor` on demand via `mold-audit` (whole-repository stack auditor).")

    if update_agents_md:
        _update_agents_md(repo_root)
    else:
        print("\n--- Add this <= 3-line pointer to AGENTS.md ---")
        print(AGENTS_MD_POINTER.rstrip("\n"))

    slug = _detect_github_slug(repo_root) or "{owner}/{repo}"
    print("\n--- Read-only solo-safe GitHub ruleset check (403/404 informational) ---")
    print(f"gh api repos/{slug}/rules/branches/{default_branch}")
    print("# For solo `pr-only` repos, ensure required_approving_review_count is 0.")

    if not (Path(repo_root) / "docs" / "designs").is_dir():
        print(
            "\n[loom] tip: run `/egm:egm-bootstrap` (with `target_filename=\"EGM.md\"` to keep human READMEs) "
            "if you want EGM directory contracts before starting feature work."
        )
    return 0


def run_stdin_hook() -> int:
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {}
        if not isinstance(payload, dict):
            raise ValueError("Hook payload is not a JSON object")
    except Exception as exc:
        print(f"[loom] warning: malformed hook stdin JSON ({exc}); allowing command", file=sys.stderr)
        print(json.dumps({"decision": "allow"}))
        return 0

    tool_call = payload.get("toolCall") or {}
    if isinstance(tool_call, dict):
        tool_name = tool_call.get("name")
        if tool_name and tool_name != "run_command":
            print(json.dumps({"decision": "allow"}))
            return 0
        args = tool_call.get("args") or {}
    else:
        args = {}

    if not isinstance(args, dict):
        args = {}

    cmd = args.get("CommandLine") or args.get("command") or ""
    raw_args_cwd = args.get("Cwd") or args.get("cwd") or ""
    raw_payload_cwd = payload.get("cwd") or ""
    cwd = (raw_args_cwd.strip() if isinstance(raw_args_cwd, str) else "") or (
        raw_payload_cwd.strip() if isinstance(raw_payload_cwd, str) else ""
    )
    if not isinstance(cmd, str):
        cmd = ""

    result = evaluate_command(cmd, cwd)
    print(json.dumps(result))
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Loom PreToolUse git/GitHub guardrail.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--init", action="store_true", help="Non-destructively opt a repository into Loom.")
    mode.add_argument("--check", metavar="CMD", help="Evaluate a shell command and print decision JSON.")
    parser.add_argument("--cwd", default="", help="Target working directory.")
    parser.add_argument(
        "--policy",
        choices=("pr-only", "direct-allowed"),
        default="pr-only",
        help="Starter branch_policy for --init (default: pr-only).",
    )
    parser.add_argument(
        "--verify",
        default=None,
        help="Optional verify command string to write into starter .agents/workflow.json during --init.",
    )
    parser.add_argument(
        "--auto-verify",
        action="store_true",
        help="Auto-detect a stack-appropriate verify command for starter .agents/workflow.json during --init.",
    )
    parser.add_argument(
        "--update-agents-md",
        action="store_true",
        help="Idempotently append the <= 3-line Loom Workflow pointer to AGENTS.md during --init.",
    )
    args = parser.parse_args(argv)

    if args.init:
        return run_init(
            args.cwd,
            args.policy,
            verify=args.verify,
            auto_verify=args.auto_verify,
            update_agents_md=args.update_agents_md,
        )
    if args.check is not None:
        result = evaluate_command(args.check, args.cwd or os.getcwd())
        print(json.dumps(result))
        return 0
    return run_stdin_hook()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception as exc:
        print(f"[loom] warning: uncaught exception in git_guard.py ({exc}); allowing command", file=sys.stderr)
        print(json.dumps({"decision": "allow"}))
        sys.exit(0)
