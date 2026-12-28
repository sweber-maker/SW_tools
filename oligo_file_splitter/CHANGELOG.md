# Oligo file splitter changelog

## 1.06 — 2026-12-28
- **Uploads no longer die on `RedirectMissingLocation`.** A resumable upload answers
  `308 Resume Incomplete` after each chunk; httplib2 treats 308 as a redirect and raises
  on the missing `Location` header, which killed the run after the parts had already
  been built. Parts now go up over `requests`
  (`google.auth.transport.requests.AuthorizedSession`), which reports 308 as the
  ordinary status it is, in 16 MB chunks, resuming from the byte range Drive says it
  holds.
- Rate-limit and stall retries cover the upload too: a 403 `rateLimitExceeded`, a 429 or
  a 5xx **reply** is now raised as retriable and waited out, not only the exceptions
  googleapiclient chose to raise.
- Per-chunk progress for each part, and a chunk Drive refuses reports its own status and
  message instead of a traceback.
- The Drive-cell test drives the whole chunked protocol — several chunks per part, 308
  between them — and reassembles each part to check it arrived intact (23 tests).

Confirmed end to end on a 279.5 MB codon-optimisation workbook: downloaded in 7 s, the
`Results` tab chosen unaided, 1,755,652 data rows split into 585,218 / 585,217 / 585,217
and written back to Drive.

## 1.05 — 2026-12-28
- **The notebook installs `xlsxwriter` if the runtime lacks it.** 1.04 assumed Colab
  ships it; where it does not, a 280 MB download finished and *then* the split died on
  `ModuleNotFoundError`. The check now runs before the download, so nothing is wasted,
  and if the install itself fails the cell says so in a sentence with the pip output.
- The engine raises a plain "Excel files need the xlsxwriter package" instead of an
  import error, for anyone running it outside the notebook.
- Silenced the `google_auth_httplib2` per-request-timeout warning, which was logged on
  every request and asks for exactly what 1.04 already does — the timeout is set when the
  `httplib2.Http` is constructed.
- Two more tests (23 in all): the missing package is reported rather than raised, and the
  notebook checks for it before resolving the file.

## 1.04 — 2026-12-28
- **A stalled transfer no longer hangs the cell.** Colab's default Drive transport
  carries no socket timeout — it says so itself: "httplib2 transport does not support
  per-request timeout" — so a chunk that stops arriving is waited on indefinitely and the
  run looks busy for ever. The Drive service is now built on an `httplib2.Http` with a
  120-second timeout, and a timed-out chunk is retried like any other transient failure
  (`TimeoutError`, `ConnectionError`, `socket.timeout` and SSL errors all count).
- The download reports MB transferred, seconds elapsed and MB/s, so a slow transfer can
  be told from a dead one at a glance. Chunks are 16 MB rather than 32 MB, so the figure
  moves twice as often.
- One more test (21 in all): a transfer that stalls once must be retried, not waited on.

## 1.03 — 2026-12-28
- **A `Results` tab is now split by default.** Codon-optimisation workbooks put a
  `Summary` tab first and the sequences on `Results`; with `SHEET_NAME` blank, 1.02 took
  the first tab and split the three-row summary. The splitter now takes a tab named
  `Results` whenever the workbook has one, whatever position it sits in, and falls back
  to the first tab otherwise. Typing a name into `SHEET_NAME` still overrides it.
- The run says which tab it is splitting and which it is ignoring, so the choice is never
  silent. Each part holds only the tab that was split; no other tab reaches the output.
- Two more tests (20 in all): `Results` beating a first `Summary` tab (and no `Summary`
  sheet in the parts), and the first tab still being used when there is no `Results`.

## 1.02 — 2026-12-28
- **Drive rate limits no longer end the run.** Colab shares one Drive API project between
  all its users, so a busy minute answers `403 rateLimitExceeded`; 1.01 treated that as a
  dead end. Every Drive call - the metadata read, each download chunk, the folder lookup
  and create, each upload chunk - now retries with a growing wait (about 8 s, then 16, 32,
  64, up to five times), which is well past the minute the quota takes to refill.
- If Drive is still refusing after that, the cell prints one sentence saying the quota is
  shared and to try again in a couple of minutes, instead of failing.
- **No more tracebacks in the output.** Anything you can act on - an empty `FILE`, a file
  Drive will not open, a path that does not exist, a workbook with no data rows, running
  out of memory - is now printed as a message. A raised error inside a Colab form cell
  buried the useful line under several screens of IPython traceback.
- Two more tests (18 in all): a Drive that refuses twice and then succeeds must still
  produce the parts, and one that never relents must end in a message, not a traceback.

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
