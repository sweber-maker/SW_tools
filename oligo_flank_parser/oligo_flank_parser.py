"""Oligo flank parser for the Twist Multiplexed Gene Fragments (MGF) submission form.

Finds the shared 5' and 3' constant flanks of a sequence list, trims them from every
sequence, and writes:

* ``<stem>_parsed_v<VERSION>.xlsx`` - the MGF submission form with the flanks in
  'Order design and details'!D14 / D17 and the trimmed sequences in 'Sequence Input'!B.
* ``<stem>_parsed_v<VERSION>.csv`` - Name, 5' Flank, Sequence, 3' Flank.

Accepted inputs: a filled MGF submission form (.xlsx), or a plain sequence list in
.csv/.tsv, .xlsx, FASTA or .txt. A plain list is placed into the blank MGF template.

The form is edited at the XML level so its formulas, dropdowns, protection and images
are kept exactly as Twist ships them.
"""
import csv
import html
import io
import os
import re
import zipfile
from pathlib import Path

VERSION = "1.01"
SUFFIX = "_parsed_v" + VERSION
ORDER_SHEET = "Order design and details"
SEQUENCE_SHEET = "Sequence Input"
FIRST_SEQUENCE_ROW = 3
MAX_SEQUENCES = 696000
MIN_FLANK_BP = 20
UPSTREAM_CELL = "D14"
DOWNSTREAM_CELL = "D17"
FORMAT_CELL = "D10"
IUPAC_DNA = set("ACGTRYSWKMBDHVN")
STRICT_DNA = set("ACGT")
TEXT_EXTENSIONS = {".csv", ".tsv", ".txt", ".fasta", ".fa", ".fna", ".fas", ".seq"}
EXCEL_EXTENSIONS = {".xlsx", ".xlsm"}
TEMPLATE_NAME = "MGF_SubmissionForm_Mar_2026.xlsx"
_HERE = Path(__file__).resolve().parent if "__file__" in globals() else Path.cwd()
DEFAULT_TEMPLATE = _HERE / "templates" / TEMPLATE_NAME

NS_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_CELL_RE = re.compile(r'<c r="([A-Z]+)(\d+)"([^>]*?)(?:/>|>(.*?)</c>)', re.S)
_ROW_RE = re.compile(r'<row r="(\d+)"([^>]*)>(.*?)</row>', re.S)
_T_RE = re.compile(r"<t(?:\s[^>]*)?>(.*?)</t>", re.S)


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


def parse_excel_list(blob):
    import openpyxl
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        wb = openpyxl.load_workbook(io.BytesIO(blob), read_only=True, data_only=True)
    try:
        for ws in wb.worksheets:
            records = [r for r in (_row_to_record(row) for row in ws.iter_rows(values_only=True)) if r]
            if records:
                return records
    finally:
        wb.close()
    return []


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
    try:
        xml = zf.read("xl/sharedStrings.xml").decode("utf-8")
    except KeyError:
        return []
    return [html.unescape("".join(_T_RE.findall(si)))
            for si in re.findall(r"<si>(.*?)</si>", xml, re.S)]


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
        with zipfile.ZipFile(io.BytesIO(blob)) as zf:
            names = _sheet_paths(zf)
    except (zipfile.BadZipFile, KeyError):
        return False
    return ORDER_SHEET in names and SEQUENCE_SHEET in names


def read_mgf_form(blob):
    """Return (records keyed by row, existing upstream, existing downstream, format)."""
    with zipfile.ZipFile(io.BytesIO(blob)) as zf:
        paths = _sheet_paths(zf)
        shared = _shared_strings(zf)
        order = zf.read(paths[ORDER_SHEET]).decode("utf-8")
        seq_xml = zf.read(paths[SEQUENCE_SHEET]).decode("utf-8")
    order_vals = {}
    for m in _CELL_RE.finditer(order):
        ref = m.group(1) + m.group(2)
        if ref in (UPSTREAM_CELL, DOWNSTREAM_CELL, FORMAT_CELL):
            order_vals[ref] = _cell_value(m.group(3), m.group(4), shared).strip()
    rows = {}
    for m in _CELL_RE.finditer(seq_xml):
        col, row = m.group(1), int(m.group(2))
        if col in ("A", "B") and row >= FIRST_SEQUENCE_ROW:
            value = _cell_value(m.group(3), m.group(4), shared).strip()
            if value:
                rows.setdefault(row, ["", ""])[col == "B"] = value
    records = {r: (name, clean_sequence(seq)) for r, (name, seq) in sorted(rows.items()) if seq}
    orphans = [r for r, (name, seq) in rows.items() if name and not seq]
    if orphans:
        raise ParseError(f"Sequence Input row {min(orphans)} has a name but no sequence "
                         f"({len(orphans)} affected).")
    return (records, clean_sequence(order_vals.get(UPSTREAM_CELL)),
            clean_sequence(order_vals.get(DOWNSTREAM_CELL)), order_vals.get(FORMAT_CELL, ""))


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


