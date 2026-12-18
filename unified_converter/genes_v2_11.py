"""Convert v4.2 workbooks with more than two constructs into the Twist genes template.

Scope (release 2.09): when any v4.2 row carries a third or fourth construct the normal
v3.1 / EC_upload routes stay rejected (unchanged policy). Instead of the audited
Name/Sequence/Vector DNA-only table used through 2.08, this release emits the genes
submission template (columns NAME | SEQUENCE | VECTOR) as the only converted output.

Rules captured from the customer spec and the paired Maiken_Carlos v4.2 -> Lundbeck genes
example:

* Output one row per populated construct block, ordered construct-major: every construct 1,
  then every construct 2, and so on (not row-major). Within a construct the designs follow the
  rearranged workbook order (2.11): four-construct designs first, then three, two and one; rows
  with the same number of constructs keep their source order.
* SEQUENCE is the construct insert exactly as supplied, UNLESS both the Kozak setting and
  the Leader setting are "Twist Sequence" (Twist adds them, so they are not in the insert):
  then SEQUENCE = Kozak DNA + Leader DNA + insert. There is no per-signal "or"; the two
  settings must agree. Mismatched settings are a hard error, never a guess.
* VECTOR: strip a leading "Empty Vector - " label (e.g. "Empty Vector - pTwist CMV BG WPRE
  Neo-NotI_XbaI" -> "pTwist CMV BG WPRE Neo-NotI_XbaI"). A value that matches the known Twist
  catalog vector list is emitted in its canonical form; anything else is passed through as
  entered. The catalog list already encodes insertion sites (a single-site vector is listed by
  name alone; a multi-site vector is listed as "[vector name]-[insertion site]").
* An amino-acid insert cannot become a DNA genes row. Those constructs are failed for the
  genes template and instead written to the codon-optimization input template (CSV), so the
  customer can run optimization and resubmit. Protein is never reverse translated here.

Never silently export a partially failed construct set: any hard error produces the audit and
report only, no genes/codon file.
"""
import io
import json
import re
from collections import Counter

import openpyxl

VERSION = "2.11"

# Known Twist catalog vectors, sourced from the bundled v4.2 template "Dropdown Lists" heavy /
# light / construct-3 / construct-4 vector menus. Placeholder and "Custom - ..." options are
# excluded. The list is the authority for "if the vector is found on the list, use it as-is";
# the only rewrite applied to a listed value is the "Empty Vector - " prefix strip below.
CATALOG_VECTORS = (
    "Empty Vector - pTwist CMV BG WPRE Neo-NotI_XbaI",
    "pTwist CMV hIgG1-HuIgG1Fc_TAG",
    "pTwist CMV hIgG2-HuIgG2Fc_TAG",
    "pTwist CMV hIgG4 S228P-HuIgG4_TAG",
    "pTwist CMV hIgG1 - L403S - hIgG1 L403S",
    "pTwist CMV hIgG1 - LALAPG + YTE-hIgG1",
    "pTwist CMV hIgG1-Fc-VHHFc_TAG",
    "pTwist CMV hIgG2-Fc-VHHFc_TAG",
    "pTwist CMV mIgG2a (truncated) - VHH mIgG2a",
    "pTwist CMV rbIgG1-rbIgG1",
    "pTwist CMV mIgG2a-mIgG2a",
    "pTwist CMV bispecific hIgG1 (knob) - bispecific hIgG1 full knob",
    "pTwist CMV bispecific hIgG1 (hole) - bispecific hIgG1 full hole",
    "pTwist CMV bispecific hIgG1-Fc (Knob)",
    "pTwist CMV hIgL2-Lambda_TAG",
    "pTwist CMV hIgK-Kappa_TAG",
    "pTwist CMV rbIgk2-rbIgk2",
    "pTwist CMV rbIgk1-rbIgk1",
    "pTwist CMV mIgL2-mIgL2",
    "pTwist CMV mIgL1-mIgL1",
    "pTwist CMV mIgk-mIgk",
    "pTwist CMV bispecific hIgG1-Fc (Hole)",
    "hIgG1 - stump-hole-bispecific (w/o stump)",
    "pTwist CMV hIgG1 - M428L/N434S-hIgG1 M428L/N434S",
    "pTwist CMV hIgG1 - LALAPG + YTE-hIgG1L234A_L235A+P329G+M252Y_S254T_T256E",
)

EMPTY_VECTOR_PREFIX = "empty vector -"

