# Submission Checklist: Documentation Toolkit

Deck slide 19 (documentation capstone). Items marked **You** cannot be produced by the agent. Status is as of the last full test and build run (384 tests pass, `validate --strict` PASS, `build --strict` BUILT).

## 1. GitHub repository contents

| Slide 19 item | Where | Status |
|---------------|-------|--------|
| Skill package: SKILL.md, scripts, references, templates | [`skills/fsd/SKILL.md`](../skills/fsd/SKILL.md), [`scripts/docgen.py`](../scripts/docgen.py), [`references/`](../references/), [`templates/`](../templates/) | Done |
| Requirements bundle | [`output/requirements_bundle.md`](../output/requirements_bundle.md) (inputs in [`examples/`](../examples/)) | Done |
| Populated `spec.yaml` | [`output/spec.yaml`](../output/spec.yaml) (40 of 40 sections, 6 diagrams) | Done |
| Generated documents | [`output/build/`](../output/build/): `.docx`, `.pdf`, `.md`, `.html` | Done |
| Validation report | [`output/validation_report.md`](../output/validation_report.md) | Done |
| Build report and manifest | [`output/build/build_report.md`](../output/build/build_report.md), [`build_manifest.json`](../output/build/build_manifest.json) | Done |
| README with setup and overview | [`README.md`](../README.md), top-level [`../README.md`](../../README.md) | Done |
| User guide | [`user-guide.md`](user-guide.md) | Done |
| Screenshots (end-to-end process evidence) | `docs/screenshots/` | **You** (see section 2) |

## 2. Screenshots to take (save in `docs/screenshots/`)

| # | Capture | How |
|---|---------|-----|
| 1 | The agent using the skill: the prompt and the agent reading `SKILL.md` | In Bob, ICA 2.0 or ICA Edge |
| 2 | `ingest` console summary: 5 of 5 sources, 4 conflicts, 10 gaps | `python scripts/docgen.py ingest` |
| 3 | `toc --format table`: 40 sections | `python scripts/docgen.py toc --format table` |
| 4 | Part of `spec.yaml` showing a cited section, a TBD and a diagram block | Editor |
| 5 | `validate --strict`: PASS, 0 errors, 0 warnings, 35 checks | `python scripts/docgen.py validate --strict` |
| 6 | `build --strict`: BV-01 to BV-09 PASS and Result BUILT | `python scripts/docgen.py build --format docx,md,html,pdf --strict` |
| 7 | The DOCX in Word: cover with draft banner, contents, a table and a figure | Open the file, update the contents field first |
| 8 | The PDF or HTML with a rendered diagram | Open the file |
| 9 | The `output/build/` folder listing and `build_report.md` | File explorer |
| 10 | `python -m pytest -q`: 384 passed | Terminal |

Do not edit screenshots to hide a warning; a real warning is better evidence than a clean fake.

## 3. Checks only you can do

- [ ] Open the DOCX in Microsoft Word. It passes the OpenXML schema check and reopens in `python-docx`, but Word itself was not run. Right-click the contents, Update field, Update entire table.
- [ ] Look through the PDF once (the toolkit reviewed pages 1, 14 and 18 only): tables, figures and page breaks.
- [ ] Spot-check 5 to 10 requirement IDs from `examples/` against the traceability matrix in the FSD (deck slide 13).
- [ ] Confirm the placeholders are acceptable: document `date`, `authors` and the approver are TBD because no source names them. Fill them in the spec if you want them in the document, then rebuild.
- [ ] Do not set `signoff.status: SIGNED_OFF` unless a named stakeholder has approved. The deck says sign-off is required before the document is final.

## 4. Video (optional, 3 minutes)

Structure from slide 18: introduction 30 s; agent usage 90 s (skill, ingest, spec, validate); document demo 60 s (build, open the document, contents, diagrams, tables); results and learnings 30 s. Upload to YouTube, Vimeo or Google Drive with public or unlisted access.

Suggested results to quote: 5 of 5 sources, 4 conflicts listed and not merged, 40 of 40 sections, 6 of 6 diagrams, 30 of 30 requirement IDs traced, 35 validation checks passed, 9 build checks passed, 384 tests passed.

## 5. Submit

- [ ] Push to GitHub (public, or access for the reviewers) and copy the link.
- [ ] Paste the video link (optional).
- [ ] Submit both links in the Learning Plan portal.

## 6. Known limits to state honestly

- All inputs are synthetic. Unknown values are `TBD`; none were guessed.
- `edit-diagram` (slide 13, optional) was not built; edit the diagram source in the spec and rebuild.
- `.drawio` diagrams are copied but not rendered.
- Only the FSD has a built-in TOC. TDD and architecture documents need their own TOC and skill.
- The 60% time reduction metric from slide 16 was not measured.
