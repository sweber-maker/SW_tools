"""Split one large CSV or Excel file into evenly sized files.

Keeps the header row in every part, makes as few files as possible, and spreads the data
rows as evenly as it can (part sizes differ by at most one row) - the same plan the
original notebook used. Parts are written as loose files into an output folder, named
``<stem>_split_v<VERSION>_part_001_of_003.<ext>``.

Everything streams. A 400 MB workbook is never held in memory: the sheet is read straight
from its XML a row at a time, any shared-string table is spooled to disk and read back by
offset, and each part is written with xlsxwriter in constant-memory mode. Reading and
writing Google Drive lives in the notebook; this module only deals in local paths.
"""
import csv
import io
import re
import zipfile
from datetime import datetime, timedelta
from itertools import islice
from pathlib import Path

VERSION = "1.05"
MAX_ROWS_PER_FILE = 696_000        # data rows per part; the header does not count
EXCEL_MAX_DATA_ROWS = 1_048_575    # Excel's row limit minus the header row
RESULTS_SHEET = "Results"          # a tab with this name is split, whatever else is there
CSV_SUFFIXES = {".csv", ".tsv", ".txt"}
EXCEL_SUFFIXES = {".xlsx", ".xlsm"}
CHUNK = 16 * 1024 * 1024           # 16 MB
OUTPUT_FOLDER_SUFFIX = "_parsed"

NS_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_DIMENSION_RE = re.compile(rb'<dimension ref="[A-Z]+\d+(?::[A-Z]+(\d+))?"')
# Number formats Excel treats as dates: the built-in ranges, plus any custom code with a
# date or time placeholder outside quoted text.
_BUILTIN_DATE_FORMATS = set(range(14, 23)) | set(range(27, 37)) | set(range(45, 48)) | set(range(50, 59))
_DATE_CODE_RE = re.compile(r'(\[[^\]]*\])|("[^"]*")|([ymdhs])', re.I)
_EXCEL_EPOCH = datetime(1899, 12, 30)


class SplitError(ValueError):
    """The input cannot be split as asked."""


# --------------------------------------------------------------------------- the plan

