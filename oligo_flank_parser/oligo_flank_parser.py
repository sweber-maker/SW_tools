"""Oligo flank parser for the Twist Multiplexed Gene Fragments (MGF) submission form.

Finds the shared 5' and 3' constant flanks of a sequence list, trims them from every
sequence, and writes:

* ``<stem>_parsed_v<VERSION>.xlsx`` - the MGF submission form with the flanks in the
  'Order design and details' upstream / downstream flank cells (D15 / D18 on the Oct 2026
  form, D14 / D17 on the older Mar 2026 form) and the trimmed sequences in 'Sequence Input'!B.
* ``<stem>_parsed_v<VERSION>.csv`` - Name, 5' Flank, Sequence, 3' Flank.

Accepted inputs: a filled MGF submission form (.xlsx), a codon-optimisation output
workbook with a ``Results`` tab, or a plain sequence list in .csv/.tsv, .xlsx, FASTA or
.txt. Anything that is not already an MGF form is placed into the blank Oct 2026 MGF
template. The flank and format cells are found by their labels in column B, so filled
forms of either layout are read and written.

The form is edited at the XML level so its formulas, dropdowns, protection and images
are kept exactly as Twist ships them.
"""
import base64
import csv
import html
import io
import os
import re
import zipfile
from pathlib import Path

VERSION = "1.07"
SUFFIX = "_parsed_v" + VERSION
ORDER_SHEET = "Order design and details"
SEQUENCE_SHEET = "Sequence Input"
RESULTS_SHEET = "Results"
FIRST_SEQUENCE_ROW = 3
MAX_SEQUENCES = 696000
MIN_FLANK_BP = 20
# Labels in column B of 'Order design and details' that mark each input row (value in D).
LAYOUT_LABELS = {
    "format": "DNA OR AA VARIANT SEQUENCES",
    "upstream": "UPSTREAM CONSTANT FLANK",
    "downstream": "DOWNSTREAM CONSTANT FLANK",
}
CURRENT_LAYOUT = {"format": 10, "upstream": 15, "downstream": 18}  # Oct 2026 form
LAYOUT_SCAN_ROWS = 60
IUPAC_DNA = set("ACGTRYSWKMBDHVN")
STRICT_DNA = set("ACGT")
TEXT_EXTENSIONS = {".csv", ".tsv", ".txt", ".fasta", ".fa", ".fna", ".fas", ".seq"}
EXCEL_EXTENSIONS = {".xlsx", ".xlsm"}
TEMPLATE_NAME = "MGF_SubmissionForm_Oct_2026.xlsx"
_HERE = Path(__file__).resolve().parent if "__file__" in globals() else Path.cwd()
DEFAULT_TEMPLATE = _HERE / "templates" / TEMPLATE_NAME

NS_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_CELL_RE = re.compile(r'<c r="([A-Z]+)(\d+)"([^>]*?)(?:/>|>(.*?)</c>)', re.S)
_ROW_RE = re.compile(r'<row r="(\d+)"([^>]*)>(.*?)</row>', re.S)
_T_RE = re.compile(r"<t(?:\s[^>]*)?>(.*?)</t>", re.S)
_DIMENSION_RE = re.compile(rb'<dimension ref="[A-Z]+\d+(?::[A-Z]+(\d+))?"')


def _zip_source(blob):
    """A source zipfile/openpyxl can open: a path on disk, or bytes already in memory.

    Uploads are spooled to a file, so a very large workbook is opened from disk and its
    bytes never sit in the kernel twice.
    """
    return str(blob) if isinstance(blob, (str, Path)) else io.BytesIO(blob)


def _source_bytes(blob):
    return Path(blob).read_bytes() if isinstance(blob, (str, Path)) else blob


class ParseError(ValueError):
    """Input cannot be parsed into a flank/insert set."""


# --------------------------------------------------------------------------- sequences

def clean_sequence(value):
    if value is None:
        return ""
    return re.sub(r"[\s\-_.]", "", str(value)).upper()


def looks_like_dna(value, min_len=8):
    seq = clean_sequence(value)
    return len(seq) >= min_len and set(seq) <= IUPAC_DNA


def _common_prefix_len(strings):
    shortest = min(strings, key=len)
    for i, ch in enumerate(shortest):
        for s in strings:
            if s[i] != ch:
                return i
    return len(shortest)


