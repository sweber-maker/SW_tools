"""Multibase / SSVL submission form validator.

Takes one "multibase" workbook (one variant per row: group, DNA start/end index,
upstream, downstream, WT DNA, variant DNA) and one Twist SSVL library submission
form, and checks the pair against the rules agreed with the customer team.

Multibase rules
  M1  Upstream (5') and downstream (3') sequences are at least 10 bp.
  M2  WT DNA is 1-18 bp.
  M3  Variant DNA is 1-18 bp.
  M4  upstream + WT + downstream occurs in FINAL SEQUENCE TO BE DELIVERED
      ('Amino Acid Variants' tab of the SSVL form).
  M5  WT DNA occurs in WILDTYPE ORF SEQUENCE - DNA.
  M6  No more than 121 rows share a start coordinate, and no more than 121 share
      an end coordinate.
  M7  A start coordinate has exactly one associated end coordinate.
  M8  The WT sequence sits at least 35 bp away from every barcode (run of Ns) in
      the final sequence to be delivered.

SSVL rules
  S1  The number of ticked "Include site?" boxes equals the number of unique
      (start, end) coordinate pairs in the multibase form, and every ticked
      column has at least one variant populated in the A -> DELETION rows.
  S2  When unique barcodes are requested, the Barcodes tab holds one row per
      ticked box, and its 5'/3' barcode flanking sequences match the sequence
      actually flanking each barcode in the final sequence to be delivered.

Output: ``<multibase stem>_validated_v<VERSION>.xlsx`` with a Summary tab and a
Multibase tab holding every input row with the offending cells highlighted.
"""
import base64
import csv
import gc
import html
import io
import re
import shutil
import tempfile
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

VERSION = "1.05"
SUFFIX = "_validated_v" + VERSION
BATCH_SUMMARY_NAME = "batch_summary_v" + VERSION + ".csv"

MIN_FLANK_BP = 10
MAX_WT_BP = 18
MAX_VARIANT_BP = 18
MAX_ROWS_PER_COORDINATE = 121
MIN_BARCODE_DISTANCE_BP = 35

EXCEL_EXTENSIONS = {".xlsx", ".xlsm"}
AA_SHEET = "Amino Acid Variants"
BARCODE_SHEET = "Barcodes"

# 'Amino Acid Variants' layout (Twist Library Submission Form v3.0).
ORF_CELL = "C14"
FIVE_FLANK_CELL = "C17"
THREE_FLANK_CELL = "C19"
FINAL_SEQUENCE_CELL = "C22"
BARCODES_REQUESTED_CELL = "C35"
POSITION_ROW = 10          # ORF-AA Position
CHECKBOX_ROW = 11          # Include site?
CODON_ROW = 13             # ORF- Codon (drives the checkbox formula)
VARIANT_FIRST_ROW = 14     # 'A'
VARIANT_LAST_ROW = 35      # 'DELETION'
FIRST_SITE_COL = 6         # column F

# 'Barcodes' layout.
BARCODE_HEADER_ROW = 3
BARCODE_POSITION_COL = 2   # column B
BARCODE_SEQUENCE_COL = 4   # column D
BARCODE_FIVE_FLANK_CELL = "G3"
BARCODE_THREE_FLANK_CELL = "G5"

MULTIBASE_COLUMNS = (
    ("group", ("group position name", "group")),
    ("name", ("position name",)),
    ("start", ("dna start index", "start index", "start")),
    ("end", ("dna end index", "end index", "end")),
    ("upstream", ("upstream sequence", "upstream")),
    ("downstream", ("downstream sequence", "downstream")),
    ("wt", ("wt dna", "wild type dna", "wildtype dna")),
    ("variant", ("variant dna", "variant")),
)
REQUIRED_MULTIBASE_FIELDS = ("start", "end", "upstream", "downstream", "wt", "variant")

RULE_TEXT = {
    "M1": f"Upstream and downstream sequences are at least {MIN_FLANK_BP} bp",
    "M2": f"WT DNA is 1-{MAX_WT_BP} bp",
    "M3": f"Variant DNA is 1-{MAX_VARIANT_BP} bp",
    "M4": "upstream + WT + downstream is found in the final sequence to be delivered",
    "M5": "WT DNA is found in the wildtype ORF sequence",
    "M6": f"No more than {MAX_ROWS_PER_COORDINATE} rows share a start or an end coordinate",
    "M7": "Each start coordinate has exactly one end coordinate",
    "M8": f"WT sequence is at least {MIN_BARCODE_DISTANCE_BP} bp from every barcode "
          "in the final sequence to be delivered",
    "S1": "Ticked 'Include site?' boxes match the unique start/end coordinate pairs, "
          "and every ticked site has at least one variant in rows A - DELETION",
    "S2": "Barcode rows match the ticked boxes and the barcode flanking sequences "
          "match the final sequence to be delivered",
}
MULTIBASE_RULES = ("M1", "M2", "M3", "M4", "M5", "M6", "M7", "M8")
SSVL_RULES = ("S1", "S2")

# Which multibase field each rule highlights.
RULE_FIELDS = {
    "M1": ("upstream", "downstream"),
    "M2": ("wt",),
    "M3": ("variant",),
    "M4": ("upstream", "wt", "downstream"),
    "M5": ("wt",),
    "M6": ("start", "end"),
    "M7": ("start", "end"),
    "M8": ("wt",),
}

IUPAC_DNA = set("ACGTRYSWKMBDHVN")


class ValidationError(ValueError):
    """The uploaded workbooks cannot be read as a multibase / SSVL pair."""


# --------------------------------------------------------------------------- helpers

def clean_sequence(value):
    """Upper-case a sequence cell and drop whitespace and common separators."""
    if value is None:
        return ""
    return re.sub(r"[\s\-_.]", "", str(value)).upper()


def column_letter(index):
    letters = ""
    while index > 0:
        index, remainder = divmod(index - 1, 26)
        letters = chr(65 + remainder) + letters
    return letters


def _text(value):
    return "" if value is None else str(value).strip()


def _is_formula(value):
    return isinstance(value, str) and value.startswith("=")


def _as_int(value):
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value) if float(value).is_integer() else None
    text = str(value).strip()
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    return None


def _load(data, data_only):
    import openpyxl
    try:
        return openpyxl.load_workbook(io.BytesIO(data), data_only=data_only)
    except Exception as exc:  # a corrupt or non-Excel upload
        raise ValidationError(f"This file could not be opened as an Excel workbook ({exc}).")


# --------------------------------------------------------------------- file routing

def classify(name, data):
    """Return 'ssvl' or 'multibase' for an uploaded workbook."""
    suffix = Path(name).suffix.lower()
    if suffix not in EXCEL_EXTENSIONS:
        raise ValidationError(
            f"{name}: unsupported file type. Upload the multibase form and the SSVL "
            "form as .xlsx workbooks.")
    # Read the sheet names out of the package directly: the SSVL form carries a
    # Barcodes tab with hundreds of thousands of rows, and parsing it twice is slow.
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as package:
            book = package.read("xl/workbook.xml").decode("utf-8", "replace")
    except Exception as exc:
        raise ValidationError(f"{name}: this file could not be opened as an Excel workbook ({exc}).")
    names = [html.unescape(match) for match in re.findall(r'<sheet[^>]*\bname="([^"]*)"', book)]
    if AA_SHEET in names:
        return "ssvl"
    if "Summary" in names and (CONSOLIDATED_SHEET in names or "Multibase" in names):
        return "report"   # a report this tool wrote, not an input form
    return "multibase"


def _header_map(values):
    """Map multibase field names onto 1-based column indexes for one header row."""
    found = {}
    for index, value in enumerate(values, start=1):
        label = _text(value).lower()
        if not label:
            continue
        for field, keys in MULTIBASE_COLUMNS:
            if field in found:
                continue
            if any(key in label for key in keys):
                found[field] = index
                break
    return found


def _find_header_row(sheet, limit=20):
    for row_index, row in enumerate(sheet.iter_rows(max_row=limit, values_only=True), start=1):
        found = _header_map(row)
        if all(field in found for field in REQUIRED_MULTIBASE_FIELDS):
            return row_index, found
    return None


