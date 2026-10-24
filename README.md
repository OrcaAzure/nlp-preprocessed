# Ilocano Culinary Dictionary: Data Pipeline

Scripts that extract Ilocano–English culinary vocabulary from an open-access Ilocano dictionary and prepare it for an online dictionary website. Built for CSE 30 (CS Special Topics: NLP), Saint Louis University.

## Source and license

The data comes from:

> Constantino, Ernesto. 1971. *Ilokano Dictionary*. Pali Language Texts: Philippines. Honolulu: University Press of Hawaii. Open Access edition funded by the NEH / Andrew W. Mellon Foundation Humanities Open Book Program.

The source is licensed **CC BY-NC-SA 4.0**. Anything derived from it (the CSV and JSON files here, and the website built from them) must:

- credit the author and publisher,
- be used **non-commercially**, and
- be shared under the **same license** (CC BY-NC-SA 4.0).

## How it works

```
Ilokano-dictionary.pdf
        │   parse.py        (needs poppler's pdftotext)
        ▼
    rows.json               every dictionary entry, parsed (6,718 entries)
        │   build.py
        ▼
ilokano_dictionary_full.csv     all entries, with food flag
ilokano_dictionary_food.csv     culinary candidates only (565 entries)
food.json                       the same 565 entries as JSON
        │   manual verification of the food CSV
        ▼
    csv_to_json.py
        ▼
ilokano_dictionary_food.json    website-ready JSON
```

## Requirements

- Python 3.8 or newer (standard library only, nothing to `pip install`)
- **poppler** (provides `pdftotext`), used by `parse.py` to read the PDF
  - Windows: download from <https://github.com/oschwartz10612/poppler-windows/releases>, unzip, add its `Library\bin` folder to `PATH`, then restart your terminal or IDE
  - macOS: `brew install poppler`
  - Linux: `sudo apt install poppler-utils`

`csv_to_json.py` does not need poppler. You can run it on its own if you already have the food CSV.

## Usage

Put `Ilokano-dictionary.pdf` in the same folder as the scripts, then run them in this order:

```
python parse.py
python build.py
python csv_to_json.py
```

Each script also accepts paths:

| Script | Arguments | Defaults |
|---|---|---|
| `parse.py` | `[dictionary.pdf] [output_folder]` | `Ilokano-dictionary.pdf`, current folder |
| `build.py` | `[folder_with_rows.json] [output_folder]` | current folder, current folder |
| `csv_to_json.py` | `[input.csv] [output.json]` | `ilokano_dictionary_food.csv`, `ilokano_dictionary_food.json` |

## Files

| File | What it is |
|---|---|
| `parse.py` | Reads the PDF and splits it into entries (headword, part of speech, affixes, definitions, examples, cross-references, page) |
| `build.py` | Classifies entries by keywords in their English definitions, flags food-related ones, and writes the CSV/JSON outputs |
| `csv_to_json.py` | Converts the verified food CSV into website-ready JSON |
| `rows.json` | Intermediate output of `parse.py` |
| `ilokano_dictionary_full.csv` | All parsed entries; `is_food_related` is `yes` or `no` |
| `ilokano_dictionary_food.csv` | Culinary candidates, in dictionary (alphabetical) order. **This is the file to verify by hand** |
| `food.json` | Raw JSON copy of the food entries (flat strings, not website-ready) |
| `ilokano_dictionary_food.json` | Final JSON for the website |

## CSV columns

