"""Synthetic tests for the multibase / SSVL validator.

Run: python -m unittest discover multibase_validator/tests

Customer workbooks stay outside GitHub. Point MBV_PRIVATE_FIXTURES at a folder
holding them to run the private-fixture test as well; missing files are reported
as skipped, never as passed.
"""
import hashlib
import io
import json
import os
import random
import sys
import unittest
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import multibase_validator as mbv  # noqa: E402

import openpyxl  # noqa: E402

RNG = random.Random(11)
BARCODE = "N" * 15


def dna(length, seed):
    rng = random.Random(seed)
    return "".join(rng.choice("ACGT") for _ in range(length))


def build_orf(sites, spacing=60, seed=3):
    """An ORF with `sites` 12 bp WT windows, each 60 bp apart. Returns (orf, windows)."""
    rng = random.Random(seed)
    orf, windows = [], []
    orf.append("".join(rng.choice("ACGT") for _ in range(spacing)))
    for index in range(sites):
        start = sum(len(part) for part in orf) + 1          # 1-based
        wt = "".join(rng.choice("ACGT") for _ in range(12))
        orf.append(wt)
        windows.append((start, start + 11, wt))
        orf.append("".join(rng.choice("ACGT") for _ in range(spacing)))
    return "".join(orf), windows


def multibase_workbook(rows, header=True):
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "Sheet1"
    if header:
        sheet.append(["Group Position Name", "Position Name (Optional)", "DNA start index",
                      "DNA end index", "Upstream sequence (at least 10bp)",
                      "Downstream sequence (at least 10bp)", "WT DNA", "Variant DNA"])
        sheet.append(["Indicate which variants should be pooled", None,
                      "Enter DNA position of START of wt/variant sequence",
                      "Enter DNA position of END of wt/variant sequence",
                      "Note: At least 30 bp required", "Note: At least 30 bp required",
                      "Wild type DNA sequence", "Variant DNA sequence"])
    for row in rows:
        sheet.append(list(row))
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def ssvl_workbook(orf, final, sites, *, barcoded=True, barcode_rows=None,
                  five_flank=None, three_flank=None, variants=True):
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = mbv.AA_SHEET
    sheet[mbv.ORF_CELL] = orf
    sheet[mbv.FINAL_SEQUENCE_CELL] = final
    sheet[mbv.BARCODES_REQUESTED_CELL] = "Yes" if barcoded else "No"
    for index in range(sites):
        letter = mbv.column_letter(mbv.FIRST_SITE_COL + index)
        sheet[f"{letter}{mbv.POSITION_ROW}"] = index + 1
        sheet[f"{letter}{mbv.CHECKBOX_ROW}"] = "\u2713"
        if variants or index == 0:
            sheet[f"{letter}{mbv.VARIANT_FIRST_ROW}"] = "A"
    barcodes = workbook.create_sheet(mbv.BARCODE_SHEET)
    barcodes[f"B{mbv.BARCODE_HEADER_ROW}"] = "ORF AA Position"
    barcodes[f"D{mbv.BARCODE_HEADER_ROW}"] = "Barcode"
    barcodes[mbv.BARCODE_FIVE_FLANK_CELL] = five_flank if five_flank is not None else ""
    barcodes[mbv.BARCODE_THREE_FLANK_CELL] = three_flank if three_flank is not None else ""
    for index in range(sites if barcode_rows is None else barcode_rows):
        row = mbv.BARCODE_HEADER_ROW + 1 + index
        barcodes[f"B{row}"] = index + 1
        barcodes[f"D{row}"] = BARCODE
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


