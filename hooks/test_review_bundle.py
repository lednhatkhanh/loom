#!/usr/bin/env python3
"""Unit tests for hooks/review_bundle.py (Python 3.9+ stdlib unittest)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BUNDLE_PATH = Path(__file__).resolve().parent / "review_bundle.py"
sys.path.insert(0, str(BUNDLE_PATH.parent))

import review_bundle  # noqa: E402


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
    (root / "AGENTS.md").write_text("# Agents\n", encoding="utf-8")
    _git(root, "add", "AGENTS.md")
    _git(root, "commit", "-m", "initial")
    if workflow_cfg is not None:
        (root / ".agents").mkdir(exist_ok=True)
        (root / ".agents" / "workflow.json").write_text(json.dumps(workflow_cfg), encoding="utf-8")
        _git(root, "add", ".agents/workflow.json")
        _git(root, "commit", "-m", "add workflow config")
    return root


class ReviewBundleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_zero_config_empty_diff_and_unborn_head(self) -> None:
        # Unborn HEAD
        unborn = self.base / "unborn"
        unborn.mkdir()
        _git(unborn, "init", "-b", "main")
        (unborn / "hello.txt").write_text("hi\n", encoding="utf-8")
        out_dir = self.base / "out-unborn"
        idx = review_bundle.build_bundle(cwd=str(unborn), out_dir_arg=str(out_dir))
        txt = idx.read_text(encoding="utf-8")
        self.assertIn("Verification: NOT RUN", txt)
        self.assertIn("hello.txt", txt)

        # Empty diff on committed repo
        repo = _init_repo(self.base / "clean", "main")
        out2 = self.base / "out-clean"
        idx2 = review_bundle.build_bundle(cwd=str(repo), out_dir_arg=str(out2))
        txt2 = idx2.read_text(encoding="utf-8")
        self.assertIn("No changes detected.", txt2)
        self.assertEqual(list(out2.glob("review-chunk-*.patch")), [])

    def test_rejects_out_inside_repo_and_cleans_stale_chunks(self) -> None:
        repo = _init_repo(self.base / "repo-out", "main")
        with self.assertRaises(ValueError):
            review_bundle.build_bundle(cwd=str(repo), out_dir_arg=str(repo / "tmp-out"))

        out_dir = self.base / "out-stale"
        out_dir.mkdir()
        stale = out_dir / "review-chunk-99.patch"
        stale.write_text("old chunk\n", encoding="utf-8")
        review_bundle.build_bundle(cwd=str(repo), out_dir_arg=str(out_dir))
        self.assertFalse(stale.exists())

    def test_verify_pass_fail_and_tail_cap(self) -> None:
        repo = _init_repo(
            self.base / "repo-verify",
            "main",
            {"schema_version": 1, "branch_policy": "pr-only", "verify": "python3 -c 'print(\"ok-pass\")'"},
        )
        out_dir = self.base / "out-pass"
        idx = review_bundle.build_bundle(cwd=str(repo), out_dir_arg=str(out_dir))
        txt = idx.read_text(encoding="utf-8")
        self.assertIn("**Exit Code:** `0`", txt)
        self.assertIn("ok-pass", txt)

        # Failing verify still exits 0 from CLI and records exit code + capped tail
        fail_cmd = "python3 -c 'import sys; [print(f\"line-{i}\") for i in range(150)]; sys.exit(3)'"
        (repo / ".agents" / "workflow.json").write_text(
            json.dumps({"schema_version": 1, "branch_policy": "pr-only", "verify": fail_cmd}),
            encoding="utf-8",
        )
        out_fail = self.base / "out-fail"
        proc = subprocess.run(
            [sys.executable, str(BUNDLE_PATH), "--cwd", str(repo), "--out", str(out_fail)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        fail_txt = (out_fail / "review-index.md").read_text(encoding="utf-8")
        self.assertIn("**Exit Code:** `3`", fail_txt)
        self.assertIn("line-149", fail_txt)
        self.assertNotIn("line-0\n", fail_txt)

    def test_untracked_text_binary_sensitive_and_egm_scratch(self) -> None:
        repo = _init_repo(self.base / "repo-files", "main")
        _git(repo, "checkout", "-b", "feat/files")

        (repo / "new_code.py").write_text("print('hello')\n", encoding="utf-8")
        (repo / "bin_asset.dat").write_bytes(b"\x00\x01\x02\xffbinary\x00")
        (repo / ".env.local").write_text("SECRET=123\n", encoding="utf-8")
        (repo / "cert.pem").write_text("PRIVATE KEY\n", encoding="utf-8")
        (repo / "concepts_brief.md").write_text("draft brief\n", encoding="utf-8")
        (repo / "2026-12-29_DRIFT_REPORT.md").write_text("drift\n", encoding="utf-8")
        # Non-EGM *_report.md must NOT be excluded
        (repo / "security_report.md").write_text("real report\n", encoding="utf-8")
        # Tracked concepts_brief.md must NOT be excluded if tracked (test with design_draft.md)
        (repo / "design_draft.md").write_text("tracked draft\n", encoding="utf-8")
        _git(repo, "add", "design_draft.md")
        _git(repo, "commit", "-m", "track design_draft")
        (repo / "design_draft.md").write_text("tracked draft updated\n", encoding="utf-8")

        out_dir = self.base / "out-files"
        idx = review_bundle.build_bundle(
            cwd=str(repo),
            out_dir_arg=str(out_dir),
            spec_arg="docs/designs/demo.md",
            phase_arg="Phase 1",
        )
        txt = idx.read_text(encoding="utf-8")
        self.assertIn("`new_code.py` (untracked)", txt)
        self.assertIn("`bin_asset.dat` (untracked)", txt)
        self.assertIn("`security_report.md` (untracked)", txt)
        self.assertIn("`design_draft.md`", txt)
        self.assertIn("`.env.local` (skipped: sensitive filename pattern)", txt)
        self.assertIn("`cert.pem` (skipped: sensitive filename pattern)", txt)
        self.assertIn("`concepts_brief.md` (skipped: transient repo-root EGM scratch file)", txt)
        self.assertIn("`2026-12-29_DRIFT_REPORT.md` (skipped: transient repo-root EGM scratch file)", txt)
        self.assertIn("**Spec:** `docs/designs/demo.md`", txt)
        self.assertIn("**Active Phase:** `Phase 1`", txt)

        chunk_content = "\n".join(p.read_text(encoding="utf-8") for p in sorted(out_dir.glob("review-chunk-*.patch")))
        self.assertNotIn("SECRET=123", chunk_content)
        self.assertNotIn("PRIVATE KEY", chunk_content)
        self.assertIn("real report", chunk_content)
        self.assertIn("Binary files", chunk_content)

    def test_adr_egm_contract_discovery_and_chunking(self) -> None:
        repo = _init_repo(self.base / "repo-chunks", "main")
        # Add ADR and EGM-headed README vs plain non-EGM README
        (repo / "docs").mkdir()
        (repo / "docs" / "DECISIONS.md").write_text("# ADRs\n", encoding="utf-8")
        (repo / "README.md").write_text("# Plain Repo README\nNo EGM headings.\n", encoding="utf-8")
        (repo / "pkg" / "sub").mkdir(parents=True)
        (repo / "pkg" / "README.md").write_text("# Pkg\n\n## Subdirectories\n- sub\n", encoding="utf-8")
        (repo / "pkg" / "sub" / "EGM.md").write_text("# Sub Contract\n", encoding="utf-8")
        _git(repo, "add", ".")
        _git(repo, "commit", "-m", "add docs")

        _git(repo, "checkout", "-b", "feat/chunk")
        # Multiple files > 700 lines combined + one single oversized file > 800 lines
        (repo / "pkg" / "sub" / "a.txt").write_text("\n".join(f"a-{i}" for i in range(400)) + "\n", encoding="utf-8")
        (repo / "pkg" / "sub" / "b.txt").write_text("\n".join(f"b-{i}" for i in range(400)) + "\n", encoding="utf-8")
        (repo / "pkg" / "sub" / "huge.txt").write_text("\n".join(f"huge-{i}" for i in range(850)) + "\n", encoding="utf-8")

        out_dir = self.base / "out-chunks"
        idx = review_bundle.build_bundle(cwd=str(repo), out_dir_arg=str(out_dir))
        txt = idx.read_text(encoding="utf-8")

        self.assertIn("docs/DECISIONS.md", txt)
        self.assertIn("pkg/README.md", txt)
        self.assertIn("pkg/sub/EGM.md", txt)
        # Plain root README without EGM headings is NOT listed as EGM Contract
        self.assertNotIn(f"EGM Contract: `{repo / 'README.md'}`", txt)

        chunks = sorted(out_dir.glob("review-chunk-*.patch"))
        self.assertEqual(len(chunks), 3)
        # First two chunks respect <= 700 lines / 40,960 bytes; third is the single oversized file intact
        for c in chunks[:2]:
            content = c.read_text(encoding="utf-8")
            self.assertLessEqual(len(content.splitlines()), 700)
            self.assertLessEqual(len(content.encode("utf-8")), 40960)
        self.assertIn("single oversized file", txt)

    def test_origin_default_branch_resolution(self) -> None:
        bare = self.base / "origin.git"
        bare.mkdir()
        _git(bare, "init", "--bare")

        repo = _init_repo(self.base / "repo-origin", "main")
        _git(repo, "remote", "add", "origin", str(bare))
        _git(repo, "push", "-u", "origin", "main")

        # Advance origin/main via a second clone so local main lags
        other = self.base / "other-clone"
        subprocess.run(["git", "clone", str(bare), str(other)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        _git(other, "config", "user.name", "Test")
        _git(other, "config", "user.email", "t@e.com")
        (other / "merged.txt").write_text("from pr\n", encoding="utf-8")
        _git(other, "add", "merged.txt")
        _git(other, "commit", "-m", "merged pr")
        _git(other, "push", "origin", "main")

        _git(repo, "fetch", "origin")
        _git(repo, "checkout", "-b", "feat/new", "origin/main")
        (repo / "mine.txt").write_text("only mine\n", encoding="utf-8")

        out_dir = self.base / "out-origin"
        idx = review_bundle.build_bundle(cwd=str(repo), out_dir_arg=str(out_dir))
        txt = idx.read_text(encoding="utf-8")
        self.assertIn("**Base Ref:** `origin/main`", txt)
        self.assertIn("mine.txt", txt)
        self.assertNotIn("merged.txt", txt)

    def test_untracked_abs_path_integrity_quoted_paths_orphan_and_malformed_config(self) -> None:
        repo = _init_repo(self.base / "repo-edge", "main")
        # 1. Untracked file containing its own absolute path must NOT be corrupted in patch body
        self_ref = repo / "path_ref.txt"
        self_ref.write_text(f"my path is {self_ref}\n", encoding="utf-8")

        # 2. Tracked file with spaces and ` b/` in name
        weird = repo / "dir with space" / "a b" / "note.txt"
        weird.parent.mkdir(parents=True)
        weird.write_text("v1\n", encoding="utf-8")
        _git(repo, "add", str(weird))
        _git(repo, "commit", "-m", "add weird path")
        weird.write_text("v2\n", encoding="utf-8")

        # 3. Malformed .agents/workflow.json reports explicit ERROR
        (repo / ".agents").mkdir(exist_ok=True)
        (repo / ".agents" / "workflow.json").write_text("{broken json", encoding="utf-8")
        (repo / "docs").mkdir(exist_ok=True)
        (repo / "docs" / "spec.md").write_text("# Spec\n", encoding="utf-8")

        out_dir = self.base / "out-edge"
        idx = review_bundle.build_bundle(cwd=str(repo), out_dir_arg=str(out_dir), spec_arg="docs/spec.md")
        txt = idx.read_text(encoding="utf-8")
        self.assertIn("ERROR: malformed `.agents/workflow.json`", txt)
        self.assertIn("dir with space/a b/note.txt", txt)
        # Spec resolved to absolute path in Context Files
        self.assertIn(f"- Spec: `{(repo / 'docs' / 'spec.md').resolve()}`", txt)

        chunk_txt = "\n".join(p.read_text(encoding="utf-8") for p in sorted(out_dir.glob("review-chunk-*.patch")))
        self.assertIn(f"+my path is {self_ref}", chunk_txt)

        # 4. Orphan branch (no merge-base with main) falls back cleanly instead of empty diff
        _git(repo, "checkout", "--orphan", "orphan-branch")
        _git(repo, "rm", "-rf", ".")
        (repo / "orphan.txt").write_text("hello orphan\n", encoding="utf-8")
        _git(repo, "add", "orphan.txt")
        _git(repo, "commit", "-m", "orphan root")
        out_orphan = self.base / "out-orphan"
        idx_orphan = review_bundle.build_bundle(cwd=str(repo), out_dir_arg=str(out_orphan), base_arg="main")
        orphan_txt = idx_orphan.read_text(encoding="utf-8")
        self.assertIn("no merge-base", orphan_txt)
        self.assertIn("`orphan.txt`", orphan_txt)


if __name__ == "__main__":
    unittest.main()
