"""Build Oligo_Flank_Parser.ipynb from oligo_flank_parser.py and upload.html.

Usage: python build_notebook.py <git-commit-holding-the-template>
The template is fetched in Colab from that commit and checked against its SHA-256.
"""
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import oligo_flank_parser as ofp  # noqa: E402

REPO = "sweber-maker/SW_tools"


def build(commit):
    source = (HERE / "oligo_flank_parser.py").read_text()
    page = (HERE / "upload.html").read_text()
    for text in (source, page):
        if "'''" in text:
            raise SystemExit("Embedded sources must not contain triple single quotes.")
    template = ofp.DEFAULT_TEMPLATE.read_bytes()
    url = (f"https://raw.githubusercontent.com/{REPO}/{commit}/oligo_flank_parser/templates/"
           + ofp.TEMPLATE_NAME)
    accept = ",".join(sorted(ofp.EXCEL_EXTENSIONS | ofp.TEXT_EXTENSIONS))
    code = f'''# @title ▶ Start oligo flank parser {{ display-mode: "form" }}
# Click ▶ once, then drop or choose files. Everything below runs automatically.
import base64, hashlib, sys, types, urllib.request, uuid
from IPython.display import HTML, JSON, display
from google.colab import output

TEMPLATE_URL = "{url}"
TEMPLATE_SHA256 = "{hashlib.sha256(template).hexdigest()}"

MODULE_SOURCE = r\'\'\'{source}\'\'\'

UPLOAD_HTML = r\'\'\'{page}\'\'\'

ofp = types.ModuleType("oligo_flank_parser")
exec(compile(MODULE_SOURCE, "oligo_flank_parser.py", "exec"), ofp.__dict__)
sys.modules["oligo_flank_parser"] = ofp
_template_cache = []


def _template():
    if not _template_cache:
        with urllib.request.urlopen(TEMPLATE_URL, timeout=60) as response:
            blob = response.read()
        if hashlib.sha256(blob).hexdigest() != TEMPLATE_SHA256:
            raise ofp.ParseError("The MGF template download did not match this release.")
        _template_cache.append(blob)
    return _template_cache[0]


def _parse_upload(name, encoded):
    try:
        result = ofp.parse_file(name, base64.b64decode(encoded, validate=True), _template)
        zip_name, data = ofp.bundle(result)
        return {{"name": zip_name, "data": base64.b64encode(data).decode("ascii"),
                "message": ofp.summary(result) + "\\nZIP: " + ", ".join(result["files"])}}
    except ofp.ParseError as exc:
        return {{"error": str(exc)}}
    except Exception as exc:  # surface unexpected problems in the page, not a silent hang
        return {{"error": type(exc).__name__ + ": " + str(exc)}}


_host = "flank_" + uuid.uuid4().hex
output.register_callback(_host + ".parse", lambda name, data: JSON(_parse_upload(name, data)))
display(HTML(UPLOAD_HTML.replace("__HOST_ID__", _host).replace("__CALLBACK__", _host + ".parse")
             .replace("__VERSION__", ofp.VERSION).replace("__ACCEPT__", "{accept}")))
'''
    nb = {
        "nbformat": 4,
        "nbformat_minor": 5,
        "metadata": {
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "colab": {"name": f"Oligo flank parser {ofp.VERSION}", "provenance": []},
            "sw_tools": {"version": ofp.VERSION, "template_url": url,
                         "template_sha256": hashlib.sha256(template).hexdigest()},
        },
        "cells": [
            {"id": "intro", "cell_type": "markdown", "metadata": {"id": "intro"},
             "source": [f"# Oligo flank parser · {ofp.VERSION}\n",
                        "**Click ▶ below once**, then drop or choose one or more files.\n",
                        "Accepts a filled MGF submission form (.xlsx) or a plain sequence list "
                        "(.csv, .xlsx, FASTA, .txt). Each file downloads as a ZIP with the parsed "
                        "MGF form and a Name / 5' Flank / Sequence / 3' Flank CSV.\n"]},
            {"id": "parser", "cell_type": "code", "execution_count": None, "outputs": [],
             "metadata": {"id": "parser", "cellView": "form", "tags": ["hide-input"]},
             "source": code.splitlines(keepends=True)},
        ],
    }
    (HERE / "Oligo_Flank_Parser.ipynb").write_text(json.dumps(nb, indent=1, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    build(sys.argv[1])
