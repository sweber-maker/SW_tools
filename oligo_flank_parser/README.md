# Oligo flank parser · 1.04

[**Open in Google Colab**](https://colab.research.google.com/github/sweber-maker/SW_tools/blob/main/oligo_flank_parser/Oligo_Flank_Parser.ipynb)

Finds the shared 5′ and 3′ constant flanks in a set of oligos, trims them off, and fills in a Twist **Multiplexed Gene Fragments (MGF) submission form**.

## Use it
1. Open the Colab link and click **▶ Start oligo flank parser** once.
2. Drop one or more files on the upload area, or click **Choose files**. Parsing starts automatically.
3. Each file downloads as `<name>_parsed_v1.04.zip`.

## Inputs
| Input | How it is read |
|---|---|
| MGF submission form (.xlsx) | `Sequence Input` tab: names in column A, sequences in column B from row 3. |
| Sequence list (.csv, .tsv, .xlsx) | One sequence per row. The longest DNA cell in a row is the sequence, and the first non-DNA cell is its name. Header rows are skipped. |
| FASTA (.fasta, .fa, .fna, .fas) | Header lines become names. Sequences can wrap across lines. |
| Text (.txt) | One sequence per line, optionally `name<tab>sequence`. |

A plain list is placed into the blank form in [`templates/MGF_SubmissionForm_Mar_2026.xlsx`](templates/MGF_SubmissionForm_Mar_2026.xlsx).

## Outputs (in the ZIP)
- `<name>_parsed_v1.04.xlsx`: the MGF form. The upstream flank goes in *Order design and details* D14, the downstream flank in D17, and the trimmed sequences in *Sequence Input* column B, on the same rows as the source. Everything else in the form is left unchanged, and its checks (length, GC, fragment count) recalculate when the file is opened.
- `<name>_parsed_v1.04.csv`: columns `Name, 5' Flank, Sequence, 3' Flank`. Unnamed rows get `seq_001`, `seq_002`, and so on.

## Rules
- 5′ flank = longest prefix shared by every sequence. 3′ flank = longest shared suffix of what remains, so the two flanks never overlap.
- If the form already has flanks in D14/D17, the newly found shared sequence is added inside them, so every full oligo is unchanged.
- Rejected: AA-format forms, non-DNA sequences, fewer than two sequences, and any sequence that would be entirely flank (for example, duplicates).
- Warning (still produces output): a flank shorter than 20 bp (the form's minimum), non-ACGT characters, or more than 300,000 sequences (the form's soft cap; the hard cap is the 696,000-row sheet).

## Large pools
Big forms are handled by streaming the input and regenerating the Sequence Input tab rather than editing its ~700,000 blank rows, so a 400,000-sequence form parses in well under a minute. In Colab the file is read in ~1.5 MB slices and streamed to the kernel (with a progress indicator), and the parsed ZIP is written on the kernel and delivered with Colab's own downloader (saved to `/content`), so large transfers never overload the memory-limited output frame. The stale calculation chain is dropped and the workbook is marked for full recalculation, so counts and lengths recompute the first time Excel opens it.

## Developers
```bash
python oligo_flank_parser.py input1.xlsx list.fasta -o out/
```
```bash
python -m unittest discover -s tests -v
```
- `build_notebook.py <commit>` rebuilds the notebook by embedding `oligo_flank_parser.py` and `upload.html`. It pins the template download to that commit and checks its SHA-256. A test fails if the notebook and the module drift apart.
- Customer example workbooks stay outside GitHub. `tests/private_fixtures.json` lists their hashes and expected results. Set `OFP_PRIVATE_FIXTURES=<folder>` to run them; without it the test is reported as skipped, not passed. Latest results: [`tests/test_results_v1.04.txt`](tests/test_results_v1.04.txt).
- [Changelog](CHANGELOG.md). The original notebook is preserved in [`originals/`](originals/).