def find_flanks(sequences):
    """Return (five_prime, three_prime, inserts).

    The 5' flank is the longest common prefix; the 3' flank is the longest common
    suffix of what remains after removing that prefix, so the two cannot overlap.
    """
    seqs = [clean_sequence(s) for s in sequences]
    if len(seqs) < 2:
        raise ParseError("Need at least two sequences to find shared flanks.")
    bad = [i for i, s in enumerate(seqs, 1) if not s or not set(s) <= IUPAC_DNA]
    if bad:
        raise ParseError(f"Sequence {bad[0]} is empty or not DNA ({len(bad)} affected). "
                         "Only DNA sequences can be parsed.")
    p = _common_prefix_len(seqs)
    rest = [s[p:] for s in seqs]
    q = _common_prefix_len([s[::-1] for s in rest])
    inserts = [s[: len(s) - q] for s in rest]
    empty = [i for i, s in enumerate(inserts, 1) if not s]
    if empty:
        raise ParseError(f"Sequence {empty[0]} would be entirely flank after trimming "
                         f"({len(empty)} affected). Check for duplicates or flank-only entries.")
    return seqs[0][:p], (rest[0][len(rest[0]) - q:] if q else ""), inserts


# --------------------------------------------------------------------------- plain lists

def _row_to_record(fields):
    """Pick (name, sequence) from a row of fields; None if the row has no DNA."""
    fields = ["" if f is None else str(f).strip() for f in fields]
    dna = [f for f in fields if looks_like_dna(f)]
    if not dna:
        return None
    seq = max(dna, key=lambda f: len(clean_sequence(f)))
    name = next((f for f in fields if f and f is not seq and not looks_like_dna(f)), "")
    return name, clean_sequence(seq)


def parse_text_list(text):
    lines = text.lstrip("﻿").splitlines()
    if any(line.lstrip().startswith(">") for line in lines):
        records, name, chunks = [], None, []
        for line in lines + [">"]:
            line = line.strip()
            if line.startswith(">"):
                if chunks:
                    records.append((name or "", clean_sequence("".join(chunks))))
                name, chunks = line[1:].strip(), []
            elif line and not line.startswith(";"):
                chunks.append(line)
        return records
    sample = "\n".join(lines[:50])
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",\t;")
    except csv.Error:
        dialect = csv.excel
    records = []
    for row in csv.reader(lines, dialect):
        if len(row) == 1:
            row = re.split(r"\s+", row[0].strip())
        rec = _row_to_record(row)
        if rec:
            records.append(rec)
    return records


def _norm_header(value):
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value).replace("\u2019", "'").strip().lower())


# Header names of the codon-optimisation Results tab, each in preference order.
RESULTS_SEQ_HEADERS = ("optimized sequence", "optimised sequence", "optimized orf",
                       "optimised orf", "sequence (aa, dna, or rna)", "sequence")
RESULTS_NAME_HEADERS = ("name", "id", "construct", "sequence name")
RESULTS_STATUS_HEADERS = ("success/failure", "success / failure", "status")
RESULTS_REASON_HEADERS = ("reason for failure", "failure reason")
RESULTS_FIVE_HEADERS = ("fixed 5' dna flank", "fixed 5' flank")
RESULTS_THREE_HEADERS = ("fixed 3' dna flank", "fixed 3' flank")
RESULTS_HEADER_SCAN_ROWS = 20


def _sheet_last_row(zf, path):
    """Last row number from a sheet's ``<dimension>``, or None when it declares none."""
    with zf.open(path) as handle:
        head = handle.read(4096)
    match = _DIMENSION_RE.search(head)
    return int(match.group(1)) if match else None


def _count_sheet_rows(zf, path):
    """Count ``<row`` tags without decoding the sheet into memory."""
    rows, carry = 0, b""
    with zf.open(path) as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            chunk = carry + block
            rows += chunk.count(b"<row ") + chunk.count(b"<row>")
            carry = chunk[-4:]  # shorter than the tag, so no match is counted twice
    return rows


def _check_sheet_size(zf, path, label):
    """Reject an oversized sheet before any of it is read into memory."""
    last = _sheet_last_row(zf, path)
    if last is None:
        last = _count_sheet_rows(zf, path)
    if last - 1 > MAX_SEQUENCES:
        raise ParseError(f"The '{label}' tab holds about {last - 1:,} sequences, more than the "
                         f"form's limit of {MAX_SEQUENCES:,}. Split the pool into files of "
                         f"{MAX_SEQUENCES:,} sequences or fewer and parse each one.")


def _shared_string_reader(zf):
    """Return index -> string, loading the shared-string table only if the sheet uses one."""
    table = []

    def get(index):
        if not table:
            table.extend(_shared_strings(zf))
        return table[index] if 0 <= index < len(table) else ""
    return get