PROTEIN_ALPHABET = set("ACDEFGHIKLMNPQRSTVWY")

# Codon-optimization input template column order and fixed defaults (from the li_last-mode.csv
# reference). Only id / organism / flank_five / sequence vary per construct.
CODON_COLUMNS = (
    "id", "seq_type", "organism", "flank_five", "sequence", "flank_three",
    "patterns_to_avoid", "preserved_sites", "product_type", "removal_patterns_only",
    "gene_repair_only", "skip_gene_scoring", "skip_gene_repair", "gene_score_cutoff",
    "gene_repair_mode_from_hub",
)
CODON_DEFAULTS = {
    "seq_type": "igg",
    "flank_three": "",
    "patterns_to_avoid": "",
    "preserved_sites": "",
    "product_type": "gene_pool",
    "removal_patterns_only": "FALSE",
    "gene_repair_only": "FALSE",
    "skip_gene_scoring": "FALSE",
    "skip_gene_repair": "FALSE",
    "gene_score_cutoff": "0.4",
    "gene_repair_mode_from_hub": "last-mode",
}


def _text(value):
    return "" if value is None else str(value).strip()


def _meaningful(value):
    text = _text(value)
    return text != "" and "PLEASE SELECT" not in text.upper()


def _norm(value):
    return re.sub(r"\s+", " ", _text(value)).lower()


_CATALOG_LOOKUP = {_norm(v): v for v in CATALOG_VECTORS}


def catalog_vector(value):
    """Return (canonical_vector_text, recognized). Strips a leading 'Empty Vector - ' label;
    returns a known catalog value verbatim; otherwise returns the input unchanged."""
    text = _text(value)
    if not _meaningful(text):
        return "", False
    recognized = _norm(text) in _CATALOG_LOOKUP
    if _norm(text).startswith(EMPTY_VECTOR_PREFIX):
        stripped = text[text.lower().find("-") + 1:].strip()
        if stripped:
            return stripped, True
    if recognized:
        return _CATALOG_LOOKUP[_norm(text)], True
    return text, False


def _dna(value):
    """Literal A/C/G/T only (whitespace/case normalized); '' if not DNA. Never reverse translate."""
    text = re.sub(r"\s+", "", _text(value)).upper()
    if text and re.fullmatch("[ACGT]+", text):
        return text
    return ""


def _is_dna(value):
    return _dna(value) != ""


def _is_protein(value):
    text = re.sub(r"\s+", "", _text(value)).upper().rstrip("*")
    if not text:
        return False
    return set(text) <= PROTEIN_ALPHABET and not re.fullmatch("[ACGT]+", text)


def _is_twist_sequence(setting):
    return _norm(setting) == "twist sequence"


def organism_from_cellline(cellline):
    text = _norm(cellline)
    if "hek" in text:
        return "Homo sapiens"
    if "cho" in text:
        return "Cricetulus griseus"
    return ""


def read_cellline(blob):
    """Read the v4.2 'Antibody Settings' Cell Line value (col B of the 'Cell Line*' row)."""
    try:
        wb = openpyxl.load_workbook(io.BytesIO(blob), read_only=True, data_only=True)
    except Exception:
        return ""
    try:
        if "Antibody Settings" not in wb.sheetnames:
            return ""
        ws = wb["Antibody Settings"]
        for row in ws.iter_rows(values_only=True):
            if row and isinstance(row[0], str) and "cell line" in row[0].strip().lower():
                for cell in row[1:]:
                    if _meaningful(cell):
                        return _text(cell)
                return ""
        return ""
    finally:
        wb.close()


def _construct_name(block, record):
    if _meaningful(block.get("name")):
        return _text(block["name"])
    base = _text(record.get("antibody")) or f"row_{record['row']}"
    return f"{base}_construct_{block['index']}"