| Column | Meaning | Separator inside the cell |
|---|---|---|
| `entry_id` | Running number in dictionary order | |
| `headword` | The Ilocano word, as printed (ALL CAPS) | |
| `homonym_no` | Number for words spelled alike, e.g. *abak* 1 "to win" and *abak* 2 "to lose" | |
| `entry_type` | `main`, `variant_form`, `affix`, or `cross_reference` | |
| `origin_language` | Source of a loanword, e.g. `Sp.` for Spanish | |
| `pronunciation` | Pronunciation in brackets, when given | |
| `pos` | Part of speech (`n`, `v`, `adj`, ...) | `; ` |
| `affixes` | Affix/focus patterns as printed, e.g. `MANG-:-AN` | ` | ` |
| `definition` | English definition, one item per sense | ` | ` |
| `sense_count` | Number of senses | |
| `examples` | Ilocano example sentences with English translations | ` | ` |
| `plural_form` | Plural form, when given | `; ` |
| `synonyms`, `antonyms`, `variants`, `see_also` | Cross-references to other entries | `; ` |
| `page` | Page number in the dictionary (see Known issues) | |
| `is_food_related` | `yes` or `no` | |
| `food_category` | Every matching category | `; ` |
| `food_confidence` | `high` or `medium` | |
| `raw_entry` | The full original entry text, useful for checking parsing errors | |

**Food categories:** `rice_grain`, `fish_seafood`, `meat_poultry`, `vegetable`, `fruit`, `cooking_method`, `dish_prepared`, `beverage`, `utensil_kitchen`, `eating_drinking_act`.

**Confidence:** `high` means the definition contains a strong food word (eat, dish, soup, vegetable, fish...) and at most three categories matched. Everything else is `medium`. Verify `medium` entries more carefully.

## Verifying the food list

The keyword filter is a first pass. Before generating the final JSON:

1. Open `ilokano_dictionary_food.csv` (save it as **CSV UTF-8** if you use Excel).
2. Delete rows that are not culinary and fix wrong categories.
3. Add missing culinary words from the full CSV (copy the whole row).
4. Keep the separators from the table above (` | ` and `; `), or the JSON conversion will split cells wrongly.
5. Run `python csv_to_json.py`.

## Output JSON

`csv_to_json.py` turns each row into an object like this:

```json
{
  "entry_id": 44,
  "headword": "abraw",
  "homonym_no": null,
  "entry_type": "main",
  "origin_language": null,
  "pronunciation": null,
  "pos": ["v"],
  "affixes": ["ag-", "mang-:-en"],
  "sense_count": 2,
  "examples": ["Abrawem man daydiay tarong ken parya. Cook the eggplant and bitter melon into a vegetable dish please."],
  "plural_form": [],
  "synonyms": [],
  "antonyms": [],
  "variants": [],
  "see_also": [],
  "page": 4,
  "food_category": ["vegetable", "cooking_method", "dish_prepared"],
  "food_confidence": "high",
  "definitions": ["to cook a vegetable dish (inabraw).", "to cook (vegetables) into a vegetable dish."],
  "raw_entry": "..."
}
```

What the conversion does:

- list columns become arrays, and number columns become integers (empty becomes `null`)
- headwords, cross-references and affixes are lowercased, and so are ALL-CAPS words inside definitions
- `definition` is renamed `definitions`, and `is_food_related` is dropped because it is always `yes`
- `raw_entry` is left untouched

## Known issues and limitations

- **Page numbers are off by one.** The `page` column holds the page number *before* the entry's actual printed page (for example, *abraw* is on printed page 5 but shows 4). Add 1 to the value, or fix it in `parse.py`.
- **Parsing is heuristic.** A few entries with unusual headwords (such as `2 BANGIR; BANGBANGIR,`) are merged or mislabeled. Check `raw_entry` when something looks wrong.
- **Entry IDs depend on the extraction.** A different extraction tool can shift `entry_id` by a few numbers. They are only labels and are unique.
- **Keyword filtering misses and over-matches.** Some culinary words are absent (for example *abbat* "to let a cooking liquid evaporate" and *abbong* "lid"), and some non-food words slip in. This is why the manual verification step exists.
- **Condiment words do not count on their own.** Salt, vinegar, sugar and similar words do not qualify an entry by themselves, and there is no condiment category in the output.
- **The source has gaps.** *Pinakbet* appears only as "see under PAKBET", and there is no *pakbet* entry. The dictionary dates from 1971, so spellings and glosses may differ from current usage.
- **Affixes are plain strings.** Their notation is kept as printed, lowercased. Structured affix data is a possible future step once the notation is confirmed with native speakers.
