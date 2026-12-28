# Oligo file splitter changelog

## 1.01 — 2026-12-28
First versioned release, from the unversioned `696K_oligo_list_file_splitter_fast`
notebook (kept in `originals/`).

- **Reads and writes Google Drive.** Paste the file's Drive sharing link, path or id into
  `FILE`; the parts are written back to Drive into a new `<input stem>_parsed` folder
  beside the input. Browser upload and download are gone — they were the reason large
  files failed — so size now costs time, not reliability.
- Drive is read through the API after `authenticate_user()`, as the account running the
  notebook, so **private** files work with nothing shared.
- **Excel no longer loads the whole sheet into memory.** The worksheet is streamed from
  its XML a row at a time, any shared-string table is spooled to disk and read back by
  offset, and parts are written with xlsxwriter in constant-memory mode. A
  1,500,000-row, 216 MB workbook splits in one pass at a flat ~0.1 GB; the old
  `calamine.to_python()` read held every row as Python objects and would exhaust a Colab
  runtime well before that.
- Parts are loose files in the output folder instead of one ZIP, so nothing has to be
  unzipped and a part can be picked up on its own.
- Output names carry the source stem and the tool version:
  `<stem>_split_v1.01_part_001_of_003.xlsx`.
- The split plan is unchanged: fewest files, sizes differing by at most one row.
- `.tsv` and `.txt` are accepted and keep their own extension. `.xls` is refused with
  advice to save as `.xlsx`, rather than failing obscurely.
- Excel parts keep text as text, numbers as numbers and dates as dates, including
  workbooks saved with the 1904 date system.
- `python-calamine` is no longer needed; the notebook installs nothing.
- Added a test suite (16 tests), a command-line entry point, and this changelog.
