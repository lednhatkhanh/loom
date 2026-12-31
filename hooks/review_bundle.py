#!/usr/bin/env python3
"""Loom deterministic verification and diff bundler for fresh-context code review.

Zero-dependency Python 3.9+ stdlib script executed by `loom-review` before
dispatching reviewer subagents.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

MAX_CHUNK_LINES = 700
MAX_CHUNK_BYTES = 40960  # 40 KB (40 * 1024)
VERIFY_TAIL_MAX_LINES = 100
VERIFY_TAIL_MAX_BYTES = 8192
DEFAULT_VERIFY_TIMEOUT = 600
MAX_ADR_FILES = 5
EMPTY_TREE_HASH = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"

EGM_ROOT_SCRATCH_EXACT = {
    "concepts_brief.md",
    "design_draft.md",
    "zoom_out_report.md",
    "comprehension_report.md",
    "critic_report.md",
    "intermediate_zoom_out_report.md",
    "implementation_readiness_report.md",
    "consolidated_review_report.md",
    "goldfish_review_report.md",
}

EGM_CONTRACT_HEADINGS_RE = re.compile(r"^##\s+(Interface|Subdirectories)\b", re.MULTILINE)


def _run_git(args: Sequence[str], cwd: str, check_rc: bool = True) -> Tuple[int, str]:
    proc = subprocess.run(
        ["git", "-c", "core.quotepath=false", *args],
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        errors="replace",
    )
    if check_rc and proc.returncode != 0:
        return proc.returncode, ""
    return proc.returncode, proc.stdout


def _load_workflow_config(repo_root: str) -> Tuple[str, Dict[str, Any]]:
    """Return ('absent'|'ok'|'invalid', dict)."""
    cfg_path = Path(repo_root) / ".agents" / "workflow.json"
    if not cfg_path.is_file():
        return ("absent", {})
    try:
        data = json.loads(cfg_path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return ("invalid", {})
        return ("ok", data)
    except (OSError, ValueError):
        return ("invalid", {})


def _resolve_default_branch(repo_root: str, cfg: Dict[str, Any]) -> str:
    if isinstance(cfg.get("default_branch"), str) and cfg["default_branch"]:
        return cfg["default_branch"]
    rc, sym = _run_git(["symbolic-ref", "--short", "refs/remotes/origin/HEAD"], repo_root)
    sym = sym.strip()
    if rc == 0 and sym:
        return sym[len("origin/") :] if sym.startswith("origin/") else sym
    protected = cfg.get("protected_branches")
    if isinstance(protected, list) and protected and isinstance(protected[0], str):
        return protected[0]
    return "main"


def _resolve_base_ref(repo_root: str, cfg: Dict[str, Any], explicit_base: Optional[str]) -> str:
    if explicit_base:
        return explicit_base
    default_branch = _resolve_default_branch(repo_root, cfg)
    rc, _ = _run_git(["rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{default_branch}"], repo_root)
    if rc == 0:
        return f"origin/{default_branch}"
    return default_branch


def _is_inside(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def _is_sensitive_untracked(rel_path: str) -> bool:
    name = os.path.basename(rel_path)
    return name.startswith(".env") or name.endswith(".pem") or name.endswith(".key")


def _is_egm_root_scratch(rel_path: str) -> bool:
    if "/" in rel_path or "\\" in rel_path:
        return False
    return rel_path in EGM_ROOT_SCRATCH_EXACT or rel_path.endswith("_DRIFT_REPORT.md")


def _cap_output_tail(text: str) -> str:
    lines = text.splitlines()
    if len(lines) > VERIFY_TAIL_MAX_LINES:
        lines = lines[-VERIFY_TAIL_MAX_LINES:]
    joined = "\n".join(lines)
    encoded = joined.encode("utf-8", errors="replace")
    if len(encoded) > VERIFY_TAIL_MAX_BYTES:
        joined = encoded[-VERIFY_TAIL_MAX_BYTES:].decode("utf-8", errors="replace")
    return joined


def _safe_fence(text: str) -> str:
    """Return a backtick fence strictly longer than any backtick run in `text`."""
    runs = [len(m.group(0)) for m in re.finditer(r"`+", text)]
    return "`" * max(4, (max(runs) + 1) if runs else 4)


def _run_verify(repo_root: str, verify_cmd: Optional[str], timeout_sec: int) -> Dict[str, Any]:
    if not verify_cmd:
        return {"ran": False}
    start = time.monotonic()
    proc = subprocess.Popen(
        verify_cmd,
        shell=True,
        cwd=repo_root,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
        start_new_session=True,
    )
    try:
        out, _ = proc.communicate(timeout=timeout_sec)
        duration = round(time.monotonic() - start, 3)
        return {
            "ran": True,
            "command": verify_cmd,
            "exit_code": proc.returncode,
            "timed_out": False,
            "duration_sec": duration,
            "output_tail": _cap_output_tail(out or ""),
        }
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except OSError:
            proc.terminate()
        try:
            out, _ = proc.communicate(timeout=3)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                proc.kill()
            out, _ = proc.communicate()
        duration = round(time.monotonic() - start, 3)
        return {
            "ran": True,
            "command": verify_cmd,
            "exit_code": "TIMEOUT",
            "timed_out": True,
            "duration_sec": duration,
            "output_tail": _cap_output_tail(out or ""),
        }


def _extract_path_from_diff_block(lines: Sequence[str]) -> str:
    """Extract canonical repo-relative path from a git diff block (handles spaces, quotes, and ` b/`)."""
    for ln in lines[1:12]:
        stripped = ln.rstrip("\r\n")
        if stripped.startswith("+++ b/"):
            return stripped[len("+++ b/") :]
        if stripped.startswith('+++ "b/') and stripped.endswith('"'):
            return stripped[len('+++ "b/') : -1]
        if stripped.startswith("rename to "):
            return stripped[len("rename to ") :]
        if stripped.startswith("Binary files ") and " and b/" in stripped:
            part = stripped.split(" and b/", 1)[1]
            if part.endswith(" differ"):
                return part[: -len(" differ")]
    # Deleted file fallback (`+++ /dev/null`)
    for ln in lines[1:12]:
        stripped = ln.rstrip("\r\n")
        if stripped.startswith("--- a/"):
            return stripped[len("--- a/") :]
        if stripped.startswith('--- "a/') and stripped.endswith('"'):
            return stripped[len('--- "a/') : -1]
    # Header fallback
    header = lines[0].strip() if lines else ""
    if header.startswith("diff --git "):
        rest = header[len("diff --git ") :]
        if rest.startswith("a/"):
            parts = rest.split(" b/")
            if len(parts) >= 2:
                return parts[-1]
    return ""


def _split_diff_by_file(patch_text: str) -> List[Tuple[str, str]]:
    """Split unified diff text into [(file_path, patch_block), ...]."""
    if not patch_text.strip():
        return []
    raw_blocks: List[List[str]] = []
    cur_lines: List[str] = []

    for line in patch_text.splitlines(keepends=True):
        if line.startswith("diff --git "):
            if cur_lines:
                raw_blocks.append(cur_lines)
            cur_lines = [line]
        else:
            cur_lines.append(line)
    if cur_lines:
        raw_blocks.append(cur_lines)

    return [(_extract_path_from_diff_block(bl), "".join(bl)) for bl in raw_blocks]


def _untracked_file_patch(repo_root: str, rel_path: str) -> str:
    proc = subprocess.run(
        ["git", "-c", "core.quotepath=false", "diff", "--no-index", "--", "/dev/null", rel_path],
        cwd=repo_root,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        errors="replace",
    )
    out = proc.stdout or ""
    if not out:
        return f"diff --git a/{rel_path} b/{rel_path}\nnew file mode 100644\n--- /dev/null\n+++ b/{rel_path}\n"
    # Rewrite ONLY line 1 (`diff --git a/dev/null b/...`) without touching file body
    nl = out.find("\n")
    if nl != -1:
        first_line = out[:nl]
        if first_line.startswith("diff --git "):
            out = f"diff --git a/{rel_path} b/{rel_path}" + out[nl:]
    return out


def _discover_adrs(repo_root: Path) -> List[str]:
    found: List[str] = []
    decisions = repo_root / "docs" / "DECISIONS.md"
    if decisions.is_file():
        found.append("docs/DECISIONS.md")
    for adr_dir_name in ("adr", "adrs"):
        adr_dir = repo_root / "docs" / adr_dir_name
        if not adr_dir.is_dir():
            continue
        readme = adr_dir / "README.md"
        if readme.is_file():
            found.append(f"docs/{adr_dir_name}/README.md")
        md_files = sorted(
            p.relative_to(repo_root).as_posix()
            for p in adr_dir.glob("*.md")
            if p.name != "README.md"
        )
        remaining = MAX_ADR_FILES - len([f for f in found if f.startswith(f"docs/{adr_dir_name}/")])
        if remaining > 0:
            found.extend(md_files[:remaining])
    return found


def _discover_egm_contracts(repo_root: Path, changed_paths: Sequence[str]) -> List[str]:
    seen_dirs = set()
    contracts: List[str] = []
    seen_files = set()

    for rel in changed_paths:
        cur = (repo_root / rel).parent
        while True:
            try:
                cur_rel = cur.resolve().relative_to(repo_root.resolve())
            except ValueError:
                break
            if cur_rel in seen_dirs:
                break
            seen_dirs.add(cur_rel)

            egm_md = cur / "EGM.md"
            if egm_md.is_file():
                rp = egm_md.relative_to(repo_root).as_posix()
                if rp not in seen_files:
                    seen_files.add(rp)
                    contracts.append(rp)

            readme_md = cur / "README.md"
            if readme_md.is_file():
                try:
                    head_text = readme_md.read_text(encoding="utf-8", errors="replace")[:4096]
                except OSError:
                    head_text = ""
                if EGM_CONTRACT_HEADINGS_RE.search(head_text):
                    rp = readme_md.relative_to(repo_root).as_posix()
                    if rp not in seen_files:
                        seen_files.add(rp)
                        contracts.append(rp)

            if cur.resolve() == repo_root.resolve():
                break
            cur = cur.parent

    return sorted(contracts)


def _chunk_blocks(blocks: Sequence[Tuple[str, str]], out_dir: Path) -> List[Dict[str, Any]]:
    chunks: List[List[str]] = []
    cur_chunk: List[str] = []
    cur_lines = 0
    cur_bytes = 0

    for _, block in blocks:
        b_lines = len(block.splitlines())
        b_bytes = len(block.encode("utf-8", errors="replace"))
        if cur_chunk and (cur_lines + b_lines > MAX_CHUNK_LINES or cur_bytes + b_bytes > MAX_CHUNK_BYTES):
            chunks.append(cur_chunk)
            cur_chunk = []
            cur_lines = 0
            cur_bytes = 0
        cur_chunk.append(block)
        cur_lines += b_lines
        cur_bytes += b_bytes
        if b_lines > MAX_CHUNK_LINES or b_bytes > MAX_CHUNK_BYTES:
            chunks.append(cur_chunk)
            cur_chunk = []
            cur_lines = 0
            cur_bytes = 0

    if cur_chunk:
        chunks.append(cur_chunk)

    chunk_meta: List[Dict[str, Any]] = []
    for idx, parts in enumerate(chunks, start=1):
        content = "".join(parts)
        filename = f"review-chunk-{idx:02d}.patch"
        path = out_dir / filename
        path.write_text(content, encoding="utf-8")
        chunk_meta.append(
            {
                "name": filename,
                "path": str(path),
                "lines": len(content.splitlines()),
                "bytes": len(content.encode("utf-8")),
            }
        )
    return chunk_meta


def build_bundle(
    cwd: str,
    out_dir_arg: Optional[str] = None,
    base_arg: Optional[str] = None,
    spec_arg: Optional[str] = None,
    phase_arg: Optional[str] = None,
    verify_timeout: int = DEFAULT_VERIFY_TIMEOUT,
) -> Path:
    work_dir = os.path.abspath(cwd or os.getcwd())
    rc, root_out = _run_git(["rev-parse", "--show-toplevel"], work_dir)
    if rc != 0 or not root_out.strip():
        raise RuntimeError(f"Not inside a git repository: {work_dir}")
    repo_root_str = root_out.strip()
    repo_root = Path(repo_root_str)

    if out_dir_arg:
        out_dir = Path(out_dir_arg).expanduser().resolve()
        if _is_inside(out_dir, repo_root):
            raise ValueError(f"--out directory must reside outside the git working tree: {out_dir}")
        out_dir.mkdir(parents=True, exist_ok=True)
    else:
        out_dir = Path(tempfile.mkdtemp(prefix="loom-review-")).resolve()

    for stale in out_dir.glob("review-chunk-*.patch"):
        stale.unlink()

    cfg_status, cfg = _load_workflow_config(repo_root_str)
    base_ref = _resolve_base_ref(repo_root_str, cfg, base_arg)
    verify_cmd = cfg.get("verify") if isinstance(cfg.get("verify"), str) and cfg["verify"].strip() else None

    verify_result = _run_verify(repo_root_str, verify_cmd, verify_timeout) if cfg_status != "invalid" else {"ran": False}

    head_rc, _ = _run_git(["rev-parse", "--verify", "--quiet", "HEAD"], repo_root_str)
    unborn_head = head_rc != 0
    base_rc, _ = _run_git(["rev-parse", "--verify", "--quiet", base_ref], repo_root_str)
    base_exists = base_rc == 0
    base_note = ""

    if unborn_head:
        base_note = " (unborn HEAD; diffed against empty tree)"
        _, tracked_patch = _run_git(["diff", EMPTY_TREE_HASH], repo_root_str, check_rc=False)
        _, diff_stat = _run_git(["diff", "--stat", EMPTY_TREE_HASH], repo_root_str, check_rc=False)
        commits: List[str] = []
    elif base_exists:
        diff_rc, tracked_patch = _run_git(["diff", "--merge-base", base_ref], repo_root_str, check_rc=False)
        if diff_rc != 0:
            # Orphan branch / unrelated history: fall back cleanly to empty tree
            base_note = f" (no merge-base with `{base_ref}`; diffed against empty tree)"
            _, tracked_patch = _run_git(["diff", EMPTY_TREE_HASH], repo_root_str, check_rc=False)
            _, diff_stat = _run_git(["diff", "--stat", EMPTY_TREE_HASH], repo_root_str, check_rc=False)
            _, log_out = _run_git(["log", "--format=%s", "HEAD"], repo_root_str, check_rc=False)
            commits = [ln for ln in log_out.splitlines() if ln.strip()]
        else:
            _, diff_stat = _run_git(["diff", "--merge-base", "--stat", base_ref], repo_root_str, check_rc=False)
            _, log_out = _run_git(["log", "--format=%s", f"{base_ref}..HEAD"], repo_root_str, check_rc=False)
            commits = [ln for ln in log_out.splitlines() if ln.strip()]
    else:
        _, tracked_patch = _run_git(["diff", "HEAD"], repo_root_str, check_rc=False)
        _, diff_stat = _run_git(["diff", "--stat", "HEAD"], repo_root_str, check_rc=False)
        commits = []

    blocks = _split_diff_by_file(tracked_patch)

    _, untracked_raw = _run_git(["ls-files", "--others", "--exclude-standard", "-z"], repo_root_str, check_rc=False)
    untracked_files = [p for p in untracked_raw.split("\0") if p]
    skipped_sensitive: List[str] = []
    skipped_egm_scratch: List[str] = []
    included_untracked: List[str] = []

    for rel in sorted(untracked_files):
        if _is_sensitive_untracked(rel):
            skipped_sensitive.append(rel)
            continue
        if _is_egm_root_scratch(rel):
            skipped_egm_scratch.append(rel)
            continue
        included_untracked.append(rel)
        blocks.append((rel, _untracked_file_patch(repo_root_str, rel)))

    changed_files: List[str] = []
    seen_changed = set()
    for path, _ in blocks:
        if path and path not in seen_changed:
            seen_changed.add(path)
            changed_files.append(path)

    chunk_meta = _chunk_blocks(blocks, out_dir)
    total_lines = sum(c["lines"] for c in chunk_meta)
    total_bytes = sum(c["bytes"] for c in chunk_meta)

    agents_md = "AGENTS.md" if (repo_root / "AGENTS.md").is_file() else None
    adrs = _discover_adrs(repo_root)
    egm_contracts = _discover_egm_contracts(repo_root, changed_files)

    resolved_spec_abs: Optional[str] = None
    if spec_arg:
        spec_path = Path(spec_arg)
        if spec_path.is_absolute():
            resolved_spec_abs = str(spec_path)
        elif (repo_root / spec_path).exists():
            resolved_spec_abs = str((repo_root / spec_path).resolve())
        else:
            resolved_spec_abs = spec_arg

    md: List[str] = [
        "# Review Bundle Index",
        "",
        f"- **Repository:** `{repo_root_str}`",
        f"- **Base Ref:** `{base_ref}`{base_note}",
    ]
    if spec_arg:
        md.append(f"- **Spec:** `{spec_arg}`")
    if phase_arg:
        md.append(f"- **Active Phase:** `{phase_arg}`")
    md.append(f"- **Totals:** {len(changed_files)} files, {total_lines} lines, {total_bytes} bytes")
    md.append("")

    md.append("## Verification")
    md.append("")
    if cfg_status == "invalid":
        md.append("Verification: NOT RUN (ERROR: malformed `.agents/workflow.json`)")
    elif not verify_result["ran"]:
        md.append("Verification: NOT RUN (no verify command configured)")
    else:
        md.append(f"- **Command:** `{verify_result['command']}`")
        md.append(f"- **Exit Code:** `{verify_result['exit_code']}`")
        md.append(f"- **Duration:** `{verify_result['duration_sec']}s`")
        if verify_result["output_tail"]:
            fence = _safe_fence(verify_result["output_tail"])
            md.append("")
            md.append(f"{fence}text")
            md.append(verify_result["output_tail"])
            md.append(fence)
    md.append("")

    md.append("## Context Files")
    md.append("")
    if agents_md:
        md.append(f"- `AGENTS.md`: `{repo_root / agents_md}`")
    if resolved_spec_abs:
        md.append(f"- Spec: `{resolved_spec_abs}`")
    if adrs:
        for adr in adrs:
            md.append(f"- ADR: `{repo_root / adr}`")
    if egm_contracts:
        for contract in egm_contracts:
            md.append(f"- EGM Contract: `{repo_root / contract}`")
    if not (agents_md or resolved_spec_abs or adrs or egm_contracts):
        md.append("- None detected")
    md.append("")

    if skipped_sensitive or skipped_egm_scratch:
        md.append("## Skipped Untracked Files")
        md.append("")
        for f in skipped_sensitive:
            md.append(f"- `{f}` (skipped: sensitive filename pattern)")
        for f in skipped_egm_scratch:
            md.append(f"- `{f}` (skipped: transient repo-root EGM scratch file)")
        md.append("")

    md.append("## Changed & Untracked Files")
    md.append("")
    if changed_files:
        for f in changed_files:
            tag = " (untracked)" if f in included_untracked else ""
            md.append(f"- `{f}`{tag}")
    else:
        md.append("- No changes detected.")
    if diff_stat.strip():
        stat_fence = _safe_fence(diff_stat)
        md.append("")
        md.append(f"{stat_fence}text")
        md.append(diff_stat.strip())
        md.append(stat_fence)
    md.append("")

    if commits:
        md.append("## Branch Commits")
        md.append("")
        for subject in commits:
            md.append(f"- {subject}")
        md.append("")

    md.append("## Patch Chunks")
    md.append("")
    if chunk_meta:
        for c in chunk_meta:
            oversized = (
                " (single oversized file — paginate with ByteOffset)"
                if (c["lines"] > MAX_CHUNK_LINES or c["bytes"] > MAX_CHUNK_BYTES)
                else ""
            )
            md.append(f"- `{c['path']}` — {c['lines']} lines, {c['bytes']} bytes{oversized}")
    else:
        md.append("- None (empty diff)")
    md.append("")

    index_path = out_dir / "review-index.md"
    index_path.write_text("\n".join(md), encoding="utf-8")
    return index_path


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Build deterministic review bundle for loom-review.")
    parser.add_argument("--out", default=None, help="Output directory (must reside outside repo root).")
    parser.add_argument("--cwd", default="", help="Repository working directory.")
    parser.add_argument("--base", default=None, help="Explicit base git ref.")
    parser.add_argument("--spec", default=None, help="Linked EGM design spec path.")
    parser.add_argument("--phase", default=None, help="Active EGM phase label.")
    parser.add_argument(
        "--verify-timeout",
        type=int,
        default=DEFAULT_VERIFY_TIMEOUT,
        help=f"Verify command timeout in seconds (default: {DEFAULT_VERIFY_TIMEOUT}).",
    )
    args = parser.parse_args(argv)

    try:
        index_path = build_bundle(
            cwd=args.cwd,
            out_dir_arg=args.out,
            base_arg=args.base,
            spec_arg=args.spec,
            phase_arg=args.phase,
            verify_timeout=args.verify_timeout,
        )
    except Exception as exc:
        print(f"[loom] error: {exc}", file=sys.stderr)
        return 1

    print(str(index_path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