def plan_split(total_rows, max_rows):
    """Fewest files under the limit; sizes differ by at most one row.

    Carried over unchanged from the original notebook, so a file split by this release is
    split the same way it always was.
    """
    if total_rows <= 0:
        raise SplitError("The file contains a header but no data rows.")
    if not isinstance(max_rows, int) or max_rows < 1:
        raise SplitError("Rows per file must be a positive whole number.")
    num_files = -(-total_rows // max_rows)
    base_rows, extra_rows = divmod(total_rows, num_files)
    rows_per_file = [base_rows + (1 if i < extra_rows else 0) for i in range(num_files)]
    assert max(rows_per_file) <= max_rows and sum(rows_per_file) == total_rows
    return rows_per_file


def part_name(stem, index, total, extension):
    padding = max(3, len(str(total)))
    return f"{stem}_split_v{VERSION}_part_{index:0{padding}d}_of_{total:0{padding}d}{extension}"


def output_folder(input_path, parent=None):
    """``<stem>_parsed`` beside the input, unless another parent is given."""
    input_path = Path(input_path)
    return Path(parent if parent is not None else input_path.parent) / (
        input_path.stem + OUTPUT_FOLDER_SUFFIX)


# --------------------------------------------------------------------------- xlsx reading

def _zip_source(blob):
    return str(blob) if isinstance(blob, (str, Path)) else io.BytesIO(blob)


def _sheet_paths(zf):
    workbook = zf.read("xl/workbook.xml").decode("utf-8")
    rels = zf.read("xl/_rels/workbook.xml.rels").decode("utf-8")
    targets = {m.group(1): m.group(2) for m in
               re.finditer(r'<Relationship [^>]*?Id="([^"]+)"[^>]*?Target="([^"]+)"', rels)}
    targets.update({m.group(2): m.group(1) for m in
                    re.finditer(r'<Relationship [^>]*?Target="([^"]+)"[^>]*?Id="([^"]+)"', rels)})
    import html
    paths = {}
    for m in re.finditer(r"<sheet\b[^>]*>", workbook):
        tag = m.group(0)
        name = html.unescape(re.search(r'name="([^"]*)"', tag).group(1))
        rid = re.search(r'r:id="([^"]+)"', tag).group(1)
        target = targets[rid].lstrip("/")
        paths[name] = target if target.startswith("xl/") else "xl/" + target
    return paths


def _is_date_1904(zf):
    try:
        return 'date1904="1"' in zf.read("xl/workbook.xml").decode("utf-8")
    except KeyError:
        return False


def _date_styles(zf):
    """Style indexes whose number format is a date or time, so serials can be converted."""
    try:
        xml = zf.read("xl/styles.xml").decode("utf-8")
    except KeyError:
        return set()
    custom = {}
    for m in re.finditer(r'<numFmt[^>]*numFmtId="(\d+)"[^>]*formatCode="([^"]*)"', xml):
        custom[int(m.group(1))] = m.group(2)
    cell_xfs = re.search(r"<cellXfs[^>]*>(.*?)</cellXfs>", xml, re.S)
    if not cell_xfs:
        return set()
    dates = set()
    for index, xf in enumerate(re.finditer(r"<xf\b[^>]*>", cell_xfs.group(1))):
        found = re.search(r'numFmtId="(\d+)"', xf.group(0))
        if not found:
            continue
        fmt_id = int(found.group(1))
        if fmt_id in _BUILTIN_DATE_FORMATS:
            dates.add(index)
        elif fmt_id in custom:
            code = custom[fmt_id]
            if any(m.group(3) for m in _DATE_CODE_RE.finditer(code)):
                dates.add(index)
    return dates


class _SharedStrings:
    """Random access to the shared-string table without keeping it in memory.

    A multi-million-row workbook's table is far too large for a Colab runtime, so the
    strings are streamed to a spool file once and read back by offset; only the offsets
    (8 bytes each) stay in RAM.
    """

    def __init__(self, zf, spool_dir=None):
        self._zf, self._spool_dir = zf, spool_dir
        self._path = self._handle = None
        self._offsets = None

    def _build(self):
        import array
        import tempfile
        import xml.etree.ElementTree as ET
        self._offsets = array.array("q", [0])
        try:
            info = self._zf.getinfo("xl/sharedStrings.xml")
        except KeyError:
            return
        spool = tempfile.NamedTemporaryFile(prefix="ofs_strings_", dir=self._spool_dir, delete=False)
        self._path = Path(spool.name)
        si_tag = f"{{{NS_MAIN}}}si"
        position = 0
        with spool:
            with self._zf.open(info) as handle:
                for _, elem in ET.iterparse(handle, events=("end",)):
                    if elem.tag != si_tag:
                        continue
                    data = "".join(elem.itertext()).encode("utf-8")
                    spool.write(data)
                    position += len(data)
                    self._offsets.append(position)
                    elem.clear()
        self._handle = self._path.open("rb")

    def __call__(self, index):
        if self._offsets is None:
            self._build()
        if not 0 <= index < len(self._offsets) - 1:
            return ""
        start, end = self._offsets[index], self._offsets[index + 1]
        self._handle.seek(start)
        return self._handle.read(end - start).decode("utf-8")

    def close(self):
        if self._handle is not None:
            self._handle.close()
            self._handle = None
        if self._path is not None:
            self._path.unlink(missing_ok=True)
            self._path = None


def _column_index(ref):
    number = 0
    for char in ref:
        if char.isdigit():
            break
        number = number * 26 + ord(char.upper()) - 64
    return number - 1


def _cell_value(cell, shared, date_styles, date_offset, v_tag, is_tag):
    kind = cell.get("t")
    if kind == "inlineStr":
        block = cell.find(is_tag)
        return "".join(block.itertext()) if block is not None else ""
    node = cell.find(v_tag)
    text = (node.text or "") if node is not None else ""
    if not text:
        return ""
    if kind == "s":
        return shared(int(text))
    if kind in ("str", "e"):
        return text
    if kind == "b":
        return text == "1"
    try:
        number = float(text)
    except ValueError:
        return text
    style = cell.get("s")
    if style is not None and int(style) in date_styles:
        return _EXCEL_EPOCH + timedelta(days=number + date_offset)
    return int(number) if number.is_integer() and abs(number) < 2 ** 53 else number


def iter_sheet_rows(zf, path, spool_dir=None):
    """Yield one list of cell values per row, streaming, releasing each row as it goes."""
    import xml.etree.ElementTree as ET
    shared = _SharedStrings(zf, spool_dir)
    date_styles = _date_styles(zf)
    date_offset = 1462 if _is_date_1904(zf) else 0
    row_tag, c_tag, v_tag, is_tag = (f"{{{NS_MAIN}}}{name}" for name in ("row", "c", "v", "is"))
    try:
        with zf.open(path) as handle:
            root = None
            for event, elem in ET.iterparse(handle, events=("start", "end")):
                if event == "start":
                    if root is None:
                        root = elem
                    continue
                if elem.tag != row_tag:
                    continue
                values = []
                for cell in elem:
                    if cell.tag != c_tag:
                        continue
                    index = _column_index(cell.get("r") or "")
                    if index < 0:
                        index = len(values)
                    while len(values) < index:
                        values.append("")
                    values.append(_cell_value(cell, shared, date_styles, date_offset, v_tag, is_tag))
                yield values
                elem.clear()
                if root is not None:
                    root.clear()        # drop finished rows so memory stays flat
    finally:
        shared.close()


def count_sheet_rows(zf, path):
    """Rows in a sheet, from its ``<dimension>`` if it has one, else by counting tags."""
    with zf.open(path) as handle:
        head = handle.read(4096)
    match = _DIMENSION_RE.search(head)
    if match:
        return int(match.group(1))
    rows, carry = 0, b""
    with zf.open(path) as handle:
        for block in iter(lambda: handle.read(CHUNK), b""):
            chunk = carry + block
            rows += chunk.count(b"<row ") + chunk.count(b"<row>")
            carry = chunk[-4:]          # shorter than the tag, so nothing is counted twice
    return rows


# --------------------------------------------------------------------------- splitting

def split_csv(input_path, out_dir, max_rows=MAX_ROWS_PER_FILE, progress=None):
    """Split a delimited text file. Two passes: count the rows, then write the parts."""
    input_path, out_dir = Path(input_path), Path(out_dir)
    say = progress or (lambda message: None)
    say("Counting rows...")
    with input_path.open("rb") as handle:
        header = handle.readline()
        if not header:
            raise SplitError("The file is empty.")
        if not header.endswith(b"\n"):
            header += b"\n"
        newlines, last, has_quotes = 0, b"\n", False
        while chunk := handle.read(CHUNK):
            newlines += chunk.count(b"\n")
            has_quotes = has_quotes or b'"' in chunk
            last = chunk[-1:]
    line_rows = newlines + (last != b"\n")

    # Splitting raw lines is only safe when no quoted field spans more than one line.
    # Quoted fields are rare in oligo lists; if any appear, count records with the csv module.
    if has_quotes:
        with input_path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.reader(handle)
            next(reader, None)
            total_rows = sum(1 for _ in reader)
        fast_path = total_rows == line_rows
        if not fast_path:
            say("Quoted multi-line fields found; using the slower csv-module path.")
    else:
        total_rows, fast_path = line_rows, True

    rows_per_file = plan_split(total_rows, max_rows)
    total_parts = len(rows_per_file)
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    if fast_path:
        with input_path.open("rb", buffering=CHUNK) as infile:
            infile.readline()           # skip the header
            for index, rows in enumerate(rows_per_file, start=1):
                target = out_dir / part_name(input_path.stem, index, total_parts, input_path.suffix.lower())
                lines = list(islice(infile, rows))
                if len(lines) != rows:
                    raise SplitError("The file ended earlier than expected while splitting.")
                if not lines[-1].endswith(b"\n"):
                    lines[-1] += b"\n"
                with target.open("wb") as out:
                    out.write(header)
                    out.write(b"".join(lines))
                written.append(target)
                say(f"Wrote {target.name}: {rows:,} data rows")
    else:
        with input_path.open("r", encoding="utf-8-sig", newline="") as infile:
            reader = csv.reader(infile)
            source_header = next(reader)
            for index, rows in enumerate(rows_per_file, start=1):
                target = out_dir / part_name(input_path.stem, index, total_parts, input_path.suffix.lower())
                with target.open("w", encoding="utf-8", newline="") as out:
                    writer = csv.writer(out)
                    writer.writerow(source_header)
                    writer.writerows(islice(reader, rows))
                written.append(target)
                say(f"Wrote {target.name}: {rows:,} data rows")
    return {"rows": total_rows, "parts": rows_per_file, "files": written, "kind": "csv"}


_XLSX_OPTIONS = {
    "constant_memory": True,        # stream rows to disk instead of holding the sheet in memory
    "strings_to_numbers": False,    # keep text such as "007" as text
    "strings_to_formulas": False,   # never turn text starting with "=" into a formula
    "strings_to_urls": False,       # don't turn web addresses into hyperlinks
    "default_date_format": "yyyy-mm-dd",
}


def split_excel(input_path, out_dir, max_rows=MAX_ROWS_PER_FILE, sheet_name=None,
                spool_dir=None, progress=None):
    """Split one worksheet of a workbook. Two streaming passes, so size costs time only.

    With no ``sheet_name``, a tab called "Results" is chosen if the workbook has one,
    otherwise the first tab. Every other tab is ignored, and a part holds only the tab
    that was split.
    """
    try:
        import xlsxwriter
    except ImportError:
        raise SplitError("Excel files need the xlsxwriter package: pip install xlsxwriter")
    input_path, out_dir = Path(input_path), Path(out_dir)
    say = progress or (lambda message: None)
    with zipfile.ZipFile(_zip_source(input_path)) as zf:
        sheets = _sheet_paths(zf)
        if not sheets:
            raise SplitError("That workbook has no worksheets.")
        def find(wanted):
            wanted = str(wanted).strip().lower()
            return next((name for name in sheets if name.strip().lower() == wanted), None)

        if sheet_name is not None:
            title = find(sheet_name)
            if title is None:
                raise SplitError(f"Sheet {sheet_name!r} not found. Sheets: {list(sheets)}")
        else:
            # A codon-optimisation workbook carries its sequences on a "Results" tab and a
            # header count on "Summary"; the Results tab is what anyone means to split.
            title = find(RESULTS_SHEET) or next(iter(sheets))
        if len(sheets) > 1:
            others = [name for name in sheets if name != title]
            say(f"Splitting the {title!r} tab; ignoring {', '.join(repr(n) for n in others)}. "
                f"Each part holds the {title!r} tab only.")
        path = sheets[title]

        say("Counting rows...")
        total_rows = max(0, count_sheet_rows(zf, path) - 1)        # minus the header
        cap = min(max_rows, EXCEL_MAX_DATA_ROWS)
        rows_per_file = plan_split(total_rows, cap)
        total_parts = len(rows_per_file)
        if max_rows > EXCEL_MAX_DATA_ROWS:
            say(f"Note: Excel files are capped at {EXCEL_MAX_DATA_ROWS:,} data rows each.")

        out_dir.mkdir(parents=True, exist_ok=True)
        written = []
        rows = iter_sheet_rows(zf, path, spool_dir)
        header = next(rows, None)
        if header is None:
            raise SplitError("The worksheet is empty.")
        say("Writing files...")
        for index, count in enumerate(rows_per_file, start=1):
            target = out_dir / part_name(input_path.stem, index, total_parts, ".xlsx")
            workbook = xlsxwriter.Workbook(str(target), _XLSX_OPTIONS)
            sheet = workbook.add_worksheet(title[:31])
            sheet.write_row(0, 0, header)
            number = 0
            for row in islice(rows, count):
                number += 1
                sheet.write_row(number, 0, row)
            workbook.close()
            if number != count:        # trailing blank rows counted in <dimension>
                say(f"  {target.name}: {number:,} rows (the sheet ended early)")
            written.append(target)
            say(f"Wrote {target.name}: {number:,} data rows")
        return {"rows": total_rows, "parts": rows_per_file, "files": written,
                "kind": "excel", "sheet": title}


def split_file(input_path, out_dir=None, max_rows=MAX_ROWS_PER_FILE, sheet_name=None,
               spool_dir=None, progress=None):
    """Split a CSV or Excel file into ``<stem>_parsed`` beside it, or into ``out_dir``."""
    input_path = Path(input_path)
    suffix = input_path.suffix.lower()
    folder = Path(out_dir) if out_dir is not None else output_folder(input_path)
    if suffix in EXCEL_SUFFIXES:
        result = split_excel(input_path, folder, max_rows, sheet_name, spool_dir, progress)
    elif suffix in CSV_SUFFIXES:
        result = split_csv(input_path, folder, max_rows, progress)
    elif suffix == ".xls":
        raise SplitError("The old .xls format is not supported. Save it as .xlsx and try again.")
    else:
        raise SplitError("The input must be .csv, .tsv, .txt, .xlsx or .xlsm.")
    result["source"] = input_path.name
    result["folder"] = folder
    return result


def summary(result):
    sizes = result["parts"]
    spread = f"{min(sizes):,}" if min(sizes) == max(sizes) else f"{min(sizes):,}-{max(sizes):,}"
    lines = [f"{result['source']}: {result['rows']:,} data rows"
             + (f" on sheet '{result['sheet']}'" if result.get("sheet") else ""),
             f"  {len(sizes)} file(s) of {spread} rows each, into {Path(result['folder']).name}/"]
    lines += [f"    {path.name}" for path in result["files"][:10]]
    if len(result["files"]) > 10:
        lines.append(f"    ... and {len(result['files']) - 10} more")
    return "\n".join(lines)


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=f"Oligo file splitter {VERSION}")
    ap.add_argument("inputs", nargs="+")
    ap.add_argument("-o", "--out", default=None, help="output folder (default <stem>_parsed)")
    ap.add_argument("-n", "--rows", type=int, default=MAX_ROWS_PER_FILE)
    ap.add_argument("--sheet", default=None,
                    help=f"worksheet to split (default: {RESULTS_SHEET!r} if present, else the first)")
    args = ap.parse_args(argv)
    status = 0
    for name in args.inputs:
        try:
            result = split_file(name, args.out, args.rows, args.sheet, progress=print)
        except SplitError as exc:
            print(f"{name}: FAILED - {exc}")
            status = 1
            continue
        print(summary(result))
    return status


if __name__ == "__main__":
    raise SystemExit(main())