def write_mgf_form(base_blob, sequence_updates, upstream, downstream, set_format_dna=False):
    with zipfile.ZipFile(io.BytesIO(base_blob)) as zf:
        paths = _sheet_paths(zf)
        replaced = {
            paths[SEQUENCE_SHEET]: _drop_cached_results(_rewrite_rows(
                zf.read(paths[SEQUENCE_SHEET]).decode("utf-8"), sequence_updates, {"A": "61", "B": "62"})),
            "xl/workbook.xml": _force_recalc(zf.read("xl/workbook.xml").decode("utf-8")),
        }
        order_updates = {14: {"D": upstream}, 17: {"D": downstream}}
        if set_format_dna:
            order_updates[10] = {"D": "DNA"}
        replaced[paths[ORDER_SHEET]] = _drop_cached_results(
            _rewrite_rows(zf.read(paths[ORDER_SHEET]).decode("utf-8"), order_updates))
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
            for info in zf.infolist():
                data = replaced[info.filename].encode("utf-8") if info.filename in replaced else zf.read(info)
                dst.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)
    return out.getvalue()


# --------------------------------------------------------------------------- pipeline

def output_stem(filename):
    return Path(filename).stem + SUFFIX


def parse_file(filename, blob, template_loader=None):
    """Parse one upload. Returns a dict with result data, files and warnings."""
    ext = Path(filename).suffix.lower()
    warnings_ = []
    if ext in EXCEL_EXTENSIONS and is_mgf_form(blob):
        mode = "MGF form"
        rows, old_up, old_down, fmt = read_mgf_form(blob)
        if fmt.upper() == "AA":
            raise ParseError("This form is set to AA variant sequences. The flank parser only "
                             "handles DNA; set 'DNA or AA' to DNA and resubmit.")
        if not rows:
            raise ParseError("No sequences found in column B of the 'Sequence Input' tab.")
        row_ids = list(rows)
        names = [rows[r][0] for r in row_ids]
        seqs = [rows[r][1] for r in row_ids]
        base = blob
    elif ext in EXCEL_EXTENSIONS or ext in TEXT_EXTENSIONS:
        mode = "sequence list"
        if ext in EXCEL_EXTENSIONS:
            records = parse_excel_list(blob)
        else:
            records = parse_text_list(blob.decode("utf-8-sig", errors="replace"))
        if not records:
            raise ParseError("No DNA sequences were found in this file.")
        names = [n for n, _ in records]
        seqs = [s for _, s in records]
        row_ids = list(range(FIRST_SEQUENCE_ROW, FIRST_SEQUENCE_ROW + len(seqs)))
        old_up = old_down = ""
        if template_loader is None:
            template_loader = DEFAULT_TEMPLATE.read_bytes
        base = template_loader()
    else:
        raise ParseError("Unsupported file type. Use .xlsx, .csv, .tsv, .txt or FASTA.")

    if len(seqs) > MAX_SEQUENCES:
        raise ParseError(f"{len(seqs):,} sequences exceeds the form limit of {MAX_SEQUENCES:,}.")
    five, three, inserts = find_flanks(seqs)
    if old_up or old_down:
        warnings_.append("The form already had flanks; the detected shared sequence was added "
                         "inside them so each full oligo is unchanged.")
    upstream, downstream = old_up + five, three + old_down
    for label, flank in (("5'", upstream), ("3'", downstream)):
        if len(flank) < MIN_FLANK_BP:
            warnings_.append(f"{label} flank is {len(flank)} bp; the form requires {MIN_FLANK_BP}+ bp.")
    if any(not set(s) <= STRICT_DNA for s in inserts + [upstream, downstream]):
        warnings_.append("Some sequences contain non-ACGT characters; the form accepts ACGT only.")
    lengths = [len(s) for s in inserts]

    updates = {}
    for row, name, insert in zip(row_ids, names, inserts):
        cells = {"B": insert}
        if mode == "sequence list" and name:
            cells["A"] = name
        updates[row] = cells
    xlsx = write_mgf_form(base, updates, upstream, downstream, set_format_dna=(mode == "sequence list"))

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