def _classify(block, record, cellline):
    """Return (kind, payload, warnings). kind is 'genes', 'codon' or 'error'."""
    name = _construct_name(block, record)
    vector, recognized = catalog_vector(block.get("vector"))
    warnings = []
    if not _meaningful(block.get("name")):
        warnings.append("Construct name derived from antibody name and construct index")
    if not _meaningful(block.get("vector")):
        warnings.append("Vector not supplied; left blank")
    elif not recognized:
        warnings.append("Vector not on the known Twist catalog list; passed through as entered")

    insert_raw = block.get("sequence")
    if not _meaningful(insert_raw):
        return "error", f"Row {record['row']}, construct {block['index']} ({name}): insert sequence is missing", warnings

    kset, lset = block.get("kozak_setting"), block.get("leader_setting")
    kozak_dna, leader_dna = _dna(block.get("kozak")), _dna(block.get("leader"))

    if _is_protein(insert_raw):
        # Amino-acid insert: cannot become a DNA genes row. Route to codon-optimization input
        # so the customer can optimize and resubmit. Protein is never reverse translated here.
        flank_five = kozak_dna + leader_dna
        row = {
            "id": name,
            "organism": organism_from_cellline(cellline),
            "flank_five": flank_five,
            "sequence": re.sub(r"\s+", "", _text(insert_raw)).upper(),
        }
        reason = []
        if _is_twist_sequence(kset) or _norm(kset) == "contained in insert sequence":
            reason.append("Kozak " + _text(kset))
        if _is_twist_sequence(lset) or _norm(lset) == "contained in insert sequence":
            reason.append("Leader " + _text(lset))
        warnings.append("Amino-acid insert routed to codon-optimization input" +
                        ("; " + ", ".join(reason) if reason else ""))
        if not flank_five:
            warnings.append("No Kozak/Leader DNA available for flank_five; left blank")
        if not row["organism"]:
            warnings.append("Cell line did not resolve to HEK/CHO; organism left blank")
        return "codon", row, warnings

    insert = _dna(insert_raw)
    if not insert:
        return "error", (f"Row {record['row']}, construct {block['index']} ({name}): insert is neither "
                         "literal A/C/G/T DNA nor recognizable protein; manual review required"), warnings

    twist_k, twist_l = _is_twist_sequence(kset), _is_twist_sequence(lset)
    if twist_k != twist_l:
        return "error", (f"Row {record['row']}, construct {block['index']} ({name}): Kozak setting "
                         f"({_text(kset) or 'blank'}) and Leader setting ({_text(lset) or 'blank'}) must "
                         "both be 'Twist Sequence' to concatenate; mixed settings are not converted"), warnings

    if twist_k and twist_l:
        if not kozak_dna:
            return "error", f"Row {record['row']}, construct {block['index']} ({name}): Twist Sequence Kozak is not literal DNA", warnings
        if not leader_dna:
            return "error", f"Row {record['row']}, construct {block['index']} ({name}): Twist Sequence Leader is not literal DNA", warnings
        sequence = kozak_dna + leader_dna + insert
        warnings.append("Kozak + Leader (Twist Sequence) concatenated to the insert")
    else:
        sequence = insert

    return "genes", {"name": name, "sequence": sequence, "vector": vector}, warnings


def construct_order(inspection):
    """Rearranged design order (2.11): most constructs first (4, 3, 2, 1), source order within.

    Returns the ordered source row numbers; `rank` maps a source row to its position so the
    genes and codon outputs follow the same arrangement as the rearranged v4.2 workbook."""
    records = [r for r in inspection.get("rows", [])]
    ordered = sorted(records, key=lambda r: (-len(r["constructs"]), r["row"]))
    return [r["row"] for r in ordered]


def _rank_map(inspection):
    return {row: position for position, row in enumerate(construct_order(inspection))}


def plan(inspection, cellline):
    """Classify every populated construct block, construct-major. Decide the output mode."""
    items = []  # (construct_index, source_row, kind, payload, warnings)
    for record in inspection["rows"]:
        for block in record["constructs"]:
            kind, payload, warnings = _classify(block, record, cellline)
            items.append((block["index"], record["row"], kind, payload, warnings, record))
    rank = _rank_map(inspection)
    items.sort(key=lambda item: (item[0], rank.get(item[1], item[1]), item[1]))

    audit = []
    errors = []
    genes_rows = []
    codon_rows = []
    any_warning = False
    for index, row, kind, payload, warnings, record in items:
        entry = {"source_row": row, "construct": index,
                 "name": payload if kind == "error" else payload.get("name") or payload.get("id"),
                 "antibody": record.get("antibody"), "kind": kind, "warnings": warnings}
        if warnings:
            any_warning = True
        if kind == "error":
            entry["error"] = payload
            errors.append(payload)
        elif kind == "genes":
            entry["vector"] = payload["vector"]
            entry["sequence_length"] = len(payload["sequence"])
            genes_rows.append(payload)
        else:
            entry["organism"] = payload["organism"]
            entry["flank_five_length"] = len(payload["flank_five"])
            codon_rows.append(payload)
        audit.append(entry)

    if not genes_rows and not codon_rows and not errors:
        errors.append("No populated constructs available to convert")

    # Duplicate construct names are retained and flagged, never silently deduplicated.
    names = [r["name"] for r in genes_rows] + [r["id"] for r in codon_rows]
    duplicates = {name for name, count in Counter(names).items() if count > 1}
    if duplicates:
        for entry in audit:
            if entry.get("name") in duplicates and entry["kind"] != "error":
                entry["warnings"].append("Construct name appears more than once; retained without deduplication")
                any_warning = True

    if errors:
        mode = "failed"
    elif codon_rows:
        mode = "codon_opt"
    else:
        mode = "genes"
    return {"mode": mode, "genes_rows": genes_rows, "codon_rows": codon_rows,
            "errors": errors, "audit": audit, "has_warnings": any_warning}


