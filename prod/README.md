# prod — production tools

Stable, ready-to-use Colab notebooks. Each tool lives in its **own subfolder** with
2–4 files: the notebook (`.ipynb`), a human-readable `README.md`, and input template(s)
where an input file applies.

These mirror the shared Google Drive folder *"SW shared Colab notebooks"*. Treat this
`prod/` tree as the source of truth; Drive is updated from here periodically.

## Tools

| Tool | Folder | What it does | Input |
|---|---|---|---|
| **Antibody / Format Converter 2.08** | [`antibody_format_converter/`](antibody_format_converter/README.md) | Converts Twist antibody order workbooks (v4.2 → v3.1 / EC_upload, etc.). Launcher for the [`unified_converter/`](../unified_converter/README.md) engine. | v4.2 workbook (.xlsx/.csv) |
| **GenePools Scoring Output Parser v2** | [`genepools_scoring_parser/`](genepools_scoring_parser/README.md) | Splits gene-scoring output into Summary / Standard / Complex / Not Accepted tabs. | scoring .csv/.xlsx |
| **JSDT Optimizer v2.17** | [`jsdt_optimizer/`](jsdt_optimizer/README.md) | Codon-optimizes protein/DNA for a chosen host with complexity repair. | sequence table .csv/.xlsx |
| **AA Detection of DNA Sequence** | [`aa_detection/`](aa_detection/README.md) | 3-frame translation + amino-acid match detection. | DNA+AA .csv/.xlsx |
| **Barcode Generator v2.5** | [`barcode_generator/`](barcode_generator/README.md) | Generates distinct, filtered DNA barcode libraries. | none (settings only) |
| **Oligo List File Splitter** | [`oligo_file_splitter/`](oligo_file_splitter/README.md) | Splits a huge CSV/Excel into evenly sized parts. | any one .csv/.xlsx |

## Conventions

- **Each subfolder is self-describing** — open its `README.md` first; it lists every
  accepted field value and option.
- **Input templates** (`template_*.csv` / `.xlsx`) are provided for every tool that
  takes a structured input. Barcode Generator takes no input; the Splitter accepts any
  file, so neither ships a template.
- **Output filenames** keep the source upload's filename stem plus a suffix
  (`_parsed`, `_optimized`, `_converted`, `_split`), per [`../AGENTS.md`](../AGENTS.md).
- **Versions** follow each tool's own established release number (shown in its filename).

## Working on a new version? → use [`../dev/`](../dev/README.md)

New or in-progress versions go in the `dev/` tree first. Promote to `prod/` once tested.
