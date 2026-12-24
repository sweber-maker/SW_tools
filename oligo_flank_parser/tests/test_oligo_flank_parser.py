"""Synthetic tests for the oligo flank parser. Run: python -m unittest discover oligo_flank_parser/tests"""
import csv
import io
import random
import sys
import unittest
import warnings
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import oligo_flank_parser as ofp  # noqa: E402

import openpyxl  # noqa: E402

UP = "ACTGACTGCAGTCGTACGATGCAAGT"      # 26 bp
DOWN = "GGATCCTTGACGCAGTTCAGCTAG"       # 24 bp
TEMPLATE = ofp.DEFAULT_TEMPLATE.read_bytes()
MAR_TEMPLATE = (ROOT / "templates" / "MGF_SubmissionForm_Mar_2026.xlsx").read_bytes()


def synthetic(n=12, seed=7):
    rng = random.Random(seed)
    inserts = []
    while len(inserts) < n:
        ins = "".join(rng.choice("ACGT") for _ in range(rng.randint(60, 90)))
        # Distinct first/last bases keep the expected flanks exactly UP/DOWN.
        ins = "ACGT"[len(inserts) % 4] + ins + "ACGT"[(len(inserts) + 1) % 4]
        inserts.append(ins)
    return inserts


def load(blob):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return openpyxl.load_workbook(io.BytesIO(blob), read_only=True)


def form_with(names, seqs, up="", down="", template=TEMPLATE):
    updates = {i + 3: ({"A": n} if n else {}) | {"B": s} for i, (n, s) in enumerate(zip(names, seqs))}
    return ofp.write_mgf_form(template, updates, up, down)


