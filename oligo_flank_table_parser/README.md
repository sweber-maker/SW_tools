# Oligo flank table parser · 1.01

[**Open in Google Colab**](https://colab.research.google.com/github/sweber-maker/SW_tools/blob/main/oligo_flank_table_parser/Oligo_Flank_Table_Parser.ipynb)

Finds the sequence column in any table, trims the 5′ and 3′ flanks that every sequence shares, and returns the same table with two flank columns added. All other columns are left as they are.

For Twist MGF submission forms, use the [Oligo flank parser](../oligo_flank_parser/README.md) instead.

## Use it
1. Open the Colab link and click **▶ Start oligo flank table parser** once.
2. Drop one or more tables on the upload area, or click **Choose files**. Parsing starts automatically.
3. Each file downloads as `<name>_flanks_v1.01.<same extension>`.

Uploading files is the only way in; there is no paste box.

## How the sequence column is found
- A column qualifies if it has at least two sequences and every non-blank cell below its header is a sequence of **A/C/G/T only**, at least 8 bp long (case and spaces are ignored). Any other cell, such as `N`, `U` or a note, disqualifies the column. The error message names the closest column and the first offending row.
- Cells above the first sequence are header rows. Blank cells are allowed and left alone.
- If several columns qualify (for example a barcode column), the one with the most sequences wins, then the one with the most bases. An exact tie is rejected.
- In a workbook, every sheet is checked. Only the sheet holding the sequence column changes.
- Only the sequence column is used to find the flanks; all other columns are ignored.

## Output
- Every other column keeps its position, header and values.
- The sequence column keeps its position and header. Each sequence is replaced by its trimmed variable region.
- `5' Flank` and `3' Flank` are added as the next two columns after the table's last column. The same shared flank is written on every sequence row, and the headers go on the header row if there is one.
- CSV/TSV/TXT keep their delimiter, line endings and UTF-8 BOM. XLSX keeps all sheets, values and formulas; it is re-saved with openpyxl, so images or charts in the workbook may not carry over.

## Rules
- 5′ flank = longest prefix shared by every sequence. 3′ flank = longest shared suffix of what remains, so the two never overlap.
- Rejected: no qualifying column, a tie between columns, fewer than two sequences, any sequence that would be entirely flank (for example a duplicate of a shorter one), MGF submission forms, and unsupported file types.
- Warning (output still produced): a flank shorter than 20 bp, or no shared flank on one side (that column is then empty).

## Colab
The file is read in ~1.5 MB slices and streamed to the kernel. The output is written to `/content` and delivered with Colab's own downloader, so large files never pass through the memory-limited output frame. The UI inherits the notebook's text color and works in dark mode.

## Developers
```bash
python oligo_flank_table_parser.py table1.csv table2.xlsx -o out/
```
```bash
python -m unittest discover -s tests -v
```
- `python build_notebook.py` rebuilds the notebook by embedding `oligo_flank_table_parser.py` and `upload.html`. A test fails if the notebook and the module drift apart, or if the notebook has saved outputs.
- Tests use synthetic sequences only. Customer tables stay outside GitHub. `tests/private_fixtures.json` is the catalog for them; it is empty until a fixture is registered, and an unregistered fixture never counts as passing. Latest results: [`tests/test_results_v1.01.txt`](tests/test_results_v1.01.txt).
- [Changelog](CHANGELOG.md). The notebook this replaces is preserved, with its saved outputs removed, in [`originals/`](originals/).
