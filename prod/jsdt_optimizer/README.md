# JSDT Optimizer — Colab v2.17

Codon-optimizes protein or DNA sequences for a chosen expression host, applies
sequence-complexity repair (GC, repeats, homopolymers, restriction sites), and
returns an Excel workbook per input file.

- **Notebook:** `JSDT_Optimizer_Colab_v2.17_FINAL.ipynb`
- **Open in Colab:** upload the notebook to [Google Colab](https://colab.research.google.com/) (or open it from Drive), then **Run** the two cells top to bottom.
- **Inputs:** 1–10 files per run, each `.csv` or `.xlsx`.
- **Output:** one ZIP named after the input stem(s) + `_optimized`, containing
  `<stem>_optimized.xlsx` (full results) and `<stem>_optimized_list.xlsx` per file.

## How to run

1. Run **Cell 1 — Initialization** (installs dependencies, loads the engine; code hidden).
2. In **Cell 2 — Run Fast Full Optimization**, set the options you want (see below), then run it.
3. The **Choose Files** dialog opens — pick up to 10 CSV/XLSX files. Processing starts automatically and the result ZIP downloads when done.

## Input file formats

The optimizer reads only the columns it recognizes; any extra columns are ignored.
Three header layouts are accepted — pick whichever matches your data. Templates for
each are in this folder.

### 1. Standard sequence table — `template_jsdt_standard.csv` / `.xlsx`

| Column | Required | Meaning |
|---|---|---|
| `Name` | **Yes** | Unique construct name. |
| `Fixed 5' DNA flank` | No | Literal DNA added to the 5′ end, kept **unchanged** (not optimized). |
| `Sequence (AA or DNA)` | **Yes** | The amino-acid or DNA sequence to optimize. |
| `Fixed 3' DNA flank` | No | Literal DNA added to the 3′ end, kept unchanged. |
| `RE Sites to Avoid` | No | Restriction-enzyme names and/or IUPAC motifs to avoid (see below). |
| `Organism of Expression` | **Yes** | Expression host (see accepted values below). |
| `Comments` | No | Free text, carried through to the output. |
| `Preliminary Issues?` | No | Free text, carried through to the output. |

Accepted header aliases (used automatically): `Sequence (AA, DNA, or RNA)` →
`Sequence (AA or DNA)`; `Sites to Avoid   (required)` → `RE Sites to Avoid`.

### 2. Standard + custom codon table — `template_jsdt_custom_codon_table.xlsx`

Same columns as above, but set `Organism of Expression` to `custom` and add a second
worksheet named exactly **`Custom Codon Table (optional)`** with columns:

| `Triplet` | `Amino acid` | `Fraction` |
|---|---|---|
| `GCT` | `A` | `0.27` |

`Triplet` is the 3-letter codon (U is read as T), `Amino acid` is the single-letter
residue, `Fraction` is its within-amino-acid usage. XLSX only (CSV has no second sheet).

### 3. Alternate "new format" — `template_jsdt_new_format.csv` / `.xlsx`

A shorter header set that maps onto the standard columns automatically:

| New-format header | Maps to |
|---|---|
| `id` | `Name` |
| `flank_five` | `Fixed 5' DNA flank` |
| `sequence` | `Sequence (AA or DNA)` |
| `flank_three` | `Fixed 3' DNA flank` |
| `patterns_to_avoid` | `RE Sites to Avoid` |
| `organism` | `Organism of Expression` |

> **More templates coming:** additional JSDT input templates are being prepared in a
> separate effort. Add each new one here as its own file **whenever its headers differ**
> from the three above, and add a matching row to the table in this section.

## Accepted values for each field

### `Organism of Expression`

Enter **any one** of:

- **A numeric Kazusa TaxID** — any organism present in the Kazusa Codon Usage
  Database (<http://www.kazusa.or.jp/codon/>), e.g. `83333`. Hosts not bundled are
  fetched live from Kazusa on first use.
- **An accepted common-name alias** (case-insensitive):

  | Host | Accepted names | Resolves to TaxID |
  |---|---|---|
  | *E. coli* | `ecoli`, `e. coli`, `escherichia coli` | 155864 |
  | Yeast | `s cerevisiae`, `s. cerevisiae`, `saccharomyces cerevisiae` | 4932 |
  | Human | `human`, `h sapiens`, `h. sapiens`, `homo sapiens` | 9606 |
  | Mouse | `mouse`, `m mouse`, `m musculus`, `m. musculus`, `mus musculus` | 10090 |
  | CHO | `cho`, `chinese hamster ovary`, `cricetulus griseus` | 10029 |

- **`custom`** — requires the `Custom Codon Table (optional)` sheet (format #2 above).

Any other text is rejected with a clear error. *E. coli* TaxIDs `562`, `83333`,
`511145`, `155864`, `316407` all resolve offline to the bundled `e_coli_316407` table.

### `RE Sites to Avoid`

Comma-, semicolon-, or newline-separated list of either:
- **Restriction-enzyme names** (looked up against Biopython's `Restriction` set plus a
  bundled common-enzyme list), e.g. `EcoRI, BamHI, NdeI`; or
- **Literal IUPAC DNA motifs** using only `A C G T R Y S W K M B D H V N`.

### `Sequence (AA or DNA)`

Amino-acid letters or DNA bases. Use the **Input sequence type** option below to force
interpretation when a short sequence is ambiguous.

## Run options (Cell 2)

| Option | Default | Accepted values / notes |
|---|---|---|
| `res_only` | `False` | Preserve input DNA codons where possible (DNA input only). |
| `CAI` | `False` | Strongly favor highest-usage codons (former "CAI" mode). |
| `his_tag` | `False` | Repair the literal `CATCATCAT` DNA repeat only. |
| `rare_codon_threshold` | `0.1` | Exclude codons below this within-AA Kazusa frequency. |
| `rare_codon_policy` | `fallback_to_best` | `fallback_to_best` or `strict`. |
| `set_gc_window` | `50` | Local GC window size (bases). |
| `global_gc_min` / `global_gc_max` | `25` / `64` | Whole-sequence GC % bounds. |
| `local_gc_min` / `local_gc_max` | `35` / `68` | Windowed GC % bounds. |
| `repeat_length` | `10` | Minimum repeat length flagged. |
| `complexities` | `""` | Extra IUPAC DNA motifs to avoid (comma/semicolon/newline). |
| `max_repair_rounds` | `100` | Max synonymous-repair iterations. |
| `force_complexity` | `False` | Up to 20 extra optimization starts to satisfy GC/repeat/homopolymer rules. |
| `num_optimizations` | `1` | Independent synonymous optimizations per sequence. |
| `max_hamming_distance_mode` | `False` | Maximize differences between multiple optimizations. |
| `scramble_mode` | `False` | Synonymous scramble mode. |
| `random_seed` | `-1` | `-1` = non-reproducible; any ≥0 integer = reproducible. |
| `input_worksheet` | `""` | Exact XLSX worksheet name; blank = auto-select the matching sheet. |
| `input_sequence_type` | `Auto` | `Auto`, `DNA`, or `AA`. |
| `export_parquet` | `False` | Also write a `.parquet` results file. |
| `cpu_cores` | `4` | `0` = all available cores; otherwise a hard cap (be polite on shared servers). |

## Output

For each input file: `<stem>_optimized.xlsx` and `<stem>_optimized_list.xlsx`,
bundled into `<combined_stem>_optimized.zip`. If any file fails, an
`..._optimized_ERRORS.zip` of diagnostic logs is produced instead of a success bundle.
