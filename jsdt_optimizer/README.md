# jsdt_optimizer

A standalone, command-line codon optimizer, version 1.01.

`jsdt_optimizer.py` reverse-translates amino-acid sequences (or re-codes DNA/RNA)
for a target expression host, then repairs the result to avoid specified
restriction sites and sequence-complexity liabilities (GC content, repeats,
homopolymers). It is a stripped, dependency-light port of the JSDT Optimizer
Colab engine (v2.20): the optimization engine is unchanged, but the notebook UI,
in-browser upload/download, subprocess orchestration and the extra Twist
order-form inputs have been removed. It runs with fixed, default optimizer
settings and always exports Parquet alongside Excel.

## Install

```bash
pip install -r requirements.txt
```

Requires Python 3.8+ and `biopython`, `python-codon-tables`, `openpyxl`,
`pandas`, `pyarrow`.

## Usage

```bash
python jsdt_optimizer.py INPUT.csv [INPUT2.csv ...] [-o OUT_DIR] [-j JOBS]
```

| option | meaning |
| --- | --- |
| `-o, --output-dir DIR` | where output files are written (default: current directory) |
| `-j, --jobs N` | worker processes; `0` = all available cores (default: 4) |
| `-q, --quiet` | suppress progress output on stderr |
| `--debug` | print a full traceback when a file fails |
| `--version` | print the version and exit |

Progress is written to stderr; a machine-readable run summary (JSON) is written
to stdout. The process exits non-zero if any input file fails.

## Input format

A single CSV with a header row. Only these columns are recognized (case- and
whitespace-insensitive); any other column is ignored:

| column | required | meaning |
| --- | --- | --- |
| `Name` | yes | construct name |
| `Sequence (AA, DNA, or RNA)` | yes | the sequence to optimize |
| `Organism of Expression` | yes | host name or numeric Kazusa TaxID |
| `Fixed 5' DNA flank` | no | constant DNA prefix (kept verbatim) |
| `Fixed 3' DNA flank` | no | constant DNA suffix (kept verbatim) |
| `Sites to Avoid (required)` | no | restriction enzymes and/or IUPAC DNA sites to avoid |
| `Parent DNA ORF` | no | codon-match this row to a parent ORF (amino-acid aligned) |

This is the only supported input. Order forms, multi-tab workbooks, the
lowercase `id,organism,flank_five,...` gene-pool CSV and custom codon-table
spreadsheets are **not** accepted.

Hosts resolved offline: **E. coli, Human (Homo sapiens), Mouse (Mus musculus),
CHO (Cricetulus griseus), S. cerevisiae**. Any other host must be given as a
numeric Kazusa TaxID; non-bundled TaxIDs are fetched from Kazusa/NCBI and
require network access.

## Outputs

For each input file `<stem>.csv`, written into the output directory:

| file | contents |
| --- | --- |
| `<stem>_optimized.xlsx` | `Summary` + per-construct `Results` (and a `Complexity Exceptions` sheet if any) |
| `<stem>_optimized_list.xlsx` | flat list of the optimized full-length sequences |
| `<stem>_optimized.parquet` | the `Results` table, zstd-compressed |

The `Results` table echoes the input columns and appends the resolved Kazusa
host, the optimized full-length sequence (flanks + ORF), the optimized ORF, a
success/failure flag and a failure reason.

## Fixed settings

All optimizer settings are fixed at the notebook defaults and are not exposed on
the command line (edit `DEFAULT_SETTINGS` in the source to change them). Notably:
rare-codon threshold 0.1 with best-codon fallback, global GC 25–64 %, local GC
35–68 % over a 50 bp window, repeat length 10, up to 100 repair rounds, one
variant per sequence, Force Complexity off, and **Parquet export always on**.

## Fidelity

The optimization engine is carried over unchanged from JSDT Optimizer v2.20; for
a fixed random seed the optimized sequences are byte-for-byte identical to the
notebook's output.