# ------------------------------------------------------------------- multibase read

def read_multibase(name, data):
    """Return {'name', 'sheet', 'header_row', 'columns', 'rows'} for a multibase form."""
    workbook = _load(data, data_only=True)
    try:
        header = None
        for sheet in workbook.worksheets:
            header = _find_header_row(sheet)
            if header is not None:
                break
        if header is None:
            raise ValidationError(
                f"{name}: no multibase header row (upstream / downstream / WT DNA / "
                "variant DNA) was found.")
        header_row, columns = header
        rows = []
        order = [field for field, _ in MULTIBASE_COLUMNS if field in columns]
        seen_data = False
        for row_index, values in enumerate(
                sheet.iter_rows(min_row=header_row + 1, values_only=True), start=header_row + 1):
            record = {field: values[columns[field] - 1] if columns[field] - 1 < len(values) else None
                      for field in order}
            start = _as_int(record.get("start"))
            end = _as_int(record.get("end"))
            sequences = [clean_sequence(record.get(f))
                         for f in ("upstream", "downstream", "wt", "variant")]
            if start is None and end is None and not any(sequences):
                continue  # blank row
            looks_like_data = (start is not None or end is not None
                               or any(seq and set(seq) <= IUPAC_DNA for seq in sequences))
            if not seen_data and not looks_like_data:
                continue  # the instruction row Twist puts under the header
            seen_data = True
            rows.append({
                "excel_row": row_index,
                "group": _text(record.get("group")),
                "name": _text(record.get("name")),
                "start": start,
                "end": end,
                "start_raw": record.get("start"),
                "end_raw": record.get("end"),
                "upstream": clean_sequence(record.get("upstream")),
                "downstream": clean_sequence(record.get("downstream")),
                "wt": clean_sequence(record.get("wt")),
                "variant": clean_sequence(record.get("variant")),
            })
        if not rows:
            raise ValidationError(f"{name}: the multibase form has no variant rows.")
        return {"name": name, "sheet": sheet.title, "header_row": header_row,
                "columns": columns, "order": order, "rows": rows}
    finally:
        workbook.close()


# ------------------------------------------------------------------------ SSVL read

def _checked_sites(values_sheet, formula_sheet):
    """Return one record per site column: letter, ORF-AA position label, ticked or not."""
    sites = []
    for column in range(FIRST_SITE_COL, values_sheet.max_column + 1):
        letter = column_letter(column)
        position = _text(values_sheet[f"{letter}{POSITION_ROW}"].value)
        checked = bool(_text(values_sheet[f"{letter}{CHECKBOX_ROW}"].value))
        if not position and not checked:
            continue
        sites.append({"column": column, "letter": letter, "position": position, "checked": checked})
    if any(site["checked"] for site in sites) or not sites:
        return sites
    # No cached tick anywhere: the form was filled in but never recalculated by Excel,
    # so fall back to the formulas. Row 11 ticks a site whenever its codon row is live.
    for site in sites:
        letter = site["letter"]
        if not _is_formula(formula_sheet[f"{letter}{CHECKBOX_ROW}"].value):
            continue
        codon = formula_sheet[f"{letter}{CODON_ROW}"].value
        site["checked"] = bool(_text(codon)) or (_is_formula(codon) and bool(site["position"]))
    return sites


def _site_has_variant(values_sheet, formula_sheet, letter, use_formulas):
    for row in range(VARIANT_FIRST_ROW, VARIANT_LAST_ROW + 1):
        if _text(values_sheet[f"{letter}{row}"].value):
            return True
    if not use_formulas:
        return False
    for row in range(VARIANT_FIRST_ROW, VARIANT_LAST_ROW + 1):
        value = formula_sheet[f"{letter}{row}"].value
        if value is not None and not _is_formula(value) and _text(value):
            return True
    return False


class _LazyFormulas:
    """The same sheet read with formulas instead of cached values.

    The SSVL form carries a Barcodes tab with hundreds of thousands of styled rows,
    so the workbook is only parsed a second time when the cached values are missing
    (a form that was filled in but never recalculated by Excel).
    """

    def __init__(self, data, sheet_name):
        self._data, self._sheet_name = data, sheet_name
        self._workbook = self._sheet = None

    def __getitem__(self, reference):
        if self._sheet is None:
            self._workbook = _load(self._data, data_only=False)
            self._sheet = self._workbook[self._sheet_name]
        return self._sheet[reference]

    @property
    def max_column(self):
        return 0

    def close(self):
        if self._workbook is not None:
            self._workbook.close()


def read_ssvl(name, data):
    values = _load(data, data_only=True)
    formulas = _LazyFormulas(data, AA_SHEET)
    try:
        if AA_SHEET not in values.sheetnames:
            raise ValidationError(f"{name}: the SSVL form has no '{AA_SHEET}' tab.")
        sheet, formula_sheet = values[AA_SHEET], formulas
        orf = clean_sequence(sheet[ORF_CELL].value)
        final = clean_sequence(sheet[FINAL_SEQUENCE_CELL].value)
        if _is_formula(sheet[ORF_CELL].value) or _is_formula(sheet[FINAL_SEQUENCE_CELL].value):
            orf, final = "", ""
        if not final:
            raise ValidationError(
                f"{name}: '{AA_SHEET}'!{FINAL_SEQUENCE_CELL} (FINAL SEQUENCE TO BE DELIVERED) "
                "is empty. Fill it in and save the form from Excel before validating.")
        if not orf:
            raise ValidationError(
                f"{name}: '{AA_SHEET}'!{ORF_CELL} (WILDTYPE ORF SEQUENCE - DNA) is empty.")
        sites = _checked_sites(sheet, formula_sheet)
        cached = any(_text(sheet[f"{site['letter']}{row}"].value)
                     for site in sites for row in (VARIANT_FIRST_ROW, VARIANT_FIRST_ROW + 1))
        for site in sites:
            site["has_variant"] = _site_has_variant(sheet, formula_sheet, site["letter"], not cached)
        barcoded = _text(sheet[BARCODES_REQUESTED_CELL].value).lower().startswith("y")
        barcode_rows, five_flank, three_flank = [], "", ""
        if BARCODE_SHEET in values.sheetnames:
            barcode_sheet = values[BARCODE_SHEET]
            five_flank = clean_sequence(barcode_sheet[BARCODE_FIVE_FLANK_CELL].value)
            three_flank = clean_sequence(barcode_sheet[BARCODE_THREE_FLANK_CELL].value)
            blanks = 0
            for row_index, row in enumerate(
                    barcode_sheet.iter_rows(min_row=BARCODE_HEADER_ROW + 1,
                                            max_col=BARCODE_SEQUENCE_COL, values_only=True),
                    start=BARCODE_HEADER_ROW + 1):
                position = row[BARCODE_POSITION_COL - 1] if len(row) >= BARCODE_POSITION_COL else None
                sequence = row[BARCODE_SEQUENCE_COL - 1] if len(row) >= BARCODE_SEQUENCE_COL else None
                if not _text(position) and not _text(sequence):
                    blanks += 1
                    # The tab is styled far past its data; stop after a long blank run.
                    if blanks > 500 and barcode_rows:
                        break
                    continue
                blanks = 0
                barcode_rows.append({"excel_row": row_index, "position": _text(position),
                                     "barcode": clean_sequence(sequence)})
        return {"name": name, "orf": orf, "final": final, "sites": sites,
                "barcoded": barcoded, "barcode_rows": barcode_rows,
                "barcode_five_flank": five_flank, "barcode_three_flank": three_flank,
                "five_flank": clean_sequence(sheet[FIVE_FLANK_CELL].value),
                "three_flank": clean_sequence(sheet[THREE_FLANK_CELL].value)}
    finally:
        values.close()
        formulas.close()


# ------------------------------------------------------------------------ the rules

def barcode_spans(final):
    """Start/end offsets of every run of Ns (a barcode) in the final sequence."""
    return [(match.start(), match.end()) for match in re.finditer("N+", final)]


