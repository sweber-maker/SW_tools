# Multibase / SSVL validator

**Version 1.04.** Checks a *multibase* form against its *SSVL* (site saturation variant
library) submission form and writes an Excel report.

[**Open in Google Colab**](https://colab.research.google.com/github/sweber-maker/SW_tools/blob/main/multibase_validator/Multibase_Validator.ipynb)
— click ▶ once, then drop both forms (together or one after the other; each is
recognised automatically). The report downloads as
`<multibase filename stem>_validated_v1.04.xlsx`.

## A whole Drive folder at once

The second cell of the notebook takes a Google Drive folder address instead of uploads.
It downloads every `.xlsx` in the folder, pairs each multibase form with the SSVL form
whose file name ends the same way (`SiteTx_multibase_FBXO38.xlsx` with
`SiteTx_SVL_form_multibase_Tranche2_FBXO38.xlsx` — both key on `FBXO38`), validates each
pair, and puts a ZIP back in the same Drive folder holding

* a report per pair,
* `<folder>_consolidated_v1.04.xlsx` — the whole tranche in one workbook (below),
* `batch_summary_v1.04.csv` — the same roll-up as a plain CSV,
* `unpaired_files.txt` — any file with no partner.

Nothing silently goes missing. The cell says how many sets it paired before it starts,
names each set as it finishes, and ends with `N/N report(s) written` and the ZIP's file
count and size. Each report is written to `/content/mbv_work` the moment it is made and
the ZIP is built from those files, so a run cut short by a closed tab or a restarted
kernel keeps what it finished: run the cell again and it skips the sets already done and
picks up the rest. The ZIP is checked before it is handed over, and by default it goes
back to Drive rather than through the notebook's output frame, which is memory-limited
and can cut a large download short — untick `save_results_to_drive` to download through
the browser instead. A pair that cannot be read is recorded as an error in the summary
without stopping the run.

## The consolidated workbook

Point the same cell at a folder of **reports** from an earlier run and it consolidates
those instead, without revalidating — useful when the forms have already been checked.
Either way the consolidated workbook holds two tabs:

* **All sets** — one row per pair: PASS/FAIL, which rules broke, the variant / coordinate
  pair / ticked box counts, how many rows are highlighted, a count per rule (M1 … S2,
  failures filled red), and the file names. Filters are on.
* **Rule results** — every set's Summary rows stacked into one tab: Set, Rule, Form,
  Checks, Result, Broken, Where. Filter by `Result = FAIL` to see only what is wrong
  across the whole tranche. Long location lists are trimmed, pointing at the set's own
  report for the full text.

From the command line, a folder of pairs or a folder of reports both work:

```bash
python multibase_validator/multibase_validator.py FOLDER -o out
```

## What it checks

### Multibase form (one variant per row)

| Rule | Check |
|------|-------|
| M1 | Upstream (5′) and downstream (3′) sequences are at least 10 bp. |
| M2 | WT DNA is 1–18 bp. |
| M3 | Variant DNA is 1–18 bp. |
| M4 | upstream + WT + downstream occurs in FINAL SEQUENCE TO BE DELIVERED (`Amino Acid Variants`!C22 of the SSVL form). |
| M5 | WT DNA occurs in WILDTYPE ORF SEQUENCE - DNA (`Amino Acid Variants`!C14). |
| M6 | No more than 121 rows share a start coordinate, and no more than 121 share an end coordinate. |
| M7 | A start coordinate has exactly one associated end coordinate. |
| M8 | The WT sequence sits at least 35 bp from every barcode (run of `N`s) in the final sequence to be delivered. |

### SSVL form

| Rule | Check |
|------|-------|
| S1 | The number of ticked “Include site?” boxes (`Amino Acid Variants` row 11) equals the number of unique start/end coordinate pairs in the multibase form — position is not compared — and every ticked column holds at least one variant in rows 14–35 (A → DELETION). |
| S2 | When unique barcodes are requested (`Amino Acid Variants`!C35 = Yes), the `Barcodes` tab holds one row per ticked box, and its 5′/3′ barcode flanking sequences (`Barcodes`!G3 / G5) match the sequence actually flanking each barcode in the final sequence to be delivered. |

## The report

* **Summary** — every rule with PASS/FAIL, how many rows or issues broke it, and where.
  Neighbouring rows that break a rule the same way collapse into one line
  (`'Sheet1' rows 28559-29042 (484 rows): start 3553 used by 484 rows`), so a rule broken
  by hundreds of rows stays readable. SSVL findings name the tab and cell.
  The header block also reports the row, pair, checkbox and barcode counts.
* **Multibase** — every input row, with a `Source row` column pointing back at the
  original workbook, the offending cells filled red, and `Broken rules` / `Details`
  columns on the right. Filters and a frozen header row are on.

## Column and cell layout

The multibase tab is found by its header row, matched on the header text
(`DNA start index`, `Upstream sequence…`, `WT DNA`, `Variant DNA`, …), so column order
and the instruction row underneath do not matter. The SSVL form is read at the
cell addresses of Twist Library Submission Form v3.0 (listed at the top of
`multibase_validator.py`). The form must have been saved from Excel so its cached
values are present; if a ticked box has no cached value, the validator falls back to
the checkbox formula.

## Developer notes

```bash
python multibase_validator/multibase_validator.py MULTIBASE.xlsx SSVL.xlsx -o out
python -m unittest discover multibase_validator/tests        # synthetic tests
python multibase_validator/build_notebook.py                 # rebuild the Colab notebook
```

`build_notebook.py` embeds `multibase_validator.py` and `upload.html` in
`Multibase_Validator.ipynb`, so the notebook fetches nothing at run time. Rebuild it
in the same commit as any change to either file — a test checks that it is in step.

Customer workbooks stay outside GitHub. `tests/private_fixtures.json` holds their
names, SHA-256 hashes and expected results; set `MBV_PRIVATE_FIXTURES` to a folder
holding them to run that test. Missing fixtures are reported as skipped, never as
passed. `tests/test_results_v1.04.txt` is the sanitized run.
