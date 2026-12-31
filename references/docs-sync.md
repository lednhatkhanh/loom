# Documentation & Contract Sync Invariants

Keep documentation synchronized in the same PR as the code change without imposing rigid file paths across repositories:

1. **Sync invalidated docs in the same PR:** Update whichever existing docs, ADRs, design specs, or EGM Peanuts/Hay directory contracts (`README.md` or `EGM.md` `Interface`, `Invariants`, and `Side Effects` sections) a change invalidates.
2. **Bootstrap new subsystems via EGM:** When a PR introduces a new multi-directory subsystem in an EGM-bootstrapped repository, suggest running `/egm:egm-bootstrap <subtree>` rather than hand-writing contract boilerplate.
3. **Preserve file-path links for drift detection:** When moving or renaming files referenced in specs or directory contracts, update those file paths in the same PR so `/egm:egm-drift-report` (which audits both `docs/designs/` and directory `README.md`/`EGM.md` sets) resolves links without broken-path findings.
4. **Respect existing repo conventions:** Follow each repository's existing index (`docs/designs/README.md` vs. `docs/designs/SITEMAP.md`), status labels (`Accepted` vs. `Approved`), notes paths (`docs/spike-notes.md` vs. `docs/notes/`), and ADR layout (`docs/DECISIONS.md` vs. `docs/adr/`) without creating duplicate directories.
5. **Keep `docs/designs/` clean:** Keep non-spec and non-RFC notes out of `docs/designs/` so `/egm:egm-drift-report` does not flag them as drifted designs.
6. **Avoid duplicate task checklists:** Do not maintain live shadow task checkboxes in markdown files (`TODO.md` or tracking tables in EGM specs).
7. **Final-phase spec completion:** Flip an EGM spec's `Status:` to `Implemented` only in the final phase PR (updating `SITEMAP.md` / `docs/designs/README.md` if present), and suggest an optional `/egm:egm-drift-report` pass once all phases land.
