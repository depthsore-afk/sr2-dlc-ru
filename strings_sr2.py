"""Extract or rebuild SR2 DLC string tables using the original file as template.

python3 strings_sr2.py extract dlc_us.le_strings > english.json
python3 strings_sr2.py extract patch_ru.le_strings > patch.json
python3 strings_sr2.py pack dlc_us.le_strings translation_review.json dlc_ru.le_strings
"""
import argparse
import json
import re
from pathlib import Path
from struct import Struct, iter_unpack

HEADER = Struct("<IHHI")
BUCKET = Struct("<II")
WORD = Struct("<I")
# patch_ru maps А..я into the game's font slots U+0123..U+0162.
TO_GAME = {c: c - 0x2ED for c in range(ord("А"), ord("я") + 1)}
FROM_GAME = {v: k for k, v in TO_GAME.items()}
TOKENS = re.compile(r'\[[^\]]+\]|\{[^}]+\}|%(?:\.\d+)?l?[a-zA-Z%]|\n\d*')


def check(ok, message):
    if not ok:
        raise ValueError(message)


def extract(data):
    """Return records in physical (dialogue) order, retaining their lookup slots."""
    magic, version, buckets, count = HEADER.unpack_from(data)
    check((magic, version) == (0xA84C7F73, 1), "unknown header")
    cursor = HEADER.size + buckets * BUCKET.size
    check(cursor + WORD.size * count <= len(data), "truncated directory")
    slots = {}
    for i, (size, start) in enumerate(iter_unpack("<II", data[HEADER.size:cursor])):
        check(start == (cursor if size else 0xFFFFFFFF), f"bad bucket {i}")
        for _ in range(size):
            offset, = WORD.unpack_from(data, cursor)
            check(offset not in slots, f"duplicate offset {offset}")
            slots[offset] = (cursor, i)
            cursor += WORD.size
    check(len(slots) == count, "wrong offset count")
    records = []
    for offset, (slot, bucket) in sorted(slots.items()):
        check(offset == cursor, f"offset {offset} expected {cursor}")
        key, = WORD.unpack_from(data, cursor)
        check((key >> 24) % buckets == bucket, f"misplaced hash {key:08x}")
        cursor += WORD.size
        start = cursor
        while data[cursor:cursor + 2] != b'\0\0':
            check(cursor + 2 <= len(data), f"missing terminator at {offset}")
            cursor += 2
        value = data[start:cursor].decode("utf-16-be").translate(FROM_GAME)
        records.append(dict(index=len(records), hash=f"{key:08x}", slot=slot,
                            offset=offset, source=value))
        cursor += 2
    check(cursor == len(data), "trailing data")
    return records


def pack(template, review):
    original = extract(template)
    check(len(review) == len(original), "record count changed")
    output = bytearray(template[:original[0]["offset"]])
    for row, ref in zip(review, original):
        i = ref["index"]
        check(all(row[k] == v for k, v in ref.items()), f"source mismatch #{i}")
        text = row["ru"]
        check(text.strip() and all(c in '\n' or ' ' <= c <= '~' or ord(c) in TO_GAME
                                   for c in text), f"unsupported text #{i}")
        check(TOKENS.findall(text) == TOKENS.findall(ref["source"]), f"tokens #{i}")
        WORD.pack_into(output, ref["slot"], len(output))
        output.extend(WORD.pack(int(ref["hash"], 16)))
        output.extend(text.translate(TO_GAME).encode("utf-16-be") + b'\0\0')
    return bytes(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("extract").add_argument("file", type=Path)
    build = commands.add_parser("pack")
    build.add_argument("file", type=Path)
    build.add_argument("review", type=Path)
    build.add_argument("output", type=Path)
    args = parser.parse_args()
    data = args.file.read_bytes()
    if args.action == "extract":
        print(json.dumps(extract(data), ensure_ascii=False, indent=2))
    else:
        rows = json.loads(args.review.read_text(encoding="utf8"))
        result = pack(data, rows)
        check([r["source"] for r in extract(result)] == [r["ru"] for r in rows],
              "decoded text mismatch")
        args.output.write_bytes(result)