class FlankTests(unittest.TestCase):
    def setUp(self):
        self.inserts = synthetic()
        self.full = [UP + s + DOWN for s in self.inserts]
        self.names = [f"var_{i}" for i in range(len(self.full))]

    def check(self, result, names=None, up_cell="D15", down_cell="D18"):
        self.assertEqual(result["five_prime"], UP)
        self.assertEqual(result["three_prime"], DOWN)
        self.assertEqual(result["count"], len(self.inserts))
        stem = Path(result["source"]).stem + "_parsed_v" + ofp.VERSION
        self.assertEqual(set(result["files"]), {stem + ".xlsx", stem + ".csv"})
        rows = list(csv.reader(io.StringIO(result["files"][stem + ".csv"].decode("utf-8-sig"))))
        self.assertEqual(rows[0], ["Name", "5' Flank", "Sequence", "3' Flank"])
        self.assertEqual([r[2] for r in rows[1:]], self.inserts)
        self.assertTrue(all(r[1] == UP and r[3] == DOWN for r in rows[1:]))
        if names:
            self.assertEqual([r[0] for r in rows[1:]], names)
        wb = load(result["files"][stem + ".xlsx"])
        order = wb[ofp.ORDER_SHEET]
        self.assertEqual(order[up_cell].value, UP)
        self.assertEqual(order[down_cell].value, DOWN)
        self.assertEqual(order["D10"].value, "DNA")
        last = 2 + len(self.inserts)
        seq_rows = list(wb[ofp.SEQUENCE_SHEET].iter_rows(min_row=3, max_row=last, max_col=2, values_only=True))
        self.assertEqual([r[1] for r in seq_rows], self.inserts)
        trailing = list(wb[ofp.SEQUENCE_SHEET].iter_rows(min_row=last + 1, max_row=last + 1,
                                                         max_col=2, values_only=True))
        self.assertTrue(not trailing or trailing[0][1] in (None, ""))
        if names:
            self.assertEqual([r[0] for r in seq_rows], names)
        wb.close()
        return rows

    def test_find_flanks(self):
        self.assertEqual(ofp.find_flanks(self.full), (UP, DOWN, self.inserts))

    def test_flanks_do_not_overlap(self):
        five, three, inserts = ofp.find_flanks(["AAAAAA" + "C" + "AAAAAA", "AAAAAA" + "G" + "AAAAAA"])
        self.assertEqual((five, three, inserts), ("AAAAAA", "AAAAAA", ["C", "G"]))

    def test_mgf_form_input(self):
        blob = form_with(self.names, self.full)
        self.check(ofp.parse_file("Customer_MGF.xlsx", blob), self.names)

    def test_current_template_is_oct_2026(self):
        self.assertEqual(ofp.TEMPLATE_NAME, "MGF_SubmissionForm_Oct_2026.xlsx")
        self.assertEqual(ofp.form_layout(TEMPLATE), ofp.CURRENT_LAYOUT)
        self.assertEqual(ofp.form_layout(MAR_TEMPLATE), {"format": 10, "upstream": 14, "downstream": 17})

    def test_older_mar_2026_form_filled_in_place(self):
        blob = form_with(self.names, self.full, template=MAR_TEMPLATE)
        result = ofp.parse_file("Old_MGF.xlsx", blob)
        self.check(result, self.names, up_cell="D14", down_cell="D17")
        self.assertTrue(any("older MGF form" in w for w in result["warnings"]))
        out = next(v for k, v in result["files"].items() if k.endswith(".xlsx"))
        order = load(out)[ofp.ORDER_SHEET]
        self.assertIn("UPSTREAM", order["B14"].value)  # labels untouched, values beside them

    def test_sequence_styles_follow_template(self):
        expected = {}
        for label, template in (("oct", TEMPLATE), ("mar", MAR_TEMPLATE)):
            with zipfile.ZipFile(io.BytesIO(template)) as zf:
                xml = zf.read(ofp._sheet_paths(zf)[ofp.SEQUENCE_SHEET]).decode()
            first, rest = ofp._data_row_styles(xml)
            expected[label] = (first, rest)
            built = ofp._build_sequence_sheet(xml, {3: {"A": "a", "B": "ACGT"}, 4: {"A": "b", "B": "ACGT"}})
            self.assertIn(f'<c r="A3" s="{first["A"]}"', built)
            self.assertIn(f'<c r="B3" s="{first["B"]}"', built)
            self.assertIn(f'<c r="A4" s="{rest["A"]}"', built)
            self.assertIn(f'<c r="B4" s="{rest["B"]}"', built)
        self.assertEqual(expected["oct"], ({"A": "58", "B": "66"}, {"A": "58", "B": "59"}))
        self.assertEqual(expected["mar"], ({"A": "61", "B": "70"}, {"A": "61", "B": "62"}))

    def test_mgf_form_existing_flanks_are_kept(self):
        blob = form_with(self.names, [s[5:-4] for s in self.full], up=UP[:5], down=DOWN[-4:])
        result = ofp.parse_file("prefilled.xlsx", blob)
        self.check(result, self.names)
        self.assertTrue(result["warnings"])

    def test_mgf_form_blank_names(self):
        rows = self.check(ofp.parse_file("nonames.xlsx", form_with([""] * len(self.full), self.full)))
        self.assertEqual(rows[1][0], "seq_01")

    def test_csv_with_header(self):
        text = "name,sequence\n" + "".join(f"{n},{s}\n" for n, s in zip(self.names, self.full))
        result = ofp.parse_file("list.csv", text.encode())
        self.check(result, self.names)
        self.assertFalse(result["warnings"])

    def test_tsv_sequence_only(self):
        text = "Sequence\n" + "\n".join(s.lower() for s in self.full)
        self.check(ofp.parse_file("list.tsv", text.encode()))

    def test_fasta_multiline(self):
        text = "".join(f">{n} desc\n{s[:40]}\n{s[40:]}\n" for n, s in zip(self.names, self.full))
        self.check(ofp.parse_file("list.fasta", text.encode()), [f"{n} desc" for n in self.names])

    def test_txt_plain(self):
        self.check(ofp.parse_file("list.txt", "\n".join(self.full).encode()))

    def test_xlsx_plain_list(self):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["ID", "DNA"])
        for n, s in zip(self.names, self.full):
            ws.append([n, s])
        buf = io.BytesIO()
        wb.save(buf)
        self.check(ofp.parse_file("list.xlsx", buf.getvalue()), self.names)

    def results_workbook(self, statuses=None, five=None, three=None, extra_tab=True):
        """A codon-optimisation output: a Summary tab plus the Results tab this parser reads."""
        wb = openpyxl.Workbook()
        if extra_tab:
            summary = wb.active
            summary.title = "Summary"
            summary.append(["JSDT Optimization Summary", "Value"])
            summary.append(["Input sequences", str(len(self.full))])
            results = wb.create_sheet("Results")
        else:
            results = wb.active
            results.title = "Results"
        results.append(["Name", "Sequence (AA, DNA, or RNA)", "Fixed 5' DNA flank",
                        "Fixed 3' DNA flank", "Organism of Expression", "Kazusa Host Organism",
                        "Optimized Sequence", "Optimized ORF", "Success/Failure",
                        "Reason for Failure"])
        for i, (name, seq) in enumerate(zip(self.names, self.full)):
            status = (statuses or {}).get(i, "SUCCESS")
            results.append([name, "MGWARQAPGKGLEWVSG", five if five is not None else UP,
                            three if three is not None else DOWN, "S. Cerevisiae",
                            "S. cerevisiae", seq, self.inserts[i], status,
                            None if status == "SUCCESS" else "complexity"])
        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()

    def test_results_tab_is_parsed_and_other_tabs_ignored(self):
        result = ofp.parse_file("codon_opt.xlsx", self.results_workbook())
        self.assertEqual(result["mode"], "Results tab")
        self.check(result, self.names)
        self.assertEqual(result["warnings"], [])

    def test_results_tab_without_other_tabs(self):
        result = ofp.parse_file("codon_opt.xlsx", self.results_workbook(extra_tab=False))
        self.check(result, self.names)

    def test_results_tab_rejects_failed_rows(self):
        blob = self.results_workbook(statuses={3: "FAILURE"})
        with self.assertRaisesRegex(ofp.ParseError, "did not optimise successfully"):
            ofp.parse_file("codon_opt.xlsx", blob)

    def test_results_tab_warns_on_mismatched_declared_flank(self):
        result = ofp.parse_file("codon_opt.xlsx", self.results_workbook(five="ACGTACGTACGTACGT"))
        self.check(result, self.names)
        self.assertTrue(any("not shared by every optimised sequence" in w for w in result["warnings"]))

    def shared_string_results_workbook(self):
        """A Results tab written the way Excel writes one: every cell a shared-string index."""
        strings, index = [], {}

        def si(text):
            if text not in index:
                index[text] = len(strings)
                strings.append(text)
            return index[text]

        header = ["Name", "Optimized Sequence", "Fixed 5' DNA flank", "Fixed 3' DNA flank",
                  "Success/Failure"]
        rows = [header] + [[n, s, UP, DOWN, "SUCCESS"] for n, s in zip(self.names, self.full)]
        body = []
        for r, row in enumerate(rows, 1):
            cells = "".join(f'<c r="{chr(65 + c)}{r}" t="s"><v>{si(v)}</v></c>'
                            for c, v in enumerate(row))
            body.append(f'<row r="{r}">{cells}</row>')
        sheet = ('<?xml version="1.0"?><worksheet xmlns="' + ofp.NS_MAIN + '">'
                 f'<dimension ref="A1:E{len(rows)}"/><sheetData>{"".join(body)}</sheetData></worksheet>')
        shared = ('<?xml version="1.0"?><sst xmlns="' + ofp.NS_MAIN + '" '
                  f'count="{len(strings)}" uniqueCount="{len(strings)}">'
                  + "".join(f"<si><t>{s}</t></si>" for s in strings) + "</sst>")
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as zf:
            zf.writestr("[Content_Types].xml",
                        '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/'
                        'package/2006/content-types"><Default Extension="xml" '
                        'ContentType="application/xml"/></Types>')
            zf.writestr("_rels/.rels",
                        '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats'
                        '.org/package/2006/relationships"><Relationship Id="rId1" Target="xl/'
                        'workbook.xml" Type="http://schemas.openxmlformats.org/officeDocument/'
                        '2006/relationships/officeDocument"/></Relationships>')
            zf.writestr("xl/workbook.xml",
                        '<?xml version="1.0"?><workbook xmlns="' + ofp.NS_MAIN + '" '
                        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/'
                        'relationships"><sheets><sheet name="Results" sheetId="1" r:id="rId1"/>'
                        "</sheets></workbook>")
            zf.writestr("xl/_rels/workbook.xml.rels",
                        '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats'
                        '.org/package/2006/relationships"><Relationship Id="rId1" '
                        'Target="worksheets/sheet1.xml" Type="http://schemas.openxmlformats.org/'
                        'officeDocument/2006/relationships/worksheet"/></Relationships>')
            zf.writestr("xl/worksheets/sheet1.xml", sheet)
            zf.writestr("xl/sharedStrings.xml", shared)
        return out.getvalue()

    def test_results_tab_with_shared_strings(self):
        """Excel-saved workbooks keep their text in a shared-string table, not in the cells."""
        self.check(ofp.parse_file("excel_saved.xlsx", self.shared_string_results_workbook()),
                   self.names)

    def test_pool_larger_than_one_form_is_split(self):
        """A pool past one form's capacity becomes numbered parts plus a manifest."""
        result = ofp.parse_file("big_pool.xlsx", self.results_workbook(), split_size=5)
        stem = "big_pool_parsed_v" + ofp.VERSION
        # Even parts, as the oligo file splitter does it: 12 in threes, not 5 / 5 / 2.
        self.assertEqual([p["sequences"] for p in result["parts"]], [4, 4, 4])
        self.assertEqual(sorted(result["files"]), sorted(
            [f"{stem}_part{i}of3{ext}" for i in (1, 2, 3) for ext in (".xlsx", ".csv")]
            + [stem + "_manifest.csv"]))
        self.assertTrue(any("split evenly into 3 forms" in w for w in result["warnings"]))

        # Every sequence appears once, in order, across the parts, trimmed as usual.
        seen = []
        for part in result["parts"]:
            rows = list(csv.reader(io.StringIO(result["files"][part["csv"]].decode("utf-8-sig"))))
            self.assertEqual(rows[0], ["Name", "5' Flank", "Sequence", "3' Flank"])
            self.assertEqual(len(rows) - 1, part["sequences"])
            self.assertTrue(all(r[1] == UP and r[3] == DOWN for r in rows[1:]))
            seen += [r[2] for r in rows[1:]]
            wb = load(result["files"][part["xlsx"]])
            sheet = wb[ofp.SEQUENCE_SHEET]
            form_rows = list(sheet.iter_rows(min_row=3, max_row=2 + part["sequences"],
                                             max_col=2, values_only=True))
            self.assertEqual([r[1] for r in form_rows], [r[2] for r in rows[1:]])
            self.assertEqual(wb[ofp.ORDER_SHEET]["D15"].value, UP)
            wb.close()
        self.assertEqual(seen, self.inserts)

        manifest = list(csv.reader(io.StringIO(
            result["files"][stem + "_manifest.csv"].decode("utf-8-sig"))))
        self.assertEqual(manifest[0][0], "Part")
        self.assertEqual([row[0] for row in manifest[1:]], ["1 of 3", "2 of 3", "3 of 3"])

    def test_split_plan_is_even_and_complete(self):
        for total, cap in ((1_500_000, 696_000), (4_000_000, 696_000), (696_001, 696_000), (10, 4)):
            sizes = ofp.plan_split(total, cap)
            with self.subTest(total=total):
                self.assertEqual(sum(sizes), total)
                self.assertLessEqual(max(sizes), cap)
                self.assertLessEqual(max(sizes) - min(sizes), 1)      # as even as it can be
                self.assertEqual(len(sizes), -(-total // cap))        # and as few files as it can be
        self.assertEqual(ofp.plan_split(1_500_000, 696_000), [500_000] * 3)

    def test_single_part_keeps_the_plain_file_names(self):
        result = ofp.parse_file("codon_opt.xlsx", self.results_workbook())
        stem = "codon_opt_parsed_v" + ofp.VERSION
        self.assertEqual(sorted(result["files"]), [stem + ".csv", stem + ".xlsx"])
        self.assertEqual(len(result["parts"]), 1)

    def test_parse_file_accepts_a_path(self):
        """Uploads are spooled to disk, so the workbook is opened from a path, not from RAM."""
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "codon_opt.xlsx"
            path.write_bytes(self.results_workbook())
            self.check(ofp.parse_file(path.name, path), self.names)

    def test_form_structure_preserved(self):
        result = ofp.parse_file("list.txt", "\n".join(self.full).encode())
        out = next(v for k, v in result["files"].items() if k.endswith(".xlsx"))
        with zipfile.ZipFile(io.BytesIO(TEMPLATE)) as a, zipfile.ZipFile(io.BytesIO(out)) as b:
            # calcChain is rebuilt by Excel, so it is dropped along with its references.
            self.assertEqual(set(a.namelist()) - {"xl/calcChain.xml"}, set(b.namelist()))
            self.assertNotIn("xl/calcChain.xml", b.namelist())
            paths = ofp._sheet_paths(a)
            changed = {paths[ofp.ORDER_SHEET], paths[ofp.SEQUENCE_SHEET], "xl/workbook.xml",
                       "[Content_Types].xml", "xl/_rels/workbook.xml.rels"}
            for name in b.namelist():
                if name not in changed:
                    self.assertEqual(a.read(name), b.read(name), name)
            self.assertNotIn("calcChain", b.read("[Content_Types].xml").decode())
            self.assertNotIn("calcChain", b.read("xl/_rels/workbook.xml.rels").decode())
            order = b.read(paths[ofp.ORDER_SHEET]).decode()
            self.assertIn("<dataValidations", order)
            self.assertIn('fullCalcOnLoad="1"', b.read("xl/workbook.xml").decode())

    def test_rejects_aa_form(self):
        blob = form_with(self.names, self.full)
        with zipfile.ZipFile(io.BytesIO(blob)) as zf:
            order_path = ofp._sheet_paths(zf)[ofp.ORDER_SHEET]
        aa = ofp.write_mgf_form(blob, {}, "", "")
        with zipfile.ZipFile(io.BytesIO(aa)) as zf:
            xml = ofp._rewrite_rows(zf.read(order_path).decode(), {10: {"D": "AA"}})
        out = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(aa)) as src, zipfile.ZipFile(out, "w") as dst:
            for info in src.infolist():
                dst.writestr(info, xml if info.filename == order_path else src.read(info))
        with self.assertRaisesRegex(ofp.ParseError, "AA"):
            ofp.parse_file("aa.xlsx", out.getvalue())

    def test_rejects_single_and_non_dna(self):
        with self.assertRaises(ofp.ParseError):
            ofp.parse_file("one.txt", self.full[0].encode())
        with self.assertRaises(ofp.ParseError):
            ofp.parse_file("none.txt", b"hello\nworld\n")
        with self.assertRaisesRegex(ofp.ParseError, "entirely flank"):
            ofp.find_flanks([self.full[0], self.full[0]])
        with self.assertRaises(ofp.ParseError):
            ofp.parse_file("x.docx", b"")

    def test_short_flank_warning(self):
        seqs = ["ACGTACGT" + s + "TTGCA" for s in self.inserts]
        result = ofp.parse_file("short.txt", "\n".join(seqs).encode())
        self.assertEqual(len([w for w in result["warnings"] if "20+" in w]), 2)

    def test_chunked_upload_reassembles(self):
        import base64
        blob = form_with(self.names, self.full)
        # Each chunk is base64 of an independent raw byte slice (as the page sends them).
        raw_chunks = [blob[i:i + 5000] for i in range(0, len(blob), 5000)]
        self.assertGreater(len(raw_chunks), 1)
        uploader = ofp.Upload(lambda: TEMPLATE)
        result = None
        for i, raw in enumerate(raw_chunks):
            is_last = i == len(raw_chunks) - 1
            result = uploader.receive_json("up1", "Customer_MGF.xlsx", i, len(raw_chunks),
                                           base64.b64encode(raw).decode("ascii"), is_last)
            self.assertNotIn("error", result)
            if not is_last:
                self.assertEqual(result["ack"], i)
        self.assertTrue(result["ready"])
        self.assertTrue(result["name"].endswith("_parsed_v" + ofp.VERSION + ".zip"))
        zip_name, zip_path = uploader.pop_result("up1")   # the ZIP stays on disk, never in RAM
        self.assertEqual(zip_name, result["name"])
        with zipfile.ZipFile(zip_path) as zf:
            self.assertEqual(sorted(zf.namelist()),
                             sorted(["Customer_MGF_parsed_v" + ofp.VERSION + ext for ext in (".xlsx", ".csv")]))
        Path(zip_path).unlink()
        self.assertFalse(uploader._parts)      # input buffers released
        self.assertFalse(uploader._results)    # result released on pop

    def test_chunked_upload_spools_to_disk(self):
        """The upload is written to a spool file, parsed from there, and cleaned up."""
        import base64
        import tempfile
        blob = self.results_workbook()
        with tempfile.TemporaryDirectory() as folder, tempfile.TemporaryDirectory() as outbox:
            uploader = ofp.Upload(lambda: TEMPLATE, spool_dir=folder, output_dir=outbox)
            raw_chunks = [blob[i:i + 4000] for i in range(0, len(blob), 4000)]
            self.assertGreater(len(raw_chunks), 1)
            for i, raw in enumerate(raw_chunks):
                is_last = i == len(raw_chunks) - 1
                result = uploader.receive_json("spool", "codon_opt.xlsx", i, len(raw_chunks),
                                               base64.b64encode(raw).decode("ascii"), is_last)
                self.assertNotIn("error", result)
                if not is_last:  # the bytes live on disk, not in the kernel's memory
                    self.assertTrue(list(Path(folder).iterdir()))
            self.assertTrue(result["ready"])
            zip_name, zip_path = uploader.pop_result("spool")
            self.assertEqual(Path(zip_path), Path(outbox) / zip_name)
            self.assertTrue(Path(zip_path).exists())
            self.assertEqual(list(Path(folder).iterdir()), [])   # spool files all cleaned up

    def test_chunked_upload_cleans_up_after_an_error(self):
        import base64
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            uploader = ofp.Upload(lambda: TEMPLATE, spool_dir=folder)
            result = uploader.receive_json("bad", "junk.xlsx", 0, 1,
                                           base64.b64encode(b"not a workbook").decode("ascii"), True)
            self.assertIn("error", result)
            self.assertEqual(list(Path(folder).iterdir()), [])

    def test_page_explains_a_dead_runtime(self):
        html = (ROOT / "upload.html").read_text()
        self.assertIn("runtime died", html.lower())
        self.assertIn("r.data&&r.data['application/json']", html)  # never dereferenced blind

    def test_chunked_upload_reports_errors(self):
        import base64
        encoded = base64.b64encode(b"not a workbook").decode("ascii")
        uploader = ofp.Upload(lambda: TEMPLATE)
        result = uploader.receive_json("bad", "junk.txt", 0, 1, encoded, True)
        self.assertIn("error", result)
        self.assertFalse(uploader._parts)

    def test_notebook_uses_chunked_callback(self):
        import json
        nb = json.loads((ROOT / "Oligo_Flank_Parser.ipynb").read_text())
        code = "".join(nb["cells"][1]["source"])
        self.assertIn("receive_json", code)
        self.assertIn("pop_result", code)
        self.assertIn("_colab_files.download", code)  # result delivered by the kernel, not the frame
        html = (ROOT / "upload.html").read_text()
        self.assertIn("file.slice", html)      # upload read in slices
        self.assertNotIn("result.data", html)  # big result bytes never enter the frame

    def test_notebook_has_a_working_drive_cell(self):
        """Very large files skip the browser: the second cell reads and writes Drive."""
        import json
        import types
        nb = json.loads((ROOT / "Oligo_Flank_Parser.ipynb").read_text())
        self.assertEqual([c["id"] for c in nb["cells"]], ["intro", "parser", "drive"])
        code = "".join(nb["cells"][2]["source"])
        compile(code, "drive_cell", "exec")          # the generated cell must be valid Python
        self.assertIn("drive.mount", code)
        self.assertIn("gdown", code)                 # a sharing link is downloaded on the kernel
        self.assertIn("parse_to_zip", code)          # and parsed straight from disk

        # It parses a path on the runtime and writes the ZIP where it is told to.
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "codon_opt.xlsx"
            source.write_bytes(self.results_workbook())
            out = Path(folder) / "results"
            out.mkdir()
            body = (code.replace('FILE = ""', f"FILE = {str(source)!r}")
                        .replace('OUTPUT_FOLDER = ""', f"OUTPUT_FOLDER = {str(out)!r}")
                        .replace('WORK = "/content"', f"WORK = {folder!r}"))
            colab = types.ModuleType("google.colab")
            colab.files = types.SimpleNamespace(download=lambda path: None)
            colab.drive = types.SimpleNamespace(mount=lambda point: self.fail("should not mount"))
            saved = dict(sys.modules)
            sys.modules.update({"google": types.ModuleType("google"), "google.colab": colab,
                                "google.colab.files": colab.files,
                                "google.colab.drive": colab.drive})
            sys.modules["oligo_flank_parser"] = ofp
            try:
                exec(compile(body, "drive_cell", "exec"),
                     {"__name__": "__main__", "_template": lambda: TEMPLATE})
            finally:
                sys.modules.clear()
                sys.modules.update(saved)
            stem = "codon_opt_parsed_v" + ofp.VERSION
            self.assertEqual([p.name for p in out.iterdir()], [stem + ".zip"])
            with zipfile.ZipFile(out / (stem + ".zip")) as zf:
                self.assertEqual(sorted(zf.namelist()), [stem + ".csv", stem + ".xlsx"])

    def test_notebook_embeds_current_module(self):
        import json
        nb = json.loads((ROOT / "Oligo_Flank_Parser.ipynb").read_text())
        code = "".join(nb["cells"][1]["source"])
        self.assertIn((ROOT / "oligo_flank_parser.py").read_text(), code)
        self.assertEqual(nb["metadata"]["sw_tools"]["version"], ofp.VERSION)


class PrivateFixtureTests(unittest.TestCase):
    """Customer workbooks are not in GitHub; these skip (not pass) when absent."""

    def test_private_fixtures(self):
        import hashlib
        import json
        import os
        folder = os.environ.get("OFP_PRIVATE_FIXTURES")
        catalog = json.loads((Path(__file__).with_name("private_fixtures.json")).read_text())
        if not folder:
            self.skipTest("OFP_PRIVATE_FIXTURES not set; private fixtures NOT tested")
        for fixture in catalog["fixtures"]:
            path = Path(folder) / fixture["file"]
            with self.subTest(fixture=fixture["file"]):
                if not path.exists():
                    self.fail(f"Missing private fixture {path}")
                blob = path.read_bytes()
                self.assertEqual(hashlib.sha256(blob).hexdigest(), fixture["sha256"])
                result = ofp.parse_file(path.name, blob)
                for key, value in fixture["expect"].items():
                    self.assertEqual(result[key], value, key)


if __name__ == "__main__":
    unittest.main()