def _distance_to_barcodes(start, end, spans):
    """Smallest gap in bp between [start, end) and any barcode; 0 when they overlap."""
    best = None
    for span_start, span_end in spans:
        if end <= span_start:
            gap = span_start - end
        elif start >= span_end:
            gap = start - span_end
        else:
            gap = 0
        best = gap if best is None else min(best, gap)
    return best


def validate(multibase, ssvl):
    """Run every rule. Returns a report dict used to build the workbook."""
    rows = multibase["rows"]
    final, orf = ssvl["final"], ssvl["orf"]
    spans = barcode_spans(final)
    violations = {rule: [] for rule in MULTIBASE_RULES + SSVL_RULES}
    row_flags = [defaultdict(set) for _ in rows]   # per row: field -> {rule codes}
    row_rules = [set() for _ in rows]

    def flag(index, rule):
        row_rules[index].add(rule)
        for field in RULE_FIELDS[rule]:
            row_flags[index][field].add(rule)

    # M6 / M7 work on the whole table first.
    start_counts = Counter(row["start"] for row in rows if row["start"] is not None)
    end_counts = Counter(row["end"] for row in rows if row["end"] is not None)
    start_to_ends = defaultdict(set)
    for row in rows:
        if row["start"] is not None and row["end"] is not None:
            start_to_ends[row["start"]].add(row["end"])
    crowded_starts = {s for s, n in start_counts.items() if n > MAX_ROWS_PER_COORDINATE}
    crowded_ends = {e for e, n in end_counts.items() if n > MAX_ROWS_PER_COORDINATE}
    split_starts = {s for s, ends in start_to_ends.items() if len(ends) > 1}
    pairs = {(row["start"], row["end"]) for row in rows
             if row["start"] is not None and row["end"] is not None}

    concat_cache = {}
    for index, row in enumerate(rows):
        upstream, downstream = row["upstream"], row["downstream"]
        wt, variant = row["wt"], row["variant"]

        if len(upstream) < MIN_FLANK_BP or len(downstream) < MIN_FLANK_BP:
            flag(index, "M1")
            violations["M1"].append(
                (row["excel_row"], f"upstream {len(upstream)} bp, downstream {len(downstream)} bp"))
        if not 1 <= len(wt) <= MAX_WT_BP:
            flag(index, "M2")
            violations["M2"].append((row["excel_row"], f"WT DNA is {len(wt)} bp"))
        if not 1 <= len(variant) <= MAX_VARIANT_BP:
            flag(index, "M3")
            violations["M3"].append((row["excel_row"], f"variant DNA is {len(variant)} bp"))

        concat = upstream + wt + downstream
        if concat not in concat_cache:
            offsets = []
            if concat:
                position = final.find(concat)
                while position != -1:
                    offsets.append(position)
                    position = final.find(concat, position + 1)
            concat_cache[concat] = offsets
        offsets = concat_cache[concat]
        if not concat or not offsets:
            flag(index, "M4")
            violations["M4"].append(
                (row["excel_row"], "upstream + WT + downstream is not in the final sequence"))

        if not wt or wt not in orf:
            flag(index, "M5")
            violations["M5"].append((row["excel_row"], "WT DNA is not in the wildtype ORF sequence"))

        if row["start"] in crowded_starts or row["end"] in crowded_ends:
            flag(index, "M6")
            detail = []
            if row["start"] in crowded_starts:
                detail.append(f"start {row['start']} used by {start_counts[row['start']]} rows")
            if row["end"] in crowded_ends:
                detail.append(f"end {row['end']} used by {end_counts[row['end']]} rows")
            violations["M6"].append((row["excel_row"], "; ".join(detail)))
        if row["start"] in split_starts:
            flag(index, "M7")
            ends = ", ".join(str(e) for e in sorted(start_to_ends[row["start"]]))
            violations["M7"].append((row["excel_row"], f"start {row['start']} has end coordinates {ends}"))

        if spans and offsets:
            distance = min(_distance_to_barcodes(offset + len(upstream),
                                                 offset + len(upstream) + len(wt), spans)
                           for offset in offsets)
            if distance < MIN_BARCODE_DISTANCE_BP:
                flag(index, "M8")
                violations["M8"].append(
                    (row["excel_row"], f"WT sequence is {distance} bp from a barcode"))

    # ------------------------------------------------------------------ SSVL rules
    checked = [site for site in ssvl["sites"] if site["checked"]]
    s1 = []
    if len(checked) != len(pairs):
        s1.append(
            f"'{AA_SHEET}' row {CHECKBOX_ROW}: {len(checked)} ticked 'Include site?' boxes, "
            f"but the multibase form has {len(pairs)} unique start/end coordinate pairs.")
    empty = [site for site in checked if not site["has_variant"]]
    for site in empty[:50]:
        s1.append(
            f"'{AA_SHEET}'!{site['letter']}{CHECKBOX_ROW}: site "
            f"{site['position'] or site['letter']} is ticked but rows "
            f"{VARIANT_FIRST_ROW}-{VARIANT_LAST_ROW} (A - DELETION) hold no variant.")
    if len(empty) > 50:
        s1.append(f"... and {len(empty) - 50} more ticked sites with no variant.")
    violations["S1"] = s1

    s2 = []
    if ssvl["barcoded"]:
        count = len(ssvl["barcode_rows"])
        if count != len(checked):
            s2.append(
                f"'{BARCODE_SHEET}' rows {BARCODE_HEADER_ROW + 1}-"
                f"{BARCODE_HEADER_ROW + max(count, 1)}: {count} barcode rows, but "
                f"{len(checked)} ticked boxes on '{AA_SHEET}' row {CHECKBOX_ROW}.")
        five, three = ssvl["barcode_five_flank"], ssvl["barcode_three_flank"]
        if not spans:
            s2.append(
                f"'{AA_SHEET}'!{FINAL_SEQUENCE_CELL}: unique barcodes are requested, but the "
                "final sequence to be delivered holds no barcode (no run of Ns).")
        if not five:
            s2.append(f"'{BARCODE_SHEET}'!{BARCODE_FIVE_FLANK_CELL}: "
                      "the 5' barcode flanking sequence is empty.")
        if not three:
            s2.append(f"'{BARCODE_SHEET}'!{BARCODE_THREE_FLANK_CELL}: "
                      "the 3' barcode flanking sequence is empty.")
        for span_start, span_end in spans:
            if five:
                actual = final[max(0, span_start - len(five)):span_start]
                if actual != five:
                    s2.append(
                        f"'{BARCODE_SHEET}'!{BARCODE_FIVE_FLANK_CELL}: the 5' flank does not match "
                        f"the final sequence before the barcode at bp {span_start + 1} "
                        f"(form '{five}', sequence '{actual}').")
            if three:
                actual = final[span_end:span_end + len(three)]
                if actual != three:
                    s2.append(
                        f"'{BARCODE_SHEET}'!{BARCODE_THREE_FLANK_CELL}: the 3' flank does not match "
                        f"the final sequence after the barcode at bp {span_end} "
                        f"(form '{three}', sequence '{actual}').")
    violations["S2"] = s2
    return {
        "multibase": multibase, "ssvl": ssvl, "violations": violations,
        "row_flags": row_flags, "row_rules": row_rules,
        "stats": {
            "rows": len(rows), "pairs": len(pairs), "checked": len(checked),
            "sites": len(ssvl["sites"]), "barcodes": len(spans),
            "barcode_rows": len(ssvl["barcode_rows"]), "barcoded": ssvl["barcoded"],
            "final_bp": len(final), "orf_bp": len(orf),
            "flagged_rows": sum(1 for rules in row_rules if rules),
        },
    }


# ------------------------------------------------------------------- report writing

def _fills():
    from openpyxl.styles import Font, PatternFill
    return {
        "bad": PatternFill("solid", fgColor="FFC7CE"),
        "good": PatternFill("solid", fgColor="C6EFCE"),
        "head": PatternFill("solid", fgColor="DDEBF7"),
        "bad_font": Font(color="9C0006"),
        "good_font": Font(color="006100"),
        "bold": Font(bold=True),
    }