def _iter_sheet_rows(zf, path, shared):
    """Yield one ``{column letter: text}`` dict per row, streaming and releasing as it goes.

    openpyxl is not used here: on a multi-hundred-thousand-row results table its row
    objects and whole-table shared strings are what exhausted the Colab kernel's memory.
    """
    import xml.etree.ElementTree as ET
    row_tag, c_tag, v_tag, is_tag = (f"{{{NS_MAIN}}}{name}" for name in ("row", "c", "v", "is"))
    with zf.open(path) as handle:
        root = None
        for event, elem in ET.iterparse(handle, events=("start", "end")):
            if event == "start":
                if root is None:
                    root = elem
                continue
            if elem.tag != row_tag:
                continue
            values = {}
            for cell in elem:
                if cell.tag != c_tag:
                    continue
                column = (cell.get("r") or "").rstrip("0123456789")
                kind = cell.get("t")
                if kind == "inlineStr":
                    block = cell.find(is_tag)
                    text = "".join(block.itertext()) if block is not None else ""
                else:
                    node = cell.find(v_tag)
                    text = node.text or "" if node is not None else ""
                    if kind == "s" and text:
                        text = shared(int(text))
                values[column] = text.strip()
            yield values
            elem.clear()
            if root is not None:
                root.clear()  # drop finished rows so memory stays flat


def read_results_sheet(zf, path, title=RESULTS_SHEET):
    """Read a codon-optimisation ``Results`` tab. Returns (records, meta).

    Only this tab is read; any other tab in the workbook (``Summary`` and friends) is
    ignored, and nothing from it reaches the output. The full optimised sequence is used
    so the shared flanks can be detected, names come from the ``Name`` column, and any
    row that did not optimise successfully stops the run rather than being exported.
    """
    _check_sheet_size(zf, path, title)
    rows = _iter_sheet_rows(zf, path, _shared_string_reader(zf))
    headers = None
    for index, row in enumerate(rows):
        candidate = {column: _norm_header(text) for column, text in row.items()}
        if any(h in RESULTS_SEQ_HEADERS for h in candidate.values()):
            headers = candidate
            break
        if index >= RESULTS_HEADER_SCAN_ROWS:
            break
    if headers is None:
        raise ParseError("The 'Results' tab has no recognisable sequence column "
                         "(expected a header such as 'Optimized Sequence').")

    def column(options):
        for option in options:
            for letter, header in headers.items():
                if header == option:
                    return letter
        return None

    seq_c = column(RESULTS_SEQ_HEADERS)
    name_c = column(RESULTS_NAME_HEADERS)
    status_c = column(RESULTS_STATUS_HEADERS)
    reason_c = column(RESULTS_REASON_HEADERS)
    five_c = column(RESULTS_FIVE_HEADERS)
    three_c = column(RESULTS_THREE_HEADERS)

    records, failures, fives, threes = [], [], set(), set()
    for offset, row in enumerate(rows):
        def cell(letter):
            return row.get(letter, "") if letter else ""
        seq, name = cell(seq_c), cell(name_c)
        if not seq and not name:
            continue
        label = name or f"row {offset + 2}"
        status = cell(status_c).upper()
        if status and not status.startswith("SUCCESS"):
            failures.append((label, cell(reason_c) or status))
            continue
        if not seq:
            failures.append((label, "no sequence in the optimised sequence column"))
            continue
        if len(records) >= MAX_SEQUENCES:
            raise ParseError(f"The '{title}' tab holds more than the form's limit of "
                             f"{MAX_SEQUENCES:,} sequences. Split the pool into files of "
                             f"{MAX_SEQUENCES:,} sequences or fewer and parse each one.")
        records.append((name, clean_sequence(seq)))
        if cell(five_c):
            fives.add(clean_sequence(cell(five_c)))
        if cell(three_c):
            threes.add(clean_sequence(cell(three_c)))
    if failures:
        first, reason = failures[0]
        raise ParseError(f"The 'Results' tab has {len(failures):,} row(s) that did not optimise "
                         f"successfully (first: {first} - {reason}). Remove or fix them and "
                         "resubmit; a partially failed set is never exported.")
    meta = {"sheet": title, "column": headers.get(seq_c, ""),
            "declared_five": sorted(fives), "declared_three": sorted(threes)}
    return records, meta


def parse_excel_list_meta(blob):
    """Return (records, meta) for a non-MGF workbook.

    A tab named ``Results`` wins outright: only that tab is read, straight from the sheet
    XML so a very large table never has to fit in memory. Otherwise the first tab holding
    DNA is used, as before.
    """
    try:
        with zipfile.ZipFile(_zip_source(blob)) as zf:
            for title, path in _sheet_paths(zf).items():
                if _norm_header(title) == _norm_header(RESULTS_SHEET):
                    return read_results_sheet(zf, path, title)
    except (zipfile.BadZipFile, KeyError):
        pass
    import openpyxl
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        wb = openpyxl.load_workbook(_zip_source(blob), read_only=True, data_only=True)
    try:
        for ws in wb.worksheets:
            records = [r for r in (_row_to_record(row) for row in ws.iter_rows(values_only=True)) if r]
            if records:
                return records, {"sheet": ws.title}
    finally:
        wb.close()
    return [], {}


