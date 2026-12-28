"""Tests for the oligo file splitter.

Run: python3 -m unittest discover -s tests
"""
import csv
import json
import shutil
import sys
import tempfile
import types
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import oligo_file_splitter as ofs  # noqa: E402

try:
    import openpyxl
except ImportError:                 # pragma: no cover
    openpyxl = None


class RateLimited(Exception):
    """What the Drive API raises when Colab's shared per-minute quota is spent."""

    resp = types.SimpleNamespace(status=403)

    def __str__(self):
        return ('<HttpError 403 ... returned "Quota exceeded for quota metric \'Queries\'">'
                " reason: rateLimitExceeded")


class SplitterTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)

    # ------------------------------------------------------------------ helpers
    def csv_file(self, rows, name="pool.csv", header="name,sequence\n"):
        path = self.folder / name
        with path.open("w", newline="") as handle:
            handle.write(header)
            for i in range(rows):
                handle.write(f"oligo_{i:05d},{'ACGT' * (i % 3 + 1)}\n")
        return path

    def excel_file(self, rows, name="pool.xlsx", sheets=("Oligos",)):
        workbook = openpyxl.Workbook()
        workbook.remove(workbook.active)
        for title in sheets:
            sheet = workbook.create_sheet(title)
            sheet.append(["Name", "Sequence", "Length", "Ordered"])
            for i in range(rows):
                sheet.append([f"oligo_{i:05d}", "ACGT" * (i % 3 + 1), 4 * (i % 3 + 1),
                              date(2026, 1, 1 + i % 28)])
        path = self.folder / name
        workbook.save(path)
        return path

    def read_part(self, path):
        sheet = openpyxl.load_workbook(path).active
        return [[cell.value for cell in row] for row in sheet.iter_rows()]

    # ------------------------------------------------------------------ the plan
    def test_split_plan_is_even_complete_and_minimal(self):
        """Fewest files, nothing over the cap, sizes differing by at most one row."""
        for total, cap in [(10, 4), (696_000, 696_000), (696_001, 696_000),
                           (1_500_000, 696_000), (4_000_000, 696_000), (3, 5)]:
            sizes = ofs.plan_split(total, cap)
            self.assertEqual(sum(sizes), total)
            self.assertLessEqual(max(sizes), cap)
            self.assertLessEqual(max(sizes) - min(sizes), 1)
            self.assertEqual(len(sizes), -(-total // cap))

    def test_plan_matches_the_original_notebook(self):
        self.assertEqual(ofs.plan_split(1_500_000, 696_000), [500_000] * 3)
        self.assertEqual(ofs.plan_split(10, 4), [4, 3, 3])

    def test_empty_input_is_refused(self):
        with self.assertRaises(ofs.SplitError):
            ofs.plan_split(0, 10)
        with self.assertRaises(ofs.SplitError):
            ofs.split_file(self.csv_file(0), self.folder / "out")

    # ------------------------------------------------------------------ naming
    def test_parts_carry_the_source_stem_and_version(self):
        result = ofs.split_file(self.csv_file(10), max_rows=4)
        self.assertEqual([p.name for p in result["files"]],
                         [f"pool_split_v{ofs.VERSION}_part_{i:03d}_of_003.csv" for i in (1, 2, 3)])

    def test_output_folder_sits_beside_the_input(self):
        source = self.csv_file(5)
        result = ofs.split_file(source, max_rows=2)
        self.assertEqual(result["folder"], source.parent / "pool_parsed")
        self.assertTrue(result["folder"].is_dir())

    def test_old_xls_is_refused_with_advice(self):
        (self.folder / "old.xls").write_bytes(b"\xd0\xcf\x11\xe0")
        with self.assertRaises(ofs.SplitError) as caught:
            ofs.split_file(self.folder / "old.xls")
        self.assertIn(".xlsx", str(caught.exception))

    # ------------------------------------------------------------------ CSV
    def test_csv_parts_keep_the_header_and_every_row_once(self):
        source = self.csv_file(1000)
        result = ofs.split_file(source, max_rows=300)
        self.assertEqual(result["parts"], [250, 250, 250, 250])
        seen = []
        for path in result["files"]:
            with path.open(newline="") as handle:
                rows = list(csv.reader(handle))
            self.assertEqual(rows[0], ["name", "sequence"])
            seen.extend(row[0] for row in rows[1:])
        self.assertEqual(seen, [f"oligo_{i:05d}" for i in range(1000)])

    def test_csv_without_a_trailing_newline_keeps_its_last_row(self):
        path = self.folder / "tail.csv"
        path.write_text("name,sequence\na,ACGT\nb,TTTT")
        result = ofs.split_file(path, max_rows=1)
        self.assertEqual(result["rows"], 2)
        self.assertEqual(Path(result["files"][-1]).read_text(), "name,sequence\nb,TTTT\n")

    def test_quoted_multiline_fields_use_the_csv_module_path(self):
        path = self.folder / "quoted.csv"
        with path.open("w", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["name", "note"])
            writer.writerow(["a", "line one\nline two"])
            writer.writerow(["b", "plain"])
            writer.writerow(["c", "another\nwrapped"])
        result = ofs.split_file(path, max_rows=2)
        self.assertEqual(result["rows"], 3)
        rows = []
        for part in result["files"]:
            with part.open(newline="") as handle:
                rows.extend(list(csv.reader(handle))[1:])
        self.assertEqual(rows, [["a", "line one\nline two"], ["b", "plain"],
                                ["c", "another\nwrapped"]])

    def test_tsv_keeps_its_own_extension(self):
        path = self.folder / "pool.tsv"
        path.write_text("name\tseq\na\tACGT\nb\tTTTT\n")
        result = ofs.split_file(path, max_rows=1)
        self.assertTrue(all(p.suffix == ".tsv" for p in result["files"]))

    # ------------------------------------------------------------------ Excel
    @unittest.skipIf(openpyxl is None, "openpyxl is not installed")
    def test_excel_parts_keep_the_header_values_and_order(self):
        source = self.excel_file(100)
        result = ofs.split_file(source, max_rows=40)
        self.assertEqual(result["parts"], [34, 33, 33])
        names = []
        for path in result["files"]:
            rows = self.read_part(path)
            self.assertEqual(rows[0], ["Name", "Sequence", "Length", "Ordered"])
            names.extend(row[0] for row in rows[1:])
        self.assertEqual(names, [f"oligo_{i:05d}" for i in range(100)])

    @unittest.skipIf(openpyxl is None, "openpyxl is not installed")
    def test_excel_keeps_text_numbers_and_dates_apart(self):
        source = self.excel_file(3)
        result = ofs.split_file(source, max_rows=10)
        first = self.read_part(result["files"][0])[1]
        self.assertEqual(first[0], "oligo_00000")
        self.assertEqual(first[2], 4)                       # a number, not "4"
        self.assertEqual(str(first[3])[:10], "2026-01-01")  # a date, not a serial number

    @unittest.skipIf(openpyxl is None, "openpyxl is not installed")
    def test_a_results_tab_wins_over_the_first_tab(self):
        """A codon-opt workbook is Summary + Results; Results is what must be split."""
        source = self.excel_file(10, sheets=("Summary", "Results"))
        result = ofs.split_file(source, self.folder / "r", max_rows=4)
        self.assertEqual(result["sheet"], "Results")
        for path in result["files"]:
            book = openpyxl.load_workbook(path)
            self.assertEqual(book.sheetnames, ["Results"])   # no Summary in the output
        messages = []
        ofs.split_file(source, self.folder / "r2", max_rows=100, progress=messages.append)
        self.assertIn("ignoring 'Summary'", " ".join(messages))

    @unittest.skipIf(openpyxl is None, "openpyxl is not installed")
    def test_without_a_results_tab_the_first_tab_is_split(self):
        source = self.excel_file(10, sheets=("Plate 1", "Plate 2"))
        self.assertEqual(ofs.split_file(source, self.folder / "p", max_rows=100)["sheet"],
                         "Plate 1")

    @unittest.skipIf(openpyxl is None, "openpyxl is not installed")
    def test_a_named_sheet_can_be_chosen(self):
        source = self.excel_file(10, sheets=("Summary", "Results"))
        default = ofs.split_file(source, self.folder / "a", max_rows=100, sheet_name="Summary")
        self.assertEqual(default["sheet"], "Summary")       # named explicitly, so it wins
        chosen = ofs.split_file(source, self.folder / "b", max_rows=100, sheet_name="results")
        self.assertEqual(chosen["sheet"], "Results")        # by name, case-insensitively
        self.assertEqual(openpyxl.load_workbook(chosen["files"][0]).active.title, "Results")
        with self.assertRaises(ofs.SplitError):
            ofs.split_file(source, self.folder / "c", sheet_name="Nope")

    @unittest.skipIf(openpyxl is None, "openpyxl is not installed")
    def test_excel_with_a_shared_string_table_reads_the_same(self):
        """Excel-saved workbooks use sharedStrings.xml; the spooled reader must handle it."""
        source = self.excel_file(5)
        import zipfile
        with zipfile.ZipFile(source) as zf:
            self.assertNotIn("xl/sharedStrings.xml", zf.namelist())   # openpyxl writes inline
        shared = self.folder / "shared.xlsx"
        self.rewrite_with_shared_strings(source, shared)
        with zipfile.ZipFile(shared) as zf:
            self.assertIn("xl/sharedStrings.xml", zf.namelist())
        result = ofs.split_file(shared, self.folder / "shared_out", max_rows=10)
        rows = self.read_part(result["files"][0])
        self.assertEqual(rows[0][0], "Name")
        self.assertEqual(rows[1][0], "oligo_00000")

    def rewrite_with_shared_strings(self, source, target):
        """Rebuild a workbook the way Excel saves one: strings in a shared table."""
        import re
        import zipfile
        with zipfile.ZipFile(source) as zf:
            names = zf.namelist()
            blobs = {name: zf.read(name) for name in names}
        sheet = [n for n in names if n.startswith("xl/worksheets/sheet")][0]
        xml = blobs[sheet].decode("utf-8")
        table = []

        def swap(match):
            text = re.search(r"<t[^>]*>(.*?)</t>", match.group(0), re.S)
            if text is None:
                return match.group(0)
            value = text.group(1)
            if value not in table:
                table.append(value)
            attrs = match.group(1).replace('t="inlineStr"', 't="s"')
            return f"<c{attrs}><v>{table.index(value)}</v></c>"

        xml = re.sub(r'<c([^>]*t="inlineStr"[^>]*)>.*?</c>', swap, xml, flags=re.S)
        blobs[sheet] = xml.encode("utf-8")
        strings = "".join(f"<si><t>{value}</t></si>" for value in table)
        blobs["xl/sharedStrings.xml"] = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            f'count="{len(table)}" uniqueCount="{len(table)}">{strings}</sst>').encode("utf-8")
        rels = blobs["xl/_rels/workbook.xml.rels"].decode("utf-8").replace(
            "</Relationships>",
            '<Relationship Id="rIdSS" Type="http://schemas.openxmlformats.org/officeDocument'
            '/2006/relationships/sharedStrings" Target="sharedStrings.xml"/></Relationships>')
        blobs["xl/_rels/workbook.xml.rels"] = rels.encode("utf-8")
        content = blobs["[Content_Types].xml"].decode("utf-8").replace(
            "</Types>",
            '<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxml'
            'formats-officedocument.spreadsheetml.sharedStrings+xml"/></Types>')
        blobs["[Content_Types].xml"] = content.encode("utf-8")
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as out:
            for name in list(blobs):
                out.writestr(name, blobs[name])

    @unittest.skipIf(openpyxl is None, "openpyxl is not installed")
    def test_a_missing_xlsxwriter_is_reported_not_raised(self):
        """Colab does not always ship xlsxwriter; the message must say what to install."""
        import unittest.mock
        source = self.excel_file(3)
        with unittest.mock.patch.dict(sys.modules, {"xlsxwriter": None}):
            with self.assertRaises(ofs.SplitError) as caught:
                ofs.split_file(source, self.folder / "x")
        self.assertIn("xlsxwriter", str(caught.exception))

    def test_the_notebook_checks_xlsxwriter_before_downloading(self):
        """A 280 MB download must not be wasted on a package that is missing."""
        cell = self.notebook_cell()
        self.assertLess(cell.index("_need_xlsxwriter()"), cell.index("_resolve(FILE)"))
        self.assertIn("pip\", \"install", cell)

    # ------------------------------------------------------------------ the notebook
    def notebook_cell(self):
        notebook = json.loads((ROOT / "696K_file_splitter.ipynb").read_text())
        return "".join(notebook["cells"][1]["source"])

    def test_notebook_is_current_and_self_contained(self):
        cell = self.notebook_cell()
        compile(cell, "cell", "exec")
        module = (ROOT / "oligo_file_splitter.py").read_text()
        self.assertIn(module, cell)                  # the notebook ships this exact module
        self.assertIn("authenticate_user", cell)     # Drive is read as the signed-in user,
        self.assertIn("get_media", cell)             # through the API, so private files work
        self.assertIn("AuthorizedSession", cell)     # and written back over requests, because
        self.assertIn("308", cell)                   # httplib2 mistakes 308 for a redirect

    @unittest.skipIf(openpyxl is None, "openpyxl is not installed")
    def test_notebook_cell_reads_a_link_and_writes_the_parts_back_to_drive(self, refusals=0,
                                                                            error=None):
        """Run the generated cell against a stubbed Drive: link in, parts in a new folder."""
        source = self.excel_file(10, name="CH437b.xlsx")
        blob = source.read_bytes()
        work = self.folder / "content"
        work.mkdir()
        cell = (self.notebook_cell()
                .replace('FILE = ""',
                         'FILE = "https://drive.google.com/file/d/1kkrmMTRMH3ogp_hg_ECiIxKL/view"')
                .replace("ROWS_PER_FILE = 696000", "ROWS_PER_FILE = 4")
                .replace('WORK = "/content"', f"WORK = {str(work)!r}")
                .replace("UPLOAD_CHUNK = 16 * 1024 * 1024",   # force several chunks per part,
                         "UPLOAD_CHUNK = 2048"))               # so the 308 path is exercised
        drive = {"created": [], "uploaded": {}, "meta_calls": 0, "timeouts": []}

        def meta():
            """The file's metadata, after however many rate-limit refusals this test wants."""
            drive["meta_calls"] += 1
            if drive["meta_calls"] <= refusals:
                raise (error or RateLimited)()
            return {"name": "CH437b.xlsx", "size": str(len(blob)),
                    "parents": ["parent_folder_id"]}

        class Download:
            def __init__(self, handle, request, chunksize=0):
                self.handle, self.request = handle, request

            def next_chunk(self, **kwargs):
                self.handle.write(self.request["data"])
                return types.SimpleNamespace(progress=lambda: 1.0,
                                             resumable_progress=len(self.request["data"])), True

        class Session:
            """Drive's resumable upload, in chunks, the way requests sees it."""

            def __init__(self, credentials):
                drive["upload_credentials"] = credentials
                self.pending = {}

            def request(self, method, url, timeout=None, json=None, data=None, headers=None):
                if method == "POST":                      # start an upload session
                    key = "session_" + json["name"]
                    self.pending[key] = [json, bytearray()]
                    drive["timeouts"].append(timeout)
                    return types.SimpleNamespace(status_code=200, headers={"Location": key},
                                                 text="")
                body, buffer = self.pending[url]          # a chunk, by byte range
                span, total = headers["Content-Range"].split()[1].split("/")
                start = int(span.split("-")[0])
                buffer[start:start + len(data)] = data
                drive["chunks"] = drive.get("chunks", 0) + 1
                if len(buffer) < int(total):
                    drive["resumed"] = drive.get("resumed", 0) + 1
                    return types.SimpleNamespace(
                        status_code=308, headers={"Range": "bytes=0-" + str(len(buffer) - 1)},
                        text="")
                drive["uploaded"][body["name"]] = (bytes(buffer), body["parents"][0])
                return types.SimpleNamespace(
                    status_code=200, headers={}, text="",
                    json=lambda: {"id": "file_" + body["name"]})

        def build(service, version, http=None):
            drive["service"] = (service, version)
            drive["timeout"] = getattr(getattr(http, "http", None), "timeout", None)
            files = types.SimpleNamespace(
                get=lambda fileId, fields, supportsAllDrives: types.SimpleNamespace(
                    execute=lambda **kw: meta()),
                get_media=lambda fileId, supportsAllDrives: {"data": blob},
                list=lambda q, fields, pageSize, supportsAllDrives, includeItemsFromAllDrives:
                    types.SimpleNamespace(execute=lambda **kw: {"files": []}),
                create=lambda body, fields=None, supportsAllDrives=False:
                    types.SimpleNamespace(
                        execute=lambda **kw: (drive["created"].append(body),
                                              {"id": "new_folder_id"})[1]))
            return types.SimpleNamespace(files=lambda: files)

        colab = types.ModuleType("google.colab")
        colab.auth = types.SimpleNamespace(authenticate_user=lambda: drive.setdefault("auth", True))
        colab.drive = types.SimpleNamespace(mount=lambda point: self.fail("should not mount"))
        google_auth = types.ModuleType("google.auth")
        google_auth.default = lambda: ("credentials", "project")
        httplib2 = types.ModuleType("httplib2")
        httplib2.Http = lambda timeout=None: types.SimpleNamespace(timeout=timeout)
        auth_httplib2 = types.ModuleType("google_auth_httplib2")
        auth_httplib2.AuthorizedHttp = lambda credentials, http=None: types.SimpleNamespace(
            credentials=credentials, http=http)
        api = types.ModuleType("googleapiclient")
        discovery = types.ModuleType("googleapiclient.discovery")
        discovery.build = build
        http = types.ModuleType("googleapiclient.http")
        http.MediaIoBaseDownload = Download
        requests_transport = types.ModuleType("google.auth.transport.requests")
        requests_transport.AuthorizedSession = Session
        transport = types.ModuleType("google.auth.transport")
        transport.requests = requests_transport
        google_auth.transport = transport
        google = types.ModuleType("google")
        google.colab, google.auth = colab, google_auth
        saved = dict(sys.modules)
        sys.modules.update({"google": google, "google.colab": colab,
                            "google.colab.auth": colab.auth, "google.colab.drive": colab.drive,
                            "googleapiclient": api, "googleapiclient.discovery": discovery,
                            "googleapiclient.http": http, "google.auth": google_auth,
                            "httplib2": httplib2, "google_auth_httplib2": auth_httplib2,
                            "google.auth.transport": transport,
                            "google.auth.transport.requests": requests_transport})
        try:
            import contextlib
            import io
            printed = io.StringIO()
            with contextlib.redirect_stdout(printed):
                exec(compile(cell, "splitter_cell", "exec"), {"__name__": "__main__"})
        finally:
            sys.modules.clear()
            sys.modules.update(saved)

        if refusals and refusals >= 6:          # the cell gives up and explains itself
            self.assertIn("refusing or stalling", printed.getvalue())
            self.assertIn("wait a couple of minutes", printed.getvalue())
            self.assertEqual(drive["uploaded"], {})
            return printed.getvalue()
        self.assertTrue(drive.get("auth"))                                   # signed in
        self.assertEqual(drive["service"], ("drive", "v3"))
        self.assertEqual(drive["timeout"], 120)      # a stalled chunk fails instead of hanging
        self.assertEqual(drive["created"], [{"name": "CH437b_parsed",       # folder beside input
                                             "mimeType": "application/vnd.google-apps.folder",
                                             "parents": ["parent_folder_id"]}])
        expected = [f"CH437b_split_v{ofs.VERSION}_part_{i:03d}_of_003.xlsx" for i in (1, 2, 3)]
        self.assertEqual(sorted(drive["uploaded"]), expected)
        self.assertEqual(drive["upload_credentials"], "credentials")
        self.assertGreater(drive["chunks"], len(drive["uploaded"]))   # more than one chunk each,
        self.assertGreater(drive.get("resumed", 0), 0)                # so 308 was handled
        for name, (content, parent) in drive["uploaded"].items():
            self.assertEqual(parent, "new_folder_id")
            path = self.folder / name
            path.write_bytes(content)
            rows = self.read_part(path)
            self.assertEqual(rows[0], ["Name", "Sequence", "Length", "Ordered"])
            self.assertGreater(len(rows), 1)
        self.assertEqual(list(work.glob("*_parsed")), [])        # scratch copies cleaned up
        self.assertIn("drive.google.com/drive/folders/new_folder_id", printed.getvalue())
        return printed.getvalue()


    @unittest.skipIf(openpyxl is None, "openpyxl is not installed")
    def test_a_drive_that_stays_rate_limited_ends_in_a_message_not_a_traceback(self):
        import unittest.mock
        with unittest.mock.patch("time.sleep"):
            printed = self.test_notebook_cell_reads_a_link_and_writes_the_parts_back_to_drive(
                refusals=99)
        self.assertNotIn("Traceback", printed)

    @unittest.skipIf(openpyxl is None, "openpyxl is not installed")
    def test_a_stalled_transfer_is_retried_rather_than_waited_on_for_ever(self):
        """Colab's default transport has no socket timeout; a stall must not hang the cell."""
        import unittest.mock
        with unittest.mock.patch("time.sleep") as slept:
            self.test_notebook_cell_reads_a_link_and_writes_the_parts_back_to_drive(
                refusals=1, error=TimeoutError)
        self.assertEqual(slept.call_count, 1)

    @unittest.skipIf(openpyxl is None, "openpyxl is not installed")
    def test_a_rate_limited_drive_is_waited_out_not_reported_as_failure(self):
        """Colab shares one Drive quota; "rateLimitExceeded" must be retried, not fatal."""
        import unittest.mock
        with unittest.mock.patch("time.sleep") as slept:
            self.test_notebook_cell_reads_a_link_and_writes_the_parts_back_to_drive(refusals=2)
        self.assertEqual(slept.call_count, 2)               # waited twice, then succeeded
        self.assertGreater(slept.call_args_list[1][0][0],   # and waited longer the second time
                           slept.call_args_list[0][0][0])


if __name__ == "__main__":
    unittest.main()
