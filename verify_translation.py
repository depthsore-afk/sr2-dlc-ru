"""Run python3 verify_translation.py from the repository root."""
import json
import re
from pathlib import Path

from strings_sr2 import TOKENS, check, extract, pack


def verify():
    source = Path("dlc_us.le_strings").read_bytes()
    patch = Path("patch_ru.le_strings").read_bytes()
    target = Path("dlc_ru.le_strings").read_bytes()
    review = json.loads(Path("translation_review.json").read_text(encoding="utf8"))
    for data, expected in [(source, 982), (patch, 18), (target, 982)]:
        rows = extract(data)
        check(len(rows) == expected, "unexpected count")
        identity = [dict(row, ru=row["source"]) for row in rows]
        check(pack(data, identity) == data, "byte round trip failed")
    check(extract(patch)[0]["source"].startswith("Если вы извлечете"), "font map")
    check(pack(source, review) == target, "review does not reproduce target")
    check(target[:1036] == source[:1036], "DLC header or bucket directory changed")
    token_count = 0
    for ref, actual, edit in zip(extract(source), extract(target), review, strict=True):
        i = ref["index"]
        for field in ("index", "hash", "slot"):
            check(ref[field] == actual[field], f"{field} mismatch at {i}")
        a, b = ref["source"], actual["source"]
        check(b == edit["ru"], f"text mismatch at {i}")
        check(TOKENS.findall(a) == TOKENS.findall(b), f"markup at {i}")
        token_count += len(TOKENS.findall(a))
        check(re.findall(r'^ *| *$', a, re.M) == re.findall(r'^ *| *$', b, re.M),
              f"boundary spaces at {i}")
        check(a != b or TOKENS.sub('', a).strip(': ') in ('', 'Unkut'),
              f"untranslated at {i}")
    print(f"982 records, {token_count} tokens including line breaks and timings. "
          "All offsets, IDs, slots, text and byte round trips OK.")


if __name__ == "__main__":
    verify()