def parse_excel_list(blob):
    return parse_excel_list_meta(blob)[0]


# --------------------------------------------------------------------------- xlsx XML

def _sheet_paths(zf):
    wb = zf.read("xl/workbook.xml").decode("utf-8")
    rels = zf.read("xl/_rels/workbook.xml.rels").decode("utf-8")
    targets = {m.group(1): m.group(2) for m in
               re.finditer(r'<Relationship [^>]*?Id="([^"]+)"[^>]*?Target="([^"]+)"', rels)}
    targets.update({m.group(2): m.group(1) for m in
                    re.finditer(r'<Relationship [^>]*?Target="([^"]+)"[^>]*?Id="([^"]+)"', rels)})
    paths = {}
    for m in re.finditer(r"<sheet\b[^>]*>", wb):
        tag = m.group(0)
        name = html.unescape(re.search(r'name="([^"]*)"', tag).group(1))
        rid = re.search(r'r:id="([^"]+)"', tag).group(1)
        target = targets[rid].lstrip("/")
        paths[name] = target if target.startswith("xl/") else "xl/" + target
    return paths


def _shared_strings(zf):
    """The workbook's shared strings, parsed as a stream so the XML is never held whole."""
    import xml.etree.ElementTree as ET
    try:
        info = zf.getinfo("xl/sharedStrings.xml")
    except KeyError:
        return []
    si_tag = f"{{{NS_MAIN}}}si"
    out = []
    with zf.open(info) as handle:
        for event, elem in ET.iterparse(handle, events=("end",)):
            if elem.tag == si_tag:
                out.append("".join(elem.itertext()))
                elem.clear()
    return out


def _cell_value(attrs, body, shared):
    if not body:
        return ""
    kind = re.search(r'\bt="([^"]+)"', attrs)
    kind = kind.group(1) if kind else "n"
    if kind == "inlineStr":
        return html.unescape("".join(_T_RE.findall(body)))
    v = re.search(r"<v>(.*?)</v>", body, re.S)
    if not v:
        return ""
    if kind == "s":
        return shared[int(v.group(1))]
    return html.unescape(v.group(1))


def is_mgf_form(blob):
    try:
        with zipfile.ZipFile(_zip_source(blob)) as zf:
            names = _sheet_paths(zf)
    except (zipfile.BadZipFile, KeyError):
        return False
    return ORDER_SHEET in names and SEQUENCE_SHEET in names


def _layout_from_rows(rows):
    """Map label rows to their row numbers from (row, column-B text) pairs."""
    layout = {}
    for row, label in rows:
        text = re.sub(r"\s+", " ", str(label or "")).strip().upper()
        for key, wanted in LAYOUT_LABELS.items():
            if key not in layout and text.startswith(wanted):
                layout[key] = row
    missing = [LAYOUT_LABELS[k] for k in LAYOUT_LABELS if k not in layout]
    if missing:
        raise ParseError("This MGF form's 'Order design and details' tab has no "
                         + " / ".join(repr(m.title()) for m in missing)
                         + " row; the form layout is not recognised.")
    return layout


def form_layout(blob):
    """Return {'format': row, 'upstream': row, 'downstream': row} for a form's order tab."""
    import warnings
    import openpyxl
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        wb = openpyxl.load_workbook(_zip_source(blob), read_only=True, data_only=True)
    try:
        return _layout_from_rows(
            (i, r[0]) for i, r in enumerate(wb[ORDER_SHEET].iter_rows(
                min_row=1, max_row=LAYOUT_SCAN_ROWS, min_col=2, max_col=2, values_only=True), 1) if r)
    finally:
        wb.close()


def read_mgf_form(blob):
    """Return (ordered {row:(name,seq)}, upstream, downstream, format, layout).

    Streams both sheets with openpyxl's read-only reader so a 700k-row form (tens of MB
    of XML) is read in a single forward pass instead of a whole-document regex scan.
    """
    import warnings
    import openpyxl
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        wb = openpyxl.load_workbook(_zip_source(blob), read_only=True, data_only=True)
    try:
        order_rows = list(wb[ORDER_SHEET].iter_rows(min_row=1, max_row=LAYOUT_SCAN_ROWS,
                                                     min_col=2, max_col=4, values_only=True))
        layout = _layout_from_rows((i, r[0]) for i, r in enumerate(order_rows, 1) if r)
        order_vals = {}
        for key, row in layout.items():
            values = order_rows[row - 1]
            value = values[2] if len(values) > 2 else None
            order_vals[key] = ("" if value is None else str(value)).strip()
        rows, orphans = {}, []
        for offset, values in enumerate(
                wb[SEQUENCE_SHEET].iter_rows(min_row=FIRST_SEQUENCE_ROW, max_col=2, values_only=True)):
            name = "" if not values or values[0] is None else str(values[0]).strip()
            seq = "" if len(values) < 2 or values[1] is None else str(values[1]).strip()
            if seq:
                rows[FIRST_SEQUENCE_ROW + offset] = (name, clean_sequence(seq))
            elif name:
                orphans.append(FIRST_SEQUENCE_ROW + offset)
    finally:
        wb.close()
    if orphans:
        raise ParseError(f"Sequence Input row {min(orphans)} has a name but no sequence "
                         f"({len(orphans)} affected).")
    return (rows, clean_sequence(order_vals.get("upstream")),
            clean_sequence(order_vals.get("downstream")), order_vals.get("format", ""), layout)


