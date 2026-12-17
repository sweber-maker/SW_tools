# Changelog - multibase / SSVL validator

## 1.05 - 2026-12-17

* The consolidated workbook has a `Rule key` tab: every code with what it checks, what a
  failure means in practice, and which columns or form cells to go and look at. The
  `All sets` tab points at it.
* Pairing no longer depends on the two names ending in the same word. Words that describe
  the file rather than the set are dropped first - `multibase`, `SVL`, `form`, `copy`,
  `final`, plain numbers and numbered labels such as `Tranche2`, `batch3` or `v2` - so
  `multibase_KLHL12.xlsx` pairs with `SVL_form_KLHL12_Tranche2.xlsx`, and
  `KEAP1 multibase FINAL.xlsx` with `ssvl-KEAP1-v3.xlsx`.
* Whatever is left over is paired only on a word that singles two files out, and the pair
  is reported for checking. A prefix every file carries pairs nothing, so two different
  sets are never married to each other: they are reported as unpaired instead.

## 1.04 - 2026-12-17

A batch run can no longer lose sets quietly.

* Each report is written to the working folder as soon as it is made and the ZIP is
  built from those files, so a run cut short keeps everything it had finished. Running
  it again skips the sets already done and finishes the rest.
* The run reports what it is doing: how many sets were paired from how many files before
  it starts, each set as it finishes, then `N/N report(s) written` and the ZIP's file
  count and size. The ZIP is opened and checked before it is handed over.
* Results go back to the Drive folder by default instead of through the notebook's
  output frame, which is memory-limited and can cut a large download short. Untick
  `save_results_to_drive` for a browser download.
* Only one pair's workbooks are held in memory at a time, and memory is released
  between pairs.
* The consolidated workbook and the summary CSV are built from the reports on disk, so
  a resumed run still covers every set.

## 1.03 - 2026-12-17

* Consolidated workbook for a whole tranche: an `All sets` tab with one row per pair
  (PASS/FAIL, the rules broken, row and checkbox counts, and a count per rule) and a
  `Rule results` tab holding every set's rule results stacked into one filterable tab.
  A batch run now writes it into the ZIP beside the per-pair reports.
* The folder control also accepts a folder of reports from an earlier run and
  consolidates them without revalidating, so a tranche already checked does not have to
  be run again.
* Report workbooks are recognised as reports: they are skipped when pairing a folder
  that holds both inputs and outputs, and the uploader says so instead of trying to
  validate one.

## 1.02 - 2026-12-17

* Folder mode: validate a whole tranche in one run instead of uploading each pair.
  Files are paired on the last word of the file name and classified by their tabs, so
  either form can be named either way round. Every report comes back in one ZIP with
  `batch_summary_v1.02.csv` (a row per pair: PASS/FAIL, row and checkbox counts, and a
  count for each of the ten rules) and, when something is unmatched,
  `unpaired_files.txt`. A pair that cannot be read is recorded as an error and the run
  carries on.
* The notebook has a second cell that takes a Google Drive folder address, downloads
  the folder, validates it and downloads the ZIP; the copies are removed from the Colab
  disk afterwards.
* The command line now accepts a folder of pairs as well as two files.

## 1.01 - 2026-12-16

First release.

* Reads a multibase form (header row matched on text, instruction row skipped) and a
  Twist SSVL Library Submission Form v3.0, recognising each by its tabs.
* Multibase rules M1-M8: flank lengths, WT and variant lengths, the
  upstream+WT+downstream context in the final sequence to be delivered, the WT
  sequence in the wildtype ORF, the 121-row limit per start or end coordinate, one end
  coordinate per start coordinate, and a 35 bp clearance between the WT sequence and
  every barcode.
* SSVL rules S1-S2: ticked "Include site?" boxes against the unique start/end
  coordinate pairs and against the A-DELETION variant rows, and - when barcodes are
  requested - the barcode row count and the 5'/3' barcode flanking sequences against
  the final sequence to be delivered.
* Output `<multibase stem>_validated_v1.01.xlsx` with a Summary tab (PASS/FAIL, counts
  and locations, with neighbouring rows collapsed into row ranges) and a Multibase tab
  holding every input row with the offending cells highlighted.
* Colab notebook with one drag-and-drop / multi-file control, chunked uploads, and
  automatic download once both forms are in.
