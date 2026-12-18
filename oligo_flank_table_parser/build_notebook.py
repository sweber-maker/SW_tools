"""Build Oligo_Flank_Table_Parser.ipynb from oligo_flank_table_parser.py and upload.html.

Usage: python build_notebook.py
The notebook embeds both sources, so it needs nothing from GitHub at run time.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import oligo_flank_table_parser as oftp  # noqa: E402

NOTEBOOK = HERE / "Oligo_Flank_Table_Parser.ipynb"


def build():
    source = (HERE / "oligo_flank_table_parser.py").read_text()
    page = (HERE / "upload.html").read_text()
    for text in (source, page):
        if "'''" in text:
            raise SystemExit("Embedded sources must not contain triple single quotes.")
    accept = ",".join(sorted(oftp.EXCEL_EXTENSIONS | oftp.TEXT_EXTENSIONS))
    code = f'''# @title ▶ Start oligo flank table parser {{ display-mode: "form" }}
# Click ▶ once, then drop or choose files. Everything below runs automatically.
import sys, types, uuid
from IPython.display import HTML, JSON, display
from google.colab import output

MODULE_SOURCE = r\'\'\'{source}\'\'\'

UPLOAD_HTML = r\'\'\'{page}\'\'\'

oftp = types.ModuleType("oligo_flank_table_parser")
exec(compile(MODULE_SOURCE, "oligo_flank_table_parser.py", "exec"), oftp.__dict__)
sys.modules["oligo_flank_table_parser"] = oftp
_uploader = oftp.Upload()


def _on_upload(*args):
    out = _uploader.receive_json(*args)
    if out.get("ready"):  # last slice parsed: write the file and let Colab serve it
        try:
            name, data = _uploader.pop_result(args[0])
            path = "/content/" + name
            with open(path, "wb") as handle:
                handle.write(data)
            from google.colab import files as _colab_files
            _colab_files.download(path)
        except Exception as exc:
            out = {{"error": "Parsed OK, but the automatic download failed (" + str(exc)
                    + "). The file is in the Colab Files panel under /content."}}
    return JSON(out)


_host = "flanktable_" + uuid.uuid4().hex
output.register_callback(_host + ".upload", lambda *args: _on_upload(*args))
display(HTML(UPLOAD_HTML.replace("__HOST_ID__", _host).replace("__CALLBACK_UPLOAD__", _host + ".upload")
             .replace("__VERSION__", oftp.VERSION).replace("__ACCEPT__", "{accept}")))
'''
    nb = {
        "nbformat": 4,
        "nbformat_minor": 5,
        "metadata": {
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "colab": {"name": f"Oligo flank table parser {oftp.VERSION}", "provenance": []},
            "sw_tools": {"version": oftp.VERSION},
        },
        "cells": [
            {"id": "intro", "cell_type": "markdown", "metadata": {"id": "intro"},
             "source": [f"# Oligo flank table parser · {oftp.VERSION}\n",
                        "**Click ▶ below once**, then drop or choose one or more tables "
                        "(.csv, .tsv, .txt, .xlsx).\n",
                        "The column holding only A/C/G/T sequences is found automatically. Its "
                        "shared 5′ and 3′ flanks are trimmed in place, and 5′ Flank / 3′ Flank "
                        "columns are added at the right edge. Every other column is unchanged.\n"]},
            {"id": "parser", "cell_type": "code", "execution_count": None, "outputs": [],
             "metadata": {"id": "parser", "cellView": "form", "tags": ["hide-input"]},
             "source": code.splitlines(keepends=True)},
        ],
    }
    NOTEBOOK.write_text(json.dumps(nb, indent=1, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    build()