def _xml_text(value):
    return html.escape(str(value), quote=False)


def _inline_cell(ref, style, text):
    style_attr = f' s="{style}"' if style else ""
    space = ' xml:space="preserve"' if text != text.strip() else ""
    return f'<c r="{ref}"{style_attr} t="inlineStr"><is><t{space}>{_xml_text(text)}</t></is></c>'


def _set_cells(row_xml, row, values, default_styles):
    """Replace or insert the given column->text cells inside one row's inner XML."""
    cells = list(_CELL_RE.finditer(row_xml))
    styles = {}
    keep = []
    for m in cells:
        if m.group(1) in values and int(m.group(2)) == row:
            s = re.search(r'\bs="(\d+)"', m.group(3))
            styles[m.group(1)] = s.group(1) if s else ""
        else:
            keep.append(m)

    def col_index(col):
        n = 0
        for ch in col:
            n = n * 26 + ord(ch) - 64
        return n

    pieces = [(col_index(m.group(1)), m.group(0)) for m in keep]
    for col, text in values.items():
        pieces.append((col_index(col), _inline_cell(f"{col}{row}", styles.get(col, default_styles.get(col, "")), text)))
    pieces.sort(key=lambda p: p[0])
    return "".join(p[1] for p in pieces)


def _rewrite_rows(sheet_xml, updates, default_styles=None):
    """updates: {row: {col: text}}. Every target row must already exist in the sheet."""
    default_styles = default_styles or {}
    pending = set(updates)

    def repl(m):
        row = int(m.group(1))
        if row not in updates:
            return m.group(0)
        pending.discard(row)
        attrs = re.sub(r'\s+spans="[^"]*"', "", m.group(2))
        return f'<row r="{row}"{attrs}>{_set_cells(m.group(3), row, updates[row], default_styles)}</row>'

    out = _ROW_RE.sub(repl, sheet_xml)
    if pending:
        out = _insert_missing_rows(out, {r: updates[r] for r in pending}, default_styles)
    return out


def _insert_missing_rows(sheet_xml, updates, default_styles):
    new_rows = {r: f'<row r="{r}">{_set_cells("", r, v, default_styles)}</row>' for r, v in updates.items()}
    order = sorted(new_rows)
    pieces, last, i = [], 0, 0
    for m in _ROW_RE.finditer(sheet_xml):
        row = int(m.group(1))
        while i < len(order) and order[i] < row:
            pieces.append(sheet_xml[last:m.start()] + new_rows[order[i]])
            last = m.start()
            i += 1
    pieces.append(sheet_xml[last:])
    out = "".join(pieces)
    tail = "".join(new_rows[r] for r in order[i:])
    if tail:
        out = out.replace("</sheetData>", tail + "</sheetData>", 1) if "</sheetData>" in out \
            else out.replace("<sheetData/>", f"<sheetData>{tail}</sheetData>", 1)
    return out


_CACHED_RE = re.compile(r"(<f\b[^>]*/>|</f>)(?:<v>[^<]*</v>|<v/>)")


def _drop_cached_results(sheet_xml):
    """Remove cached formula results so every spreadsheet app recalculates them."""
    return _CACHED_RE.sub(r"\1", sheet_xml)


def _force_recalc(workbook_xml):
    if "<calcPr" not in workbook_xml:
        return workbook_xml.replace("</workbook>", '<calcPr fullCalcOnLoad="1"/></workbook>', 1)
    return re.sub(r"<calcPr\b([^>]*?)(/?)>",
                  lambda m: "<calcPr" + re.sub(r'\s+fullCalcOnLoad="[^"]*"', "", m.group(1))
                  + ' fullCalcOnLoad="1"' + m.group(2) + ">", workbook_xml, count=1)


