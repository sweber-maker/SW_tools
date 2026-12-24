# Oligo flank parser changelog

## 1.10 — 2026-12-24
- Added a second notebook cell for very large files: paste a Google Drive path or sharing link and the runtime reads the file straight from Drive (mounting it, or downloading the link with `gdown`), parses it from disk, and writes the ZIP back beside the input in Drive or into `OUTPUT_FOLDER`. Nothing crosses the browser in either direction, which is what made a 400 MB upload — and the several-hundred-MB ZIP coming back — unreliable.
- Results under 50 MB are still downloaded automatically; anything larger is left in Drive with its path printed.
- The generated cell is compiled and executed in the test suite, including the path-in / ZIP-out round trip, so it cannot drift from the module.

 1.10 — 2026-12-24
- Parts are now **evenly sized**, matching the oligo file splitter's `plan_split`: as few forms as possible, rows shared out equally, remainder spread one row at a time. 1,500,000 sequences become three forms of 500,000 rather than 696,000 / 696,000 / 108,000 as in 1.08.

## 1.08 — 2026-12-24
- **Large pools are now split instead of refused.** A pool past one form's capacity (696,000 sequences) is written as numbered forms — `<name>_parsed_v1.08_part1of6.xlsx` and its CSV, in sheet order — plus a manifest CSV listing each part, its sequence count, first and last name, and the flanks. This is what the parser was for; 1.07 rejected these files instead.
- **Nothing is held in memory any more.** The input is streamed twice (once to find the shared flanks, once to write the output) and only the running flanks are kept; a shared-string table is spooled to disk and read back by offset (8 bytes per string in RAM); each part's sequences are spooled to its CSV and streamed from there into its form; finished files are added to the ZIP from disk; and the ZIP is handed to Colab by path instead of as bytes. A 400 MB workbook now costs about as much memory as a small one.
- Upload slices raised from 1.5 MB to 3 MB, halving the round trips on a very large file, and the progress line shows chunk counts.
- `parse_to_zip()` is the new streaming entry point; `parse_file()` keeps the old bytes-in-memory behaviour for the command line and the tests. `Upload.pop_result()` now returns the ZIP's path, not its bytes.
- Measured on a 1,500,000-sequence, 216 MB workbook through the full chunked-upload path: 4 minutes 13 seconds, **0.36 GB peak memory**, split into forms of 696,000 / 696,000 / 108,000 sequences, with every part's form matching its CSV row for row.
- Output rows are written contiguously from row 3, and unnamed sequences get their `seq_000001` name in the form as well as in the CSV, so parts stay traceable.

