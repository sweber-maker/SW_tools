# Antibody / Format Converter — 2.08

Converts Twist antibody order workbooks between formats — v4.2 → **v3.1** and
**EC_upload**, plus the other routes listed below. This notebook is a thin **launcher**:
when you press ▶ it downloads a checksum-verified engine package and runs it, so the
notebook itself stays tiny.

- **Notebook:** `Antibodies_format_Converter_2.08.ipynb`
- **Engine (full source, tests, release bundles):** [`../../unified_converter/`](../../unified_converter/README.md)
- **Input:** one or more Twist v4.2 antibody order workbooks (`.xlsx` / `.csv`), plus the
  other input types below.
- **Output:** one ZIP per upload, named `<input stem>_converted_v2.08.zip`; every file
  inside keeps the source filename and version.

## How to run

1. Open in [Google Colab](https://colab.research.google.com/) and press **▶ Start converter** once.
2. Drag in (or choose) one or more `.xlsx` / `.csv` files. Each is processed automatically.
3. Download the ZIP for each file.

## Conversion routes

| Input | Output(s) |
|---|---|
| v4.2 workbook | template-preserving **v3.1** + **EC_upload** |
| Paired Sequence Download CSV / supported legacy XLSX | v4.2, v3.1, EC_upload |
| EC input | v4.2 |
| Row-1, 22-column Sequence intake | **EC_upload only** (input-only format) |
| Existing v3.1 input | normalized v3.1 |

## Important rules (summary)

- **Wells** use 96-well coordinates `A1`–`H12`; numeric positions 1–96 convert in
  column-major order (1=A1, 2=B1, 8=H1, 9=A2, 96=H12), preserving plate identity.
- **Any 3rd/4th construct** anywhere in a v4.2 workbook **rejects** normal template
  conversion for the whole workbook. A separate, audited **DNA-only construct table**
  (`Name | Sequence | Vector Name`) is offered when DNA validation succeeds; protein is
  never reverse-translated and existing Kozak/leader sequences are never duplicated.
- **v4.2 → v3.1** maps occupied add-ons to service cells using exact dropdown options;
  ambiguous/unmapped requests and source notes are preserved in notes columns.

The full, authoritative rules, validation evidence, and version history live with the
engine: **[`unified_converter/README.md`](../../unified_converter/README.md)**.

> This folder intentionally contains only the launcher + this README. The converter's
> code, templates, tests, and release ZIPs are **not duplicated** here — they remain the
> single source of truth under `unified_converter/`.