def location_text(sheet, locations, limit=25):
    """Where a rule broke, in at most `limit` lines.

    Multibase hits arrive as (row, detail); runs of neighbouring rows that break a
    rule the same way collapse into one line, so a rule broken by hundreds of rows
    stays readable. SSVL hits are already written out and pass through.
    """
    if not locations:
        return ""
    if not isinstance(locations[0], tuple):
        shown = list(locations[:limit])
        if len(locations) > limit:
            shown.append(f"... and {len(locations) - limit} more")
        return "\n".join(shown)
    runs = []
    for excel_row, detail in locations:
        if runs and runs[-1][2] == detail and runs[-1][1] + 1 == excel_row:
            runs[-1][1] = excel_row
        else:
            runs.append([excel_row, excel_row, detail])
    shown = []
    for first, last, detail in runs[:limit]:
        where = (f"'{sheet}' row {first}" if first == last
                 else f"'{sheet}' rows {first}-{last} ({last - first + 1} rows)")
        shown.append(f"{where}: {detail}")
    if len(runs) > limit:
        shown.append(f"... and {len(runs) - limit} more blocks of rows")
    return "\n".join(shown)


def build_report(report, max_locations=25):
    """Return the validation workbook as bytes."""
    import openpyxl
    from openpyxl.utils import get_column_letter

    style = _fills()
    multibase, ssvl = report["multibase"], report["ssvl"]
    violations, stats = report["violations"], report["stats"]
    workbook = openpyxl.Workbook()

    summary = workbook.active
    summary.title = "Summary"
    summary.append([f"Multibase / SSVL validation - version {VERSION}"])
    summary["A1"].font = style["bold"]
    summary.append([])
    for label, value in (
            ("Multibase form", multibase["name"]),
            ("Multibase tab", f"{multibase['sheet']} (header row {multibase['header_row']})"),
            ("SSVL form", ssvl["name"]),
            ("Variant rows", stats["rows"]),
            ("Unique start/end pairs", stats["pairs"]),
            ("Ticked 'Include site?' boxes", stats["checked"]),
            ("Barcodes requested", "Yes" if stats["barcoded"] else "No"),
            ("Barcode rows on Barcodes tab", stats["barcode_rows"]),
            ("Barcodes (N runs) in final sequence", stats["barcodes"]),
            ("Wildtype ORF length (bp)", stats["orf_bp"]),
            ("Final sequence length (bp)", stats["final_bp"]),
            ("Multibase rows with a broken rule", stats["flagged_rows"]),
    ):
        summary.append([label, value])
        summary.cell(row=summary.max_row, column=1).font = style["bold"]
    summary.append([])

    header_row = summary.max_row + 1
    summary.append(["Rule", "Form", "Checks", "Result", "Broken", "Where"])
    for column in range(1, 7):
        cell = summary.cell(row=header_row, column=column)
        cell.font = style["bold"]
        cell.fill = style["head"]

    def add_rule(rule, form, locations):
        failed = len(locations)
        row = summary.max_row + 1
        summary.append([rule, form, RULE_TEXT[rule], "FAIL" if failed else "PASS",
                        failed, location_text(multibase["sheet"], locations, max_locations)])
        result = summary.cell(row=row, column=4)
        result.fill = style["bad"] if failed else style["good"]
        result.font = style["bad_font"] if failed else style["good_font"]
        summary.cell(row=row, column=6).alignment = openpyxl.styles.Alignment(wrap_text=True,
                                                                             vertical="top")

    for rule in MULTIBASE_RULES:
        add_rule(rule, "Multibase", violations[rule])
    for rule in SSVL_RULES:
        add_rule(rule, "SSVL", violations[rule])

    summary.column_dimensions["A"].width = 8
    summary.column_dimensions["B"].width = 12
    summary.column_dimensions["C"].width = 58
    summary.column_dimensions["D"].width = 9
    summary.column_dimensions["E"].width = 9
    summary.column_dimensions["F"].width = 95
    summary.freeze_panes = f"A{header_row + 1}"

    # ---------------------------------------------------------------- Multibase tab
    sheet = workbook.create_sheet("Multibase")
    order = multibase["order"]
    titles = {"group": "Group Position Name", "name": "Position Name (Optional)",
              "start": "DNA start index", "end": "DNA end index",
              "upstream": "Upstream sequence (at least 10bp)",
              "downstream": "Downstream sequence (at least 10bp)",
              "wt": "WT DNA", "variant": "Variant DNA"}
    headers = ["Source row"] + [titles[field] for field in order] + ["Broken rules", "Details"]
    sheet.append(headers)
    for column in range(1, len(headers) + 1):
        cell = sheet.cell(row=1, column=column)
        cell.font = style["bold"]
        cell.fill = style["head"]

    details_by_row = defaultdict(list)
    for rule in MULTIBASE_RULES:
        for excel_row, detail in violations[rule]:
            details_by_row[excel_row].append(f"{rule}: {detail}")

    for index, row in enumerate(multibase["rows"]):
        flags = report["row_flags"][index]
        rules = sorted(report["row_rules"][index])
        values = [row["excel_row"]]
        for field in order:
            values.append(row["start_raw"] if field == "start" else
                          row["end_raw"] if field == "end" else row[field])
        values.append(", ".join(rules))
        values.append("; ".join(details_by_row.get(row["excel_row"], [])))
        sheet.append(values)
        if not rules:
            continue
        excel_row_index = sheet.max_row
        for position, field in enumerate(order, start=2):
            if flags.get(field):
                cell = sheet.cell(row=excel_row_index, column=position)
                cell.fill = style["bad"]
                cell.font = style["bad_font"]
        for column in (len(order) + 2, len(order) + 3):
            cell = sheet.cell(row=excel_row_index, column=column)
            cell.fill = style["bad"]
            cell.font = style["bad_font"]

    widths = {"group": 20, "name": 22, "start": 14, "end": 14, "upstream": 34,
              "downstream": 34, "wt": 20, "variant": 22}
    sheet.column_dimensions["A"].width = 11
    for position, field in enumerate(order, start=2):
        sheet.column_dimensions[get_column_letter(position)].width = widths[field]
    sheet.column_dimensions[get_column_letter(len(order) + 2)].width = 18
    sheet.column_dimensions[get_column_letter(len(order) + 3)].width = 70
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{sheet.max_row}"

    buffer = io.BytesIO()
    workbook.save(buffer)
    workbook.close()
    return buffer.getvalue()


def output_name(multibase_name):
    return Path(multibase_name).stem + SUFFIX + ".xlsx"


def summary_text(report):
    stats = report["stats"]
    violations = report["violations"]
    broken = [rule for rule in MULTIBASE_RULES + SSVL_RULES if violations[rule]]
    lines = [f"{stats['rows']} multibase rows, {stats['pairs']} unique start/end pairs, "
             f"{stats['checked']} ticked boxes."]
    if not broken:
        lines.append("All 10 rules pass.")
    else:
        lines.append(f"{len(broken)} rule(s) broken: " + ", ".join(broken))
        for rule in broken:
            count = len(violations[rule])
            unit = "row" if rule in MULTIBASE_RULES else "issue"
            lines.append(f"  {rule} - {RULE_TEXT[rule]}: {count} {unit}{'s' if count != 1 else ''}")
        lines.append(f"{stats['flagged_rows']} multibase row(s) highlighted on the Multibase tab.")
    return "\n".join(lines)


# ------------------------------------------------------- consolidating a tranche

HEADER_LABELS = ("Multibase form", "Multibase tab", "SSVL form", "Variant rows",
                 "Unique start/end pairs", "Ticked 'Include site?' boxes",
                 "Barcodes requested", "Barcode rows on Barcodes tab",
                 "Barcodes (N runs) in final sequence", "Wildtype ORF length (bp)",
                 "Final sequence length (bp)", "Multibase rows with a broken rule")
CONSOLIDATED_SHEET = "All sets"
FINDINGS_SHEET = "Rule results"
RULE_KEY_SHEET = "Rule key"

