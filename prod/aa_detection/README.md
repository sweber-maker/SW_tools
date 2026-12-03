# AA Detection of DNA Sequence

Translates each DNA sequence in all **three reading frames** and checks whether a given
amino-acid (protein) query appears in any frame. Useful for confirming that a DNA
construct encodes an expected peptide.

- **Notebook:** `AA_detection_of_DNA_sequence.ipynb`
- **Open in Colab:** upload the notebook to [Google Colab](https://colab.research.google.com/), run the single cell.
- **Input:** one `.csv`, `.xlsx`, or `.xls` file with a DNA column and an AA column.
- **Output:** `translated_frame_matches.csv`, `.xlsx`, and `_summary.csv` (download automatically).

## How to run

1. Run the one cell.
2. Choose your file when prompted.
3. The three output files download automatically; a summary prints below the cell.

## Input file format

Template: `template_aa_detection_input.csv` / `.xlsx`.

The tool finds your columns by **name matching** (case-insensitive), so exact headers
are not required — only that the names contain the right keyword:

| Column | Required | Match rule |
|---|---|---|
| DNA | **Yes** | Header must **contain** `dna` (e.g. `DNA`, `DNA_seq`, `insert dna`). |
| AA / protein | **Yes** | Header must **contain** `aa` or `protein` (e.g. `AA`, `AA_query`, `Protein`). |

Any other columns (e.g. `Name`) are preserved in the output. If either column cannot be
found, the run stops with a clear message.

### Cleaning applied

- **DNA:** uppercased; anything outside `A C G T N` is stripped before translation.
- **AA query:** uppercased; when `CLEAN_AA_QUERY = True` (default) anything outside
  `A–Z` and `*` is stripped. Codons containing `N` translate to `X`.

## Output columns added

For every row: `DNA_clean`, `AA_query_clean`, `frame_1_AA`, `frame_2_AA`,
`frame_3_AA`, `AA_found_any_frame`, `AA_found_frame_1/2/3`, and `matched_frames`.

The summary reports the detected columns and match counts per frame.

> **Note:** this tool currently writes a fixed output name (`translated_frame_matches.*`)
> rather than one derived from the input filename. See the repo convention in
> `../../AGENTS.md`; aligning the output name to the source stem is a suggested future tweak.
