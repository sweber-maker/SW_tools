"""Oligo flank table parser.

Finds the sequence column in an uploaded table (the column whose entries are only
A/C/G/T), detects the 5' and 3' flanks shared by every sequence, trims them, and writes
the table back with every other column untouched. The trimmed sequence replaces the
original in its own cell, and two new columns at the right edge carry the 5' and 3'
flank, repeated on every sequence row.
"""
import base64
import csv
import io
import re
from pathlib import Path

VERSION = "1.01"
SUFFIX = "_flanks_v" + VERSION
DNA = set("ACGT")
MIN_SEQUENCE_BP = 8          # shorter all-ACGT cells (e.g. a well row "A") are not sequences
MIN_FLANK_BP = 20
TEXT_EXTENSIONS = {".csv", ".tsv", ".txt"}
EXCEL_EXTENSIONS = {".xlsx", ".xlsm"}
FIVE_HEADER = "5' Flank"
THREE_HEADER = "3' Flank"
MGF_SHEETS = {"Order design and details", "Sequence Input"}


class ParseError(ValueError):
    """A problem with the upload that the user can fix."""


# --------------------------------------------------------------------------- sequences

def clean_sequence(value):
    if value is None:
        return ""
    return re.sub(r"\s+", "", str(value)).upper()


def is_sequence(value):
    s = clean_sequence(value)
    return len(s) >= MIN_SEQUENCE_BP and set(s) <= DNA


def _is_blank(value):
    return value is None or str(value).strip() == ""


def column_letter(index):
    """0-based column index -> spreadsheet letters (0 -> A)."""
    letters = ""
    index += 1
    while index:
        index, rem = divmod(index - 1, 26)
        letters = chr(65 + rem) + letters
    return letters


def scan_column(values):
    """Classify one column. Returns (sequence_row_indexes, first_problem or None).

    Non-blank cells above the first sequence are header rows. Below it, every non-blank
    cell must be an A/C/G/T sequence; blank cells are allowed and left alone.
    """
    rows, problem = [], None
    for i, value in enumerate(values):
        if _is_blank(value):
            continue
        if is_sequence(value):
            rows.append(i)
        elif rows:
            problem = (i, str(value))
            break
    return rows, problem


def find_sequence_column(tables):
    """tables: {table_name: list of row lists}. Picks the (table, column) holding the sequences.

    A column qualifies when it has at least two sequences and nothing but A/C/G/T
    sequences below its header. The one with the most sequences wins (ties: most bases).
    """
    candidates, near = [], []
    for table, rows in tables.items():
        width = max((len(r) for r in rows), default=0)
        for col in range(width):
            values = [r[col] if col < len(r) else None for r in rows]
            seq_rows, problem = scan_column(values)
            if len(seq_rows) < 2:
                continue
            if problem:
                near.append((len(seq_rows), table, col, problem))
                continue
            bases = sum(len(clean_sequence(values[i])) for i in seq_rows)
            candidates.append((len(seq_rows), bases, table, col, seq_rows))
    if not candidates:
        message = "No column containing only A/C/G/T sequences was found."
        if near:
            count, table, col, (row, value) = max(near)
            where = (f"'{table}' " if len(tables) > 1 else "") + f"column {column_letter(col)}"
            message += (f" Closest: {where} has {count} sequences but row {row + 1} holds "
                        f"'{value[:40]}', which is not an A/C/G/T sequence.")
        raise ParseError(message)
    candidates.sort(key=lambda c: (c[0], c[1]), reverse=True)
    best = candidates[0]
    if len(candidates) > 1 and candidates[1][:2] == best[:2]:
        other = candidates[1]
        raise ParseError(
            f"Two columns look equally like the sequence column ({column_letter(best[3])} and "
            f"{column_letter(other[3])}). Remove one and resubmit.")
    return best[2], best[3], best[4]


def _common_prefix_len(strings):
    shortest = min(strings, key=len)
    for i, ch in enumerate(shortest):
        if any(s[i] != ch for s in strings):
            return i
    return len(shortest)


