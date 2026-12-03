# Oligo List File Splitter (fast)

Splits one large CSV or Excel file into several smaller files, each with a capped number
of **data rows**, keeping the header row in every part. Built for very large oligo lists
(hundreds of thousands to millions of rows). Parts are packaged into a single ZIP.

- **Notebook:** `696K_oligo_list_file_splitter_fast.ipynb`
- **Open in Colab:** upload the notebook to [Google Colab](https://colab.research.google.com/).
- **Input:** one `.csv`, `.xlsx`, `.xlsm`, or `.xls` file. (Accepts **any** such file, so
  there is no fixed input template — your own file is the input.)
- **Output:** `<input stem>_split.zip`.

## How to run

1. Run the first cell (installs `python-calamine` + `xlsxwriter`).
2. In the settings cell, set `MAX_ROWS_PER_FILE` and run it.
3. Choose your file (or use Drive mode — see below). The ZIP downloads when finished.

## Settings and accepted values

| Setting | Default | Accepted values / notes |
|---|---|---|
| `MAX_ROWS_PER_FILE` | `696000` | Positive integer. **Data rows only** — the header does not count. |
| `USE_DRIVE` | `False` | `True` reads/writes Google Drive instead of browser upload/download (faster for big files). |
| `DRIVE_INPUT` | `/content/drive/MyDrive/oligos.csv` | Used only when `USE_DRIVE = True`. |
| `SHEET_NAME` | `None` | Excel only: worksheet to split; `None` = first sheet. |

## Behavior

- Keeps the header in every output part.
- Creates **as few files as possible**; row counts differ by at most one row between parts.
- **CSV in → CSV parts.** **Excel in → `.xlsx` parts** (cell values only — no formatting,
  formulas, column widths, or other sheets).
- Excel parts are capped at 1,048,575 data rows each (Excel's row limit minus the header).
- Handles quoted multi-line CSV fields safely (falls back to the slower csv-module path only when needed).

## Output

`<input stem>_split.zip` containing parts named
`<stem>_part_001_of_NNN.csv` (or `.xlsx`), zero-padded to the file count.
