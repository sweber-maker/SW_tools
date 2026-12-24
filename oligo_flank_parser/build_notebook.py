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


# Uploads are spooled to /content and parsed straight into a ZIP there: neither the
# upload nor the output is ever held in the kernel's memory or passed through the frame.
_uploader = ofp.Upload(_template, spool_dir="/content", output_dir="/content")


def _on_upload(*args):
    out = _uploader.receive_json(*args)
    if out.get("ready"):  # last chunk parsed: hand Colab the ZIP that is already on disk
        try:
            zip_name, zip_path = _uploader.pop_result(args[0])
            from google.colab import files as _colab_files
            _colab_files.download(zip_path)
        except Exception as exc:
            out = {{"error": "Parsed OK, but the automatic download failed (" + str(exc)
                    + "). The ZIP is in the Colab Files panel under /content."}}
    return JSON(out)


_host = "flank_" + uuid.uuid4().hex
output.register_callback(_host + ".upload", lambda *args: _on_upload(*args))
display(HTML(UPLOAD_HTML.replace("__HOST_ID__", _host).replace("__CALLBACK_UPLOAD__", _host + ".upload")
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
                        "Accepts a filled MGF submission form (.xlsx), a codon-optimisation output "
                        "workbook with a `Results` tab (only that tab is read), or a plain "
                        "sequence list (.csv, .xlsx, FASTA, .txt). Each file downloads as a ZIP "
                        "with the parsed MGF form and a Name / 5' Flank / Sequence / 3' Flank "
                        "CSV. A pool larger than one form holds (696,000 sequences) is split "
                        "into numbered forms with a manifest.\n"]},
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