class Scenario:
    """A matching multibase / SSVL pair that passes every rule, ready to be broken."""

    def __init__(self, sites=3, variants_per_site=4, flank=15):
        self.orf, self.windows = build_orf(sites)
        self.five = dna(80, 1)
        self.three = dna(80, 2)
        self.barcode_five = dna(26, 4)
        self.barcode_three = dna(26, 5)
        # Final sequence: 5' pad, ORF, pad, barcode flanked by its own sequences, 3' pad.
        self.final = (self.five + self.orf + self.three + self.barcode_five
                      + BARCODE + self.barcode_three + dna(40, 6))
        self.rows = []
        for group, (start, end, wt) in enumerate(self.windows, start=1):
            offset = len(self.five) + start - 1
            upstream = self.final[offset - flank:offset]
            downstream = self.final[offset + len(wt):offset + len(wt) + flank]
            for index in range(variants_per_site):
                variant = wt[:3] + "ACGT"[index % 4] * 3 + wt[6:]
                self.rows.append([group, f"site_{group}", start, end,
                                  upstream, downstream, wt, variant])
        self.sites = sites

    def files(self, **ssvl):
        return (multibase_workbook(self.rows),
                ssvl_workbook(self.orf, self.final, self.sites,
                              five_flank=ssvl.pop("five_flank", self.barcode_five),
                              three_flank=ssvl.pop("three_flank", self.barcode_three),
                              **ssvl))

    def report(self, **ssvl):
        multibase, form = self.files(**ssvl)
        return mbv.validate(mbv.read_multibase("mb.xlsx", multibase),
                            mbv.read_ssvl("ssvl.xlsx", form))


def broken(report):
    return sorted(rule for rule, hits in report["violations"].items() if hits)


