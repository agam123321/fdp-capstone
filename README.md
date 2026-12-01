# FDP Capstone: Inventory Item Migration and FSD Documentation

Two projects for the same fictitious client, GlobalTech Manufacturing, which is moving from Oracle E-Business Suite R12 to Oracle Fusion Cloud. Both use the Skills approach: a `SKILL.md` that an AI agent loads, backed by Python scripts that do the checking.

| Project | What it does | Start here |
|---------|--------------|------------|
| [`fusion-data-migration-skill/`](fusion-data-migration-skill/README.md) | Migrates Inventory Item master data from an EBS extract to Fusion FBDI files: extract and profile, transform, validate, reconcile, package. | [README](fusion-data-migration-skill/README.md), [HOW-TO](fusion-data-migration-skill/docs/HOW-TO.md), [SKILL.md](fusion-data-migration-skill/skills/inventory-item/SKILL.md) |
| [`tech-doc-toolkit/`](tech-doc-toolkit/README.md) | Writes the Functional Specification Document (FSD) for that migration from five requirement files: ingest, TOC, spec, validate, build to DOCX, Markdown, HTML and PDF with diagrams. | [README](tech-doc-toolkit/README.md), [user guide](tech-doc-toolkit/docs/user-guide.md), [SKILL.md](tech-doc-toolkit/skills/fsd/SKILL.md) |

The two connect: the FSD documents the Inventory Item migration that the first project performs. The capstone instructions are in [`FDP-Data-Migration-Capstone-Instructions.pptx`](FDP-Data-Migration-Capstone-Instructions.pptx) and [`FDP-Tech-Documentation-Capstone-Instructions.pptx`](FDP-Tech-Documentation-Capstone-Instructions.pptx); the working plan is [`fdp-capstone-plan.md`](fdp-capstone-plan.md).

## Results

| | Data migration | Documentation |
|---|---|---|
| Input | 96 EBS item rows with 44 injected quality defects | 5 requirement files (BRD, user stories, NFR sheet, notes, e-mail) |
| Output | `InventoryItemImport_*.zip` with `manifest.xml`, two FBDI tabs of 64 rows each | 40-section FSD as DOCX, MD, HTML and PDF, 6 diagrams, 27 tables |
| Control | 96 source = 64 packaged + 25 rejected + 7 excluded (balanced) | 30 of 30 requirement IDs traced; 4 conflicts and 40 TBDs reported, not guessed |
| Tests | 472 pass | 384 pass |
| Sign-off | `PENDING` (packaged with `--allow-unsigned`) | `PENDING`; document status `draft` |

Neither project fabricates facts the decks do not give. FBDI column details and similar items are `TBD` in the migration contract, and unknown values in the FSD are registered `TBD-nnn` entries. No Fusion upload was run.

## Run everything

Python 3.10 or later (tested on 3.14).

```powershell
# Data migration
cd fusion-data-migration-skill
pip install -r requirements.txt
python engine/run_pipeline.py --allow-unsigned
python -m pytest -q

# Documentation
cd ../tech-doc-toolkit
pip install -r requirements.txt
python scripts/docgen.py validate --strict
python scripts/docgen.py build --format docx,md,html,pdf --strict
python -m pytest -q
```

The documentation build draws diagrams with Graphviz, Mermaid CLI and a Chromium browser. They are optional; see the [toolkit README](tech-doc-toolkit/README.md#optional-renderers-diagrams-and-pdf).

## Before you submit

The video, screenshots, GitHub link and the Word check are done by the author. See [`tech-doc-toolkit/docs/submission-checklist.md`](tech-doc-toolkit/docs/submission-checklist.md) (documentation) and [`fusion-data-migration-skill/docs/checklist-evidence.md`](fusion-data-migration-skill/docs/checklist-evidence.md) (migration).

Each project folder has its own `.gitignore` and can be pushed as its own repository, or push the whole `FDP/` folder as one.
