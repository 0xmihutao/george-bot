#!/usr/bin/env python3
"""Read-only Google Drive access for George. Uses the same tokens as tools/gmail.py;
the account must have been authorized with `tools/gmail.py auth <account> --drive`.

  .venv/bin/python tools/gdrive.py search <account> "<drive query>" [-n 100]
      e.g. "name contains 'W2'"  or  "'me' in owners and mimeType != 'application/vnd.google-apps.folder'"
  .venv/bin/python tools/gdrive.py download <account> <file_id> <out_path>
      Google Docs/Sheets/Slides are exported (PDF / XLSX / PDF); other files download as-is.
"""
import argparse
import io
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gmail import service  # noqa: E402
from googleapiclient.http import MediaIoBaseDownload  # noqa: E402

EXPORT = {
    "application/vnd.google-apps.document": "application/pdf",
    "application/vnd.google-apps.spreadsheet": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.google-apps.presentation": "application/pdf",
}


def drive(account):
    return service(account, "drive", "v3")


def folder_paths(svc):
    """Map folder id -> 'Parent/Child' path for folders the user owns."""
    folders, tok = {}, None
    while True:
        r = svc.files().list(q="mimeType='application/vnd.google-apps.folder' and trashed=false",
                             fields="nextPageToken, files(id,name,parents)", pageSize=1000, pageToken=tok).execute()
        for f in r["files"]:
            folders[f["id"]] = f
        tok = r.get("nextPageToken")
        if not tok:
            break

    def path(fid, depth=0):
        f = folders.get(fid)
        if not f or depth > 20:
            return ""
        parent = path((f.get("parents") or [None])[0], depth + 1)
        return f"{parent}/{f['name']}" if parent else f["name"]
    return path


def cmd_search(a):
    svc = drive(a.account)
    path = folder_paths(svc)
    q = f"({a.query}) and trashed=false" if a.query else "trashed=false"
    tok, n = None, 0
    while n < a.n:
        r = svc.files().list(q=q, pageSize=min(100, a.n - n), pageToken=tok,
                             fields="nextPageToken, files(id,name,mimeType,size,modifiedTime,parents)").execute()
        for f in r["files"]:
            print(json.dumps({"id": f["id"], "name": f["name"], "folder": path((f.get("parents") or [None])[0]),
                              "mimeType": f["mimeType"], "size": f.get("size"),
                              "modified": f["modifiedTime"][:10]}, ensure_ascii=False))
            n += 1
        tok = r.get("nextPageToken")
        if not tok:
            break


def cmd_download(a):
    svc = drive(a.account)
    meta = svc.files().get(fileId=a.file_id, fields="name,mimeType").execute()
    mt = meta["mimeType"]
    req = svc.files().export_media(fileId=a.file_id, mimeType=EXPORT[mt]) if mt in EXPORT \
        else svc.files().get_media(fileId=a.file_id)
    out = Path(a.out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    buf = io.FileIO(out, "wb")
    dl = MediaIoBaseDownload(buf, req)
    done = False
    while not done:
        _, done = dl.next_chunk()
    buf.close()
    print(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search"); s.add_argument("account"); s.add_argument("query", nargs="?", default=""); s.add_argument("-n", type=int, default=100); s.set_defaults(f=cmd_search)
    s = sub.add_parser("download"); s.add_argument("account"); s.add_argument("file_id"); s.add_argument("out_path"); s.set_defaults(f=cmd_download)
    a = ap.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