# What a failure means and where to go and look, for the key tab.
RULE_FAILURE = {
    "M1": (f"An upstream or downstream sequence is shorter than {MIN_FLANK_BP} bp.",
           "The Upstream / Downstream columns of the flagged rows."),
    "M2": (f"WT DNA is empty or longer than {MAX_WT_BP} bp.",
           "The WT DNA column of the flagged rows."),
    "M3": (f"Variant DNA is empty or longer than {MAX_VARIANT_BP} bp.",
           "The Variant DNA column of the flagged rows."),
    "M4": ("upstream + WT + downstream does not occur in the final sequence, so the "
           "variant cannot be built where the row says. Usually the flanks were taken "
           "from a different sequence, or the final sequence has been edited since.",
           f"The flanks and WT of the flagged rows, against '{AA_SHEET}'!"
           f"{FINAL_SEQUENCE_CELL}."),
    "M5": ("The WT DNA does not occur in the wildtype ORF, so the row does not describe "
           "this ORF.",
           f"The WT DNA column, against '{AA_SHEET}'!{ORF_CELL}."),
    "M6": (f"More than {MAX_ROWS_PER_COORDINATE} rows share one start or one end "
           "coordinate, over what the process allows for a single site.",
           "The DNA start / end index columns; the Where column names the coordinate "
           "and how many rows use it."),
    "M7": ("One start coordinate is used with two different end coordinates, so the "
           "window is not defined.",
           "The DNA start / end index columns of the flagged rows."),
    "M8": (f"The WT window sits within {MIN_BARCODE_DISTANCE_BP} bp of a barcode (a run "
           "of Ns) in the final sequence, too close to read the two apart.",
           "The Where column gives the gap in bp for each block of rows; the barcode's "
           f"position is in '{AA_SHEET}'!{FINAL_SEQUENCE_CELL}."),
    "S1": ("The ticked 'Include site?' boxes do not match the number of unique start/end "
           "coordinate pairs in the multibase form, or a ticked site has no variant.",
           f"'{AA_SHEET}' row {CHECKBOX_ROW} (the ticks) and rows "
           f"{VARIANT_FIRST_ROW}-{VARIANT_LAST_ROW} (A - DELETION)."),
    "S2": ("The Barcodes tab does not hold one row per ticked box, or its 5'/3' flanking "
           "sequences are not what actually flanks the barcode in the final sequence.",
           f"'{BARCODE_SHEET}' rows {BARCODE_HEADER_ROW + 1} down, and "
           f"{BARCODE_FIVE_FLANK_CELL} / {BARCODE_THREE_FLANK_CELL}."),
}


def report_record(key, report, report_name, max_locations=25):
    """One tranche entry, taken from a validation run still in memory."""
    stats, violations = report["stats"], report["violations"]
    sheet = report["multibase"]["sheet"]
    return {
        "set": key,
        "multibase": report["multibase"]["name"],
        "ssvl": report["ssvl"]["name"],
        "report": report_name,
        "header": {
            "Multibase form": report["multibase"]["name"],
            "Multibase tab": f"{sheet} (header row {report['multibase']['header_row']})",
            "SSVL form": report["ssvl"]["name"],
            "Variant rows": stats["rows"],
            "Unique start/end pairs": stats["pairs"],
            "Ticked 'Include site?' boxes": stats["checked"],
            "Barcodes requested": "Yes" if stats["barcoded"] else "No",
            "Barcode rows on Barcodes tab": stats["barcode_rows"],
            "Barcodes (N runs) in final sequence": stats["barcodes"],
            "Wildtype ORF length (bp)": stats["orf_bp"],
            "Final sequence length (bp)": stats["final_bp"],
            "Multibase rows with a broken rule": stats["flagged_rows"],
        },
        "rules": [{"rule": rule,
                   "form": "Multibase" if rule in MULTIBASE_RULES else "SSVL",
                   "checks": RULE_TEXT[rule],
                   "result": "FAIL" if violations[rule] else "PASS",
                   "broken": len(violations[rule]),
                   "where": location_text(sheet, violations[rule], max_locations)}
                  for rule in MULTIBASE_RULES + SSVL_RULES],
    }


def read_report(name, data):
    """One tranche entry, read back from a report workbook this tool wrote."""
    workbook = _load(data, data_only=True)
    try:
        if "Summary" not in workbook.sheetnames:
            raise ValidationError(
                f"{name}: this is not a validation report (it has no Summary tab).")
        sheet = workbook["Summary"]
        header, rules, in_rules = {}, [], False
        for row in sheet.iter_rows(values_only=True):
            first = _text(row[0] if row else None)
            if first == "Rule":
                in_rules = True
                continue
            if in_rules and first in RULE_TEXT:
                rules.append({"rule": first, "form": _text(row[1]), "checks": _text(row[2]),
                              "result": _text(row[3]),
                              "broken": _as_int(row[4]) or 0, "where": _text(row[5])})
            elif not in_rules and first in HEADER_LABELS:
                header[first] = row[1]
        if not rules:
            raise ValidationError(f"{name}: the Summary tab holds no rule results.")
        return {"set": pair_key(_text(header.get("Multibase form")) or name),
                "multibase": _text(header.get("Multibase form")),
                "ssvl": _text(header.get("SSVL form")),
                "report": name, "header": header, "rules": rules}
    finally:
        workbook.close()


def build_consolidated(records, title="", max_where=400):
    """One workbook for a whole tranche: a roll-up tab and every rule result.

    Returns the workbook as bytes. `records` come from report_record (a live run)
    or read_report (saved report workbooks); both carry the same fields.
    """
    import openpyxl
    from openpyxl.styles import Alignment
    from openpyxl.utils import get_column_letter

    style = _fills()
    rules_in_order = list(MULTIBASE_RULES + SSVL_RULES)
    workbook = openpyxl.Workbook()

    # ------------------------------------------------- tab 1: one row per set
    overview = workbook.active
    overview.title = CONSOLIDATED_SHEET
    overview.append([f"Multibase / SSVL validation - {len(records)} set(s)"
                     + (f" - {title}" if title else "") + f" - version {VERSION}"])
    overview["A1"].font = style["bold"]
    overview.append([f"Rule codes M1-S2 are explained on the '{RULE_KEY_SHEET}' tab; "
                     f"every set's rule results are on '{FINDINGS_SHEET}'."])
    header = (["Set", "Result", "Rules broken", "Variant rows", "Unique start/end pairs",
               "Ticked boxes", "Rows highlighted"] + rules_in_order
              + ["Multibase form", "SSVL form", "Report"])
    header_row = overview.max_row + 1
    overview.append(header)
    for column in range(1, len(header) + 1):
        cell = overview.cell(row=header_row, column=column)
        cell.font = style["bold"]
        cell.fill = style["head"]
    for record in records:
        if record.get("error"):
            row = overview.max_row + 1
            overview.append([record["set"], "ERROR", record["error"]]
                            + [""] * (len(header) - 5)
                            + [record.get("multibase", ""), record.get("ssvl", "")])
            overview.cell(row=row, column=2).fill = style["bad"]
            overview.cell(row=row, column=2).font = style["bad_font"]
            continue
        by_rule = {entry["rule"]: entry for entry in record["rules"]}
        broken = [rule for rule in rules_in_order
                  if by_rule.get(rule, {}).get("result") == "FAIL"]
        row = overview.max_row + 1
        overview.append([record["set"], "FAIL" if broken else "PASS", ", ".join(broken),
                         record["header"].get("Variant rows"),
                         record["header"].get("Unique start/end pairs"),
                         record["header"].get("Ticked 'Include site?' boxes"),
                         record["header"].get("Multibase rows with a broken rule")]
                        + [by_rule.get(rule, {}).get("broken", "") for rule in rules_in_order]
                        + [record["multibase"], record["ssvl"], record["report"]])
        result = overview.cell(row=row, column=2)
        result.fill = style["bad"] if broken else style["good"]
        result.font = style["bad_font"] if broken else style["good_font"]
        for offset, rule in enumerate(rules_in_order):
            cell = overview.cell(row=row, column=8 + offset)
            if by_rule.get(rule, {}).get("result") == "FAIL":
                cell.fill = style["bad"]
                cell.font = style["bad_font"]
    widths = ([12, 10, 22, 12, 13, 12, 14] + [7] * len(rules_in_order) + [34, 44, 40])
    for index, width in enumerate(widths, start=1):
        overview.column_dimensions[get_column_letter(index)].width = width
    overview.freeze_panes = f"B{header_row + 1}"
    overview.auto_filter.ref = f"A{header_row}:{get_column_letter(len(header))}{overview.max_row}"

    # --------------------------------- tab 2: every set's rule results, stacked
    findings = workbook.create_sheet(FINDINGS_SHEET)
    findings_header = ["Set", "Rule", "Form", "Checks", "Result", "Broken", "Where"]
    findings.append(findings_header)
    for column in range(1, len(findings_header) + 1):
        cell = findings.cell(row=1, column=column)
        cell.font = style["bold"]
        cell.fill = style["head"]
    for record in records:
        if record.get("error"):
            row = findings.max_row + 1
            findings.append([record["set"], "", "", "", "ERROR", "", record["error"]])
            findings.cell(row=row, column=5).fill = style["bad"]
            findings.cell(row=row, column=5).font = style["bad_font"]
            continue
        for entry in record["rules"]:
            row = findings.max_row + 1
            where = entry["where"] or ""
            if len(where) > max_where:
                where = where[:max_where].rsplit("\n", 1)[0] + "\n... see the set's own report"
            findings.append([record["set"], entry["rule"], entry["form"], entry["checks"],
                             entry["result"], entry["broken"], where])
            result = findings.cell(row=row, column=5)
            failed = entry["result"] == "FAIL"
            result.fill = style["bad"] if failed else style["good"]
            result.font = style["bad_font"] if failed else style["good_font"]
            findings.cell(row=row, column=7).alignment = Alignment(wrap_text=True,
                                                                   vertical="top")
    for letter, width in zip("ABCDEFG", (12, 7, 11, 58, 9, 9, 95)):
        findings.column_dimensions[letter].width = width
    findings.freeze_panes = "A2"
    findings.auto_filter.ref = f"A1:G{findings.max_row}"

    # ------------------------------------------- tab 3: what the rule codes mean
    key_sheet = workbook.create_sheet(RULE_KEY_SHEET)
    key_sheet.append([f"What the rule codes mean - version {VERSION}"])
    key_sheet["A1"].font = style["bold"]
    key_sheet.append([])
    key_header = ["Rule", "Form", "What it checks", "What a failure means", "Where to look"]
    key_sheet.append(key_header)
    for column in range(1, len(key_header) + 1):
        cell = key_sheet.cell(row=3, column=column)
        cell.font = style["bold"]
        cell.fill = style["head"]
    for rule in rules_in_order:
        meaning, where = RULE_FAILURE[rule]
        key_sheet.append([rule, "Multibase" if rule in MULTIBASE_RULES else "SSVL",
                          RULE_TEXT[rule], meaning, where])
        for column in (3, 4, 5):
            key_sheet.cell(row=key_sheet.max_row, column=column).alignment = Alignment(
                wrap_text=True, vertical="top")
    for letter, width in zip("ABCDE", (7, 11, 52, 62, 52)):
        key_sheet.column_dimensions[letter].width = width
    key_sheet.freeze_panes = "A4"

    buffer = io.BytesIO()
    workbook.save(buffer)
    workbook.close()
    return buffer.getvalue()


