#!/usr/bin/env python3
r"""
annotate.py - local annotation tool for the Ilokano dictionary (runs on YOUR computer only)

PURPOSE
  Shows one ROW of dictionary_extracted.csv at a time (one headword + one part of speech +
  one definition block) and asks "Is this sense a culinary term?". If yes, you pick one of the
  seven categories in codebook.json; if no, it moves on. Every row gets its own label, so the
  adjective and the verb sense of the same headword are labeled separately. Every answer is
  written to the annotations file the moment you give it.

USAGE (run from the folder that contains data/)
  python annotator/annotate.py
  Then open http://127.0.0.1:8765 (a browser tab opens by itself unless you add --no-browser).
  It opens at the first row that is still unlabeled, whoever is at the keyboard.
  Stop the program with Ctrl+C.
  Type your name in the box at the top of the page if you want each label to say who made it
  (optional; the browser remembers it).

OPTIONS
  --from N --to M    optional; only show rows of dictionary entries numbered N..M
                     (entry ilo-00123 is number 123). Leave out to show everything.
  --data PATH        rows file from 01_extract_dictionary.py      (default data/dictionary_extracted.csv)
  --audit PATH       optional page numbers and original text      (default data/dictionary_audit.csv)
  --out FOLDER       where the annotation file is written         (default annotations/)
  --port N           local port                                   (default 8765)
  --no-browser       do not open a browser tab automatically

ROW IDS
  The extracted CSV has one row per sense block, and several rows can share one entry_id
  (ABABAW has an adjective row and a verb row, both ilo-00010). This tool gives every row its
  own id: entry_id plus the row's position inside that entry, in file order.
      ilo-00010-1   ABABAW  adj.
      ilo-00010-2   ABABAW  v.
  dictionary_extracted.csv itself is never changed. The ids depend on the row ORDER in that file;
  each label also stores the headword, pos, affix and the first 50 characters of the
  definition, and the tool warns at start-up if any saved label no longer matches its row
  (for example after re-running 01_extract_dictionary.py).

FILES
  Reads   data/dictionary_extracted.csv   one row per sense block
          data/dictionary_audit.csv       printed page and original entry text (optional)
          codebook.json                   the seven category names and definitions (editable)
          index.html                      the page
  Writes  annotations/annotations.csv     ONE shared file for everybody, one line per labeled row
            row_id, entry_id, sense, headword, pos, affix, definition_start, annotator (may be
            blank), is_culinary (yes/no), category (blank when no), unsure (0/1), note, timestamp
          annotations/backups/            a copy at start-up and one every 200 saves (newest 15 kept)
  An annotations file from the earlier per-entry version (no row_id column) is NOT converted,
  because one label per entry cannot be split across senses. It is renamed to
  annotations_per_entry_OLD_<time>.csv in the same folder, and you start fresh.

DESIGN DECISIONS
  - Python standard library only. Nothing to install.
  - The server listens on 127.0.0.1 only and rejects requests whose Origin or Host is not local.
  - Each save rewrites the whole annotation file through a temporary file and an atomic
    replace, so a crash cannot leave a half-written CSV.
  - An answer of "no" is stored explicitly. Rows without any line are the ones not yet done.
  - Rows are shown in file order. After an answer the page jumps to the next unlabeled row.
  - Rows that hold only a cross-reference (no definition) are still rows, and are labeled too.
  - To re-label a row, open it (list, search, Back) and answer again; the latest answer replaces
    the old one (and the annotator name on it becomes the person who changed it).
  - If the CSV is changed from outside while the program runs (for example you pull your
    partner's work with git), the next save re-reads the file first, so their labels are kept.
    The page itself only shows them after you reload it.

KNOWN LIMITATIONS
  - On Windows, do not keep the annotation CSV open in Excel while annotating: Excel locks the
    file and saving will fail (the page shows an error and does not advance). Close it first.
  - Two people on different computers should take turns on the shared file (commit and pull in
    between), not work at the same moment: git cannot merge two edits to the same lines.
    Two people editing DIFFERENT rows merge fine, because lines are sorted by row.
  - Only rows inside the --from/--to range are shown, but labels outside the range already in the
    file are kept untouched.
"""
import argparse
import csv
import json
import os
import re
import shutil
import sys
import threading
import time
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
LABEL_FIELDS = ["row_id", "entry_id", "sense", "headword", "pos", "affix", "definition_start",
                "annotator", "is_culinary", "category", "unsure", "note", "timestamp"]
