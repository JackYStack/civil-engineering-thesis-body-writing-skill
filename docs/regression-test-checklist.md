# Regression Test Checklist

Use this checklist before publishing repository changes, after router/reference restructuring, or after adding workflow scripts.

## Required Commands

Run from the skill root:

```bash
python -X utf8 scripts/validate_all.py .
git status --short --branch
```

## Phase 8D Regression Cases

At minimum, review the following ordinary workflows after major changes:

1. Thesis sentence anti-vague revision.
2. PCSP model-application paragraph revision.
3. Citation reduction with local/Zotero-first support.
4. DOCX abstract or conclusion safe revision.
5. InstSci-to-Zotero import preview.
6. SCI abstract or introduction rewrite.
7. Target-journal full-manuscript polishing blueprint.
8. Thesis subsection revision that removes chapter-role meta-discourse from the body.
9. Single-section DOCX revision with visual QA limited to the changed section pages.
10. Resolve competing formatting sources by degree and date. Preserve valid fields and check the affected pages without copying a prior thesis layout.
11. Scientific reporting distinguishes independent specimens/measurements, FE calibration/validation and ML grouping/preprocessing leakage.
12. Formula transcription, mathematics/units, mechanical assumptions, native-object structure and rendering are checked separately.
13. Quantitative tables/plots reconcile with mapped source data, including missingness, signed bias, percentages, uncertainty and transforms.
14. Changed results propagate to affected abstract/conclusion/captions/reply quotations without claiming unseen files were checked.
15. Metadata lookup failures and overlapping error bars do not become unsupported scientific verdicts.

Use [pressure-test-scenarios.md](pressure-test-scenarios.md) for ambiguous evidence and scope limits. Use [forward-test-scenarios.md](forward-test-scenarios.md) for reusable fresh-context prompts. Use [public-usage-recipes.md](../references/examples/public-usage-recipes.md) for human-facing prompt templates. Record public-safe outcomes in [real-task-regression-results.md](real-task-regression-results.md).

## Repository Distribution Gate

Do not push or merge repository changes unless:

- all validators pass;
- README installation and usage instructions are current;
- examples are generic and do not contain private paths, real Zotero keys, specific unpublished paper titles, or hidden data;
- `references/index.md` links the examples and source notes, while maintenance scenarios live in `docs/`,
- the task table in `SKILL.md` points directly to the relevant guides and each task is represented in both scenario sets,
- the intended diff excludes temporary files, generated analysis reports, local Word/PDF drafts, and user data;
- the working tree is clean after the changes are committed.

## Privacy And Distribution Gate

Before publishing repository changes, scan for:

- private Windows paths such as `C:\Users\<用户名>\...` or project-specific drive locations;
- Zotero storage paths or item keys tied to a personal library;
- actual DOI strings copied from sample papers;
- API keys, cookies, access tokens, or browser profile paths;
- concrete sample-paper titles, author names, unpublished results, or raw data.

Generic placeholders such as `[docx 路径]`, `[DOI/title list]`, `YOUR_ELSEVIER_KEY`, and `C:\Users\<用户名>\.codex\skills\` are allowed.

## Maintenance Notes

- Register executable checks once in `scripts/validate_all.py`. Use `scripts/validate_skill_contracts.py` for guide links and scenario definitions.
- Link each new guide from its owning task or the topic index. Keep maintenance references separate from execution paths.
- Record architecture or distribution changes in [update-log.md](update-log.md).
- Prefer focused reference files over growing the root `SKILL.md`.
- Use [systematic-integration-map.md](../references/meta/systematic-integration-map.md) for lifecycle/source coverage. Record structural, numeric, behavioral, rendered and native-client checks separately, including unperformed ones; a scenario definition is not a passed behavioral test.

## Civil studies and illustrations

- Check a theory/code comparison and a monitoring case in the forward scenarios. Keep definitions, reference changes and applicability visible across text and figures.
- Run `python -B -X utf8 scripts/test_civil_visuals.py`. Check which optional backends ran, then inspect representative outputs at intended size. Use separate synthetic fixtures for tool tests.
- A missing renderer may limit delivery to source. An interactive geometry preview cannot validate FE results. Check photo integrity and the controlling publication policy separately.
- Recheck the institution, degree and submission term before applying template or disclosure requirements.
