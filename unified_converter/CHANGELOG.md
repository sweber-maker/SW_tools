# Changelog

## 2.12

- v3.1 output: **Normalization** and **Aliquoting** are now recorded as free text. The request is written to the notes column (`Order Details!C9` / `C11`) and the dropdown cell (`B9` / `B11`) is left blank, so no concentration or aliquot split is ever selected on the customer's behalf — including when the request exactly matches a template option. A source note on the same row is appended after the request, separated by `; `.
- Each move is reported as `normalization request moved to the notes column; dropdown left blank` (and the aliquoting equivalent), so the validation report still shows what was asked for.
- Every other Order Details row (scale, pooling, cell line, purification, elution buffer, buffer exchange, sterile filtration, shipping container, …) keeps its existing dropdown mapping. EC_upload, v4.2, genes and codon-optimization outputs are unchanged from 2.11.
- Validation: 143 synthetic/launcher/reference checks pass (10 new, 1 updated for the new behaviour).

## 2.11

- Split a mixed one/two-chain input across **every** output, not EC_upload alone: v3.1 and v4.2 are now emitted once per chain count (`_1chain` / `_2chain`), and a mixed v4.2 upload also comes back as v4.2. Uniform inputs keep their existing single outputs and names.
- Build the v4.2 split from the uploaded workbook itself: rows of the other chain count removed, kept rows compacted from row 4, every other tab, the cell styles and the template's AD formula retained (translated to the new row). The per-chain v3.1 files therefore keep the source Order Details and add-on selections.
- Treat a formula cell as its calculated value everywhere. An array formula (an openpyxl formula object, not `=` text) no longer reads as literal content, so a leftover name-column array formula no longer fails an upload and no longer counts as a populated third/fourth construct. A formula with no stored value is empty; a sequence row whose name resolves to nothing is still refused by cell reference.
- For a workbook with 3+ constructs, add `<source>_converted_v2.11_v4.2_grouped.xlsx`: the upload rearranged with four-construct designs first, then three, two and one (source order within a count, whole rows including the transfection ratio). v3.1 and EC_upload stay rejected.
- Order the genes template and the codon-optimization input by the same arrangement: still construct-major, with designs in the rearranged 4→3→2→1 order. Uniform-construct workbooks are byte-identical to 2.10 ordering.
- Validation: 133 synthetic/launcher/reference checks pass (25 new). Two private customer workbooks were run end to end and recorded in `customer_cases.json` by hash and sanitized counts only.

## 2.10

