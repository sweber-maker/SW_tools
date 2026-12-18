# Version 2.11 — chain-count splits on every output, formulas as values, 4→1 construct order

## 1. One/two-chain split now covers v3.1 and v4.2, not just EC_upload

Through 2.10 a workbook holding both one-chain and two-chain designs produced one EC_upload per
chain count but a single combined v3.1, and no v4.2 at all. From 2.11 every output of a mixed
workbook is split the same way, one file per chain count:

| Input | Mixed one/two-chain outputs |
|---|---|
| v4.2 | `EC_upload_1chain`, `EC_upload_2chain`, `v3.1_1chain`, `v3.1_2chain`, `v4.2_1chain`, `v4.2_2chain` |
| EC | `v4.2_1chain`, `v4.2_2chain` |
| Sequence Download / legacy Sequence | `EC_upload`, `v4.2` and `v3.1`, each per chain count |
| Row-1 Sequence intake | `EC_upload` per chain count (input-only format: still no v3.1/v4.2) |

A workbook whose designs all have the same chain count is unchanged: the outputs keep their plain
`EC_upload` / `v3.1` / `v4.2` names, and a v4.2 input still produces no v4.2 copy.

**The v4.2 split keeps the source format.** It is the uploaded workbook itself with the other
chain count's rows removed and the kept rows compacted from row 4 — every other tab (Instructions,
Contact Information, Antibody Settings, Dropdown Lists, Characterization Add-ons, …), the cell
styles and the template's own `AD` formula scaffold are retained, and the formula is translated to
the row it now sits on. Because the settings and add-on tabs travel with the split, the per-chain
v3.1 files carry the same Order Details and service selections as the combined file did.

## 2. A formula cell counts as its value

openpyxl hands an ordinary formula over as text starting with `=`, but an **array formula** arrives
as an object. The 2.10 parser recognised only the first form, so a leftover array formula in the
antibody-name column read as a filled-in name and failed the whole upload:

```
Conversion failed: Antibody Designs!O783: Construct 1 / VH sequence is missing for antibody
'<openpyxl.worksheet.formula.ArrayFormula object at 0x...>'
```

In 2.11 a formula — text or object, in any column — stands for its calculated value:

- Workbooks are read with the stored (cached) values, so a name or sequence built by a formula
  converts as the value Excel last computed.
- A formula with no stored value is empty, so a stray array-formula scaffold no longer invents a
  design, and no longer reads as a populated third or fourth construct in the extra-construct scan.
- A row that has sequences but whose name resolves to nothing is still refused by name and cell
  reference. Nothing is silently dropped.

## 3. Workbooks with 3+ constructs come back rearranged

A third or fourth construct still rejects the v3.1 and EC_upload routes. In addition to the genes
template (or the codon-optimization input), 2.11 writes `<source>_converted_v2.11_v4.2_grouped.xlsx`:
the uploaded workbook rearranged so that **four-construct designs come first, then three, then two,
then one**. Designs with the same number of constructs keep their source order, each row moves
whole (transfection ratio included), and the file is a normal v4.2 workbook that can be re-uploaded.

The genes template and the codon-optimization input follow the same arrangement: still
construct-major (every construct 1, then every construct 2, …), with the designs inside each
construct in the rearranged 4→3→2→1 order. A workbook whose designs all have the same construct
count is ordered exactly as before.

## Checks

```sh
python -m unittest discover -s unified_converter/chain_split_tests -v
python -m unittest discover -s unified_converter/construct_order_tests -v
python -m unittest discover -s unified_converter/vector_tests -v
python -m unittest discover -s unified_converter/genes_tests -v
python -m unittest discover -s unified_converter/format_tests -v
python -m unittest discover -s unified_converter/first_row_tests -v
python -m unittest discover -s unified_converter/signal_tests -v
python -m unittest discover -s unified_converter/incomplete_tests -v
python -m unittest discover -s unified_converter/intake_tests -v
python -m unittest discover -s unified_converter/launcher_tests -v
python -m unittest discover -s unified_converter/reference_tests -v
```

133 checks pass, including 14 new chain-split checks and 11 new construct-order / formula checks.
Two private customer workbooks were run end to end for this release and are recorded in
`customer_cases.json` by hash and sanitized counts only (`customer_19`, `customer_20`); the raw
files stay outside GitHub. Older private fixtures were unavailable and are not counted as passing.
