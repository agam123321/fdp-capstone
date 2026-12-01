# User Guide: FSD Documentation Toolkit

For a consultant who wants to produce or update a Functional Specification Document with the toolkit and an AI agent. The commands are run from the `tech-doc-toolkit/` folder. Setup is in the [README](../README.md#2-setup).

## 1. Who does what

| Task | Agent | Person |
|------|-------|--------|
| Read and merge the requirement files | `ingest` | Provide the files and their precedence |
| Write every section of `spec.yaml` from the bundle | yes, following [`skills/fsd/SKILL.md`](../skills/fsd/SKILL.md) | Review |
| Decide conflicts and fill TBDs | never | Business owner |
| Validate and build | yes | Read the reports |
| Sign off | never | Named stakeholder |

## 2. Make the agent use the skill

Point the agent (IBM Bob, ICA 2.0 or ICA Edge) at [`skills/fsd/SKILL.md`](../skills/fsd/SKILL.md), or copy the `skills/fsd/` folder into the agent's skills folder. The skill loads when the request matches its description, for example:

> Write an FSD for the Inventory Item migration from the requirements in `examples/`.

> Validate the FSD spec and build the document.

The skill tells the agent the workflow, the content rules (no invented facts, `TBD-nnn` for unknowns, `[S1]` citations, conflicts listed not merged) and the diagram rules (at most 15 nodes per figure).

## 3. Step by step

### 3.1 Prepare the sources
Put the requirement files in a folder (docx, pdf, xlsx, eml, md; the sample is `examples/`). List them in `sources.yaml`, most authoritative first. The order gives the tags `S1`, `S2`, and so on. Files that are not listed are used with the lowest authority and reported as unranked.

### 3.2 Ingest
```powershell
python scripts/docgen.py ingest --input-dir examples --sources examples/sources.yaml --output output/requirements_bundle.md
```
The bundle records the time it was generated and the spec cites that time, so on the finished sample write to another file (`--output output/try_bundle.md`) unless you intend to review the whole spec against the new bundle; `validate --strict` warns (CT-12) when the two no longer match. Read the console summary: sources read, conflicts (`C-nn`), gaps, open questions and the requirement IDs found. A source that could not be read is shown as `MISSING` or `SKIPPED`; tell the agent so that it records TBDs for what only that source could have said. Open `requirements_bundle.md` and read the conflicts first.

### 3.3 Check the table of contents
```powershell
python scripts/docgen.py toc --format table
```
The default FSD TOC has 40 sections (33 required) and 6 recommended diagrams. To change it for a project, write an override file (see `templates/toc_override.example.yaml`: `extends: default`, then `override`, `remove`, `add`) and pass `--template FILE` to `toc`, `init`, `validate` and `build`.

### 3.4 Scaffold and write the spec
```powershell
python scripts/docgen.py init --bundle output/requirements_bundle.md --output output/spec.yaml
```
`init` creates one entry per TOC key and copies the source register, conflicts, TBDs and traceability rows from the bundle. The agent then writes the content of every section. Format: [`references/spec-schema.md`](../references/spec-schema.md). Writing guidance per section: [`references/fsd-writing-guide.md`](../references/fsd-writing-guide.md). Rules: [`references/content-rules.md`](../references/content-rules.md).

`init` will not overwrite an existing spec. `--force` replaces it, including everything written by hand, so copy the file first.

### 3.5 Validate
```powershell
python scripts/docgen.py validate --report output/validation_report.md
python scripts/docgen.py validate --strict --report output/validation_report.md
```
35 checks in six layers: structure, completeness, diagrams, content, coverage and reporting. Errors always fail; warnings fail only with `--strict`. Fix the spec, never the report, and run again until `--strict` passes. Open TBDs, unresolved conflicts and the sign-off gate are reported as information; they are not errors.

| Common finding | Fix |
|----------------|-----|
| A section key is missing or unknown | Use exactly the keys from `toc --format keys`. Never add content under an "Additional Information" heading. |
| A required section is empty | Write it. If the sources say nothing, write what is unknown and register a `TBD-nnn`. |
| A diagram is missing or has more than 15 nodes | Add the source, or split the figure. |
| A statement has no citation | Add `[S1]`, or `[S2:US-004]` for a requirement. |
| A `TBD-nnn` is used but not registered (or the reverse) | Add or remove the entry in `tbd_register`. |
| A requirement ID is not traced | Add a row in `traceability`. |

### 3.6 Build
```powershell
python scripts/docgen.py build --format docx,md,html,pdf --strict
```
`build` validates first and refuses (exit 1, nothing written) if the spec has errors. It then renders the diagrams, writes the files and opens each one again to check it. Options: `--output-dir`, `--skip-diagrams`, `--spec`, `--bundle`, `--template`. DOCX and Markdown are required; HTML and PDF are best effort (a failure is a warning).

Result in `output/build/`:

| File | Content |
|------|---------|
| `FSD_<object>_v<version>.docx` | cover page, contents, list of tables, list of figures, 40 sections, tables, figures with captions, revision history, sign-off status |
| `.md`, `.html`, `.pdf` | the same content; the HTML file is self-contained |
| `diagrams/` | the diagram sources (`.dot`, `.mmd`) and the rendered `.png` files |
| `build_manifest.json` | status, input and output hashes, counts, diagram sizes, checks, revision history |
| `build_report.md` | the same facts as a readable report |
| `validation_report.md` | the validation report of the spec that was built |

Post-build checks: BV-01 files written, BV-02 DOCX opens, BV-03 Markdown, BV-04 HTML, BV-05 PDF, BV-06 every document and requirement ID appears in every file, BV-07 diagrams are valid images, BV-08 diagram text is at least 7 pt on A4, BV-09 the draft banner is in every file. The status is `BUILT`, `BUILT_WITH_WARNINGS` or `FAILED`.

### 3.7 Review and publish
1. Open the DOCX in Word. Right-click the contents and choose Update field, then Update entire table, to refresh the page numbers.
2. Go through the open TBDs and the conflicts with the business owner. Record each decision in the spec: set the conflict `status` and `decided_by`, replace the TBD by the confirmed value with its source, and update `tbd_register`.
3. Spot-check five to ten requirement IDs from the source files against the traceability matrix and the text.
4. Edit a figure by changing its `source` in the spec, then validate and build again. `.drawio` figures are copied, not rendered, so open them in draw.io.
5. Raise `metadata.version`, add a `revision_history` row and set the `date` and `authors` (they are TBD until a person provides them).
6. Sign-off: only a named person, with a date, may change `metadata.signoff.status` to `SIGNED_OFF` (with `approver` and `date`). Until then every file shows the draft banner. The toolkit and the agent never set this value.

## 4. Troubleshooting

| Symptom | Cause and fix |
|---------|---------------|
| `ERROR: spec not found` (exit 2) | Run `init` first, or pass `--spec`. |
| `ERROR: requirements bundle not found` (exit 2) | Run `ingest` first, or pass `--bundle`. |
| `Build refused ... Nothing was written` (exit 1) | The spec fails validation. Run `validate`, fix, and rebuild. |
| `diagram DG-xx is not rendered` | The renderer is missing. Install it or set `DOCGEN_DOT`, `DOCGEN_MMDC` or `DOCGEN_BROWSER`. `--skip-diagrams` builds the text only (not with `--strict`). |
| `diagram DG-xx could not be rendered` | The diagram source has a syntax error. Run the source through Mermaid or Graphviz by hand and correct it in the spec. |
| `BV-08 WARN ... too small` | The figure is wide and was shrunk to fit the page. Split it, shorten the labels, or lay a Graphviz flow out top to bottom with `rankdir=TB`. |
| `pdf was not written` | No Chromium browser found. Set `DOCGEN_BROWSER`. The other formats are not affected. |
| Test `TestSavedReport` fails | `output/validation_report.md` is older than the spec. Run `validate --strict --report output/validation_report.md` again. |
| `init` fails with "already exists" | Intended. See 3.4. |

## 5. Using the toolkit for another object

1. Replace the files in `examples/` (or point `--input-dir` at your folder) and write `sources.yaml`.
2. Run `ingest`, `init` with a new `--output`, and have the agent write the spec.
3. Change `examples/sources.yaml` `expected_facts` so that `ingest` reports the gaps that matter for your object.
4. TDD and architecture documents are not supported yet: they need a TOC file for the document type and their own skill.
