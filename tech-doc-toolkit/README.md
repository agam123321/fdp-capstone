# Documentation Toolkit: AI-Assisted FSD for the Inventory Item Migration

A skill package that lets an AI agent (IBM Bob, ICA 2.0 or ICA Edge) write a **Functional Specification Document (FSD)** from raw requirement files, check it, and render it as DOCX, Markdown, HTML and PDF with diagrams. The sample document covers the **Inventory Item migration** from Oracle EBS R12 to Oracle Fusion Cloud for GlobalTech Manufacturing (a fictitious company). It is the documentation use case of the FDP capstone; the migration itself is in [`../fusion-data-migration-skill/`](../fusion-data-migration-skill/README.md).

The agent drafts, people review. Nothing is invented: unknown facts are written as `TBD-nnn`, every statement cites its source (`[S1]`, `[S2:US-004]`), and conflicts between sources are listed, never merged. Stakeholder sign-off stays `PENDING`; the toolkit cannot grant approval.

- User guide: [`docs/user-guide.md`](docs/user-guide.md)
- The skill the agent loads: [`skills/fsd/SKILL.md`](skills/fsd/SKILL.md)
- Submission checklist: [`docs/submission-checklist.md`](docs/submission-checklist.md)

## 1. Workflow

```mermaid
flowchart LR
    A["examples/<br>5 requirement files"] -->|ingest| B["requirements_bundle.md"]
    B -->|toc + init| C["spec.yaml skeleton"]
    C -->|"agent writes<br>(SKILL.md rules)"| D["spec.yaml"]
    D -->|validate| E["validation_report.md"]
    E -->|"0 errors"| F["build"]
    F --> G["DOCX / MD / HTML / PDF<br>+ diagrams + manifest"]
```

| Step | Command | Output |
|------|---------|--------|
| 1 Ingest | `python scripts/docgen.py ingest` | `output/requirements_bundle.md` (the date stamp in it is cited by the spec; see section 3) |
| 2 TOC | `python scripts/docgen.py toc --format table` | 40 sections (33 required, 6 recommended diagrams) |
| 3 Scaffold | `python scripts/docgen.py init` | `output/spec.yaml` skeleton |
| 4 Write | the agent follows `skills/fsd/SKILL.md` | populated `output/spec.yaml` |
| 5 Validate | `python scripts/docgen.py validate --strict --report output/validation_report.md` | validation report, exit 0 or 1 |
| 6 Build | `python scripts/docgen.py build --format docx,md,html,pdf --strict` | `output/build/` delivery package |

`edit-diagram` (deck slide 13, optional) was not built. To change a figure, edit its `source` in `spec.yaml` and rebuild.

## 2. Setup

Python 3.10 or later (tested on 3.14).

```powershell
cd tech-doc-toolkit
pip install -r requirements.txt
python -m pytest -q
```

The test suite has 384 tests. One of them builds the real document and is skipped if the renderers below are missing.

### Optional renderers (diagrams and PDF)

`ingest`, `toc`, `init` and `validate` need only Python. `build` writes DOCX and Markdown without any extra tool, but to draw the diagrams it needs:

| Tool | Used for | Install (as done for the sample build) | Override |
|------|----------|----------------------------------------|----------|
| Graphviz `dot` | `graphviz` diagrams (DG-01, DG-04) | `winget install Graphviz.Graphviz` | `DOCGEN_DOT` |
| Mermaid CLI `mmdc` | `mermaid` diagrams (DG-02, 03, 05, 06) | `npm i -g @mermaid-js/mermaid-cli` | `DOCGEN_MMDC` |
| Chromium browser (Edge or Chrome) | Mermaid rendering, HTML to PDF | already on most machines | `DOCGEN_BROWSER` |