def _data_row_styles(sheet_xml, start_row=FIRST_SEQUENCE_ROW):
    """Return the A/B cell styles of the first data row and of the row after it.

    Style indexes differ between form releases (the Mar 2026 form uses 61/70/62, the
    Oct 2026 form 58/66/59), so they are read from the template rather than hard-coded.
    """
    found = {}
    for m in _ROW_RE.finditer(sheet_xml):
        row = int(m.group(1))
        if row in (start_row, start_row + 1):
            found[row] = {c.group(1): (re.search(r'\bs="(\d+)"', c.group(3)) or [None, ""])[1]
                          for c in _CELL_RE.finditer(m.group(3)) if c.group(1) in ("A", "B")}
        if row > start_row + 1:
            break
    first = found.get(start_row, {})
    return first, found.get(start_row + 1, first)


def _build_sequence_sheet(template_xml, row_cells, start_row=FIRST_SEQUENCE_ROW):
    """Regenerate the Sequence Input body instead of editing the template's ~700k blank rows.

    Header rows (r < start_row) are copied verbatim; every populated entry becomes one
    freshly written ``<row>`` at its own row number, so cost scales with the number of
    sequences rather than the size of the blank template. ``row_cells`` is an ordered
    ``{row: {'A': name, 'B': sequence}}`` mapping.
    """
    open_tag = re.search(r"<sheetData[^>]*>", template_xml)
    if open_tag is None:  # empty <sheetData/>
        head, _, tail = template_xml.partition("<sheetData/>")
        prefix, suffix, header = head + "<sheetData>", "</sheetData>" + tail, ""
    else:
        start, end = open_tag.end(), template_xml.index("</sheetData>")
        prefix, suffix = template_xml[:start], template_xml[end:]
        header_parts = []
        for m in _ROW_RE.finditer(template_xml, start, end):  # lazy: stops at first data row
            if int(m.group(1)) < start_row:
                header_parts.append(m.group(0))
            else:
                break
        header = "".join(header_parts)
    first, rest = _data_row_styles(template_xml, start_row)
    out = [prefix, header]
    for row in sorted(row_cells):
        cells = row_cells[row]
        name = cells.get("A")
        styles = first if row == start_row else rest  # the first data row has its own style
        astyle = f' s="{styles["A"]}"' if styles.get("A") else ""
        bstyle = f' s="{styles["B"]}"' if styles.get("B") else ""
        pieces = [f'<c r="A{row}"{astyle} t="inlineStr"><is><t>{_xml_text(name)}</t></is></c>'
                  if name else f'<c r="A{row}"{astyle}/>']
        pieces.append(f'<c r="B{row}"{bstyle} t="inlineStr"><is><t>'
                      f'{_xml_text(cells.get("B", ""))}</t></is></c>')
        pieces.append(f'<c r="AF{row}"><f>IF(B{row}="","",LEN(B{row}))</f></c>')
        out.append(f'<row r="{row}">{"".join(pieces)}</row>')
    out.append(suffix)
    return "".join(out)


def _drop_calc_chain(name, data, zf):
    """Return edited bytes that forget the stale calcChain, or None to drop the part.

    The calc chain lists every formula cell in calc order; regenerating the sheet changes
    which cells exist, so the chain is removed and its references stripped. Excel rebuilds
    it on open because the workbook is marked for a full recalculation.
    """
    if name == "xl/calcChain.xml":
        return None
    if name == "[Content_Types].xml":
        return re.sub(r'<Override PartName="/xl/calcChain\.xml"[^>]*/>', "", data.decode("utf-8")).encode("utf-8")
    if name == "xl/_rels/workbook.xml.rels":
        return re.sub(r'<Relationship [^>]*?calcChain\.xml"[^>]*?/>', "", data.decode("utf-8")).encode("utf-8")
    return data


def write_mgf_form(base_blob, sequence_rows, upstream, downstream, set_format_dna=False, layout=None):
    if layout is None:
        layout = form_layout(base_blob)
    with zipfile.ZipFile(_zip_source(base_blob)) as zf:
        paths = _sheet_paths(zf)
        replaced = {
            paths[SEQUENCE_SHEET]: _build_sequence_sheet(
                zf.read(paths[SEQUENCE_SHEET]).decode("utf-8"), sequence_rows).encode("utf-8"),
            "xl/workbook.xml": _force_recalc(zf.read("xl/workbook.xml").decode("utf-8")).encode("utf-8"),
        }
        order_updates = {layout["upstream"]: {"D": upstream}, layout["downstream"]: {"D": downstream}}
        if set_format_dna:
            order_updates[layout["format"]] = {"D": "DNA"}
        replaced[paths[ORDER_SHEET]] = _drop_cached_results(
            _rewrite_rows(zf.read(paths[ORDER_SHEET]).decode("utf-8"), order_updates)).encode("utf-8")
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
            for info in zf.infolist():
                data = replaced.get(info.filename)
                if data is None:
                    data = _drop_calc_chain(info.filename, zf.read(info), zf)
                    if data is None:
                        continue  # calcChain.xml removed entirely
                dst.writestr(info.filename, data, compress_type=zipfile.ZIP_DEFLATED)
    return out.getvalue()