LOCAL_HOSTS = ("127.0.0.1", "localhost")


def entry_number(entry_id):
    return int(entry_id.rsplit("-", 1)[-1])


def row_key(row_id):
    """Sort key for ids like ilo-00010-2: (entry number, sense number)."""
    try:
        eid, k = row_id.rsplit("-", 1)
        return (entry_number(eid), int(k))
    except ValueError:
        return (10 ** 9, 0)


def load_rows(data_path, audit_path):
    """One record per CSV row, in file order, with a row id of entry_id + position in the entry."""
    if not os.path.exists(data_path):
        sys.exit("Rows file not found: %s\nRun 01_extract_dictionary.py first, or pass --data."
                 % data_path)
    audit = {}
    if audit_path and os.path.exists(audit_path):
        with open(audit_path, newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                audit[r["entry_id"]] = (r.get("printed_page", ""), r.get("source_text", ""))
    rows, counts = [], {}
    with open(data_path, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            eid = r["entry_id"]
            k = counts[eid] = counts.get(eid, 0) + 1
            rows.append({"id": "%s-%d" % (eid, k), "eid": eid, "n": entry_number(eid), "k": k,
                         "hw": r["headword"], "pos": r.get("pos", ""), "affix": r.get("affix", ""),
                         "def": r.get("definition", ""), "ex": r.get("examples", ""),
                         "syn": r.get("synonyms", ""), "ant": r.get("antonyms", ""),
                         "vari": r.get("variants", ""), "see": r.get("see_also", ""),
                         "page": audit.get(eid, ("", ""))[0]})
    for row in rows:
        row["of"] = counts[row["eid"]]
    sources = {eid: audit[eid][1] for eid in counts if eid in audit and audit[eid][1]}
    return rows, sources


def load_codebook(path):
    with open(path, encoding="utf-8") as f:
        cats = json.load(f)
    if not isinstance(cats, list) or not all("name" in c and "definition" in c for c in cats):
        sys.exit("codebook.json must be a list of {name, definition} objects.")
    return cats


def retire_old_format(path):
    """Move aside an annotations file that has no row_id column (the per-entry version)."""
    if not os.path.exists(path):
        return
    with open(path, newline="", encoding="utf-8-sig") as f:
        header = next(csv.reader(f), [])
    if header and "row_id" not in header:
        new = os.path.join(os.path.dirname(path),
                           "annotations_per_entry_OLD_%s.csv" % datetime.now().strftime("%Y%m%d-%H%M%S"))
        os.replace(path, new)
        print("NOTE: %s was in the old per-entry format and cannot be converted.\n"
              "      It was renamed to %s and you are starting a fresh per-row file." % (path, new))


def check_drift(labels, rows_by_id):
    """Warn when a saved label no longer matches the row its id points to."""
    changed, missing = [], []
    for rid, L in labels.items():
        r = rows_by_id.get(rid)
        if r is None:
            missing.append(rid)
        elif ((L["headword"], L["pos"], L["affix"], L["definition_start"].strip()) !=
              (r["hw"], r["pos"], r["affix"], r["def"][:50].strip())):
            changed.append(rid)
    if changed or missing:
        print("WARNING: %d saved labels do not match their rows in the data file, and %d point to rows "
              "that no longer exist.\n         Was dictionary_extracted.csv re-generated? Examples: %s"
              % (len(changed), len(missing), ", ".join((changed + missing)[:5])))


class Store:
    """Holds the labels in memory and mirrors them to the annotation CSV on every change."""

    def __init__(self, path, rows_by_id, category_names):
        self.path = path
        self.rows_by_id, self.category_names = rows_by_id, set(category_names)
        self.lock = threading.Lock()
        self.saves = 0
        self.labels = {}
        self.mtime = None                      # modification time of the file as we last saw it
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        retire_old_format(path)
        if os.path.exists(path):
            self.labels = self._read()
            self.mtime = os.stat(path).st_mtime_ns
            self.backup()

    def _read(self):
        labels = {}
        with open(self.path, newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                if r.get("row_id"):
                    labels[r["row_id"]] = {k: r.get(k, "") or "" for k in LABEL_FIELDS}
        return labels

    def _sync(self):
        """If the file was changed by something else (git pull, a copy), take its content first."""
        if os.path.exists(self.path) and os.stat(self.path).st_mtime_ns != self.mtime:
            self.backup()
            self.labels = self._read()
            self.mtime = os.stat(self.path).st_mtime_ns

    def backup(self):
        if not os.path.exists(self.path):
            return
        folder = os.path.join(os.path.dirname(self.path), "backups")
        os.makedirs(folder, exist_ok=True)
        stem = os.path.splitext(os.path.basename(self.path))[0]
        shutil.copy2(self.path, os.path.join(folder, "%s_%s.csv" % (stem, datetime.now().strftime("%Y%m%d-%H%M%S"))))
        old = sorted(f for f in os.listdir(folder) if f.startswith(stem + "_"))
        for f in old[:-15]:
            os.remove(os.path.join(folder, f))

    def _write(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=LABEL_FIELDS)
            w.writeheader()
            for rid in sorted(self.labels, key=row_key):
                w.writerow(self.labels[rid])
        for attempt in range(5):               # Windows: the file may be briefly locked
            try:
                os.replace(tmp, self.path)
                self.mtime = os.stat(self.path).st_mtime_ns
                return
            except PermissionError:
                time.sleep(0.2)
        raise PermissionError("Could not write %s - is it open in Excel?" % self.path)

    def set_label(self, row_id, is_culinary, category, unsure, note, annotator=""):
        if is_culinary not in ("yes", "no"):
            raise ValueError("is_culinary must be 'yes' or 'no'")
        if is_culinary == "yes" and category not in self.category_names:
            raise ValueError("unknown category")
        if is_culinary == "no":
            category = ""
        row = self.rows_by_id[row_id]
        annotator = re.sub(r"\s+", " ", str(annotator or "")).strip()[:60]
        label = {"row_id": row_id, "entry_id": row["eid"], "sense": row["k"], "headword": row["hw"],
                 "pos": row["pos"], "affix": row["affix"], "definition_start": row["def"][:50],
                 "annotator": annotator, "is_culinary": is_culinary, "category": category,
                 "unsure": 1 if unsure else 0, "note": (note or "").strip()[:500],
                 "timestamp": datetime.now().isoformat(timespec="seconds")}
        with self.lock:
            self._sync()
            previous = self.labels.get(row_id)
            self.labels[row_id] = label
            try:
                self._write()
            except Exception:
                if previous is None:
                    del self.labels[row_id]
                else:
                    self.labels[row_id] = previous
                raise
            self.saves += 1
            if self.saves % 200 == 0:
                self.backup()
        return label

    def clear_label(self, row_id):
        with self.lock:
            self._sync()
            previous = self.labels.pop(row_id, None)
            try:
                self._write()
            except Exception:
                if previous is not None:
                    self.labels[row_id] = previous
                raise


def make_handler(state):
    class Handler(BaseHTTPRequestHandler):
        server_version = "Annotator/2.0"

        def log_message(self, *args):
            pass

        def _send(self, code, payload, ctype="application/json; charset=utf-8"):
            data = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _local_only(self):
            host = (self.headers.get("Host") or "").split(":")[0]
            if host not in LOCAL_HOSTS:
                return False
            origin = self.headers.get("Origin")
            if origin:
                o = urlparse(origin)
                if o.hostname not in LOCAL_HOSTS or (o.port or 80) != self.server.server_port:
                    return False
            return True

        def do_GET(self):
            if not self._local_only():
                return self._send(403, {"error": "local access only"})
            path = urlparse(self.path).path
            if path in ("/", "/index.html"):
                with open(os.path.join(HERE, "index.html"), "rb") as f:
                    return self._send(200, f.read(), "text/html; charset=utf-8")
            if path == "/api/data":
                return self._send(200, state["payload"]())
            if path == "/favicon.ico":
                return self._send(204, b"", "image/x-icon")
            self._send(404, {"error": "not found"})

        def do_POST(self):
            if not self._local_only():
                return self._send(403, {"error": "local access only"})
            path = urlparse(self.path).path
            try:
                length = int(self.headers.get("Content-Length") or 0)
                if length > 100_000:
                    return self._send(413, {"error": "request too large"})
                body = json.loads(self.rfile.read(length) or b"{}")
                rid = body.get("row_id")
                if rid not in state["in_range"]:
                    return self._send(400, {"error": "that row is not in the range being shown"})
                if path == "/api/label":
                    label = state["store"].set_label(rid, body.get("is_culinary"), body.get("category", ""),
                                                     bool(body.get("unsure")), body.get("note", ""),
                                                     body.get("annotator", ""))
                    return self._send(200, {"ok": True, "label": state["public"](label)})
                if path == "/api/clear":
                    state["store"].clear_label(rid)
                    return self._send(200, {"ok": True})
                self._send(404, {"error": "not found"})
            except (ValueError, KeyError) as e:
                self._send(400, {"error": str(e)})
            except PermissionError as e:
                self._send(500, {"error": str(e)})
            except Exception as e:  # keep the server alive; show the reason in the page
                self._send(500, {"error": "%s: %s" % (type(e).__name__, e)})

    return Handler


def main():
    ap = argparse.ArgumentParser(description="Local annotation tool for the Ilokano dictionary (one label per row).")
    ap.add_argument("--data", default="data/dictionary_extracted.csv")
    ap.add_argument("--audit", default="data/dictionary_audit.csv")
    ap.add_argument("--out", default="annotations")
    ap.add_argument("--from", dest="first", type=int, default=None)
    ap.add_argument("--to", dest="last", type=int, default=None)
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()

    categories = load_codebook(os.path.join(HERE, "codebook.json"))
    all_rows, sources = load_rows(a.data, a.audit)
    by_id = {r["id"]: r for r in all_rows}
    lo = a.first if a.first is not None else min(r["n"] for r in all_rows)
    hi = a.last if a.last is not None else max(r["n"] for r in all_rows)
    rows = [r for r in all_rows if lo <= r["n"] <= hi]
    if not rows:
        sys.exit("No rows for entries between %d and %d." % (lo, hi))
    in_range = {r["id"] for r in rows}
    shown_sources = {r["eid"]: sources[r["eid"]] for r in rows if r["eid"] in sources}

    path = os.path.join(a.out, "annotations.csv")
    store = Store(path, by_id, [c["name"] for c in categories])
    check_drift(store.labels, by_id)

    def public(label):
        return {"is_culinary": label["is_culinary"], "category": label["category"],
                "unsure": int(label["unsure"] or 0), "note": label["note"],
                "annotator": label.get("annotator", "")}

    def payload():
        return {"range": [lo, hi], "categories": categories, "rows": rows, "sources": shown_sources,
                "labels": {rid: public(l) for rid, l in store.labels.items() if rid in in_range}}

    state = {"store": store, "in_range": in_range, "payload": payload, "public": public}
    try:
        server = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(state))
    except OSError:
        sys.exit("Port %d is already in use - is the annotation tool already running in another "
                 "window? Close it, or start this one with --port %d." % (a.port, a.port + 1))
    done = sum(1 for rid in store.labels if rid in in_range)
    url = "http://127.0.0.1:%d" % a.port
    print("Rows: %d (dictionary entries %d-%d) | already labeled: %d" % (len(rows), lo, hi, done))
    print("Saving to: %s" % os.path.abspath(path))
    print("Open %s   (Ctrl+C to stop)" % url)
    if not a.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped. %d labels in %s" % (len(store.labels), path))


if __name__ == "__main__":
    main()