def find_flanks(sequences):
    """5' flank = longest shared prefix; 3' flank = longest shared suffix of what remains."""
    if len(sequences) < 2:
        raise ParseError("Need at least two sequences to find shared flanks.")
    five = sequences[0][:_common_prefix_len(sequences)]
    rest = [s[len(five):] for s in sequences]
    n3 = _common_prefix_len([s[::-1] for s in rest])
    three = rest[0][len(rest[0]) - n3:] if n3 else ""
    inserts = [s[:len(s) - n3] if n3 else s for s in rest]
    empty = [i for i, s in enumerate(inserts) if not s]
    if empty:
        raise ParseError(f"{len(empty)} sequence(s) would be entirely flank (for example a "
                         "duplicate of a shorter sequence), so the flanks cannot be separated.")
    return five, three, inserts


# --------------------------------------------------------------------------- readers/writers

def _decode(blob):
    bom = blob.startswith(b"\xef\xbb\xbf")
    return blob.decode("utf-8-sig", errors="replace"), bom


def _delimiter(ext, text):
    if ext == ".tsv":
        return "\t"
    if ext == ".csv":
        return ","
    sample = "\n".join(text.splitlines()[:50])
    counts = {d: sample.count(d) for d in ("\t", ",", ";")}
    best = max(counts, key=counts.get)
    return best if counts[best] else "\t"


def _label_row(seq_rows, values):
    """The header row is the row just above the first sequence, if it holds a header."""
    row = seq_rows[0] - 1
    return row if row >= 0 and not _is_blank(values[row]) else None


def parse_text_table(ext, blob):
    text, bom = _decode(blob)
    newline = "\r\n" if "\r\n" in text else "\n"
    delim = _delimiter(ext, text)
    rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=delim))
    _, col, seq_rows = find_sequence_column({"table": rows})
    values = [r[col] if col < len(r) else None for r in rows]
    five, three, inserts = find_flanks([clean_sequence(values[i]) for i in seq_rows])
    width = max(len(r) for r in rows)
    header = _label_row(seq_rows, values)
    if header is not None:
        rows[header] += [""] * (width - len(rows[header])) + [FIVE_HEADER, THREE_HEADER]
    for i, insert in zip(seq_rows, inserts):
        rows[i][col] = insert
        rows[i] += [""] * (width - len(rows[i])) + [five, three]
    out = io.StringIO()
    csv.writer(out, delimiter=delim, lineterminator=newline).writerows(rows)
    data = out.getvalue().encode("utf-8-sig" if bom else "utf-8")
    return {"table": None, "column": col, "header": values[header] if header is not None else "",
            "flank_columns": (width, width + 1), "seq_rows": seq_rows,
            "five_prime": five, "three_prime": three, "inserts": inserts, "data": data}


def parse_excel_table(ext, blob):
    try:
        import openpyxl
    except ImportError as exc:  # pragma: no cover
        raise ParseError("openpyxl is needed to read .xlsx files.") from exc
    try:
        wb = openpyxl.load_workbook(io.BytesIO(blob), keep_vba=(ext == ".xlsm"))
    except Exception as exc:
        raise ParseError(f"Could not open this workbook ({exc}).") from exc
    if MGF_SHEETS <= set(wb.sheetnames):
        raise ParseError("This is an MGF submission form. Use the Oligo flank parser for forms; "
                         "this tool is for plain tables.")
    tables = {ws.title: [list(r) for r in ws.iter_rows(values_only=True)] for ws in wb.worksheets}
    sheet, col, seq_rows = find_sequence_column(tables)
    ws = wb[sheet]
    values = [r[col] if col < len(r) else None for r in tables[sheet]]
    five, three, inserts = find_flanks([clean_sequence(values[i]) for i in seq_rows])
    width = ws.max_column
    header = _label_row(seq_rows, values)
    if header is not None:
        ws.cell(header + 1, width + 1, FIVE_HEADER)
        ws.cell(header + 1, width + 2, THREE_HEADER)
    for i, insert in zip(seq_rows, inserts):
        ws.cell(i + 1, col + 1).value = insert
        ws.cell(i + 1, width + 1, five)
        ws.cell(i + 1, width + 2, three)
    out = io.BytesIO()
    wb.save(out)
    return {"table": sheet if len(wb.sheetnames) > 1 else None, "column": col,
            "header": values[header] if header is not None else "",
            "flank_columns": (width, width + 1), "seq_rows": seq_rows,
            "five_prime": five, "three_prime": three, "inserts": inserts, "data": out.getvalue()}


