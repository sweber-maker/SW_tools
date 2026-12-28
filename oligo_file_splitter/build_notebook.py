"""Build Oligo_File_Splitter.ipynb from oligo_file_splitter.py.

Usage: python build_notebook.py
The module source is embedded in the notebook, so the notebook is self-contained.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import oligo_file_splitter as ofs  # noqa: E402


def build():
    source = (HERE / "oligo_file_splitter.py").read_text()
    if "'''" in source:
        raise SystemExit("The embedded source must not contain triple single quotes.")

    code = f'''# @title ▶ Split a large oligo file from Google Drive {{ display-mode: "form" }}
# Paste the file's Drive sharing link (or its path, or its id), set the rows per file,
# and run this cell. The file is read from Drive and the parts are written back to Drive,
# into a new "<file name>_parsed" folder beside the input. Nothing goes through the
# browser, so file size costs time, not reliability.
FILE = ""  # @param {{type:"string"}}
ROWS_PER_FILE = {ofs.MAX_ROWS_PER_FILE}  # @param {{type:"integer"}}
SHEET_NAME = ""  # @param {{type:"string"}}
OUTPUT_FOLDER = ""  # @param {{type:"string"}}

import os, re, shutil, sys, types

MODULE_SOURCE = r\'\'\'{source}\'\'\'

ofs = types.ModuleType("oligo_file_splitter")
exec(compile(MODULE_SOURCE, "oligo_file_splitter.py", "exec"), ofs.__dict__)
sys.modules["oligo_file_splitter"] = ofs

MOUNT = "/content/drive"
WORK = "/content"
LINK = re.compile(r"/d/([A-Za-z0-9_-]{{20,}})|[?&]id=([A-Za-z0-9_-]{{20,}})|^([A-Za-z0-9_-]{{25,}})$")


def _service():
    """The Drive API as the account running this notebook, so private files are fine."""
    from google.colab import auth
    auth.authenticate_user()
    from googleapiclient.discovery import build as _build
    return _build("drive", "v3")


def _mount():
    if not os.path.ismount(MOUNT) and not os.path.isdir(MOUNT + "/MyDrive"):
        from google.colab import drive as _drive
        _drive.mount(MOUNT)
    return MOUNT + "/MyDrive"


def _human(size):
    return format(size / 1e6, ".1f") + " MB" if size >= 1e6 else format(size / 1e3, ".0f") + " KB"


def _download(service, file_id):
    from googleapiclient.http import MediaIoBaseDownload
    try:
        meta = service.files().get(fileId=file_id, fields="name,size,parents",
                                   supportsAllDrives=True).execute()
    except Exception as exc:
        raise SystemExit("Drive would not open that file: " + str(exc)
                         + "\\nCheck the link, or paste the file's path instead, for example "
                           "MyDrive/oligos/CH437b.xlsx")
    target = os.path.join(WORK, meta["name"])
    size = int(meta.get("size") or 0)
    print("Downloading " + meta["name"] + (" (" + _human(size) + ")" if size else "") + "...")
    request = service.files().get_media(fileId=file_id, supportsAllDrives=True)
    with open(target, "wb") as handle:
        downloader = MediaIoBaseDownload(handle, request, chunksize=32 * 1024 * 1024)
        done = False
        while not done:
            status, done = downloader.next_chunk()
            if status:
                print("\\r  " + str(int(status.progress() * 100)) + "%", end="")
    print("\\r  100%")
    parents = meta.get("parents") or []
    return target, (parents[0] if parents else None)


def _resolve(text):
    """A Drive link, id or path -> (local path, Drive parent folder id or None)."""
    text = text.strip().strip('"').strip("'")
    if not text:
        raise SystemExit("Paste the file's Drive link, id or path into FILE, then run again.")
    link = LINK.search(text)
    if link:
        return _download(_service(), link.group(1) or link.group(2) or link.group(3))
    if os.path.exists(text):
        return text, None
    my_drive = _mount()
    for candidate in (text, re.sub(r"^/?(My ?Drive/)?", "", text)):
        path = os.path.join(my_drive, candidate.lstrip("/"))
        if os.path.exists(path):
            return path, None
    raise SystemExit("No such file: " + text + "\\nUse the path as Drive shows it, for example "
                     "MyDrive/oligos/CH437b.xlsx")


def _drive_folder(service, name, parent_id):
    """Reuse <name> under the input's folder if it is already there, else create it."""
    safe = name.replace("'", "\\\\'")
    query = ("mimeType='application/vnd.google-apps.folder' and trashed=false and name='"
             + safe + "' and '" + parent_id + "' in parents")
    found = service.files().list(q=query, fields="files(id)", pageSize=1,
                                 supportsAllDrives=True,
                                 includeItemsFromAllDrives=True).execute().get("files")
    if found:
        return found[0]["id"]
    body = {{"name": name, "mimeType": "application/vnd.google-apps.folder",
            "parents": [parent_id]}}
    return service.files().create(body=body, fields="id", supportsAllDrives=True).execute()["id"]