def consolidate_report_files(files, title="", progress=None):
    """Build the consolidated workbook from saved report workbooks.

    `files` is a list of (name, path); anything that is not a report written by
    this tool is skipped with a note. Returns (records, problems).
    """
    say = progress or (lambda message: None)
    records, problems = [], []
    for name, path in sorted(files, key=lambda item: item[0]):
        if Path(name).suffix.lower() not in EXCEL_EXTENSIONS:
            continue
        try:
            record = read_report(name, Path(path).read_bytes())
        except ValidationError as exc:
            problems.append(str(exc))
            continue
        say(f"  read {name}")
        records.append(record)
    records.sort(key=lambda record: record["set"])
    return records, problems


def consolidated_name(stem):
    return f"{stem}_consolidated_v{VERSION}.xlsx"


# Words that say what a file is rather than which set it belongs to. They are
# ignored when matching one form to another, so only the distinctive part counts.
IGNORED_NAME_TOKENS = frozenset("""
MULTIBASE MULTI BASE SVL SSVL FORM FORMS SUBMISSION LIBRARY TRANCHE BATCH SET
VALIDATED CONSOLIDATED REPORT COPY FINAL DRAFT NEW OLD REV REVISED VERSION
V XLSX SHEET TEMPLATE AA DNA ORF SITE SITES SATURATION VARIANT VARIANTS
""".split())


# Labels that carry a number, e.g. Tranche2, batch3, v1_2: still only a label.
NUMBERED_LABEL = re.compile(
    r"(?:TRANCHE|BATCH|SET|PART|ROUND|REV|VER|VERSION|V)\d+(?:[._]\d+)*\Z")


def name_tokens(name):
    """The words of a file name, in order, with the uninformative ones dropped."""
    words = [word.upper() for word in re.split(r"[^A-Za-z0-9]+", Path(name).stem) if word]
    kept = [word for word in words
            if word not in IGNORED_NAME_TOKENS and not word.isdigit()
            and not NUMBERED_LABEL.match(word)]
    return kept or words


def pair_key(name):
    """The word that says which set a file belongs to: its last distinctive word.

    SiteTx_multibase_FBXO38.xlsx and SiteTx_SVL_form_multibase_Tranche2_FBXO38.xlsx
    both key on FBXO38, and so does FBXO38_multibase_v2.xlsx, because "multibase",
    "SVL form", "Tranche2" and "v2" say what the file is, not which set it is.
    """
    return name_tokens(name)[-1].strip().upper()


def pair_folder(files):
    """Sort (name, path) pairs into {key: {'multibase': …, 'ssvl': …}} plus leftovers.

    Each file is classified by its tabs, so a file that does not say in its name
    which form it is still lands in the right slot. Two files are a pair when their
    last distinctive word matches (FBXO38); anything left over is paired with the
    one file it shares a distinctive word with, when that choice is unambiguous on
    both sides. Returns (pairs, problems), pairs sorted by key.
    """
    groups = defaultdict(dict)
    problems, leftovers = [], []
    for name, path in files:
        if Path(name).suffix.lower() not in EXCEL_EXTENSIONS:
            continue
        try:
            kind = classify(name, Path(path).read_bytes())
        except ValidationError as exc:
            problems.append(f"{name}: {exc}")
            continue
        if kind == "report":
            continue  # a report from an earlier run, sitting beside its inputs
        key = pair_key(name)
        if kind in groups[key]:
            problems.append(f"{key}: more than one {kind} form "
                            f"({groups[key][kind][0]} and {name}); using the first.")
            continue
        groups[key][kind] = (name, path)

    pairs = {}
    for key in sorted(groups):
        group = groups[key]
        if "multibase" in group and "ssvl" in group:
            pairs[key] = group
        else:
            kind = "multibase" if "multibase" in group else "ssvl"
            leftovers.append((key, kind, group[kind]))

    # Second pass: pair what is left on a word the two share, but only on a word
    # that singles them out - one leftover of each kind and no others. A prefix every
    # file carries (SiteTx) or a gene that appears three times cannot pair anything,
    # so DCAF1 is never married to DCAF15.
    matched = set()
    by_token = defaultdict(lambda: {"multibase": [], "ssvl": []})
    for key, kind, entry in leftovers:
        for token in set(name_tokens(entry[0])):
            by_token[token][kind].append((key, entry))
    for token in sorted(by_token):
        sides = by_token[token]
        if len(sides["multibase"]) != 1 or len(sides["ssvl"]) != 1:
            continue
        (multibase_key, multibase_entry), (ssvl_key, ssvl_entry) = \
            sides["multibase"][0], sides["ssvl"][0]
        if multibase_key in matched or ssvl_key in matched:
            continue
        if token != multibase_key and token != ssvl_key:
            continue  # a word neither file is keyed on (a shared prefix) pairs nothing
        pairs[multibase_key] = {"multibase": multibase_entry, "ssvl": ssvl_entry}
        matched.update({multibase_key, ssvl_key})
        problems.append(f"{multibase_entry[0]} and {ssvl_entry[0]} were paired on "
                        f"'{token}', not on their last word - check that is right.")
    for key, kind, entry in leftovers:
        if key in matched:
            continue
        missing = "SSVL form" if kind == "multibase" else "multibase form"
        problems.append(f"{key}: no {missing} to go with {entry[0]}.")
    return {key: pairs[key] for key in sorted(pairs)}, problems


