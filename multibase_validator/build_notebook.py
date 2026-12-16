"""Build Multibase_Validator.ipynb from multibase_validator.py and upload.html.

Usage: python build_notebook.py
The validator and the upload page are embedded in the notebook, so the notebook
needs nothing from GitHub at run time.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import multibase_validator as mbv  # noqa: E402


def build():
    source = (HERE / "multibase_validator.py").read_text()
    page = (HERE / "upload.html").read_text()
    for text in (source, page):
        if "'''" in text:
            raise SystemExit("Embedded sources must not contain triple single quotes.")
    accept = ",".join(sorted(mbv.EXCEL_EXTENSIONS))
    code = f'''# @title ▶ Start multibase / SSVL validator {{ display-mode: "form" }}
# Click ▶ once, then drop both forms. Everything below runs automatically.
import sys, types, uuid
from IPython.display import HTML, JSON, display
from google.colab import output

MODULE_SOURCE = r\'\'\'{source}\'\'\'

UPLOAD_HTML = r\'\'\'{page}\'\'\'

mbv = types.ModuleType("multibase_validator")
exec(compile(MODULE_SOURCE, "multibase_validator.py", "exec"), mbv.__dict__)
sys.modules["multibase_validator"] = mbv

_uploader = mbv.Upload()


def _on_upload(*args):
    out = _uploader.receive_json(*args)
    if out.get("ready"):  # both forms are in: write the report and let Colab serve it
        try:
            name, data = _uploader.pop_result(args[0])
            path = "/content/" + name
            with open(path, "wb") as handle:
                handle.write(data)
            from google.colab import files as _colab_files
            _colab_files.download(path)
        except Exception as exc:
            out = {{"error": "Validated OK, but the automatic download failed (" + str(exc)
                    + "). The report is in the Colab Files panel under /content."}}
    return JSON(out)


_host = "mbv_" + uuid.uuid4().hex
output.register_callback(_host + ".upload", lambda *args: _on_upload(*args))
display(HTML(UPLOAD_HTML.replace("__HOST_ID__", _host)
             .replace("__CALLBACK_UPLOAD__", _host + ".upload")
             .replace("__VERSION__", mbv.VERSION).replace("__ACCEPT__", "{accept}")))
'''
    nb = {
        "nbformat": 4,
        "nbformat_minor": 5,
        "metadata": {
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "colab": {"name": f"Multibase SSVL validator {mbv.VERSION}", "provenance": []},
            "sw_tools": {"version": mbv.VERSION},
        },
        "cells": [
            {"id": "intro", "cell_type": "markdown", "metadata": {"id": "intro"},
             "source": [f"# Multibase / SSVL validator · {mbv.VERSION}\n",
                        "**Click ▶ below once**, then drop the multibase form and the SSVL "
                        "form together (or one after the other - each is recognised "
                        "automatically).\n",
                        "\n",
                        "The report downloads as `<multibase name>"
                        f"{mbv.SUFFIX}.xlsx`: a **Summary** tab listing every rule with "
                        "PASS/FAIL and where it broke, and a **Multibase** tab holding every "
                        "input row with the offending cells highlighted.\n"]},
            {"id": "validator", "cell_type": "code", "execution_count": None, "outputs": [],
             "metadata": {"id": "validator", "cellView": "form", "tags": ["hide-input"]},
             "source": code.splitlines(keepends=True)},
        ],
    }
    (HERE / "Multibase_Validator.ipynb").write_text(json.dumps(nb, indent=1, ensure_ascii=False) + "\n")
    print(f"Wrote {HERE / 'Multibase_Validator.ipynb'} ({mbv.VERSION})")


if __name__ == "__main__":
    build()