# --------------------------------------------------------------------------- pipeline

def output_stem(filename):
    return Path(filename).stem + SUFFIX


def parse_file(filename, blob, template_loader=None):
    """Parse one upload. Returns a dict with result data, files and warnings."""
    ext = Path(filename).suffix.lower()
    warnings_ = []
    meta = {}
    if ext in EXCEL_EXTENSIONS and is_mgf_form(blob):
        mode = "MGF form"
        rows, old_up, old_down, fmt, layout = read_mgf_form(blob)
        if fmt.upper() == "AA":
            raise ParseError("This form is set to AA variant sequences. The flank parser only "
                             "handles DNA; set 'DNA or AA' to DNA and resubmit.")
        if not rows:
            raise ParseError("No sequences found in column B of the 'Sequence Input' tab.")
        row_ids = list(rows)
        names = [rows[r][0] for r in row_ids]
        seqs = [rows[r][1] for r in row_ids]
        base = blob
        if layout != CURRENT_LAYOUT:
            warnings_.append("This is an older MGF form layout (flanks in D{upstream}/D{downstream}); "
                             "it was filled in place. New orders should use the Oct 2026 form."
                             .format(**layout))
    elif ext in EXCEL_EXTENSIONS or ext in TEXT_EXTENSIONS:
        mode = "sequence list"
        if ext in EXCEL_EXTENSIONS:
            records, meta = parse_excel_list_meta(blob)
            if _norm_header(meta.get("sheet", "")) == _norm_header(RESULTS_SHEET):
                mode = "Results tab"
        else:
            records = parse_text_list(_source_bytes(blob).decode("utf-8-sig", errors="replace"))
        if not records:
            raise ParseError("No DNA sequences were found in this file.")
        names = [n for n, _ in records]
        seqs = [s for _, s in records]
        row_ids = list(range(FIRST_SEQUENCE_ROW, FIRST_SEQUENCE_ROW + len(seqs)))
        del records  # a big pool is held once, not twice, while the output is built
        old_up = old_down = ""
        if template_loader is None:
            template_loader = DEFAULT_TEMPLATE.read_bytes
        base = template_loader()
        layout = None
    else:
        raise ParseError("Unsupported file type. Use .xlsx, .csv, .tsv, .txt or FASTA.")

    if len(seqs) > MAX_SEQUENCES:
        raise ParseError(f"{len(seqs):,} sequences exceeds the form limit of {MAX_SEQUENCES:,}.")
    five, three, inserts = find_flanks(seqs)
    del seqs  # the full sequences are no longer needed; the trimmed inserts replace them
    if old_up or old_down:
        warnings_.append("The form already had flanks; the detected shared sequence was added "
                         "inside them so each full oligo is unchanged.")
    upstream, downstream = old_up + five, three + old_down
    for label, declared, flank, matches in (
            ("5'", meta.get("declared_five") or [], upstream, str.startswith),
            ("3'", meta.get("declared_three") or [], downstream, str.endswith)):
        if len(declared) > 1:
            warnings_.append(f"The 'Results' tab declares {len(declared)} different fixed {label} "
                             "flanks; the detected shared flank is used.")
        elif declared and not matches(flank, declared[0]):
            warnings_.append(f"The fixed {label} flank declared in the 'Results' tab "
                             f"({declared[0]}) is not shared by every optimised sequence; "
                             f"the detected flank ({flank or 'none'}) is used instead.")
    for label, flank in (("5'", upstream), ("3'", downstream)):
        if len(flank) < MIN_FLANK_BP:
            warnings_.append(f"{label} flank is {len(flank)} bp; the form requires {MIN_FLANK_BP}+ bp.")
    if any(not set(s) <= STRICT_DNA for s in inserts + [upstream, downstream]):
        warnings_.append("Some sequences contain non-ACGT characters; the form accepts ACGT only.")
    lengths = [len(s) for s in inserts]

    updates = {}
    for row, name, insert in zip(row_ids, names, inserts):
        cells = {"B": insert}
        if name:  # the sheet is rewritten wholesale, so names must be re-emitted for both modes
            cells["A"] = name
        updates[row] = cells
    xlsx = write_mgf_form(base, updates, upstream, downstream, set_format_dna=(mode == "sequence list"),
                          layout=layout)
    del updates

    width = len(str(len(inserts)))
    csv_buf = io.StringIO()
    writer = csv.writer(csv_buf, lineterminator="\r\n")
    writer.writerow(["Name", "5' Flank", "Sequence", "3' Flank"])
    for i, (name, insert) in enumerate(zip(names, inserts), 1):
        writer.writerow([name or f"seq_{i:0{width}d}", upstream, insert, downstream])

    stem = output_stem(filename)
    return {
        "source": filename,
        "mode": mode,
        "count": len(inserts),
        "five_prime": upstream,
        "three_prime": downstream,
        "min_length": min(lengths),
        "max_length": max(lengths),
        "warnings": warnings_,
        "files": {stem + ".xlsx": xlsx, stem + ".csv": csv_buf.getvalue().encode("utf-8-sig")},
    }