# --------------------------------------------------------------------------- pipeline

def output_name(filename):
    path = Path(filename)
    return path.stem + SUFFIX + path.suffix.lower()


def parse_file(filename, blob):
    ext = Path(filename).suffix.lower()
    if ext in EXCEL_EXTENSIONS:
        result = parse_excel_table(ext, blob)
    elif ext in TEXT_EXTENSIONS:
        result = parse_text_table(ext, blob)
    else:
        raise ParseError("Unsupported file type. Use .csv, .tsv, .txt, .xlsx or .xlsm.")
    warnings_ = []
    for label, flank in (("5'", result["five_prime"]), ("3'", result["three_prime"])):
        if not flank:
            warnings_.append(f"No shared {label} flank was found; that flank column is empty.")
        elif len(flank) < MIN_FLANK_BP:
            warnings_.append(f"{label} flank is only {len(flank)} bp.")
    lengths = [len(s) for s in result["inserts"]]
    result.update(source=filename, output=output_name(filename), count=len(lengths),
                  min_length=min(lengths), max_length=max(lengths), warnings=warnings_)
    return result


def summary(result):
    col = column_letter(result["column"])
    where = (f"sheet '{result['table']}', " if result["table"] else "") + f"column {col}"
    if result["header"]:
        where += f" ('{result['header']}')"
    five_col, three_col = (column_letter(c) for c in result["flank_columns"])
    lines = [
        f"{result['source']}: {result['count']:,} sequences in {where}",
        f"  5' flank ({len(result['five_prime'])} bp) -> column {five_col}: {result['five_prime']}",
        f"  3' flank ({len(result['three_prime'])} bp) -> column {three_col}: {result['three_prime']}",
        f"  trimmed sequences ({result['min_length']}-{result['max_length']} bp) stay in column {col}",
        f"  output: {result['output']}",
    ]
    lines += ["  WARNING: " + w for w in result["warnings"]]
    return "\n".join(lines)


class Upload:
    """Reassemble a file streamed from Colab in small slices and hold its parsed result.

    The memory-limited output frame never holds the whole upload or the result: slices
    are decoded into a kernel-side buffer, and the notebook writes the output to /content
    and serves it with Colab's own downloader.
    """

    def __init__(self):
        self._parts = {}
        self._results = {}

    def receive(self, upload_id, name, index, total, chunk, is_last):
        buf = self._parts.setdefault(upload_id, bytearray())
        if chunk:
            buf += base64.b64decode(chunk, validate=True)
        if not is_last:
            return {"ack": index, "bytes": len(buf)}
        self._parts.pop(upload_id, None)
        result = parse_file(name, bytes(buf))
        self._results[upload_id] = (result["output"], result["data"])
        return {"ready": True, "name": result["output"], "bytes": len(result["data"]),
                "message": summary(result)}

    def pop_result(self, upload_id):
        return self._results.pop(upload_id)

    def receive_json(self, upload_id, name, index, total, chunk, is_last):
        try:
            return self.receive(upload_id, name, index, total, chunk, is_last)
        except ParseError as exc:
            self._parts.pop(upload_id, None)
            return {"error": str(exc)}
        except Exception as exc:
            self._parts.pop(upload_id, None)
            return {"error": type(exc).__name__ + ": " + str(exc)}


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=f"Oligo flank table parser {VERSION}")
    ap.add_argument("inputs", nargs="+")
    ap.add_argument("-o", "--out", default=".")
    args = ap.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    status = 0
    for path in map(Path, args.inputs):
        try:
            result = parse_file(path.name, path.read_bytes())
        except ParseError as exc:
            print(f"{path.name}: FAILED - {exc}")
            status = 1
            continue
        (out / result["output"]).write_bytes(result["data"])
        print(summary(result))
    return status


if __name__ == "__main__":
    raise SystemExit(main())
