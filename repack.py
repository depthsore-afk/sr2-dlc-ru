"""Rebuild the fixed-layout Russian table from the review JSON.

python3 repack.py
python3 repack.py dlc_us.le_strings translation_review.json /tmp/test.le_strings

The optional --compact export recalculates offsets. Never use it for the
fixed-layout release file.
"""
import argparse
import json
import re
from pathlib import Path

from extract import TO_GAME, WORD, check, extract

# SR2 wraps dialogue itself and reads the final numeric line as a sync cue.
DURATION = re.compile(r"\n([0-9]+)\Z")
TOKENS = re.compile(r"\[[^\]\n]+\]|\{[^}\n]+\}|%(?:\.\d+)?l?[a-zA-Z%]")
FOLD = str.maketrans({"\u0451": "е", "\u0401": "Е"})


def normalize(text):
    return text.translate(FOLD)


def split_duration(text):
    match = DURATION.search(text)
    if match:
        return text[:match.start()], match[1]
    return text, None


def validate_markup(index, source, text):
    """Keep the original cue and preserve the score panels' line layout."""
    original, old = split_duration(source)
    body, new = split_duration(text)
    check(new == old, f"duration #{index}")
    check(original.count("\n") == body.count("\n"), f"line breaks #{index}")
    for before, after in zip(original.split("\n"), body.split("\n"), strict=True):
        check(TOKENS.findall(before) == TOKENS.findall(after), f"markup #{index}")
    check(not re.search(r"[\[\]{}%]", TOKENS.sub("", body)), f"stray markup #{index}")
    if 642 <= index <= 665:
        check(text == " ".join(text.split()), f"title spacing #{index}")
    # Original boundary spaces can be significant, especially in the score UI.
    for pattern in (r"^ *", r" *$"):
        check(re.findall(pattern, original, re.M) == re.findall(pattern, body, re.M),
              f"boundary spaces #{index}")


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
        text = normalize(row["ru"])
        check(text.strip() and all(c == "\n" or " " <= c <= "~" or ord(c) in TO_GAME
                                   for c in text), f"unsupported text #{i}")
        validate_markup(i, ref["source"], text)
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("template", nargs="?", type=Path, default=Path("dlc_us.le_strings"))
    parser.add_argument("review", nargs="?", type=Path, default=Path("translation_review.json"))
    parser.add_argument("output", nargs="?", type=Path, default=Path("dlc_ru.le_strings"))
    parser.add_argument("--compact", action="store_true", help="export consecutive records")
    args = parser.parse_args()
    output = args.output.resolve()
    check(output not in (args.template.resolve(), args.review.resolve()), "output is an input")
    check(not args.compact or output != Path("dlc_ru.le_strings").resolve(),
          "use a separate file for compact exports")
    rows = json.loads(args.review.read_text(encoding="utf-8"))
    data = pack(args.template.read_bytes(), rows, compact=args.compact)
    decoded = extract(data, compact=args.compact)
    for actual, row in zip(decoded, rows, strict=True):
        check(actual["source"] == normalize(row["ru"]), f"round trip #{row['index']}")
    args.output.write_bytes(data)


if __name__ == "__main__":
    main()