def bundle(result):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in result["files"].items():
            zf.writestr(name, data)
    return output_stem(result["source"]) + ".zip", out.getvalue()


def summary(result):
    lines = [
        f"{result['source']} ({result['mode']}): {result['count']:,} sequences",
        f"  5' flank ({len(result['five_prime'])} bp): {result['five_prime']}",
        f"  3' flank ({len(result['three_prime'])} bp): {result['three_prime']}",
        f"  trimmed lengths: {result['min_length']}-{result['max_length']} bp",
    ]
    lines += ["  WARNING: " + w for w in result["warnings"]]
    return "\n".join(lines)


class Upload:
    """Assemble a file streamed from the Colab front-end and hold its parsed result.

    Colab's output frame is memory-limited: holding a whole 400k-row workbook (~40 MB of
    base64) or its ZIP there crashes the frame. So the page reads the file in small raw
    slices, each base64-encoded on its own. Each slice is appended to a spool file on the
    kernel's disk rather than to a buffer in RAM, and the workbook is then opened from
    that file, so a very large upload never sits in memory twice. The result stays on the
    kernel, where the notebook writes it out and hands it to the browser with Colab's own
    downloader, so the big bytes never pass back through the frame. Keyed by upload id;
    the front-end sends one file at a time, so slices arrive in order.
    """

    def __init__(self, template_loader=None, spool_dir=None):
        self._parts = {}      # upload_id -> [path, open handle, bytes written]
        self._results = {}    # upload_id -> (zip_name, zip_bytes)
        self._template_loader = template_loader
        self._spool_dir = spool_dir

    def _spool(self, upload_id, name):
        part = self._parts.get(upload_id)
        if part is None:
            import tempfile
            handle = tempfile.NamedTemporaryFile(
                prefix="ofp_upload_", suffix=Path(name).suffix, dir=self._spool_dir, delete=False)
            part = self._parts[upload_id] = [Path(handle.name), handle, 0]
        return part

    def _discard(self, upload_id):
        part = self._parts.pop(upload_id, None)
        if part is None:
            return
        path, handle, _ = part
        try:
            handle.close()
        finally:
            path.unlink(missing_ok=True)

    def receive(self, upload_id, name, index, total, chunk, is_last):
        part = self._spool(upload_id, name)
        if chunk:
            data = base64.b64decode(chunk, validate=True)
            part[1].write(data)
            part[2] += len(data)
        if not is_last:
            return {"ack": index, "bytes": part[2]}
        path, handle, size = part
        handle.flush()
        handle.close()
        try:
            result = parse_file(name, path, self._template_loader)
        finally:
            self._parts.pop(upload_id, None)
            path.unlink(missing_ok=True)
        zip_name, data = bundle(result)
        self._results[upload_id] = (zip_name, data)
        return {"ready": True, "name": zip_name, "bytes": len(data),
                "message": summary(result) + "\nZIP: " + ", ".join(result["files"])}

    def pop_result(self, upload_id):
        """Return (zip_name, zip_bytes) for the just-parsed upload and release it."""
        return self._results.pop(upload_id)

    def receive_json(self, upload_id, name, index, total, chunk, is_last):
        """receive(), with any error turned into a message the page can show."""
        try:
            return self.receive(upload_id, name, index, total, chunk, is_last)
        except ParseError as exc:
            self._discard(upload_id)
            return {"error": str(exc)}
        except MemoryError:
            self._discard(upload_id)
            return {"error": "This file is too large for the Colab runtime's memory. Split the "
                             "pool into smaller files, or run the parser on a high-RAM runtime."}
        except Exception as exc:  # surface unexpected problems instead of a silent hang
            self._discard(upload_id)
            return {"error": type(exc).__name__ + ": " + str(exc)}


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=f"Oligo flank parser {VERSION}")
    ap.add_argument("inputs", nargs="+")
    ap.add_argument("-o", "--out", default=".")
    ap.add_argument("--template", default=str(DEFAULT_TEMPLATE))
    args = ap.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    status = 0
    for path in map(Path, args.inputs):
        try:
            result = parse_file(path.name, path.read_bytes(), Path(args.template).read_bytes)
        except ParseError as exc:
            print(f"{path.name}: FAILED - {exc}")
            status = 1
            continue
        for name, data in result["files"].items():
            (out / name).write_bytes(data)
        print(summary(result))
    return status


if __name__ == "__main__":
    raise SystemExit(main())
