# Oligo file splitter · 1.06

Splits one large CSV or Excel file into evenly sized files, keeping the header row in
every part. Built for very large oligo lists — hundreds of thousands to millions of rows,
hundreds of megabytes.

- **Notebook:** `696K_file_splitter.ipynb` (one cell; the code is hidden behind a form)
- **Input:** one `.csv`, `.tsv`, `.txt`, `.xlsx` or `.xlsm` file **in Google Drive**
- **Output:** a new folder `<input stem>_parsed/` **beside the input in Drive**, holding
  `<input stem>_split_v1.06_part_001_of_00N.<ext>`

## How to run

1. Open the notebook in Colab.
2. Paste the file's Drive **sharing link** (or its path, or its id) into `FILE`.
3. Set `ROWS_PER_FILE` if 696,000 is not what you want, then click ▶.

The file is read from Drive and the parts are written back to Drive. Nothing is uploaded
or downloaded through the browser, which is what used to make large files fail: size now
costs time, not reliability.

| Setting | Accepted values | Default |
| --- | --- | --- |
| `FILE` | a Drive sharing link (`https://drive.google.com/file/d/…`), a Drive path (`MyDrive/oligos/CH437b.xlsx`), a bare file id, or a path on the runtime | — |
| `ROWS_PER_FILE` | whole number ≥ 1; data rows per part, the header does not count | `696000` |
| `SHEET_NAME` | Excel only: the worksheet to split; blank = the **`Results`** tab if the workbook has one, otherwise the first tab | blank |
| `OUTPUT_FOLDER` | a Drive path to write into instead of beside the input; the `<stem>_parsed` folder is created inside it | blank |

Parts are uploaded over `requests` (an `AuthorizedSession`) in 16 MB chunks, not over
httplib2, which reads Drive's `308 Resume Incomplete` — sent after every chunk of a
resumable upload — as a redirect and fails on the missing `Location` header
(`RedirectMissingLocation`). Each chunk resumes from the byte range Drive reports it
holds, and progress is printed per part.

The Drive transport is given a **120-second socket timeout**, and the download reports
MB transferred and MB/s as it goes. Colab's default transport has no timeout at all, so a
transfer that stalls mid-chunk waits for ever and the cell just sits there looking busy —
if a run goes quiet for many minutes on an earlier version, that is what happened. A
stalled chunk now fails and is retried.

If Drive answers `rateLimitExceeded`, the cell waits and tries again (up to five times,
backing off to about a minute). Colab shares one Drive API project between everyone using
it, so that error means the minute is busy, not that anything is wrong with your file. If
it is still refusing after that, the cell says so in a sentence and stops - wait a couple
of minutes and click ▶ again.

A **private** file is fine. The notebook signs in with `authenticate_user()` and reads
through the Drive API as the account running it — nothing has to be shared with "Anyone
with the link", which is what `gdown` would have needed. Expect a consent popup the first
time you run the cell.

## How the split is planned

Unchanged from the original notebook, so a file splits the way it always did:

- as few files as possible — `ceil(rows / ROWS_PER_FILE)`
- rows shared out equally, the remainder one row at a time, so part sizes differ by at
  most one row (1,500,000 rows at 696,000 → **500,000 / 500,000 / 500,000**, not
  696,000 / 696,000 / 108,000)
- the header row is repeated in every part, and rows stay in their original order

Excel parts are capped at 1,048,575 data rows whatever `ROWS_PER_FILE` says, because that
is Excel's own row limit.

## Which tab is split

A codon-optimisation workbook has a `Summary` tab first and the sequences on a `Results`
tab. Leave `SHEET_NAME` blank and the splitter takes **`Results`** whenever the workbook
has a tab by that name, whatever position it is in; otherwise it takes the first tab.
Type a name into `SHEET_NAME` to override that.

Every other tab is ignored, and each output part holds only the tab that was split — so
no `Summary` sheet rides along in the parts.

## What is preserved, and what is not

CSV in gives CSV out, byte for byte apart from the split. Excel parts keep the cell
values — text stays text (`007` is not turned into `7`), numbers stay numbers, dates stay
dates — and the worksheet name, but **not** formatting, formulas, column widths, data
validation or any other sheet. A field containing a line break is handled correctly; the
splitter notices quoted multi-line fields and switches to a slower, exact path.

## Memory

Everything streams, so a 400 MB workbook never sits in memory:

- the worksheet is read straight from its XML, one row at a time
- a shared-string table is spooled to disk and read back by offset (8 bytes per string
  stays in RAM)
- parts are written with xlsxwriter in constant-memory mode
- CSV is split by raw bytes in two passes, without parsing fields

Measured on a 1,500,000-row, 216 MB workbook: see `tests/test_results_v1.06.txt` and the
changelog.

## Files

| File | What it is |
| --- | --- |
| `696K_file_splitter.ipynb` | the Colab notebook (generated — do not edit by hand) |
| `oligo_file_splitter.py` | the engine: the split plan, the CSV and Excel splitters |
| `build_notebook.py` | rebuilds the notebook from the module (`python3 build_notebook.py`) |
| `tests/` | the test suite and its recorded results |
| `originals/696K_oligo_list_file_splitter_fast.ipynb` | the notebook this release came from, kept unchanged |

## Command line

```
python3 oligo_file_splitter.py pool.xlsx --rows 696000 --sheet Results
```

Writes `pool_parsed/` beside the input, the same as the notebook does in Drive.

## Tests

```
python3 -m unittest discover -s tests
```

23 tests: the split plan (even, complete, minimal), CSV and Excel round trips, value
types, tab selection (`Results` winning, the first tab otherwise, an explicit name
overriding both), shared-string workbooks, and the notebook's Drive cell executed
against a stubbed Drive API — a link in, parts uploaded chunk by chunk (308s and all)
into a new `_parsed` folder and reassembled to check they arrived whole,
including a Drive that refuses twice with `rateLimitExceeded`, one that stalls, and one
that never relents.