## 1.07 — 2026-12-24
- Fixed large codon-optimisation workbooks killing the Colab runtime ("Runtime died", or a `Cannot read properties of undefined` error in the page, which was the same crash seen from the browser side).
- A `Results` tab is now read straight from the sheet XML as a stream, with the shared-string table loaded only if the workbook uses one; openpyxl is no longer used for it. A 400,000-row results workbook parses end to end in ~1 minute at ~1.2 GB of RAM (was ~1.4 GB and twice as slow, with openpyxl's row objects on top).
- The tab's size is checked before anything is read: a file over the form's 696,000-sequence limit is now rejected in about a second, with a message saying how far over it is and to split the pool, instead of running the runtime out of memory first.
- Uploads are spooled to a file on the kernel's disk and the workbook is opened from that path, so a large upload is no longer held in memory as well. Spool files are deleted after parsing and after any error.
- `parse_file` accepts a path as well as bytes, for the same reason.
- The upload page no longer dereferences a dead kernel's reply: if the runtime stops responding it says so and tells you to reconnect and try a smaller file. A `MemoryError` on the kernel is reported the same way.

## 1.06 — 2026-12-24
- Accepts a codon-optimisation output workbook. A tab named `Results` now wins outright: only that tab is parsed, every other tab (`Summary` and the like) is ignored, and nothing from them reaches the output.
- The `Results` tab is read by header, not by guesswork: names from `Name`, sequences from `Optimized Sequence` (the full optimised construct, so the fixed flanks are detected and trimmed back to the ORF).
- A `Results` row whose `Success/Failure` is not `SUCCESS`, or that has no optimised sequence, stops the run and names the first offender; a partially failed set is never exported.
- The `Fixed 5' / 3' DNA flank` columns are cross-checked against the detected flanks; a mismatch or a mixture of declared flanks is reported as a warning and the detected flank is used.
- Verified on a 200,000-row `Results` workbook (parsed in ~35 s) and on the 19-row codon-optimisation example.

## 1.05 — 2026-12-21
- Output form is now the **Oct 2026** MGF submission form (`templates/MGF_SubmissionForm_Oct_2026.xlsx`). A plain list such as a `name,sequence` CSV has its shared flanks split off and is entered into that form: upstream flank in D15, downstream flank in D18, DNA in D10, names and trimmed sequences in Sequence Input A/B from row 3.
- Flank and format cells are located by their column-B labels instead of fixed addresses, because the Oct 2026 form moved them down one row (D14/D17 → D15/D18). Filled Mar 2026 forms are still read and filled in place, with a warning that the layout is older.
- Sequence Input cell styles are read from the form instead of being hard-coded (the Oct 2026 form renumbered them).
- Dropped the 300,000-sequence soft-limit warning: the Oct 2026 form accepts up to 696,000 sequences, which remains the hard limit.
- Verified on the supplied 23-sequence example: 32 bp 5′ flank, 48 bp 3′ flank, every validation check on the form passes after recalculation (only Project Name is left for the customer).
- The Mar 2026 template is kept in `templates/` for regression tests of older forms.

## 1.04 — 2026-12-04
- Fixed the Colab output frame crashing (grey "sad face") on large files, and made the UI dark-mode friendly. The widget no longer holds the whole upload or the result in the memory-limited output frame: the file is read in small raw slices and sent chunked, and the parsed ZIP is written on the kernel and delivered with Colab's own downloader (saved to /content) instead of being passed back through the frame. Verified in a browser that a 5 MB file reassembles byte-for-byte.
- All text now inherits the notebook's theme color so it is legible in Colab dark mode; panels are translucent and only buttons/links are white-on-color.

## 1.03 — 2026-12-04
- Fixed large uploads hanging at "Parsing…" in Colab. The file was sent to the kernel as one argument; Colab's browser-to-kernel channel stalls on a ~40 MB payload (a 400,000-row form), so the compute never started. The page now streams the file in ~2 MB chunks, shows upload progress, and parses once all chunks arrive. Verified in a browser: a 5 MB file splits into 4 ordered chunks and reassembles losslessly.

## 1.02 — 2026-12-04
- Large forms: a full 700k-row MGF workbook (tens of MB of XML) is now read with a streaming reader and the Sequence Input tab is regenerated instead of edited row by row. A 400,000-sequence form goes from a multi-minute hang to about 30 seconds end to end.
- The stale calc chain is dropped so Excel rebuilds it on open; the workbook is already marked for full recalculation.
- Added a soft-limit warning when a list exceeds 300,000 sequences (the form's own cap), still producing output up to the 696,000 sheet capacity.
- Names in an input form's column A are preserved in the output.

## 1.01 — 2026-12-04
- First release, replacing `originals/oligo_flank_parser_colab_1.ipynb` (kept for reference).
- One ▶ click in Colab: setup is hidden and a drag-and-drop / multi-file chooser processes files as soon as they are selected.
- Input-mode option and paste box removed. Accepts a filled Twist MGF submission form (`Sequence Input` tab), or a plain sequence list in .csv/.tsv, .xlsx, FASTA or .txt.
- Outputs per file (in one ZIP): `<name>_parsed_v1.01.xlsx` (MGF form with flanks in D14/D17 and trimmed sequences in column B) and `<name>_parsed_v1.01.csv` (Name, 5' Flank, Sequence, 3' Flank).
- Form edited at XML level to preserve formulas, dropdowns, protection and images. Cached formula results are cleared so lengths and counts recalculate on open.
- Flanks already filled in on a form are kept, and the newly found shared sequence is added inside them, so every full oligo stays the same.
- Rejects AA forms, non-DNA sequences, fewer than two sequences, and sequences that would be entirely flank. Warns when a flank is under 20 bp or contains non-ACGT characters.
