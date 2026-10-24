#!/usr/bin/env python3
"""
Convert the (manually verified) ilokano_dictionary_food.csv into JSON for the website.

Only the columns that exist in the CSV are written, so you can delete any columns you don't
need (except `headword`, which is required). Cells are converted like this:

- list columns become arrays:  pos, affixes, definition, examples, plural_form, synonyms,
                               antonyms, variants, see_also, food_category
- entry_id/homonym_no/sense_count/page become numbers (empty -> null)
- origin_language, pronunciation, entry_type, food_confidence: empty -> null
- headwords and cross-references are lowercased (the dictionary prints them in ALL CAPS);
  ALL-CAPS words inside definitions (e.g. "(INABRAW)") are lowercased too
- `definition` is renamed `definitions` (it is a list, one item per sense);
  `is_food_related` is dropped (always "yes"); every other column is kept as is

Usage: python csv_to_json.py [input.csv] [output.json]
"""
import re, sys, csv, json

PIPE = re.compile(r"\s*\|\s*")      # separates senses / examples / affixes
SEMI = re.compile(r"\s*;\s*")       # separates pos, synonyms, categories, etc.
CAPS = re.compile(r"\b[A-ZÑ][A-ZÑ'\-]+\b")

PIPE_FIELDS = {"affixes", "definition", "examples"}
SEMI_FIELDS = {"pos", "plural_form", "synonyms", "antonyms", "variants", "see_also", "food_category"}
LOWER_FIELDS = {"synonyms", "antonyms", "variants", "see_also", "plural_form", "affixes"}
INT_FIELDS = {"entry_id", "homonym_no", "sense_count", "page"}
NULLABLE_TEXT = {"origin_language", "pronunciation", "food_confidence", "entry_type"}
DROP = {"is_food_related"}


def split(value, rx):
    return [x for x in rx.split(value.strip()) if x] if value.strip() else []


def convert(row):
    out = {}
    for key, cell in row.items():
        if key is None or key in DROP:       # None = extra cells with no column header
            continue
        value = cell or ""
        if key in PIPE_FIELDS:
            value = split(value, PIPE)
        elif key in SEMI_FIELDS:
            value = split(value, SEMI)
        elif key in INT_FIELDS:
            value = int(value.strip()) if value.strip().isdigit() else None
        elif key in NULLABLE_TEXT:
            value = value.strip() or None
        if key == "headword":
            value = value.strip().lower()
        if key in LOWER_FIELDS:
            value = [x.lower() for x in value]
        if key == "definition":
            value = [CAPS.sub(lambda m: m.group(0).lower(), d) for d in value]
            key = "definitions"
        out[key] = value
    return out


def main(inp="ilokano_dictionary_food_v2.csv", out="ilokano_dictionary_food.json"):
    with open(inp, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if "headword" not in (reader.fieldnames or []):
            sys.exit("The CSV needs a 'headword' column.")
        entries = [convert(r) for r in reader]
    with open(out, "w", encoding="utf-8") as f:
        json.dump(entries, f, ensure_ascii=False, indent=2)
    print(f"Wrote {len(entries)} entries to {out}")


if __name__ == "__main__":
    main(*sys.argv[1:3])