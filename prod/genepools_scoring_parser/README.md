# GenePools Scoring Output Parser — v2

Takes a Twist gene-scoring output file and splits it into a clean, multi-tab Excel
workbook: **Summary**, **All Sequences**, **Standard**, **Complex**, **Not Accepted**.
It also applies the standard reclassification rule (some *Complex* genes become
*Standard*).

- **Notebook:** `GenePools_Scoring_Output_Parser_v2.ipynb`
- **Open in Colab:** upload the notebook to [Google Colab](https://colab.research.google.com/), run the single cell.
- **Input:** one `.xlsx`, `.xls`, or `.csv` scoring file.
- **Output:** `<input stem>_parsed.xlsx` (downloads automatically).

## How to run

1. Run the one cell.
2. Choose your scoring file when prompted.
3. The parsed `.xlsx` downloads automatically. Progress and counts print below the cell.

## Input file formats

The parser auto-detects which of two layouts your file uses. A template for the
preferred (optimization-results) layout is in this folder:
`template_genepools_scoring_input.csv` / `.xlsx`.

### 1. Optimization-results layout (preferred)

Recognized by these header names appearing anywhere in the header row:

| Column | Required | Meaning |
|---|---|---|
| `Name` | **Yes** | Construct name (output column A). |
| `Full Optimized Sequence` | **Yes** | The DNA sequence (output column C). |
| `Score` | **Yes** | Classification — must be one of the three values below. |
| `Gene Numeric Score` | **Yes** | Numeric score; drives the Complex→Standard rule. |
| `Scoring Issues` | **Yes** | Free-text issues; `UNI29` here blocks reclassification. |

### 2. Original scoring layout (fallback)

A file with **at least 10 columns** and no recognized headers is read positionally,
using columns **A, C, D, E, J** (1st, 3rd, 4th, 5th, 10th) as Name, Sequence,
Classification, Numeric score, and Issues respectively.

## Accepted values

### `Score` (classification)

Must be exactly one of (surrounding spaces are trimmed):

- `Standard`
- `Complex`
- `Not Accepted`

Any other text (e.g. blank or `NA`) is retained under **All Sequences** and counted as
"Other / Unclassified" in the Summary, not forced into a category. If none of the three
values appear at all, the file is rejected (likely an un-scored input was uploaded).

### Reclassification rule (applied automatically)

A row classified **Complex** is changed to **Standard** when **both**:
- its `Gene Numeric Score` ≤ **0.69**, and
- its `Scoring Issues` does **not** contain `UNI29`.

Complex rows with a missing/invalid numeric score stay Complex (and are reported).

## Output

`<input stem>_parsed.xlsx` with five tabs:

| Tab | Contents |
|---|---|
| **Summary** | Counts per final category. |
| **All Sequences** | Every row, original order, columns Name / Sequence / Classification. |
| **Standard** | Final Standard rows. |
| **Complex** | Final Complex rows. |
| **Not Accepted** | Not-Accepted rows. |
