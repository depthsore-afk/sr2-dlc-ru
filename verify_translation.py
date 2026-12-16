"""Run python3 verify_translation.py from the repository root."""
import hashlib
import json
import struct
import re
from pathlib import Path

from strings_sr2 import TOKENS, check, extract, pack, retime_dialogue


# dlc_us is a byte-identical copy of 40a012c:dlc_ru.le_strings.
STOCK_SHA256 = "100abca4579c5941b74b89ae3934c4827eeee4458a4406d86cbe69e204dd27c5"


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


def verify():
    source = Path("dlc_us.le_strings").read_bytes()
    patch = Path("patch_ru.le_strings").read_bytes()
    target = Path("dlc_ru.le_strings").read_bytes()
    review = json.loads(Path("translation_review.json").read_text(encoding="utf8"))
    verify_layout(source, target, review)
    compact = pack(source, review, compact=True)
    check([r["source"] for r in extract(compact, compact=True)] ==
          [r["ru"] for r in review], "compact rebuild mismatch")
    for data, expected in [(source, 982), (patch, 18), (target, 982)]:
        rows = extract(data, compact=data is not target)
        check(len(rows) == expected, "unexpected count")
        identity = [dict(row, ru=row["source"]) for row in rows]
        check(pack(data, identity) == data, "byte round trip failed")
    check(extract(patch)[0]["source"].startswith("Если вы извлечете"), "font map")
    check(pack(source, review) == target, "review does not reproduce target")
    token_count = 0
    timed_count = 0
    for ref, actual, edit in zip(extract(source), extract(target), review, strict=True):
        i = ref["index"]
        for field in ("index", "hash", "slot", "offset"):
            check(ref[field] == actual[field], f"{field} mismatch at {i}")
        a, b = ref["source"], actual["source"]
        check(b == edit["ru"], f"text mismatch at {i}")
        expected = retime_dialogue(a)
        check(TOKENS.findall(expected) == TOKENS.findall(b), f"markup at {i}")
        if expected != a:
            timed_count += 1
        if 642 <= i <= 665:
            check(b == "  ".join(b.split()), f"title spacing at {i}")
        token_count += len(TOKENS.findall(a))
        check(re.findall(r'^ *| *$', a, re.M) == re.findall(r'^ *| *$', b, re.M),
              f"boundary spaces at {i}")
        check(a != b or TOKENS.sub('', a).strip(': ') in ('', 'Unkut', 'MVP', 'SWAT'),
              f"untranslated at {i}")
    check(timed_count == 150, "unexpected retimed dialogue count")
    print(f"982 records, {token_count} tokens including {timed_count} updated timings. "
          "All offsets, IDs, slots, text and byte round trips OK.")


if __name__ == "__main__":
    verify()