If `npm i` tries to download its own Chromium, set `PUPPETEER_SKIP_DOWNLOAD=true` first; the toolkit passes your installed browser to Mermaid. When a tool is missing, `build` reports the diagram as `NOT_RENDERED` with a warning and keeps the diagram source; `--strict` turns that into a failure. Use `--skip-diagrams` (without `--strict`) to build the text only. The toolkit never draws an image by itself.

## 3. Quick start

```powershell
# Check and rebuild the sample (the committed bundle and spec belong together)
python scripts/docgen.py ingest --output output/try_bundle.md   # optional: read the sources again; leaves the committed bundle alone
python scripts/docgen.py validate --strict            # the authored output/spec.yaml must pass
python scripts/docgen.py build --format docx,md,html,pdf --strict
```

`init` refuses to overwrite `output/spec.yaml` because it holds the hand-written content (`--force` destroys it). Back it up before using `--force`.

`ingest` stamps the bundle with the time it ran, and the spec records that stamp (`metadata.bundle.generated`). Running `ingest` over `output/requirements_bundle.md` therefore makes `validate --strict` warn (CT-12 and CT-09) until someone reviews the spec against the new bundle and updates the stamp. Write a new bundle to another file to compare, as above, and delete it afterwards.

Exit codes: `0` ok, `1` a check failed (`validate`, or `build` when the spec has errors or a file fails its post-build check), `2` bad input (missing file, invalid YAML, unknown format), `3` not implemented (not used at present).

## 4. Results for the sample FSD

| Item | Result |
|------|--------|
| Sources read | 5 of 5 (S1 BRD, S2 user stories and RICE, S3 NFR sheet, S4 meeting notes, S5 e-mail) |
| Conflicts found by ingest | 4 (volume, inactive items, description length, approval limit), all `UNRESOLVED` |
| Sections | 40 of 40 written (33 required, 7 optional) |
| Diagrams | 6 of 6 recommended, all rendered and captioned (at most 15 nodes) |
| Tables | 27 numbered tables, header rows repeat across pages |
| Requirement IDs traced | 30 of 30 (BR, US, NFR) |
| Open TBDs | 40 of 40 registered, none filled with a guess |
| `validate --strict` | PASS, 35 checks, 0 errors, 0 warnings |
| `build --strict` | BUILT, 9 post-build checks pass (files open, IDs present, diagrams legible, banner shown) |
| Tests | 384 pass |
| Sign-off | `PENDING`; document status `draft` |

Evidence: [`output/validation_report.md`](output/validation_report.md), [`output/build/build_report.md`](output/build/build_report.md) and [`output/build/build_manifest.json`](output/build/build_manifest.json). The document itself is in [`output/build/`](output/build/).

## 5. Layout

```
tech-doc-toolkit/
  scripts/docgen.py        CLI: ingest, toc, init, validate, build
  skills/fsd/SKILL.md      the skill: trigger, workflow, content rules, diagram guidance, bundled files
  templates/               fsd_toc.yaml (default TOC), toc_override.example.yaml
  references/              spec-schema.md, content-rules.md, diagram-guide.md, fsd-writing-guide.md
  examples/                the five sample requirement files, sources.yaml, generate_examples.py
  output/                  requirements_bundle.md, spec.yaml, validation_report.md, build/
  tests/                   pytest suite (384 tests)
  docs/                    user-guide.md, submission-checklist.md
```

## 6. Limits and open items

- All inputs are synthetic. Figures come from the capstone decks; unknown values (dates, authors, approver, owners) are TBD and listed in the TBD register of the FSD.
- Only the FSD document type has a built-in TOC. A TDD or architecture document needs its own TOC and skill; a project TOC can extend the default (`--template`).
- `.drawio` diagrams are copied to the delivery folder but not rendered.
- The DOCX passes the OpenXML schema check and reopens with `python-docx`, but it was not opened in Microsoft Word. In Word, right-click the contents and choose Update field to refresh page numbers.
- Page layout was reviewed by eye on a few PDF pages only.
- Screenshots, the video and the GitHub link are submission items for the author; see the checklist.