def batch_summary_rows(records):
    """One row per set for the batch summary CSV, from consolidated records."""
    rules_in_order = list(MULTIBASE_RULES + SSVL_RULES)
    header = (["Set", "Multibase form", "SSVL form", "Result", "Variant rows",
               "Unique start/end pairs", "Ticked boxes", "Rows highlighted"]
              + rules_in_order + ["Report"])
    rows = [header]
    for record in records:
        if record.get("error"):
            rows.append([record["set"], record.get("multibase", ""), record.get("ssvl", ""),
                         "ERROR: " + record["error"]] + [""] * (len(header) - 4))
            continue
        by_rule = {entry["rule"]: entry for entry in record["rules"]}
        broken = [rule for rule in rules_in_order
                  if by_rule.get(rule, {}).get("result") == "FAIL"]
        rows.append([record["set"], record["multibase"], record["ssvl"],
                     "FAIL: " + ", ".join(broken) if broken else "PASS",
                     record["header"].get("Variant rows"),
                     record["header"].get("Unique start/end pairs"),
                     record["header"].get("Ticked 'Include site?' boxes"),
                     record["header"].get("Multibase rows with a broken rule")]
                    + [by_rule.get(rule, {}).get("broken", "") for rule in rules_in_order]
                    + [record["report"]])
    return rows


def batch_overview(records, problems=()):
    """A short plain-text roll-up of a batch run."""
    done = [record for record in records if not record.get("error")]
    failed = [record for record in records if record.get("error")]
    clean = [record for record in done
             if all(entry["result"] == "PASS" for entry in record["rules"])]
    lines = [f"{len(done)} set(s) validated, {len(clean)} with every rule passing."]
    for record in records:
        if record.get("error"):
            lines.append(f"  {record['set']}: ERROR - {record['error']}")
            continue
        broken = [f"{entry['rule']} ({entry['broken']})" for entry in record["rules"]
                  if entry["result"] == "FAIL"]
        lines.append(f"  {record['set']}: " + ("PASS" if not broken
                                               else "broken " + ", ".join(broken)))
    if failed:
        lines.append(f"{len(failed)} set(s) could not be validated.")
    for problem in problems:
        lines.append("  ! " + problem)
    return "\n".join(lines)


def validate_batch(files, progress=None, zip_stem="multibase_SSVL", workdir=None):
    """Validate every pair in `files` (a list of (name, path)) into one ZIP.

    Returns (zip_name, zip_path, results, problems).

    Each report is written to `workdir` as soon as it is made and the ZIP is built
    from those files at the end, so a run that is cut short (a closed tab, a
    restarted kernel) keeps everything it had finished: run it again on the same
    workdir and it picks up where it stopped. Nothing but one pair's workbooks is
    held in memory at a time.
    """
    say = progress or (lambda message: None)
    pairs, problems = pair_folder(files)
    say(f"Paired {len(pairs)} set(s) from {len(files)} file(s).")
    for problem in problems:
        say("! " + problem)
    if not pairs:
        raise ValidationError("No multibase / SSVL pairs were found in that folder.")

    workdir = Path(workdir or Path(tempfile.mkdtemp(prefix="mbv_reports_")))
    workdir.mkdir(parents=True, exist_ok=True)
    results, done = [], 0
    for index, (key, group) in enumerate(pairs.items(), start=1):
        multibase_name, multibase_path = group["multibase"]
        ssvl_name, ssvl_path = group["ssvl"]
        target = workdir / output_name(multibase_name)
        say(f"[{index}/{len(pairs)}] {key}: {multibase_name} + {ssvl_name}")
        if target.exists() and target.stat().st_size:
            done += 1
            say(f"    already done in an earlier run - keeping {target.name}")
            results.append((key, {"report_name": target.name, "multibase": multibase_name,
                                  "ssvl": ssvl_name}))
            continue
        try:
            report_name, blob, report = validate_pair(
                multibase_name, Path(multibase_path).read_bytes(),
                ssvl_name, Path(ssvl_path).read_bytes())
            target.write_bytes(blob)
        except Exception as exc:  # one bad pair must not stop the whole run
            message = (str(exc) if isinstance(exc, ValidationError)
                       else f"{type(exc).__name__}: {exc}")
            say(f"    ERROR - {message}")
            results.append((key, {"error": message, "multibase": multibase_name,
                                  "ssvl": ssvl_name}))
            continue
        done += 1
        results.append((key, {"report_name": report_name, "multibase": multibase_name,
                              "ssvl": ssvl_name}))
        say("    " + summary_text(report).replace("\n", "\n    "))
        del report, blob
        gc.collect()
    say(f"{done}/{len(pairs)} report(s) written to {workdir}.")

    # Consolidate from the reports on disk, so a resumed run covers every set.
    written = [(entry["report_name"], workdir / entry["report_name"])
               for _, entry in results if not entry.get("error")]
    records, read_problems = consolidate_report_files(written, title=zip_stem)
    by_set = {record["set"]: record for record in records}
    for key, entry in results:
        if entry.get("error"):
            by_set[key] = {"set": key, "error": entry["error"], "report": "",
                           "multibase": entry["multibase"], "ssvl": entry["ssvl"],
                           "header": {}, "rules": []}
    ordered = [by_set[key] for key in sorted(by_set)]
    problems.extend(read_problems)

    zip_name = f"{zip_stem}{SUFFIX}.zip"
    zip_path = workdir.parent / zip_name
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, path in written:
            archive.write(path, name)
        if ordered:
            archive.writestr(consolidated_name(zip_stem),
                             build_consolidated(ordered, title=zip_stem))
        text = io.StringIO()
        csv.writer(text, lineterminator="\n").writerows(batch_summary_rows(ordered))
        archive.writestr(BATCH_SUMMARY_NAME, text.getvalue())
        if problems:
            archive.writestr("unpaired_files.txt", "\n".join(problems) + "\n")
    with zipfile.ZipFile(zip_path) as archive:   # never hand back an archive that will not open
        broken_entry = archive.testzip()
        if broken_entry:
            raise ValidationError(f"The ZIP did not come out intact ({broken_entry}).")
        say(f"ZIP holds {len(archive.namelist())} file(s), "
            f"{zip_path.stat().st_size // 1024} KB.")
    return zip_name, zip_path, results, problems


def run_folder(files, stem="multibase_SSVL", progress=None, workdir=None):
    """Validate a folder of form pairs, or consolidate a folder of reports.

    Returns (name, path, overview). A folder holding form pairs gives the ZIP of
    reports; a folder holding reports from an earlier run gives the consolidated
    workbook, so the same control serves both. The result is handed back as a file
    on disk, never as one large value, so delivering it cannot truncate it.
    """
    say = progress or (lambda message: None)
    workdir = Path(workdir or tempfile.mkdtemp(prefix="mbv_out_"))
    workdir.mkdir(parents=True, exist_ok=True)
    pairs, _ = pair_folder(files)
    if pairs:
        name, path, results, problems = validate_batch(
            files, progress=say, zip_stem=stem, workdir=workdir / "reports")
        records, _ = consolidate_report_files(
            [(entry["report_name"], workdir / "reports" / entry["report_name"])
             for _, entry in results if not entry.get("error")], title=stem)
        for key, entry in results:
            if entry.get("error"):
                records.append({"set": key, "error": entry["error"], "report": "",
                                "multibase": entry["multibase"], "ssvl": entry["ssvl"],
                                "header": {}, "rules": []})
        records.sort(key=lambda record: record["set"])
        return name, path, batch_overview(records, problems)

    records, problems = consolidate_report_files(files, title=stem, progress=say)
    if not records:
        raise ValidationError(
            "That folder holds neither form pairs nor validation reports."
            + ("\n" + "\n".join(problems) if problems else ""))
    broken = [record["set"] for record in records
              if any(entry["result"] == "FAIL" for entry in record["rules"])]
    overview = [f"Consolidated {len(records)} report(s); "
                f"{len(records) - len(broken)} with every rule passing."]
    overview += ["  ! " + problem for problem in problems]
    path = workdir / consolidated_name(stem)
    path.write_bytes(build_consolidated(records, title=stem))
    return path.name, path, "\n".join(overview)