def codon_rows_for(inspection, cellline):
    """Same amino-acid logic as the genes route, used to add a codon-optimization input
    alongside the normal conversion for ANY format. Returns (codon_rows, audit), construct-major.
    Only amino-acid constructs are included; DNA constructs convert through the standard route."""
    items = []
    for record in inspection.get("rows", []):
        for block in record["constructs"]:
            kind, payload, warnings = _classify(block, record, cellline)
            if kind == "codon":
                items.append((block["index"], record["row"], payload, warnings, record))
    rank = _rank_map(inspection)
    items.sort(key=lambda item: (item[0], rank.get(item[1], item[1]), item[1]))
    rows = [payload for _, _, payload, _, _ in items]
    audit = [{"source_row": row, "construct": index, "name": payload["id"],
              "antibody": record.get("antibody"), "organism": payload["organism"],
              "flank_five_length": len(payload["flank_five"]), "warnings": warnings}
             for index, row, payload, warnings, record in items]
    return rows, audit


def genes_workbook(rows):
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "Sheet1"
    sheet.append(["NAME", "SEQUENCE", "VECTOR"])
    for row in rows:
        sheet.append([row["name"], row["sequence"], row["vector"]])
        for cell in sheet[sheet.max_row]:
            cell.data_type = "s"  # literal text, never formulas
    sheet.freeze_panes = "A2"
    for column, width in [("A", 32), ("B", 90), ("C", 44)]:
        sheet.column_dimensions[column].width = width
    output = io.BytesIO()
    workbook.save(output)
    workbook.close()
    return output.getvalue()


def codon_csv(rows):
    import csv
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(CODON_COLUMNS)
    for row in rows:
        values = dict(CODON_DEFAULTS)
        values.update(row)
        writer.writerow([values.get(column, "") for column in CODON_COLUMNS])
    return buffer.getvalue().encode("utf-8")


def convert_extra(blob, inspection, base, version=VERSION, source=None):
    """Build the genes (or codon-optimization) output for a rejected >2-construct workbook.

    Returns (generated_files, report_rows, audit). generated_files is a list of (filename, bytes).
    report_rows is a list of (label, count, status, detail)."""
    cellline = read_cellline(blob)
    result = plan(inspection, cellline)
    audit = {
        "converter_version": version,
        "source": source,
        "mode": result["mode"],
        "cell_line": cellline,
        "extra_construct_rows": list(inspection["extra_rows"]),
        "constructs": result["audit"],
        "errors": result["errors"],
    }
    generated = []
    report = []
    if result["mode"] == "genes":
        generated.append((f"{base}_genes.xlsx", genes_workbook(result["genes_rows"])))
        status = "REVIEW" if result["has_warnings"] else "OK"
        report.append(("genes", len(result["genes_rows"]), status,
                       "Genes template (NAME | SEQUENCE | VECTOR); normal conversions rejected"))
    elif result["mode"] == "codon_opt":
        generated.append((f"{base}_codon_opt_input.csv", codon_csv(result["codon_rows"])))
        detail = (f"{len(result['codon_rows'])} amino-acid construct(s) need codon optimization before a "
                  "genes submission; run optimization and resubmit the updated v4.2 form")
        ready = len(result["genes_rows"])
        if ready:
            detail += f"; {ready} DNA construct(s) are ready and will convert on resubmission"
        report.append(("codon_opt_input", len(result["codon_rows"]), "ACTION", detail))
    else:
        report.append(("genes", 0, "FAILED", "; ".join(result["errors"])))
    generated.append((f"{base}_genes_audit.json",
                      json.dumps(audit, indent=2, default=str).encode()))
    return generated, report, audit
