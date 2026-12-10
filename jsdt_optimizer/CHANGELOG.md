# Changelog — jsdt_optimizer

All releases of the standalone `jsdt_optimizer.py` tool. Versions start at 1.01.

## 1.01 — 2026-12-10

Initial release. A stripped, standalone `.py` port of the JSDT Optimizer Colab
notebook (engine v2.20), intended for external, programmatic use.

- Carried the JSDT v2.20 optimization engine over unchanged (codon selection,
  restriction-site / complexity repair, parent-ORF matching, offline codon
  tables for E. coli, Human, Mouse, CHO and S. cerevisiae). Verified
  byte-for-byte identical to the notebook for a fixed random seed.
- Removed all Colab/notebook code: `google.colab` upload/download, `@param`
  form cells, the embedded gzip+base64 worker blob, and the subprocess +
  `settings.json`/`status.json` orchestration. The engine now runs in-process
  behind a plain `argparse` CLI.
- Restricted input to the single flat `Name / Sequence / Organism` CSV template.
  The Multiplexed Gene Fragments and Gene Pools order forms, the lowercase
  gene-pool CSV, XLSX input and custom codon-table spreadsheets are no longer
  accepted.
- Fixed all optimizer settings at the notebook defaults with no command-line
  overrides, except that **Parquet export is always on**.
- Outputs keep the source filename stem plus the `_optimized` suffix
  (`<stem>_optimized.xlsx`, `<stem>_optimized_list.xlsx`,
  `<stem>_optimized.parquet`); the tool version is recorded in the Summary sheet.
- Added `-o/--output-dir`, `-j/--jobs`, `-q/--quiet`, `--debug` and `--version`;
  a JSON run summary is printed to stdout and the exit code is non-zero on any
  failure.
