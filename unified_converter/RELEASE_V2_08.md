# Version 2.08

Output wells use A1–H12. Numeric positions 1–96 map down the eight rows before advancing the column: 1=A1, 2=B1, 8=H1, 9=A2, 96=H12. Existing labels are canonicalized (for example, a01 becomes A1); plate identity is preserved. Invalid positions fail clearly. Existing EC assignment of missing coordinates across multiple 96-well plates is retained. Blank coordinates in v3.1/v4.2 remain blank rather than inventing a plate map.

Occupied v4.2 `Characterization Add-ons` selections and assay fields from `Antibody Settings` map to v3.1 `Additional Service Requests`. Known assay aliases select the exact template option, `Yes`. Source scope qualifiers and notes are retained in column C. Unknown options remain in the matching service's notes; unmatched assays and metadata append to `Order Details!C17`, preserving existing requests and notes. Negative or conflicting selections never authorize a service. A nanoDSF-only request does not authorize DLS, and BLI epitope binning does not become SPR binning.

The template's antigen-name rows are merged A:C headings. Antigen names are preserved in the notes beside each antigen section (C20/C29/C38), without changing merged headings. Supported antigen tags, supplier/storage details, buffers, URLs, quantity requests, molecular weight and oligomeric state map to available inputs. Dropdown fields use the template's exact choices; uncertain options, unsupported metadata and antigens beyond the three available sections go to notes.

The OX40 input/output pair verifies 93 preserved records and 93 canonical well positions. The source's selected requests populate six service rows (one combined assay receives two source requests), with qualifiers and unresolved metadata preserved in notes. The incomplete HER2 input still reports its missing VH at O4; no sequence is fabricated.

The versioned notebook loads its checksum-verified runtime from the immutable `unified-v2.08` GitHub tag. Local tests use the same bundle via `engine.load_engine`. Older unavailable private fixtures were not rerun and are not counted as passing.

Checks:

```sh
python -m unittest discover -s unified_converter/format_tests -v
python -m unittest discover -s unified_converter/first_row_tests -v
python -m unittest discover -s unified_converter/signal_tests -v
python -m unittest discover -s unified_converter/incomplete_tests -v
python -m unittest discover -s unified_converter/launcher_tests -v
```

Launcher checks require `nbformat`. See `format_tests/real_cases_v2_08_results.json` for sanitized available-fixture results. Actual customer workbooks and downloads remain outside the repository.
