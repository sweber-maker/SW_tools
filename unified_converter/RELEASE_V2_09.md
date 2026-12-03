# Version 2.09 — Antibodies order format converter

Release 2.09 renames the tool to **Antibodies order format converter** and adds the Twist
**genes template** route for v4.2 workbooks that carry more than two constructs, plus a
**codon-optimization input** template for amino-acid constructs.

## Genes template (v4.2 with more than two constructs)

A third or fourth construct anywhere in a v4.2 workbook continues to reject the normal v3.1 and
EC_upload routes. In 2.09 the only converted output for such a workbook is the genes submission
template — a single sheet with columns **NAME | SEQUENCE | VECTOR**. This replaces the
Name/Sequence/Vector DNA-only fallback table used through 2.08.

- **Order** is construct-major: every construct 1, then every construct 2, then 3, then 4 (not
  row-major). Within a construct, rows keep source order.
- **SEQUENCE** is the construct insert exactly as supplied. If and only if both the Kozak setting
  and the Leader setting are `Twist Sequence` (Twist adds them, so they are not in the insert),
  the output is `Kozak DNA + Leader DNA + insert`. The two settings must agree; a mixed pair is a
  hard error. Amino-acid inserts are never reverse translated.
- **VECTOR**: a leading `Empty Vector - ` label is stripped
  (`Empty Vector - pTwist CMV BG WPRE Neo-NotI_XbaI` -> `pTwist CMV BG WPRE Neo-NotI_XbaI`). A value
  that matches the known Twist catalog-vector list is written in its canonical form; anything else
  is passed through exactly as entered. The catalog list is sourced from the heavy / light /
  construct-3 / construct-4 vector menus of the bundled v4.2 template, and already encodes
  insertion sites (a single-site vector is listed by name; a multi-site vector as
  `[vector name]-[insertion site]`).

Never silently export a partially failed construct set: any hard error produces the audit and
report only, with no genes or codon file.

## Codon-optimization input (amino-acid constructs)

An amino-acid insert cannot become a DNA genes row. In the genes route those constructs are
failed for the template and written instead to the codon-optimization input CSV, so the order can
be optimized and resubmitted. This same output is also added, **as an extra file alongside the
normal conversion, for any input format** whenever amino-acid constructs are present.

Columns (fixed order):

```
id, seq_type, organism, flank_five, sequence, flank_three, patterns_to_avoid, preserved_sites,
product_type, removal_patterns_only, gene_repair_only, skip_gene_scoring, skip_gene_repair,
gene_score_cutoff, gene_repair_mode_from_hub
```

- `id` = construct name, `seq_type` = `igg`, `sequence` = the amino-acid insert, `flank_three` empty.
- `flank_five` = Kozak + Leader DNA concatenated; no restriction-enzyme sites (`patterns_to_avoid`
  and `preserved_sites` empty).
- `organism` = `Homo sapiens` when the Antibody Settings Cell Line indicates HEK, or
  `Cricetulus griseus` when it indicates CHO.
- Fixed defaults: `product_type=gene_pool`, `removal_patterns_only=FALSE`, `gene_repair_only=FALSE`,
  `skip_gene_scoring=FALSE`, `skip_gene_repair=FALSE`, `gene_score_cutoff=0.4`,
  `gene_repair_mode_from_hub=last-mode`.

The codon-optimization input for any format is scanned from the input's v4.2 representation (the
source for v4.2 and the row-1 Sequence intake, or the generated v4.2 for EC and Sequence Download
inputs).

## Checks

```sh
python -m unittest discover -s unified_converter/genes_tests -v
python -m unittest discover -s unified_converter/format_tests -v
python -m unittest discover -s unified_converter/first_row_tests -v
python -m unittest discover -s unified_converter/signal_tests -v
python -m unittest discover -s unified_converter/incomplete_tests -v
python -m unittest discover -s unified_converter/intake_tests -v
python -m unittest discover -s unified_converter/launcher_tests -v
python -m unittest discover -s unified_converter/reference_tests -v
```

95 synthetic / launcher / reference tests pass. The private genes reference check regenerates the
genes output through the packaged engine and compares it row-for-row to the supplied expected
workbook:

```sh
python unified_converter/check_genes_reference.py --fixtures-dir /path/to/private --report out.json
```

Raw customer workbooks and their sequences stay outside GitHub; `genes_reference.json` holds only
filenames, SHA-256 hashes and sanitized counts, and
`Twist_Unified_Intake_Converter_v2.09_genes_reference_results.json` records the sanitized outcome.
Older unavailable private fixtures were not rerun and are not counted as passing.
