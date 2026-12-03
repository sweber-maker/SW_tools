# dev — in-progress tool versions

Staging area for **new or updated** versions of the tools before they are promoted to
[`../prod/`](../prod/README.md).

## How to use it

1. Put the work-in-progress notebook (and any new templates/README changes) in the
   matching subfolder here — e.g. a new JSDT release goes in `dev/jsdt_optimizer/`.
2. Keep the same layout as `prod/`: **notebook + README + input template(s)**.
3. When a version is tested and ready, move/copy its files into the corresponding
   `prod/<tool>/` folder, bump the version in the filename, and add a line to
   [`../prod/CHANGELOG.md`](../prod/CHANGELOG.md).

Subfolders mirror `prod/` and currently hold a `.gitkeep` placeholder each. These are
intentionally empty until a new version is in progress.

| Tool | dev folder |
|---|---|
| Antibody / Format Converter | `antibody_format_converter/` |
| GenePools Scoring Output Parser | `genepools_scoring_parser/` |
| JSDT Optimizer | `jsdt_optimizer/` |
| AA Detection of DNA Sequence | `aa_detection/` |
| Barcode Generator | `barcode_generator/` |
| Oligo List File Splitter | `oligo_file_splitter/` |