def validate_pair(multibase_name, multibase_data, ssvl_name, ssvl_data):
    """Read both workbooks, run the rules, and return (filename, bytes, report)."""
    report = validate(read_multibase(multibase_name, multibase_data),
                      read_ssvl(ssvl_name, ssvl_data))
    return output_name(multibase_name), build_report(report), report


# ------------------------------------------------------------------- Colab plumbing

class Upload:
    """Assemble files streamed from the Colab front-end and pair them up.

    The page sends one file at a time in small slices. The first workbook of a pair
    is held until its partner arrives, then both are validated together.
    """

    def __init__(self):
        self._parts = {}     # upload_id -> bytearray of the file so far
        self._held = {}      # 'multibase' / 'ssvl' -> (name, bytes)
        self._results = {}   # upload_id -> (filename, bytes)

    def reset(self):
        self._parts.clear()
        self._held.clear()
        self._results.clear()

    def receive(self, upload_id, name, index, total, chunk, is_last):
        buffer = self._parts.setdefault(upload_id, bytearray())
        if chunk:
            buffer += base64.b64decode(chunk, validate=True)
        if not is_last:
            return {"ack": index, "bytes": len(buffer)}
        self._parts.pop(upload_id, None)
        data = bytes(buffer)
        kind = classify(name, data)
        if kind == "report":
            raise ValidationError(
                f"{name} is a validation report, not a form to validate. Upload the "
                "multibase form and the SSVL form themselves.")
        self._held[kind] = (name, data)
        other = "ssvl" if kind == "multibase" else "multibase"
        label = {"multibase": "multibase form", "ssvl": "SSVL form"}
        if other not in self._held:
            return {"waiting": True,
                    "message": f"Read as the {label[kind]}. Waiting for the {label[other]}."}
        multibase_name, multibase_data = self._held["multibase"]
        ssvl_name, ssvl_data = self._held["ssvl"]
        self._held.clear()
        filename, blob, report = validate_pair(multibase_name, multibase_data,
                                               ssvl_name, ssvl_data)
        self._results[upload_id] = (filename, blob)
        return {"ready": True, "name": filename, "bytes": len(blob),
                "message": summary_text(report)}

    def pop_result(self, upload_id):
        return self._results.pop(upload_id)

    def receive_json(self, upload_id, name, index, total, chunk, is_last):
        """receive(), with any error turned into a message the page can show."""
        try:
            return self.receive(upload_id, name, index, total, chunk, is_last)
        except ValidationError as exc:
            self._parts.pop(upload_id, None)
            return {"error": str(exc)}
        except Exception as exc:  # surface unexpected problems instead of a silent hang
            self._parts.pop(upload_id, None)
            return {"error": type(exc).__name__ + ": " + str(exc)}


# ----------------------------------------------------------------- Google Drive

DRIVE_ID_PATTERN = re.compile(r"[-\w]{25,}")


def drive_folder_id(reference):
    """The folder id inside a Drive link, or the reference itself if it is an id."""
    text = str(reference).strip().strip("/")
    match = DRIVE_ID_PATTERN.search(text.split("?")[0])
    if not match:
        raise ValidationError(
            "That does not look like a Google Drive folder link or id. Paste the folder's "
            "address, e.g. https://drive.google.com/drive/folders/1yWPq...")
    return match.group(0)


def drive_download_folder(reference, destination, progress=None, service=None):
    """Download every .xlsx in a Drive folder to `destination`. Colab only.

    Returns [(name, path)] ready for validate_batch. Needs an authenticated Colab
    session: `from google.colab import auth; auth.authenticate_user()`.
    """
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaIoBaseDownload

    say = progress or (lambda message: None)
    service = service or build("drive", "v3")
    folder = drive_folder_id(reference)
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    listing, token = [], None
    while True:
        answer = service.files().list(
            q=f"'{folder}' in parents and trashed = false",
            fields="nextPageToken, files(id, name, size)", pageSize=1000, pageToken=token,
            supportsAllDrives=True, includeItemsFromAllDrives=True).execute()
        listing.extend(answer.get("files", []))
        token = answer.get("nextPageToken")
        if not token:
            break
    wanted = sorted((item for item in listing
                     if Path(item["name"]).suffix.lower() in EXCEL_EXTENSIONS),
                    key=lambda item: item["name"])
    if not wanted:
        raise ValidationError(
            "That Drive folder holds no .xlsx files. Check the link, and that the "
            "account running this notebook can open the folder.")
    say(f"Downloading {len(wanted)} file(s) from Drive…")
    files = []
    for index, item in enumerate(wanted, start=1):
        path = destination / item["name"]
        request = service.files().get_media(fileId=item["id"], supportsAllDrives=True)
        with open(path, "wb") as handle:
            downloader = MediaIoBaseDownload(handle, request, chunksize=8 * 1024 * 1024)
            done = False
            while not done:
                _, done = downloader.next_chunk()
        say(f"  [{index}/{len(wanted)}] {item['name']}")
        files.append((item["name"], path))
    return files


def drive_upload_file(path, folder_reference, service=None, progress=None):
    """Upload one file into a Drive folder and return its link.

    Results go back to Drive rather than through the notebook's output frame,
    which is memory-limited and can cut a large download short.
    """
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    say = progress or (lambda message: None)
    service = service or build("drive", "v3")
    path = Path(path)
    media = MediaFileUpload(str(path), resumable=True, chunksize=8 * 1024 * 1024)
    request = service.files().create(
        body={"name": path.name, "parents": [drive_folder_id(folder_reference)]},
        media_body=media, fields="id, webViewLink", supportsAllDrives=True)
    answer = None
    while answer is None:
        _, answer = request.next_chunk()
    say(f"Uploaded {path.name} ({path.stat().st_size // 1024} KB) to Drive.")
    return answer.get("webViewLink", "")


def drive_folder_name(reference, service=None):
    """The folder's own name, used to name the ZIP."""
    from googleapiclient.discovery import build
    service = service or build("drive", "v3")
    answer = service.files().get(fileId=drive_folder_id(reference), fields="name",
                                 supportsAllDrives=True).execute()
    return re.sub(r"[^\w.-]+", "_", answer.get("name", "drive_folder")).strip("_")


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description=f"Multibase / SSVL validator {VERSION}")
    parser.add_argument("inputs", nargs="+",
                        help="one multibase form and one SSVL form, or a folder of pairs")
    parser.add_argument("-o", "--out", default=".")
    args = parser.parse_args(argv)
    destination = Path(args.out)
    destination.mkdir(parents=True, exist_ok=True)

    folders = [Path(item) for item in args.inputs if Path(item).is_dir()]
    if folders:
        if len(folders) != len(args.inputs):
            raise SystemExit("Give either a folder of pairs or two files, not both.")
        files = [(path.name, path) for folder in folders
                 for path in sorted(folder.iterdir()) if path.is_file()]
        stem = folders[0].resolve().name if len(folders) == 1 else "multibase_SSVL"
        try:
            name, path, overview = run_folder(files, stem=stem, progress=print,
                                              workdir=destination / (stem + "_work"))
        except ValidationError as exc:
            raise SystemExit(str(exc))
        shutil.move(str(path), destination / name)
        print(overview)
        print(f"Wrote {destination / name}")
        return 0

    held = {}
    for path in map(Path, args.inputs):
        data = path.read_bytes()
        held[classify(path.name, data)] = (path.name, data)
    missing = {"multibase", "ssvl"} - set(held)
    if missing:
        raise SystemExit(f"Missing the {', '.join(sorted(missing))} form.")
    filename, blob, report = validate_pair(*held["multibase"], *held["ssvl"])
    (destination / filename).write_bytes(blob)
    print(summary_text(report))
    print(f"Wrote {destination / filename}")
    return 1 if report["stats"]["flagged_rows"] or any(
        report["violations"][rule] for rule in SSVL_RULES) else 0


if __name__ == "__main__":
    raise SystemExit(main())
