#!/usr/bin/env python3
r"""
tiebreak.py - local tiebreaker tool: the third annotator labels ONLY the rows on which the
first two annotators disagree (runs on YOUR computer only)

USAGE (from any folder, or with the Run button in your editor)
  python adjudication/tiebreak.py
  Then open http://127.0.0.1:8765 (a browser tab opens by itself unless you add --no-browser).
  Controls are the same as the normal annotation page (Y / N, 1-7, U, E, S, B, C), plus:
      Z  adopt annotator 1's label        X  adopt annotator 2's label
  Stop the program with Ctrl+C.

WHAT COUNTS AS A DISAGREEMENT
  A row both annotators labeled where the answers differ: one said culinary and the other did not,
  or both said culinary but chose different categories. Rows only one of them labeled are ignored.

OPTIONS
  --a PATH / --b PATH      annotator files (default annotations/annotator1.csv, annotator2.csv)
  --name-a / --name-b      names shown on the page            (default Annotator 1 / Annotator 2)
  --blind                  do not show the two earlier answers (the tiebreaker decides from scratch)
  --data PATH              rows file                          (default data/dictionary_extracted.csv)
  --audit PATH             optional page numbers/source text  (default data/dictionary_audit.csv)
  --out FOLDER             where the result is written        (default adjudication/output/)
  --port N, --no-browser   as in annotate.py

FILES
  Reads   the two annotation files, data/dictionary_extracted.csv, annotator/codebook.json, tiebreak.html
  Writes  output/tiebreaks.csv     same columns as annotations.csv, one line per resolved row
          output/backups/          copies (newest 15 kept)
  Afterwards build the final labels with:
      python adjudication/compare_annotators.py

Python standard library only. The server listens on 127.0.0.1 only. Saving works exactly as in
annotate.py (atomic rewrite on every answer; re-label a row by opening it and answering again).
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

HERE = os.path.dirname(os.path.abspath(__file__))       # <project>/adjudication
ROOT = os.path.dirname(HERE)                            # <project>
OUTPUT = os.path.join(HERE, "output")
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
                with open(os.path.join(HERE, "tiebreak.html"), "rb") as f:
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


def read_labels(path):
    if not os.path.exists(path):
        sys.exit("Annotation file not found: %s" % path)
    out = {}
    with open(path, newline="", encoding="utf-8-sig") as f:
        rdr = csv.DictReader(f)
        if "row_id" not in (rdr.fieldnames or []):
            sys.exit("%s has no row_id column - is it an annotations.csv from annotate.py?" % path)
        for r in rdr:
            if r.get("row_id") and r.get("is_culinary") in ("yes", "no"):
                out[r["row_id"]] = r
    return out


def label_key(L):
    return "no" if L["is_culinary"] == "no" else "yes:" + L["category"]


def pick(L):
    return {"is_culinary": L["is_culinary"], "category": L["category"] if L["is_culinary"] == "yes" else "",
            "note": L.get("note", "")}


def main():
    ap = argparse.ArgumentParser(description="Tiebreaker tool: label only the rows where two annotators disagree.")
    ap.add_argument("--a", default=os.path.join(ROOT, "annotations", "annotator1.csv"), help="annotator 1 file")
    ap.add_argument("--b", default=os.path.join(ROOT, "annotations", "annotator2.csv"), help="annotator 2 file")
    ap.add_argument("--name-a", default="Annotator 1")
    ap.add_argument("--name-b", default="Annotator 2")
    ap.add_argument("--blind", action="store_true", help="do not show the two earlier answers")
    ap.add_argument("--data", default=os.path.join(ROOT, "data", "dictionary_extracted.csv"))
    ap.add_argument("--audit", default=os.path.join(ROOT, "data", "dictionary_audit.csv"))
    ap.add_argument("--out", default=OUTPUT)
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()

    categories = load_codebook(os.path.join(ROOT, "annotator", "codebook.json"))
    all_rows, sources = load_rows(a.data, a.audit)
    by_id = {r["id"]: r for r in all_rows}
    A, B = read_labels(a.a), read_labels(a.b)
    shared = [rid for rid in A if rid in B]
    unknown = [rid for rid in shared if rid not in by_id]
    if unknown:
        print("WARNING: %d shared rows are not in the data file and are ignored (wrong --data?)." % len(unknown))
    dis = {rid for rid in shared if rid in by_id and label_key(A[rid]) != label_key(B[rid])}
    print("Labeled by annotator 1: %d | by annotator 2: %d | by both: %d | disagreements: %d"
          % (len(A), len(B), len(shared), len(dis)))
    if not dis:
        sys.exit("The two annotators agree on every row they both labeled - nothing to break.")

    rows = []
    for r in all_rows:
        if r["id"] in dis:
            r = dict(r)
            if not a.blind:
                r["pa"], r["pb"] = pick(A[r["id"]]), pick(B[r["id"]])
            rows.append(r)
    lo, hi = min(r["n"] for r in rows), max(r["n"] for r in rows)
    shown_sources = {r["eid"]: sources[r["eid"]] for r in rows if r["eid"] in sources}
    meta = {"nameA": a.name_a, "nameB": a.name_b, "blind": a.blind}

    path = os.path.join(a.out, "tiebreaks.csv")
    store = Store(path, by_id, [c["name"] for c in categories])
    check_drift(store.labels, by_id)

    def public(label):
        return {"is_culinary": label["is_culinary"], "category": label["category"],
                "unsure": int(label["unsure"] or 0), "note": label["note"],
                "annotator": label.get("annotator", "")}

    def payload():
        return {"range": [lo, hi], "categories": categories, "rows": rows, "sources": shown_sources,
                "meta": meta, "labels": {rid: public(l) for rid, l in store.labels.items() if rid in dis}}

    state = {"store": store, "in_range": dis, "payload": payload, "public": public}
    try:
        server = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(state))
    except OSError:
        sys.exit("Port %d is already in use - is another annotation tool running? Close it, or use --port %d."
                 % (a.port, a.port + 1))
    done = sum(1 for rid in store.labels if rid in dis)
    url = "http://127.0.0.1:%d" % a.port
    print("Rows to resolve: %d | already resolved: %d" % (len(rows), done))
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