- Strip the `Empty Vector - ` menu label from vector names on the v3.1, EC_upload and v4.2 routes (the genes route already did so); a cell holding only the label is left untouched.
- Stop fuzzy-matching vector names to template dropdown options. A template option is used only on an exact or punctuation-insensitive match (e.g. `pTwist CMV hIgK-Kappa_TAG` -> the EC template's `pTwist CMV hIgK - Kappa_TAG`); every other vector name is written exactly as entered and reported as `custom vector retained verbatim; review`.
- Stop fuzzy-matching Kozak and Leader values: the v3.1 Kozak Setting / Leader Setting fields and the v4.2 Kozak / leader sequence columns now follow the same exact-or-verbatim rule that Kozak/leader sequences already used since 2.05. Unmatched settings are reported as `custom Kozak/Leader setting retained verbatim; review`.
- Conversion routing, wells, add-on mapping, the genes template and the codon-optimization input are unchanged from 2.09.
- Validation: 108 synthetic/launcher/reference checks pass, including 13 new vector/Kozak/leader checks. No private customer fixtures were available this session and none are counted as passing.

## 2.09

- Rename the tool to **Antibodies order format converter** (notebook title, Colab name and upload UI header); release version 2.09.
- Convert any v4.2 workbook with more than two constructs into the **genes template** only (columns `NAME | SEQUENCE | VECTOR`), replacing the 2.02–2.08 Name/Sequence/Vector DNA-only fallback. v3.1 and EC_upload stay rejected; no other converted file is produced.
  - Output rows are construct-major: every construct 1, then every construct 2, and so on.
  - SEQUENCE is the insert as supplied, unless both Kozak and Leader settings are "Twist Sequence" (not in the insert), in which case Kozak + Leader DNA are concatenated ahead of the insert. Mixed Kozak/Leader settings are a hard error, never a guess; protein is never reverse translated.
  - VECTOR strips a leading "Empty Vector - " label (e.g. `Empty Vector - pTwist CMV BG WPRE Neo-NotI_XbaI` -> `pTwist CMV BG WPRE Neo-NotI_XbaI`); values matching the Twist catalog-vector list (sourced from the bundled v4.2 template) are emitted canonically; anything else is passed through as entered.
- Add the **codon-optimization input template** (CSV: `id, seq_type, organism, flank_five, sequence, flank_three, patterns_to_avoid, preserved_sites, product_type, removal_patterns_only, gene_repair_only, skip_gene_scoring, skip_gene_repair, gene_score_cutoff, gene_repair_mode_from_hub`). Amino-acid inserts cannot form a DNA genes row, so in the genes route they are written here instead; `seq_type=igg`, `flank_five`=Kozak+Leader DNA, `organism`=Homo sapiens (HEK) or Cricetulus griseus (CHO) from the Antibody Settings Cell Line, with fixed `gene_pool` / `0.4` / `last-mode` defaults.
- Emit that codon-optimization input as an **additional output for any input format** (same amino-acid logic), alongside the standard conversion, whenever amino-acid constructs are detected in the input's v4.2 representation.
- Validation: 95 synthetic/launcher/reference tests pass; the private Maiken_Carlos v4.2 -> Lundbeck genes output is reproduced row-for-row (291 constructs). Raw customer files remain outside GitHub; only hashes and sanitized counts are committed.

## 2.08

- Canonicalize populated output wells to A1–H12 across EC, v3.1 and v4.2 routes; numeric 1–96 counts down A–H before advancing columns. Preserve plate identity and reject invalid coordinates.
- Map occupied v4.2 characterization add-ons and settings assays to v3.1 service requests using exact template dropdown options. Retain scope qualifiers, antigen metadata, ambiguous selections and unmatched requests in notes.
- Preserve conflicting requests in notes without choosing Yes; nanoDSF-only does not authorize DLS, and BLI binning does not become SPR binning.

## 2.07 (draft; unpublished)

- Reject named v4.2 rows with a missing VH sequence before EC parsing can silently discard them; report the exact source cell and explain when a VL sequence is present. Reject sequence rows without an antibody name.
- Show the actual validation failure in Colab alongside the downloadable report. Do not reinterpret a VL-only submission as VH or fabricate missing sequence.
- HER2 upload reproduces the missing-O4 failure; existing OX40 input/output retain all 93 records.

## 2.06

- Add the header-detected, input-only row-1 Sequence intake format (22 v4.2-like columns). Produce EC_upload only.
- Reuse existing signal-DNA handling, mixed-chain EC partitioning, versioned output names and extra-construct rejection/DNA fallback.
- Validate column layout and incomplete named constructs; map diagnostic rows back to the original source.
- Add Incyte as private case 15: 100 paired antibodies, 200 primary sequences and 400 signal-DNA fields preserved in one EC output.
- Pass 17 format tests, 18 signal tests, 10 launcher checks, all 15 private fixtures and the 33-construct Summit reference.


## 2.05

- Resolve source Twist leader/Kozak instruction fields from explicit source DNA definitions or exact known insert-prefix evidence.
- Keep literal custom DNA out of fuzzy dropdown matching; unresolved/non-DNA EC signal values are blank with review messages. Never reverse translate AA inputs.
- Correct the SK example (64 VH leaders) while preserving VL DNA and primary AA sequences; add it as private regression case 14.
- Map the same fixture's 0.5 mg/mL normalization shorthand by concentration.
- Preserve the lightweight START_HERE launcher, source-based versioned outputs and strict extra-construct rejection/fallback.


## 2.04

- Replace the oversized single-code-line notebook with a 3.5 KB root START_HERE launcher and identical versioned notebook.
- Download the frozen runtime package on ▶ from a versioned GitHub tag, verifying its SHA-256 before execution.
- Validate proper notebook cell IDs/schema and display startup errors visibly. Preserve multi-file chooser and drag/drop.
- Conversion logic is byte-identical to 2.03 apart from release identifiers. Ten launcher checks, all 13 private fixtures, and all 33 Summit reference inserts pass.


## 2.03

- Extend the private catalog to 13 real files with Summit: nine three-construct and three two-construct rows. Normal routes reject it; the fallback exports 33 DNA constructs with existing prefixes retained. Converter code/notebook is unchanged; test coverage is extended.

- Add 12 private real-workbook regression cases by filename, hash and independent expected counts. All 12 pass.
- Correct no-shipment cross-field mapping, affirmative/negative sterile-filtration mapping and Micronic container volume matching.
- Normalize existing v3.1 files, repairing invalid input styles while preserving values, service selections and notes.
- Split mixed one/two-chain EC inputs into separate EC_upload workbooks; retain a combined v3.1 output.
- Record 113 synthetic checks (110 passed, three pre-existing CSV/EC failures) and private customer-suite validation.


## 2.02

- Label EC outputs EC_upload and retain source filenames plus release version in every download.
- Scan every v4.2 row and reject normal template conversion for any extra construct, including unnamed/incomplete rows and low-level conversion entry points.
- Export a separate Name / Sequence / Vector Name DNA table with a per-construct assembly audit when all DNA checks succeed.
- Avoid adding existing Kozak/leader prefixes; block protein, ambiguous DNA and uncertain partial/internal matches rather than guessing. Never export a partially failed construct set.
- Distinguish the known empty template formula scaffold from populated or unresolved extra-construct fields.
- Label rejection/failure clearly in Colab and continue other uploads after failures.


## 2.01

- Replace the unified converter's old plain v3.1 workbook generator with a template-preserving engine isolated from EC globals.
- Restore template structure, source-only Order Details, contacts, source isotypes, plate/well positions, and custom Kozak/leader sequences.
- Keep unsupported isotypes in the report and select Other rather than a different IgG subclass; retain custom vector names conservatively.
- Reject named v4.2 designs without their first sequence instead of silently producing inconsistent outputs.
- Embed reviewable engine/UI sources and templates in a self-contained, hidden-code Colab notebook with multiple-file picker and drag/drop.
- Include source names, `_converted`, and version 2.01 in each output; produce one ZIP per upload.
- Add focused and full release evidence: 20 v3.1 checks passed; full release 56/59 passed, with three unchanged CSV/EC defects documented.

## 2.0 uploaded baseline

- Preserve the user-uploaded unified notebook unchanged.
- Record 51-test baseline: 37 passed and 14 failed, plus a paired 258-design comparison.
