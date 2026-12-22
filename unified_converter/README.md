# Antibodies order format converter — version 2.12

[Open START_HERE in Google Colab](https://colab.research.google.com/github/sweber-maker/SW_tools/blob/main/START_HERE.ipynb)

Click ▶ once, then drag one or multiple XLSX/CSV files into the upload area or click **Choose files**. Each upload gets its own ZIP named `original upload_converted_v2.12.zip`; every generated file inside retains that source name and release version. The 3.5 KB launcher loads a checksum-verified runtime package after ▶, avoiding the huge embedded code line in older notebooks. See [the 2.04 launcher notes](LAUNCHER_V2_04.md). The release retains the 2.05 signal-field corrections described below.

## Normalization and aliquoting notes in 2.12

In the v3.1 output, **Normalization** and **Aliquoting** are recorded as free text: the request is
written to the Order Details notes column (`C9` / `C11`) and the dropdown cell (`B9` / `B11`) is
left blank, even when the request matches a template option word for word. A note on the same
source row is appended after the request. Every other Order Details row keeps its dropdown
mapping. See [release details](RELEASE_V2_12.md).

## Chain-count splits, formulas and construct order in 2.11

A workbook holding both one-chain and two-chain designs now splits **every** output, not just
EC_upload: `v3.1_1chain` / `v3.1_2chain` and `v4.2_1chain` / `v4.2_2chain` are produced alongside
the EC files, and a mixed v4.2 upload comes back as v4.2 as well. The v4.2 split is the uploaded
workbook with the other chain count's rows removed, keeping its tabs, styles and settings. Uniform
inputs are unchanged.

A formula cell is read as its calculated value, so an array formula left in the sheet no longer
fails an upload or looks like an extra construct. A workbook with 3+ constructs additionally comes
back as `..._v4.2_grouped.xlsx`, rearranged with four-construct designs first, then three, two and
one; the genes and codon-optimization outputs follow the same order. See [release details](RELEASE_V2_11.md).

## Vector names and Kozak / leader values in 2.10

The `Empty Vector - ` menu label is removed from vector names on every route. Custom vector names,
Kozak settings and Leader settings are no longer snapped to the nearest dropdown option: a template
option is used only when it is the same value apart from punctuation and case, and anything else is
written exactly as entered and flagged for review in the report. See [release details](RELEASE_V2_10.md).

## Genes template and codon-optimization input in 2.09

A v4.2 workbook with **more than two constructs** converts to the Twist **genes template** only — a single sheet `NAME | SEQUENCE | VECTOR`, construct-major (all construct 1, then all construct 2, …). v3.1 and EC_upload stay rejected. SEQUENCE is the insert as supplied unless both Kozak and Leader settings are `Twist Sequence`, in which case Kozak + Leader DNA are concatenated ahead of it. VECTOR strips a leading `Empty Vector - ` label and otherwise keeps catalog vectors as-is. Amino-acid inserts are written to the **codon-optimization input** CSV instead of the genes template (protein is never reverse translated), and that codon-optimization input is also added as an extra file alongside the normal conversion for any input format whenever amino-acid constructs are present. See [release details](RELEASE_V2_09.md).

## Wells, add-ons and validation in 2.08

Output wells use A1–H12 (numeric 1=A1, 2=B1, 8=H1, 9=A2, 96=H12). Selected v4.2 add-ons map to v3.1 service fields using exact template dropdown options; uncertain requests, scope qualifiers and unsupported metadata remain in notes. Missing VH sequences fail with the specific cell shown in Colab. See [release details](RELEASE_V2_08.md).

All 56 automated checks pass. The three available private cases verify both 93-record OX40 workbooks and the expected missing-VH failure for HER2. Older private fixtures were unavailable and were not rerun for 2.08. See [validation](releases/unified_v2.08_validation.json) and [available-case results](format_tests/real_cases_v2_08_results.json).

## Input-only Sequence intake in 2.06

The row-1, 22-column Sequence table (such as `incyte_test.xlsx`) is now an **input-only EC_upload route**. Detection uses headers, not filenames. It does not generate v3.1/v4.2 outputs or expose an output in the source layout. The 100-antibody fixture retains all 200 primary sequences and signal DNA. See [format rules and test evidence](INPUT_ONLY_V2_06.md).

At release 2.06, all 17 new-format tests, 18 signal tests, 10 launcher checks and 15 private customer cases passed. [Release validation](releases/unified_v2.06_validation.json) records the tested notebook hash; [customer outcomes](Twist_Unified_Intake_Converter_v2.06_customer_test_results.json) contain no raw customer data.

## Leader DNA fix in 2.05

Instruction strings are no longer accepted as EC leader/Kozak DNA. The converter uses a unique source-defined Twist DNA choice when explicitly selected, or an exact known DNA prefix; unresolved instructions become blank with review messages. Literal custom DNA is never fuzzy-corrected to another sequence. Both primary DNA/AA inserts remain unchanged. The SK example now has 64/64 corrected VH leaders and 64/64 preserved VL leaders. See [the 2.05 fix and evidence](LEADER_DNA_V2_05.md).

All 18 signal tests, 10 launcher checks and 14 real-file cases pass, including all 12 EC template variants and the Summit final reference. See [release validation](releases/unified_v2.05_validation.json) and [customer results](Twist_Unified_Intake_Converter_v2.05_customer_test_results.json).

## Real-file regression set

[The customer case list](customer_cases.json) contains 18 fixtures, including the OX40 input/output pair and incomplete HER2 case. The first 15 passed their expected checks at release 2.06; the three available additions were checked for 2.08. The initial 12 files retain 1,330 normal design rows, including the duplicate IL2 upload. The Summit file has nine three-construct and three two-construct rows: both normal formats are rejected and a separate 33-construct DNA list is verified, with every supplied Kozak/leader prefix already present. See the [customer results](Twist_Unified_Intake_Converter_v2.03_customer_test_results.json) and [release report](Twist_Unified_Intake_Converter_v2.03_test_report.md).

The SK case adds 64 paired designs with amino-acid inserts and a source-defined 51-base Twist leader.

The tool also maps no-physical-shipment and Yes/No sterile-filtration choices correctly, respects Micronic tube volume, repairs existing v3.1 inputs through template normalization, and splits mixed one/two-chain EC inputs by chain count. Existing v3.1 sources receive a normalized v3.1 output only.

```sh
python unified_converter/run_customer_tests.py --fixtures-dir /path/to/private/workbooks --output-dir /path/to/private/outputs
```

The raw customer files remain private external fixtures; only filenames, hashes and sanitized outcomes are stored in GitHub. Missing fixtures fail rather than being silently counted as passing.

## Normal outputs

- v4.2 input → template-preserving **v3.1** and **EC_upload**.
- Paired Sequence Download CSV / supported legacy XLSX → v4.2, v3.1 and EC_upload.
- EC input → v4.2.
- Row-1 22-column Sequence intake → EC_upload only (input-only format).
- Existing v3.1 input → normalized v3.1 (including existing service selections/notes).

EC_upload means the EC workbook format. The tool selects the applicable one of the 12 EC template variants; it does not create 12 alternative orders for each input. All 12 variants are tested.

The v3.1 fixes from 2.01 remain: six template tabs, instruction rows, styles and formulas; source-only Order Details; contacts; source isotypes and plate/well values; custom sequences retained. Dropdown controls are removed. Review scientific choices and warnings before ordering.

## Any third or fourth construct: reject normal conversion

The scanner checks **every v4.2 row**, including rows lacking an antibody name or first sequence. Populated third/fourth construct fields reject both v3.1 and EC_upload for the **entire workbook**. Low-level standard conversion entry points also enforce the rule. Third/fourth construct placeholders alone do not count as populated constructs. A declared three/four-part transfection ratio also prevents normal conversion. A two-part ratio does not imply extra constructs and is reported as unrepresented in v3.1.

The bundled template's known blank AD formula is ignored when its source vector is blank. Cached formula DNA counts as occupied; an unknown unresolved formula is not assumed empty.

## Separate DNA-only fallback (superseded in 2.09)

> Since 2.09 a >2-construct workbook converts to the genes template (`NAME | SEQUENCE | VECTOR`) described above, not the Name/Sequence/Vector DNA-only table below. The rejection policy, amino-acid handling and "never export a partially failed set" rule are unchanged; the section below documents the 2.02–2.08 fallback for history.

For a rejected v4.2 workbook, the ZIP contains a separate `*_DNA_constructs.xlsx` when DNA validation succeeds. It has exactly three columns:

**Name | Sequence | Vector Name**

It includes every populated construct block from every row, including one/two-construct rows in a mixed workbook. An audit JSON records source rows, construct indices, assembly actions, warnings and errors. Both normal outputs remain marked **REJECTED**; the fallback is never presented as a successful v3.1/EC_upload conversion.

DNA assembly checks:

- Use literal A/C/G/T DNA; normalize whitespace and case. Never reverse translate protein or resolve ambiguous bases by guessing.
- If the full Kozak + leader prefix is already present, retain the insert unchanged (including a preceding cloning overhang).
- If the insert already starts with the leader, add only the missing Kozak. If it starts with the Kozak, add only the missing leader.
- If neither prefix is present, concatenate Kozak + leader + insert. Do not trim short coincidental base overlaps.
- Do not duplicate a Kozak already included in the separately supplied leader field.
- Block uncertain partial/internal/reversed matches for manual DNA review instead of editing a coding sequence by guesswork. An internal Kozak motif alone is not treated as a verified 5-prime signal.
- Missing separate Kozak/leader data is reported as unverifiable; supplied DNA is retained without inventing missing components. Missing vector names remain blank with a warning; absent construct names are derived and reported. Duplicate names are retained and flagged, not silently deduplicated.

If any construct cannot be validated/assembled, **no partial DNA table is exported**. The downloadable ZIP contains the failure report/audit instead. A transfection ratio declaring a different number of constructs also blocks the fallback. Alphabet validation does not establish reading frame, signal-peptide function or biological suitability; a protein composed only of A/C/G/T letters cannot be distinguished from DNA by alphabet alone.

The UI explicitly labels normal-conversion rejection and failed DNA checks. One failed upload does not stop the other files in a batch.

## Reproduce validation

```sh
python -m pip install -r unified_converter/requirements.txt
python unified_converter/run_v2_03_tests.py
```

The complete run retains three previously documented CSV/EC failures as ordinary failures, so it exits nonzero. They concern incomplete CSV records being skipped, mixed CAC/CAT His-tag length counting, and underscore-separated tube filename hints. Incomplete CSV records can affect downstream outputs; review input completeness before ordering. They are outside the new extra-construct/fallback changes.

The synthetic suite has **113 tests: 110 passed and 3 known failures**. See [2.03 test report](Twist_Unified_Intake_Converter_v2.03_test_report.md), [machine-readable results](Twist_Unified_Intake_Converter_v2.03_test_results.json), [full log](Twist_Unified_Intake_Converter_v2.03_test_log.txt).

```sh
python unified_converter/check_example.py 'input.xlsx' 'expected.xlsx' --notebook unified_converter/Twist_Unified_Intake_Converter_v2.03.ipynb
```

The comparison records observations; its exit status alone does not establish zero differences. User source/example workbooks stay outside the repository.

Optional browser check (Playwright + Chromium): `python unified_converter/tests_v2_03/check_upload_browser.py`. Local picker, drag/drop, per-file error handling and ZIP download checks mock the Colab kernel bridge; live Colab and native Microsoft Excel visual rendering still need a user-browser check.

## Launcher validation

All 17 input-format tests, 18 signal tests, 10 launcher checks and 15 private real-file cases pass against 2.06. See [validation details](LEADER_DNA_V2_05.md). The historical 2.03 report records the earlier baseline and three remaining CSV/EC limitations; current signal fixes have separate 2.05 coverage.

## Source and history

Build the current launcher with `python unified_converter/build_launcher_v2_06.py`. The new input is implemented in `intake_v2_06.py`, `routing_v2_06.py` and `runtime_v2_06.py`; its intermediate normalization is not an exported format. The 2.05 signal/EC fixes are inherited; 2.06 adds the input-only adapter and route while retaining the existing extra-construct rules. The self-contained 2.03 archive can still be rebuilt with `python unified_converter/build_v2_03.py`. Sources: `constructs_v2_02.py`, `routing_v2_03.py`, `runtime_v2_03.py`, `v3_engine_v2_03.py`, `ui_v2_03/`. Increment the version for future releases.

The original v2.0 upload and baseline, v2.01 repair, v2.02 fallback release, and earlier standalone releases remain available. Run `run_tests.py` for the original baseline or `run_v2_01_tests.py` for 2.01. Published notebooks are retained unchanged.

## Summit final CSV reference

The [separate private-reference check](SUMMIT_REFERENCE.md) confirms that all 33 Summit fallback inserts match the supplied final-sequence CSV exactly, including names and vector/insertion-site metadata. It compares Insert sequence, not the full vector Construct sequence. This is reference validation, not a change to supported conversion routes.