class ValidatorTests(unittest.TestCase):

    def setUp(self):
        warnings.simplefilter("ignore")
        self.scenario = Scenario()

    # ------------------------------------------------------------------ reading
    def test_clean_pair_passes_every_rule(self):
        report = self.scenario.report()
        self.assertEqual(broken(report), [])
        self.assertEqual(report["stats"]["rows"], 12)
        self.assertEqual(report["stats"]["pairs"], 3)
        self.assertEqual(report["stats"]["checked"], 3)

    def test_instruction_row_is_not_a_variant(self):
        multibase = mbv.read_multibase("mb.xlsx", multibase_workbook(self.scenario.rows))
        self.assertEqual(len(multibase["rows"]), 12)
        self.assertEqual(multibase["rows"][0]["excel_row"], 3)

    def test_classify_routes_each_form(self):
        multibase, form = self.scenario.files()
        self.assertEqual(mbv.classify("a.xlsx", multibase), "multibase")
        self.assertEqual(mbv.classify("b.xlsx", form), "ssvl")
        with self.assertRaises(mbv.ValidationError):
            mbv.classify("a.csv", multibase)

    def test_missing_final_sequence_is_reported(self):
        form = ssvl_workbook(self.scenario.orf, "", 3)
        with self.assertRaises(mbv.ValidationError):
            mbv.read_ssvl("ssvl.xlsx", form)

    # ------------------------------------------------------------ multibase rules
    def test_m1_short_flanks(self):
        self.scenario.rows[0][4] = self.scenario.rows[0][4][:9]
        report = self.scenario.report()
        self.assertEqual(broken(report), ["M1", "M4"])
        self.assertEqual(report["violations"]["M1"][0][0], 3)
        self.assertIn("upstream", report["row_flags"][0])
        self.assertIn("downstream", report["row_flags"][0])

    def test_m2_wt_too_long(self):
        start, end, wt = self.scenario.windows[0]
        long_wt = self.scenario.orf[start - 1:start - 1 + 19]
        self.scenario.rows[0][6] = long_wt
        self.scenario.rows[0][5] = self.scenario.final[
            len(self.scenario.five) + start - 1 + 19:][:15]
        report = self.scenario.report()
        self.assertIn("M2", broken(report))
        self.assertEqual(report["row_rules"][0], {"M2"})

    def test_m3_variant_too_long(self):
        self.scenario.rows[1][7] = "A" * 19
        report = self.scenario.report()
        self.assertEqual(broken(report), ["M3"])
        self.assertEqual(report["violations"]["M3"][0][0], 4)

    def test_m4_context_not_in_final_sequence(self):
        self.scenario.rows[2][4] = "TTTTTTTTTTTTTTT"
        report = self.scenario.report()
        self.assertEqual(broken(report), ["M4"])
        self.assertEqual(report["violations"]["M4"][0][0], 5)

    def test_m5_wt_not_in_orf(self):
        scenario = self.scenario
        row = scenario.rows[0]
        # A WT window that exists in the final sequence but not in the ORF.
        offset = len(scenario.five) + len(scenario.orf) + 5
        row[4] = scenario.final[offset - 15:offset]
        row[6] = scenario.final[offset:offset + 12]
        row[5] = scenario.final[offset + 12:offset + 27]
        report = scenario.report()
        self.assertEqual(broken(report), ["M5"])
        self.assertIn("wt", report["row_flags"][0])

    def test_m6_too_many_rows_on_one_coordinate(self):
        scenario = Scenario(sites=1, variants_per_site=mbv.MAX_ROWS_PER_COORDINATE)
        self.assertEqual(broken(scenario.report()), [])
        scenario = Scenario(sites=1, variants_per_site=mbv.MAX_ROWS_PER_COORDINATE + 1)
        report = scenario.report()
        self.assertIn("M6", broken(report))
        self.assertEqual(len(report["violations"]["M6"]), mbv.MAX_ROWS_PER_COORDINATE + 1)

    def test_m7_one_start_two_ends(self):
        self.scenario.rows[1][3] = self.scenario.rows[1][3] + 3
        report = self.scenario.report()
        self.assertIn("M7", broken(report))
        self.assertEqual({row for row, _ in report["violations"]["M7"]}, {3, 4, 5, 6})

    def test_m8_too_close_to_barcode(self):
        scenario = self.scenario
        # Put a WT window 20 bp ahead of the barcode instead of inside the ORF.
        start = scenario.final.index(BARCODE) - 20
        scenario.rows[0][4] = scenario.final[start - 15:start]
        scenario.rows[0][6] = scenario.final[start:start + 8]
        scenario.rows[0][5] = scenario.final[start + 8:start + 23]
        report = scenario.report()
        self.assertIn("M8", broken(report))
        self.assertIn("12 bp from a barcode", report["violations"]["M8"][0][1])

    def test_m8_passes_when_there_is_no_barcode(self):
        scenario = Scenario()
        scenario.final = scenario.five + scenario.orf + scenario.three
        report = mbv.validate(
            mbv.read_multibase("mb.xlsx", multibase_workbook(scenario.rows)),
            mbv.read_ssvl("ssvl.xlsx", ssvl_workbook(scenario.orf, scenario.final, scenario.sites,
                                                     barcoded=False)))
        self.assertEqual(broken(report), [])

    # ----------------------------------------------------------------- SSVL rules
    def test_s1_checkbox_count_mismatch(self):
        multibase, form = self.scenario.files()
        form = ssvl_workbook(self.scenario.orf, self.scenario.final, self.scenario.sites + 2,
                             five_flank=self.scenario.barcode_five,
                             three_flank=self.scenario.barcode_three,
                             barcode_rows=self.scenario.sites + 2)
        report = mbv.validate(mbv.read_multibase("mb.xlsx", multibase),
                              mbv.read_ssvl("ssvl.xlsx", form))
        self.assertEqual(broken(report), ["S1"])
        self.assertIn("5 ticked", report["violations"]["S1"][0])

    def test_s1_ticked_site_without_a_variant(self):
        report = self.scenario.report(variants=False)
        self.assertEqual(broken(report), ["S1"])
        self.assertEqual(len(report["violations"]["S1"]), 2)

    def test_s2_barcode_row_count(self):
        report = self.scenario.report(barcode_rows=2)
        self.assertEqual(broken(report), ["S2"])
        self.assertIn("2 barcode rows", report["violations"]["S2"][0])

    def test_s2_flanks_must_match_final_sequence(self):
        report = self.scenario.report(five_flank=dna(26, 99))
        self.assertEqual(broken(report), ["S2"])
        self.assertIn("5' flank does not match", report["violations"]["S2"][0])
        report = self.scenario.report(three_flank=dna(26, 98))
        self.assertIn("3' flank does not match", report["violations"]["S2"][0])

    def test_s2_is_skipped_when_barcodes_are_not_requested(self):
        report = self.scenario.report(barcoded=False, barcode_rows=0)
        self.assertEqual(broken(report), [])

    # -------------------------------------------------------------------- output
    def test_report_workbook_highlights_broken_cells(self):
        self.scenario.rows[1][7] = "A" * 19          # M3, variant column
        report = self.scenario.report()
        blob = mbv.build_report(report)
        workbook = openpyxl.load_workbook(io.BytesIO(blob))
        self.assertEqual(workbook.sheetnames, ["Summary", "Multibase"])
        summary = workbook["Summary"]
        results = {row[0].value: row[3].value for row in summary.iter_rows(min_row=1)
                   if row[0].value in mbv.RULE_TEXT}
        self.assertEqual(results["M3"], "FAIL")
        self.assertEqual(results["M1"], "PASS")
        sheet = workbook["Multibase"]
        self.assertEqual(sheet.max_row, len(self.scenario.rows) + 1)
        flagged = sheet.cell(row=3, column=9)        # second data row, Variant DNA
        self.assertEqual(flagged.fill.fgColor.rgb[-6:], "FFC7CE")
        self.assertEqual(sheet.cell(row=3, column=10).value, "M3")
        self.assertEqual(sheet.cell(row=2, column=9).fill.fill_type, None)

    def test_output_name_keeps_the_source_stem(self):
        self.assertEqual(mbv.output_name("SiteTx_multibase_FBXO38.xlsx"),
                         f"SiteTx_multibase_FBXO38{mbv.SUFFIX}.xlsx")
        self.assertIn(mbv.VERSION, mbv.SUFFIX)

    def test_summary_text_lists_broken_rules(self):
        self.scenario.rows[1][7] = "A" * 19
        text = mbv.summary_text(self.scenario.report())
        self.assertIn("M3", text)
        self.assertIn("1 rule(s) broken", text)

    # ------------------------------------------------------------ Colab plumbing
    def test_chunked_upload_pairs_both_forms(self):
        import base64
        multibase, form = self.scenario.files()
        upload = mbv.Upload()
        first = upload.receive_json("u1", "mb.xlsx", 0, 1,
                                    base64.b64encode(multibase).decode(), True)
        self.assertTrue(first.get("waiting"))
        chunks = [form[i:i + 5000] for i in range(0, len(form), 5000)]
        for index, chunk in enumerate(chunks):
            last = index == len(chunks) - 1
            answer = upload.receive_json("u2", "ssvl.xlsx", index, len(chunks),
                                         base64.b64encode(chunk).decode(), last)
        self.assertTrue(answer.get("ready"))
        self.assertTrue(answer["name"].endswith(f"{mbv.SUFFIX}.xlsx"))
        name, blob = upload.pop_result("u2")
        self.assertTrue(blob.startswith(b"PK"))

    def test_chunked_upload_reports_errors(self):
        import base64
        upload = mbv.Upload()
        answer = upload.receive_json("u1", "notes.txt", 0, 1,
                                     base64.b64encode(b"hello").decode(), True)
        self.assertIn("error", answer)

    def test_notebook_embeds_the_current_module(self):
        notebook = json.loads((ROOT / "Multibase_Validator.ipynb").read_text())
        source = "".join(notebook["cells"][1]["source"])
        self.assertIn(f'VERSION = "{mbv.VERSION}"', source)
        self.assertIn((ROOT / "upload.html").read_text().strip()[:60], source)
        self.assertEqual(notebook["metadata"]["sw_tools"]["version"], mbv.VERSION)


