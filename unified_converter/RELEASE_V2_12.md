# Version 2.12 — normalization and aliquoting go to the v3.1 notes column

## What changed

In the v3.1 **Order Details** tab, two rows no longer use their dropdown:

| Row | Template label | 2.11 behaviour | 2.12 behaviour |
|---|---|---|---|
| 9 | Normalization | best-matching dropdown option written to `B9` | `B9` blank, request written to `C9` |
| 11 | Aliquoting | best-matching dropdown option written to `B11` | `B11` blank, request written to `C11` |

The value is written exactly as the source gave it. If the source row also carried a note, the two
are joined with `; `:

```
Normalization | 0.5 mg/mL | normalize after QC   ->   B9 = (blank)   C9 = 0.5 mg/mL; normalize after QC
Aliquots      | 2 x 0.5 mL                       ->   B11 = (blank)  C11 = 2 x 0.5 mL
```

This holds even when the request is word-for-word a template option (`0.5 mg/mL Normalization`,
`2 aliquots (1mL Pur)`): it still goes to the notes column and the dropdown stays blank. A row with
only a note and no value keeps the note, as before. A row with neither stays blank in both columns.

The concentration-matching special case that 2.05–2.11 used for normalization is no longer reached.

## Why

Normalization and aliquoting are quoted and scheduled by hand. Writing a dropdown selection implied
a committed concentration or aliquot split that the customer had not necessarily chosen, and an
approximate match could commit the order to the wrong one. Recording the request verbatim in the
notes column keeps the intent and leaves the decision to the order review.

## Reporting

Each move appears in the validation report:

```
Order Details!B9   0.5 mg/mL   ->   (none)   normalization request moved to the notes column; dropdown left blank
Order Details!B11  2 aliquots  ->   (none)   aliquoting request moved to the notes column; dropdown left blank
```

## Not changed

Every other Order Details row maps to its dropdown exactly as in 2.11, including the negative
sterile-filtration and no-physical-shipment special cases and the add-on mapping into `C17`.
EC_upload, v4.2 (including the chain-count splits and the 4→1 grouped rebuild), the genes template
and the codon-optimization input are untouched.

## Validation

143 synthetic, launcher and reference checks pass: 10 new checks in `unified_converter/notes_tests/`
covering both rows, value+note joining, note-only rows, exact-option inputs, the report entries and
the unchanged dropdown rows, plus one updated 2.05-era normalization check in `signal_tests`. No
private customer workbook was rerun this session, and none is counted as passing.
