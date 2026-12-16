"""Run python3 qa_check.py from the repository root."""
import hashlib
import json
import struct
from pathlib import Path

from extract import FROM_GAME, TO_GAME, check, extract, make_review
from repack import TOKENS, is_dialogue, normalize, pack, split_duration, validate_markup


# dlc_us is a byte-identical copy of 40a012c:dlc_ru.le_strings.
STOCK_SHA256 = "100abca4579c5941b74b89ae3934c4827eeee4458a4406d86cbe69e204dd27c5"


BRANDS = (
    "Ultor", "Channel 6", "Unkut", "Joystick Junkies", "FUZZ", "Freckle Bitches",
    "Tornado", "Peewee", "Scout Prototype", "Movember", "Purgatory", "Motel Marquart",
    "Corporate Warfare", "Ultor Exposed", "Blood In, Blood Out: The Johnny Gat Story",
)
# These seven broadcasts each occupy a single record, with no separate cue times.
BROADCASTS = {369, *range(636, 642)}


def verify_alphabet():
    alphabet = "".join(map(chr, range(0x410, 0x450)))
    slots = "".join(map(chr, range(0x123, 0x163)))
    check(alphabet.translate(TO_GAME) == slots, "font encoding")
    check(slots.translate(FROM_GAME) == alphabet, "font decoding")
    check(normalize("\u0401\u0451") == "Ее", "Russian normalization")


def verify_layout(stock, target, review):
    """Check against actual stock record boundaries without using extract/pack."""
    check(hashlib.sha256(stock).hexdigest() == STOCK_SHA256, "wrong stock DLC")
    check(len(stock) == len(target) == 104440, "DLC size changed")
    check(target[:4964] == stock[:4964], "header, buckets or offsets changed")
    offsets = sorted(struct.unpack_from("<982I", stock, 1036))
    check(offsets[0] == 4964 and len(set(offsets)) == 982, "bad record layout")
    spare = 0
    for a, b, row in zip(offsets, offsets[1:] + [len(stock)], review, strict=True):
        check(a % 2 == 0 and b % 2 == 0, f"unaligned record {a}")
        check(target[a:a+4] == stock[a:a+4], f"hash changed at {a}")
        check(stock[a+4:b] == (row["source"] + "\0").encode("utf-16-be"),
              f"unexpected stock gap or text at {a}")
        # Inspect big-endian code units directly, including every unused byte.
        units = struct.unpack(f">{(b-a-4)//2}H", target[a+4:b])
        check(0 in units, f"no terminator at {a}")
        end = units.index(0)
        check(not any(units[end:]), f"dirty tail at {a}")
        spare += 2 * (len(units) - end - 1)
        decoded = []
        for code in units[:end]:
            if 0x123 <= code <= 0x162:
                decoded.append(chr(ord("А") + code - 0x123))
            else:
                check(code == 10 or 32 <= code <= 126, f"unexpected code {code}")
                decoded.append(chr(code))
        check("".join(decoded) == row["ru"], f"payload mismatch at {a}")
    print(f"Stock size, directory, offsets and hashes identical. {spare} zero-filled bytes.")


def verify_text(rows):
    tokens = timed = wrapped = 0
    variants = {}
    for row in rows:
        i, source, text = row["index"], row["source"], row["ru"]
        check(text == normalize(text), f"unsupported Russian letter #{i}")
        validate_markup(i, source, text, release=True)
        tokens += len(TOKENS.findall(source))
        english = source.replace("Channel Six", "Channel 6").replace("channel six", "Channel 6")
        for name in BRANDS:
            check(english.count(name) == text.count(name), f"{name} mismatch #{i}")
        check(source != text or TOKENS.sub("", source).strip(": ") in ("", "Unkut", "MVP", "SWAT"),
              f"untranslated #{i}")
        if 642 <= i <= 665:
            check(text == "  ".join(text.split()), f"title spacing #{i}")

        body, ms = split_duration(text)
        key = split_duration(source)[0].strip()
        check(variants.setdefault(key, body.strip()) == body.strip(), f"variant mismatch #{i}")
        if ms:
            timed += 1
        if not is_dialogue(i):
            continue
        speech = body.strip()
        check(speech.endswith((".", "!", "?")), f"missing punctuation #{i}")
        check(speech.count('"') % 2 == 0, f"unpaired quotes #{i}")
        lines = speech.split("\n")
        lengths = [len(line) for line in lines]
        check(len(speech) <= 55 or len(lines) == 2, f"missing wrap #{i}")
        check(min(lengths) * 2 >= max(lengths), f"unbalanced lines #{i}")
        check(i in BROADCASTS or max(lengths) <= 60, f"overlong line #{i}")
        wrapped += len(lines) == 2

    check(timed == 150, "unexpected dialogue timer count")
    print(f"{len(rows)} records, {tokens} engine tokens, {timed} timers, "
          f"{wrapped} manually wrapped subtitles.")


def verify():
    source = Path("dlc_us.le_strings").read_bytes()
    patch = Path("patch_ru.le_strings").read_bytes()
    target = Path("dlc_ru.le_strings").read_bytes()
    review = json.loads(Path("translation_review.json").read_text(encoding="utf-8"))
    verify_alphabet()
    verify_layout(source, target, review)
    check(make_review(source, target) == review, "bilingual JSON round trip failed")
    verify_text(review)
    for data, expected in [(source, 982), (patch, 18), (target, 982)]:
        rows = extract(data, compact=data is not target)
        check(len(rows) == expected, "unexpected count")
        identity = [dict(row, ru=row["source"]) for row in rows]
        check(pack(data, identity) == data, "byte round trip failed")
    check(extract(patch)[0]["source"].startswith("Если вы извлечете"), "patch font map")
    check(pack(source, review) == target, "review does not reproduce target")
    compact = pack(source, review, compact=True)
    check([r["source"] for r in extract(compact, compact=True)] ==
          [r["ru"] for r in review], "compact rebuild mismatch")
    print("Alphabet, patch, stock, translated and compact round trips OK.")


if __name__ == "__main__":
    verify()