class BatchTests(unittest.TestCase):
    """Folder mode: pairing by file name, one ZIP, one summary row per pair."""

    def setUp(self):
        warnings.simplefilter("ignore")
        self.folder = Path(__file__).parent / "_batch_tmp"
        self.folder.mkdir(exist_ok=True)
        self.written = []

    def tearDown(self):
        import shutil
        shutil.rmtree(self.folder, ignore_errors=True)

    def write(self, name, data):
        path = self.folder / name
        path.write_bytes(data)
        self.written.append((name, path))
        return path

    def add_set(self, gene, **ssvl):
        scenario = Scenario()
        multibase, form = scenario.files(**ssvl)
        self.write(f"SiteTx_multibase_{gene}.xlsx", multibase)
        self.write(f"SiteTx_SVL_form_multibase_Tranche2_{gene}.xlsx", form)
        return scenario

    def test_pair_key_uses_the_last_word(self):
        self.assertEqual(mbv.pair_key("SiteTx_multibase_FBXO38.xlsx"), "FBXO38")
        self.assertEqual(mbv.pair_key("SiteTx_SVL_form_multibase_Tranche2_FBXO38.xlsx"),
                         "FBXO38")
        self.assertEqual(mbv.pair_key("plain.xlsx"), "PLAIN")

    def test_pair_folder_matches_both_halves(self):
        self.add_set("AAA")
        self.add_set("BBB")
        pairs, problems = mbv.pair_folder(self.written)
        self.assertEqual(sorted(pairs), ["AAA", "BBB"])
        self.assertEqual(problems, [])
        self.assertIn("multibase", pairs["AAA"])
        self.assertIn("ssvl", pairs["AAA"])

    def test_pair_key_ignores_words_that_say_what_a_file_is(self):
        for name, key in (
                ("SiteTx_multibase_FBXO38.xlsx", "FBXO38"),
                ("SiteTx_SVL_form_multibase_Tranche2_FBXO38.xlsx", "FBXO38"),
                ("FBXO38_multibase_v2.xlsx", "FBXO38"),
                ("multibase_KLHL12.xlsx", "KLHL12"),
                ("SVL_form_KLHL12_Tranche2.xlsx", "KLHL12"),
                ("Copy of SiteTx_multibase_VHL.xlsx", "VHL"),
                ("SiteTx_SVL_form_multibase_Tranche2_VHL (1).xlsx", "VHL"),
                ("ssvl-KEAP1-v3.xlsx", "KEAP1"),
                ("KEAP1 multibase FINAL.xlsx", "KEAP1")):
            self.assertEqual(mbv.pair_key(name), key, name)

    def test_names_that_differ_in_shape_still_pair(self):
        scenario = Scenario()
        multibase, form = scenario.files()
        self.write("multibase_KLHL12.xlsx", multibase)
        self.write("SVL_form_KLHL12_Tranche2.xlsx", form)
        pairs, problems = mbv.pair_folder(self.written)
        self.assertEqual(sorted(pairs), ["KLHL12"])
        self.assertEqual(problems, [])

    def test_a_shared_prefix_never_pairs_two_different_sets(self):
        scenario = Scenario()
        multibase, form = scenario.files()
        self.write("SiteTx_multibase_DCAF1.xlsx", multibase)
        self.write("SiteTx_SVL_form_multibase_Tranche2_DCAF15.xlsx", form)
        pairs, problems = mbv.pair_folder(self.written)
        self.assertEqual(pairs, {})
        self.assertEqual(len(problems), 2)
        self.assertTrue(any("DCAF1:" in problem for problem in problems))
        self.assertTrue(any("DCAF15:" in problem for problem in problems))

    def test_a_near_miss_pairs_on_the_shared_key_word_with_a_note(self):
        scenario = Scenario()
        multibase, form = scenario.files()
        self.write("multibase_GID4.xlsx", multibase)
        self.write("SSVL_GID4_resubmission_2.xlsx", form)
        pairs, problems = mbv.pair_folder(self.written)
        self.assertEqual(sorted(pairs), ["GID4"])
        self.assertEqual(len(problems), 1)
        self.assertIn("paired on 'GID4'", problems[0])
        self.assertIn("check that is right", problems[0])

    def test_pair_folder_reports_an_unmatched_file(self):
        self.add_set("AAA")
        scenario = Scenario()
        self.write("SiteTx_multibase_LONELY.xlsx", scenario.files()[0])
        pairs, problems = mbv.pair_folder(self.written)
        self.assertEqual(sorted(pairs), ["AAA"])
        self.assertEqual(len(problems), 1)
        self.assertIn("LONELY", problems[0])
        self.assertIn("no SSVL form", problems[0])

    def test_validate_batch_zips_a_report_per_pair(self):
        self.add_set("AAA")
        broken_set = self.add_set("BBB")
        # Break one rule in the BBB multibase form and rewrite it.
        broken_set.rows[0][7] = "A" * 19
        (self.folder / "SiteTx_multibase_BBB.xlsx").write_bytes(
            multibase_workbook(broken_set.rows))
        name, path, results, problems = mbv.validate_batch(
            self.written, zip_stem="tranche", workdir=self.folder / "work")
        self.assertEqual(name, f"tranche{mbv.SUFFIX}.zip")
        import zipfile as zf
        with zf.ZipFile(path) as archive:
            names = archive.namelist()
            summary = archive.read(mbv.BATCH_SUMMARY_NAME).decode()
        self.assertIn(f"SiteTx_multibase_AAA{mbv.SUFFIX}.xlsx", names)
        self.assertIn(f"SiteTx_multibase_BBB{mbv.SUFFIX}.xlsx", names)
        self.assertNotIn("unpaired_files.txt", names)
        self.assertEqual(len(results), 2)
        rows = [line.split(",") for line in summary.strip().splitlines()]
        self.assertEqual(rows[0][0], "Set")
        self.assertEqual(rows[1][0], "AAA")
        self.assertEqual(rows[1][3], "PASS")
        self.assertIn("M3", summary)

    def test_validate_batch_keeps_going_after_a_bad_pair(self):
        self.add_set("AAA")
        scenario = Scenario()
        self.write("SiteTx_multibase_BAD.xlsx", scenario.files()[0])
        self.write("SiteTx_SVL_form_multibase_Tranche2_BAD.xlsx",
                   ssvl_workbook(scenario.orf, "", 3))   # no final sequence
        name, path, results, problems = mbv.validate_batch(
            self.written, workdir=self.folder / "work")
        outcomes = dict(results)
        self.assertNotIn("error", outcomes["AAA"])
        self.assertIn("FINAL SEQUENCE", outcomes["BAD"]["error"])
        _, _, overview = mbv.run_folder(self.written, workdir=self.folder / "work2")
        self.assertIn("AAA: PASS", overview)
        self.assertIn("BAD: ERROR", overview)

    def test_unpaired_files_are_listed_in_the_zip(self):
        self.add_set("AAA")
        self.write("SiteTx_multibase_LONELY.xlsx", Scenario().files()[0])
        name, path, results, problems = mbv.validate_batch(
            self.written, workdir=self.folder / "work")
        import zipfile as zf
        with zf.ZipFile(path) as archive:
            self.assertIn("LONELY", archive.read("unpaired_files.txt").decode())

    def test_an_interrupted_run_is_picked_back_up(self):
        self.add_set("AAA")
        self.add_set("BBB")
        work = self.folder / "work"
        mbv.validate_batch(self.written, zip_stem="tranche", workdir=work)
        reports = sorted(path.name for path in work.iterdir())
        self.assertEqual(len(reports), 2)
        # Lose one report, as a kernel restart mid-run would: only it is redone.
        (work / reports[1]).unlink()
        said = []
        name, path, results, problems = mbv.validate_batch(
            self.written, zip_stem="tranche", workdir=work, progress=said.append)
        self.assertIn("already done in an earlier run", "\n".join(said))
        self.assertIn("2/2 report(s) written", "\n".join(said))
        import zipfile as zf
        with zf.ZipFile(path) as archive:
            self.assertEqual(len([n for n in archive.namelist() if n.endswith(".xlsx")]), 3)

    def test_a_folder_with_no_pairs_is_refused(self):
        with self.assertRaises(mbv.ValidationError):
            mbv.validate_batch([], workdir=self.folder / "work")

    def test_drive_folder_id_from_link_or_id(self):
        folder = "1yWPqeE5c2Jemd-Ut-zGiMcj26QPw9ny8"
        self.assertEqual(mbv.drive_folder_id(folder), folder)
        self.assertEqual(
            mbv.drive_folder_id(f"https://drive.google.com/drive/u/0/folders/{folder}"), folder)
        self.assertEqual(mbv.drive_folder_id(f"https://drive.google.com/drive/folders/{folder}?usp=sharing"),
                         folder)
        with self.assertRaises(mbv.ValidationError):
            mbv.drive_folder_id("not a folder")

    def test_notebook_has_the_drive_folder_cell(self):
        notebook = json.loads((ROOT / "Multibase_Validator.ipynb").read_text())
        folder_cell = "".join(notebook["cells"][-1]["source"])
        self.assertIn("drive_folder", folder_cell)
        self.assertIn("drive_download_folder", folder_cell)
        self.assertIn("run_folder", folder_cell)
        self.assertIn("authenticate_user", folder_cell)


