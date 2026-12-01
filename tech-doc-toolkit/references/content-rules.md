# Content Rules for the FSD

These rules are what `validate` checks and what the reviewer expects. Syntax is defined in
[`spec-schema.md`](spec-schema.md#5-citations-tbd-and-conflict-syntax).

## 1. No invented facts

A fact is any number, date, name, system, table, field, limit, role, target or decision.
Allowed: what the requirements bundle states. Not allowed: anything from memory, from other projects, or "typical" values.

| Do | Do not |
|----|--------|
| "Go-live is Q2 2027 [S1, S2, S4, S5]." | "Go-live is 30 June 2027." (day not in any source) |
| "Cutover downtime target: TBD-007 [G-07]." | "Cutover downtime is 24 hours." |
| "The maximum item number length is 40 [S1]." | "Fusion allows 300 characters." (not sourced) |
| "Owner: TBD-004 [G-09]." | "Owner: the Supply Chain Director." |

If something must be inferred to keep the text coherent, label it as an assumption (`note`, `kind: assumption`),
cite what it is based on, add a `TBD-nn` to confirm it, and list it in `assumptions_constraints`.
Oracle Fusion details that no source confirms (tab names, columns, lookup values, job names) are TBD.

## 2. TBD markers

- Written `TBD-nnn` (three digits, from `001`), at the place where the value belongs.
- Every `TBD-nnn` has exactly one entry in `tbd_register` (`description`, `section`, `owner`, `origin`, `source`, `status`).
- Origin links the TBD to the bundle: `G-nn` (gap), `Q-nn` (open question), `C-nn` (conflict).
- Owner is the literal `TBD` unless a source names one.
- Reuse a `TBD-nnn` when the same unknown appears twice; do not create duplicates.
- Never leave a cell blank, and never use "N/A", "unknown", "to be confirmed" or "TBC" instead. (The ingest treats those as unknown in sources, but the spec uses `TBD-nnn`.)
- A closed TBD (`status: CLOSED`) needs a `resolution` with a citation; the value replaces the marker in the text.

## 3. Citations

- Format: `[S1]`, `[S1, S3]`, `[S2:US-004]` (tag with locator). The tag must exist in `sources`.
- Put the citation at the end of the sentence or table row. A table may use a `Source` column instead.
- Cite every source that states the fact; when sources agree, list all of them. Order by precedence (S1 first).
- A citation must be true: the source must say it. Do not cite a source for a rewording that changes the meaning.
- Derived statements (a count, a sum, a comparison) cite the sources of all inputs and say "derived".
- Context from the decks that is not in a source is not citable. Do not use it.

## 4. Conflicts are listed, not merged

When the bundle shows a conflict `C-nn`:

1. Copy it to `conflicts` with every value, its source and location, `status: UNRESOLVED`.
2. In the text, state that sources differ and give each value with its tag, for example
   "Description maximum length is 240 [S1, S3] or 255 [S5]; see [C-03]."
3. Add a TBD for the decision owner and decision date.
4. Do not pick the highest-precedence value as the answer, do not average, do not drop the minority value.
5. Where the document needs a working value (for example a rule row), cite `[C-nn]` and state which value the design currently assumes only if a source says so.

A fact stated as TBD in one source and with a value in another is not a conflict: use the value and cite that source.

## 5. Tables

- Caption, header row, equal cell count per row, no merged or empty cells.
- IDs in the first column, unique within the document.
- One fact per cell. No line breaks in cells; use a `list` block for long content.
- Columns for table-style sections are fixed (see schema). Add extra columns only after the required ones.
- Keep tables to at most 25 rows; split by topic otherwise.
- Cell text is plain; citations in cells are written `[S1]` as in text.

## 6. Requirement IDs and traceability

- Document IDs: `FR-nnn`, `BRL-nnn`, `NF-nnn`. They are assigned in order and never reused.
- Source IDs (`BR-`, `US-`, `NFR-`, `BRU-`, `REQ-`) stay unchanged in `source_ref`.
- Every ID in the bundle Requirement Register must appear (a) in the text or tables, and (b) in the `traceability` registry with at least one `doc_ids` entry.
- One source requirement may map to many document IDs, and one document ID may cite many source IDs.
- Test cases come from sources only; otherwise `TBD-nnn`.
- An FR with no `source` is an error. An FR that restates a source with different numbers is an error.

## 7. Diagrams

- Source goes into the spec (`diagram` block), at most 15 nodes, every label sourced or `TBD`. See [`diagram-guide.md`](diagram-guide.md).
- Refer to every figure in the text by its ID ("see DG-02").

## 8. Sign-off and status

- Agent output is `status: draft` and `signoff.status: PENDING`.
- A business stakeholder must sign off before proceeding (validation checklist). The agent does not mark `SIGNED_OFF`, and does not invent approver names or dates.
- Version and revision history change with each rebuild after review.

## 9. Language and style

- Active voice, present tense; "shall" for requirements, "must" never mixed with "shall" in the same table.
- Define abbreviations on first use and add them to the glossary (EBS, FBDI, RICE, UOM, ...).
- Neutral, no marketing language, no "etc.", no "as appropriate".
- Same name for the same thing: use the names in the sources (for example "organization + item number").

## 10. Quick defects list (what reviewers flag)

1. Uncited fact. 2. Invented value. 3. Blank cell. 4. Unregistered `TBD-nnn`. 5. Conflict missing or merged.
6. Requirement ID from the bundle not in the document. 7. Table row with wrong cell count. 8. Diagram over 15 nodes
or without caption. 9. Section key not in the TOC. 10. Empty required section.
