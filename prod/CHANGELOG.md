# prod changelog

Tracks additions and changes to the `prod/` tool set. Each tool also carries its own
established version in its notebook filename.

## 2026-12-03

- **Initial `prod/` + `dev/` structure.** Imported six shared Colab notebooks from the
  Google Drive folder *"SW shared Colab notebooks"*, each into its own `prod/` subfolder
  with a human-readable README and input template(s) where applicable:
  - `antibody_format_converter/` — Antibodies format Converter **2.08** (launcher for the
    existing `unified_converter/` engine; README only, no duplicated engine/templates).
  - `genepools_scoring_parser/` — GenePools Scoring Output Parser **v2** + CSV/XLSX template.
  - `jsdt_optimizer/` — JSDT Optimizer **v2.17** + three templates (standard, custom
    codon table, alternate "new format"). *Two further templates pending from a separate effort.*
  - `aa_detection/` — AA Detection of DNA Sequence + CSV/XLSX template.
  - `barcode_generator/` — Barcode Generator **v2.5** (settings-only; no template).
  - `oligo_file_splitter/` — Oligo List File Splitter (accepts any file; no template).
- Added `dev/` with matching empty subfolders for staging new versions.
