#!/usr/bin/env python3
"""
STEP 3 - Convert a dictionary CSV into the nested JSON the website reads.

Input : a CSV from step 1 or 2 (default: data/dictionary_filtered.csv)
Output: data/dictionary.json

The CSV has one row per sense block (entry_id and headword repeat). The JSON groups the rows
back into one object per entry, in dictionary order:

  {
    "metadata": { ...source, license, counts... },
    "entries": [
      {
        "entry_id": "ilo-00365",
        "headword": "AMBING",
        "senses": [
          { "pos": "v.", "affix": "/AG-, -UM-/", "definition": "...", "examples": "...",
            "synonyms": [], "antonyms": [], "variants": [], "see_also": [], "category": [] },
          ...
        ]
      }
    ]
  }

  * synonyms / antonyms / variants / see_also / category are split on "; " into JSON lists.
  * any other column in the CSV (e.g. a gold-label column you merge in later) is carried along
    at sense level, unchanged.
  * "matched_terms" (an audit column from step 2) is dropped by default; see --drop.

Options
  --require COLUMN   keep only entries in which at least one row has a non-empty COLUMN
                     (e.g. --require category, or later --require is_culinary_term).
                     The whole entry is kept, with all of its sense blocks.
  --drop COLUMN ...  columns to leave out of the JSON (default: matched_terms)
  --bare             write only the list of entries, without the metadata wrapper

Standard library only. Usage:
  python 03_csv_to_json.py --input data/dictionary_extracted.csv --output data/dictionary.json
"""
import argparse
import csv
import json
import os

LIST_COLUMNS = {"synonyms", "antonyms", "variants", "see_also", "category"}
ENTRY_COLUMNS = ("entry_id", "headword")

METADATA = {
    "title": "Ilocano dictionary data derived from Constantino's Ilokano Dictionary",
    "source": {
        "title": "Ilokano Dictionary",
        "author": "Ernesto Constantino",
        "year": 1971,
        "publisher": "University of Hawaii Press",
        "edition": "Open Access edition (NEH / Mellon Foundation)",
    },
    "license": "CC BY-NC-SA 4.0",
    "license_url": "https://creativecommons.org/licenses/by-nc-sa/4.0/",
    "notes": ("Derived from the source dictionary; shared under the same license "
              "(ShareAlike), for non-commercial use, with attribution to the original author."),
}

def split_list(value):
    return [v.strip() for v in value.split(";") if v.strip()] if value else []

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input", default="data/dictionary_filtered.csv")
    ap.add_argument("--output", default="data/dictionary.json")
    ap.add_argument("--require", default=None, help="keep only entries with a non-empty value in this column")
    ap.add_argument("--drop", nargs="*", default=["matched_terms"], help="columns to omit")
    ap.add_argument("--bare", action="store_true", help="write only the list of entries")
    a = ap.parse_args()

    with open(a.input, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        columns = reader.fieldnames
        if a.require and a.require not in columns:
            raise SystemExit("--require column %r not found. Columns: %s" % (a.require, columns))
        entries, index = [], {}
        for row in reader:
            eid = row["entry_id"]
            if eid not in index:
                index[eid] = {"entry_id": eid, "headword": row["headword"], "senses": []}
                entries.append(index[eid])
            sense = {}
            for col in columns:
                if col in ENTRY_COLUMNS or col in a.drop:
                    continue
                sense[col] = split_list(row[col]) if col in LIST_COLUMNS else row[col]
            if a.require:
                sense["_keep"] = bool(row[a.require].strip())
            index[eid]["senses"].append(sense)

    if a.require:
        entries = [e for e in entries if any(s["_keep"] for s in e["senses"])]
        for e in entries:
            for s in e["senses"]:
                del s["_keep"]

    n_senses = sum(len(e["senses"]) for e in entries)
    out = entries if a.bare else {
        "metadata": dict(METADATA, entry_count=len(entries), sense_count=n_senses),
        "entries": entries,
    }
    os.makedirs(os.path.dirname(os.path.abspath(a.output)), exist_ok=True)
    with open(a.output, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print("entries: %d | sense blocks: %d | written to %s" % (len(entries), n_senses, os.path.abspath(a.output)))

if __name__ == "__main__":
    main()