class ConsolidationTests(unittest.TestCase):
    """One workbook for a tranche: a roll-up tab and every set's rule results."""

    def setUp(self):
        warnings.simplefilter("ignore")
        self.folder = Path(__file__).parent / "_cons_tmp"
        self.folder.mkdir(exist_ok=True)
        self.written = []

    def tearDown(self):
        import shutil
        shutil.rmtree(self.folder, ignore_errors=True)

    def make_report(self, gene, break_rule=False):
        scenario = Scenario()
        if break_rule:
            scenario.rows[0][7] = "A" * 19          # M3
        multibase, form = scenario.files()
        multibase = multibase_workbook(scenario.rows)
        name, blob, report = mbv.validate_pair(f"SiteTx_multibase_{gene}.xlsx", multibase,
                                               f"SiteTx_SVL_form_Tranche2_{gene}.xlsx", form)
        path = self.folder / name
        path.write_bytes(blob)
        self.written.append((name, path))
        return name, report

    def test_report_workbooks_are_classified_as_reports(self):
        name, _ = self.make_report("AAA")
        self.assertEqual(mbv.classify(name, (self.folder / name).read_bytes()), "report")

    def test_reports_are_not_mistaken_for_input_forms(self):
        self.make_report("AAA")
        pairs, problems = mbv.pair_folder(self.written)
        self.assertEqual(pairs, {})
        self.assertEqual(problems, [])

    def test_uploader_rejects_a_report(self):
        name, _ = self.make_report("AAA")
        import base64
        answer = mbv.Upload().receive_json(
            "u1", name, 0, 1, base64.b64encode((self.folder / name).read_bytes()).decode(), True)
        self.assertIn("validation report", answer.get("error", ""))

    def test_read_report_recovers_the_summary(self):
        name, report = self.make_report("AAA", break_rule=True)
        record = mbv.read_report(name, (self.folder / name).read_bytes())
        self.assertEqual(record["set"], "AAA")
        self.assertEqual(record["multibase"], "SiteTx_multibase_AAA.xlsx")
        self.assertEqual(len(record["rules"]), 10)
        by_rule = {entry["rule"]: entry for entry in record["rules"]}
        self.assertEqual(by_rule["M3"]["result"], "FAIL")
        self.assertEqual(by_rule["M3"]["broken"], 1)
        self.assertEqual(by_rule["M1"]["result"], "PASS")
        self.assertEqual(record["header"]["Variant rows"], report["stats"]["rows"])

    def test_consolidated_workbook_has_both_tabs(self):
        self.make_report("AAA")
        self.make_report("BBB", break_rule=True)
        records, problems = mbv.consolidate_report_files(self.written)
        self.assertEqual(problems, [])
        blob = mbv.build_consolidated(records, title="tranche")
        workbook = openpyxl.load_workbook(io.BytesIO(blob))
        self.assertEqual(workbook.sheetnames,
                         [mbv.CONSOLIDATED_SHEET, mbv.FINDINGS_SHEET, mbv.RULE_KEY_SHEET])
        key_sheet = workbook[mbv.RULE_KEY_SHEET]
        key_rows = {row[0]: row for row in key_sheet.iter_rows(min_row=4, values_only=True)}
        self.assertEqual(sorted(key_rows), sorted(mbv.MULTIBASE_RULES + mbv.SSVL_RULES))
        self.assertEqual(key_rows["M8"][2], mbv.RULE_TEXT["M8"])
        self.assertIn("within 35 bp of a barcode", key_rows["M8"][3])
        self.assertTrue(all(row[4] for row in key_rows.values()))   # every rule says where
        overview = workbook[mbv.CONSOLIDATED_SHEET]
        rows = {row[0]: row for row in overview.iter_rows(min_row=4, values_only=True)}
        self.assertEqual(rows["AAA"][1], "PASS")
        self.assertEqual(rows["BBB"][1], "FAIL")
        self.assertEqual(rows["BBB"][2], "M3")
        self.assertEqual(rows["BBB"][9], 1)           # the M3 column
        findings = workbook[mbv.FINDINGS_SHEET]
        self.assertEqual(findings.max_row, 1 + 2 * 10)
        self.assertEqual(findings["A2"].value, "AAA")

    def test_run_folder_consolidates_a_folder_of_reports(self):
        self.make_report("AAA")
        self.make_report("BBB")
        name, path, overview = mbv.run_folder(self.written, stem="tranche",
                                              workdir=self.folder / "work")
        self.assertEqual(name, f"tranche_consolidated_v{mbv.VERSION}.xlsx")
        self.assertIn("Consolidated 2 report(s)", overview)
        workbook = openpyxl.load_workbook(path)
        self.assertEqual(workbook[mbv.CONSOLIDATED_SHEET]["A4"].value, "AAA")

    def test_run_folder_validates_a_folder_of_forms(self):
        scenario = Scenario()
        multibase, form = scenario.files()
        for name, data in (("SiteTx_multibase_AAA.xlsx", multibase),
                           ("SiteTx_SVL_form_Tranche2_AAA.xlsx", form)):
            path = self.folder / name
            path.write_bytes(data)
            self.written.append((name, path))
        name, path, overview = mbv.run_folder(self.written, stem="tranche",
                                              workdir=self.folder / "work")
        self.assertTrue(name.endswith(".zip"))
        self.assertIn("1 set(s) validated", overview)
        import zipfile as zf
        with zf.ZipFile(path) as archive:
            self.assertIn(mbv.consolidated_name("tranche"), archive.namelist())

    def test_run_folder_rejects_an_unrelated_folder(self):
        (self.folder / "notes.txt").write_text("nothing to see")
        with self.assertRaises(mbv.ValidationError):
            mbv.run_folder([("notes.txt", self.folder / "notes.txt")])


