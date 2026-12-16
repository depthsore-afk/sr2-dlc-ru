"""Read the SR2 DLC tables. Records are returned in physical dialogue order.

python3 extract.py patch_ru.le_strings
python3 extract.py dlc_ru.le_strings --original dlc_us.le_strings -o review.json

Directory fields and hashes are little-endian. Each absolute offset points
to a hash, then big-endian font codes terminated by a zero code unit.
"""
import argparse
import json
import sys
from pathlib import Path
from struct import Struct, iter_unpack

HEADER = Struct("<IHHI")
BUCKET = Struct("<II")
WORD = Struct("<I")
# patch_ru maps А..я into the game's font slots U+0123..U+0162.
TO_GAME = {c: c - 0x2ED for c in range(ord("А"), ord("я") + 1)}
FROM_GAME = {v: k for k, v in TO_GAME.items()}


def check(ok, message):
    if not ok:
        raise ValueError(message)


def extract(data, *, compact=False):
    """Return records in physical (dialogue) order, retaining their lookup slots."""
    check(len(data) >= HEADER.size, "truncated header")
    magic, version, buckets, count = HEADER.unpack_from(data)
    check((magic, version) == (0xA84C7F73, 1), "unknown header")
    check(buckets and count, "empty table")
    cursor = HEADER.size + buckets * BUCKET.size
    check(cursor + WORD.size * count <= len(data), "truncated directory")
    slots = {}
    for i, (size, start) in enumerate(iter_unpack("<II", data[HEADER.size:cursor])):
        check(start == (cursor if size else 0xFFFFFFFF), f"bad bucket {i}")
        check(size <= count - len(slots), f"oversized bucket {i}")
        for _ in range(size):
            offset, = WORD.unpack_from(data, cursor)
            check(offset not in slots, f"duplicate offset {offset}")
            slots[offset] = (cursor, i)
            cursor += WORD.size
    check(len(slots) == count, "wrong offset count")
    records = []
    offsets = sorted(slots)
    for offset, end in zip(offsets, offsets[1:] + [len(data)]):
        slot, bucket = slots[offset]
        check(offset % 2 == end % 2 == 0 and offset + 6 <= end <= len(data),
              f"invalid record bounds {offset}:{end}")
        check(offset == cursor, f"offset {offset} expected {cursor}")
        key, = WORD.unpack_from(data, cursor)
        check((key >> 24) % buckets == bucket, f"misplaced hash {key:08x}")
        cursor += WORD.size
        start = cursor
        while data[cursor:cursor + 2] != b'\0\0':
            check(cursor + 2 < end, f"missing terminator at {offset}")
            cursor += 2
        value = data[start:cursor].decode("utf-16-be").translate(FROM_GAME)
        records.append(dict(index=len(records), hash=f"{key:08x}", slot=slot,
                            offset=offset, source=value))
        cursor += 2
        if compact:
            check(cursor == end, f"unexpected gap at {cursor}")
        check(not any(data[cursor:end]), f"nonzero tail at {cursor}")
        cursor = end
    return records


def make_review(original, translated):
    """Use the English offsets as the immutable template for the bilingual JSON."""
    rows = extract(original)
    for row, localized in zip(rows, extract(translated), strict=True):
        check((row["hash"], row["slot"]) == (localized["hash"], localized["slot"]),
              f"lookup mismatch at {row['index']}")
        row["ru"] = localized["source"]
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--original", type=Path, help="English template for bilingual JSON")
    parser.add_argument("-o", "--output", type=Path)
    args = parser.parse_args()
    data = args.file.read_bytes()
    rows = make_review(args.original.read_bytes(), data) if args.original else extract(data)
    payload = json.dumps(rows, ensure_ascii=False, indent=2).encode("utf-8")
    if args.output:
        for path in (args.file, args.original):
            check(not path or path.resolve() != args.output.resolve(), "output is an input")
        args.output.write_bytes(payload)
    else:
        sys.stdout.buffer.write(payload)


if __name__ == "__main__":
    main()
