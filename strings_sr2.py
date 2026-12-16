"""Extract or rebuild SR2 DLC string tables using the original file as template.

python3 strings_sr2.py extract dlc_us.le_strings > english.json
python3 strings_sr2.py extract patch_ru.le_strings > patch.json
python3 strings_sr2.py pack dlc_us.le_strings translation_review.json dlc_ru.le_strings

By default pack replaces text in place without moving any record. --compact
instead writes consecutive variable-length records as in the stock tables.
All offsets are absolute byte positions of the 32-bit record hashes.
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
TOKENS = re.compile(r'\[[^\]]+\]|\{[^}]+\}|%(?:\.\d+)?l?[a-zA-Z%]|\n(?:[0-9]+\Z)?')

# Only numeric suffixes on their own final line are subtitle timings.
# Give flashes a 1.4 s floor, then taper from +50% to ~35% for longer lines.
DISPLAY_MS = {
    500: 1400, 600: 1400, 750: 1400, 800: 1400,
    1000: 1500, 1250: 1850, 1500: 2200, 1750: 2500,
    2000: 2800, 2500: 3500, 3500: 4750, 3750: 5100,
    4000: 5400, 4500: 6100, 5000: 6750, 7500: 10150, 8000: 10800,
}


def retime_dialogue(source):
    """Apply once to the stock source, never to previously edited timings."""
    body, separator, suffix = source.rpartition("\n")
    if not separator or not suffix.isdecimal():
        return source
    return body + separator + str(DISPLAY_MS.get(int(suffix), suffix))


def check(ok, message):
    if not ok:
        raise ValueError(message)


def extract(data, *, compact=False):
    """Return records in physical (dialogue) order, retaining their lookup slots."""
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


def pack(template, review, *, compact=False):
    """Keep the entire lookup table and hash locations intact unless compacting."""
    original = extract(template)
    check(len(review) == len(original), "record count changed")
    output = bytearray(template)
    if compact:
        del output[original[0]["offset"]:]
    ends = [r["offset"] for r in original[1:]] + [len(template)]
    for row, ref in zip(review, original):
        i = ref["index"]
        check(all(row[k] == v for k, v in ref.items()), f"source mismatch #{i}")
        text = row["ru"]
        check(text.strip() and all(c in '\n' or ' ' <= c <= '~' or ord(c) in TO_GAME
                                   for c in text), f"unsupported text #{i}")
        # Identity round trips and older reviews retain their original durations.
        source = ref["source"]
        tokens = TOKENS.findall(text)
        check(tokens == TOKENS.findall(source) or
              tokens == TOKENS.findall(retime_dialogue(source)), f"tokens #{i}")
        payload = text.translate(TO_GAME).encode("utf-16-be") + b'\0\0'
        start = ref["offset"]
        if compact:
            WORD.pack_into(output, ref["slot"], len(output))
            output.extend(template[start:start + WORD.size])
            output.extend(payload)
        else:
            start += WORD.size
            capacity = ends[i] - start
            check(len(payload) <= capacity,
                  f"record #{i}: {len(payload)//2 - 1} units exceed {capacity//2 - 1}")
            output[start:ends[i]] = payload.ljust(capacity, b'\0')
    return bytes(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("extract").add_argument("file", type=Path)
    build = commands.add_parser("pack")
    build.add_argument("file", type=Path)
    build.add_argument("review", type=Path)
    build.add_argument("output", type=Path)
    build.add_argument("--compact", action="store_true",
                       help="recalculate offsets and omit unused slot space")
    args = parser.parse_args()
    data = args.file.read_bytes()
    if args.action == "extract":
        print(json.dumps(extract(data), ensure_ascii=False, indent=2))
    else:
        rows = json.loads(args.review.read_text(encoding="utf8"))
        result = pack(data, rows, compact=args.compact)
        check([r["source"] for r in extract(result)] == [r["ru"] for r in rows],
              "decoded text mismatch")
        args.output.write_bytes(result)