def _upload(service, path, folder_id):
    from googleapiclient.http import MediaFileUpload
    media = MediaFileUpload(str(path), resumable=True, chunksize=32 * 1024 * 1024)
    request = service.files().create(body={{"name": os.path.basename(path),
                                           "parents": [folder_id]}},
                                     media_body=media, fields="id", supportsAllDrives=True)
    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            print("\\r  " + os.path.basename(path) + " " + str(int(status.progress() * 100)) + "%",
                  end="")
    print("\\r  " + os.path.basename(path) + " 100%")
    return response["id"]


source_path, parent_id = _resolve(FILE)
name = os.path.basename(source_path)
folder_name = os.path.splitext(name)[0] + ofs.OUTPUT_FOLDER_SUFFIX

if OUTPUT_FOLDER.strip():
    destination = OUTPUT_FOLDER.strip()
    if not (os.path.isabs(destination) or destination.startswith(MOUNT)):
        destination = os.path.join(_mount(), re.sub(r"^/?(My ?Drive/)?", "", destination))
    local_out, upload_to = os.path.join(destination, folder_name), None
elif source_path.startswith(MOUNT):                       # read from a mounted Drive folder
    local_out, upload_to = os.path.join(os.path.dirname(source_path), folder_name), None
elif parent_id:                                           # came from a link: write back beside it
    local_out, upload_to = os.path.join(WORK, folder_name), parent_id
else:
    local_out, upload_to = os.path.join(WORK, folder_name), None

result = ofs.split_file(source_path, local_out, int(ROWS_PER_FILE),
                        SHEET_NAME.strip() or None, spool_dir=WORK, progress=print)
print()
print(ofs.summary(result))

if upload_to:
    service = _service()
    folder_id = _drive_folder(service, folder_name, upload_to)
    print("\\nUploading " + str(len(result["files"])) + " file(s) to Drive folder "
          + folder_name + "/ ...")
    for path in result["files"]:
        _upload(service, path, folder_id)
        os.remove(path)
    shutil.rmtree(local_out, ignore_errors=True)
    print("\\nDone: https://drive.google.com/drive/folders/" + folder_id)
else:
    print("\\nDone: " + local_out)
'''

    nb = {
        "nbformat": 4,
        "nbformat_minor": 5,
        "metadata": {
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "colab": {"name": f"Oligo file splitter {ofs.VERSION}", "provenance": []},
            "sw_tools": {"version": ofs.VERSION},
        },
        "cells": [
            {"id": "intro", "cell_type": "markdown", "metadata": {"id": "intro"},
             "source": [f"# Oligo file splitter · {ofs.VERSION}\n",
                        "Splits one large CSV or Excel file into evenly sized files, keeping the "
                        "header row in every part.\n",
                        "\n",
                        "**Click ▶ once**, with the file's Google Drive link (or path, or id) in "
                        "`FILE`. The parts are written back to Drive, into a new "
                        "`<file name>_parsed` folder beside the input, so nothing is uploaded or "
                        "downloaded through the browser and file size costs time, not "
                        "reliability.\n",
                        "\n",
                        "- as few files as possible, sizes differing by at most one row\n",
                        "- `.csv`/`.tsv`/`.txt` in gives the same format out; `.xlsx`/`.xlsm` in "
                        "gives `.xlsx` parts from one worksheet (`SHEET_NAME`, blank = the first)\n",
                        "- Excel parts keep cell values (text, numbers, dates) but not "
                        "formatting, formulas or other sheets\n"]},
            {"id": "splitter", "cell_type": "code", "execution_count": None, "outputs": [],
             "metadata": {"id": "splitter", "cellView": "form", "tags": ["hide-input"]},
             "source": code.splitlines(keepends=True)},
        ],
    }
    (HERE / "Oligo_File_Splitter.ipynb").write_text(json.dumps(nb, indent=1, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    build()