class PrivateFixtureTests(unittest.TestCase):
    """Checks against customer workbooks held outside GitHub."""

    def test_private_fixtures(self):
        warnings.simplefilter("ignore")
        catalog = json.loads((Path(__file__).parent / "private_fixtures.json").read_text())
        folder = os.environ.get("MBV_PRIVATE_FIXTURES")
        if not folder:
            self.skipTest("MBV_PRIVATE_FIXTURES is not set; customer workbooks stay off GitHub.")
        folder = Path(folder)
        checked = 0
        for case in catalog["fixtures"]:
            multibase = folder / case["multibase"]
            form = folder / case["ssvl"]
            if not multibase.exists() or not form.exists():
                print(f"SKIPPED (fixture missing): {case['multibase']} + {case['ssvl']}")
                continue
            for path, expected in ((multibase, case["multibase_sha256"]),
                                   (form, case["ssvl_sha256"])):
                self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), expected,
                                 f"{path.name} is not the catalogued fixture")
            report = mbv.validate(mbv.read_multibase(multibase.name, multibase.read_bytes()),
                                  mbv.read_ssvl(form.name, form.read_bytes()))
            for key, value in case["expect"]["stats"].items():
                self.assertEqual(report["stats"][key], value, f"{case['multibase']}: {key}")
            self.assertEqual(broken(report), case["expect"]["broken"], case["multibase"])
            for rule, count in case["expect"]["counts"].items():
                self.assertEqual(len(report["violations"][rule]), count,
                                 f"{case['multibase']}: {rule}")
            checked += 1
        if not checked:
            self.skipTest("No private fixtures were available.")


if __name__ == "__main__":
    unittest.main(verbosity=2)
