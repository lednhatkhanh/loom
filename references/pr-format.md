<!-- Adapted in part from mattpocock/skills (MIT); see THIRD_PARTY_NOTICES.md. -->

# Pull Request Format

If the repository defines `.github/pull_request_template.md`, follow that template instead (preserving `Closes #<n>` and `Spec: docs/designs/<slug>.md#<phase>` footers). Otherwise use this template:

```markdown
## Summary
- <What changed and why — max 3 bullets by default>

<!-- Include a short Mermaid/ASCII diagram ONLY when state transitions, data flow, or system topology changed. -->

## Evidence
- `<exact verification command>` -> `<pass/fail summary, counts, or screenshot>`

## Merge Danger
- <1–2 lines: reversibility (one-way vs. two-way door) and blast radius if reverted or broken>

Closes #<n>
Spec: docs/designs/<slug>.md#<phase>
```

## Rules

- Omit `Closes #<n>` if no GitHub issue is linked; omit `Spec:` if no EGM design doc applies.
- For Fast Path doc-only PRs, state explicitly in `## Evidence` that fresh-context code review was skipped and why (e.g., `Fast Path: docs/comments/formatting only`).
- Never paste raw multi-hundred-line terminal dumps into `## Evidence`; keep it to the exact command and concise outcome.
