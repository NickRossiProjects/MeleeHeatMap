"""Rebuild data.json (move names and hitboxes). Only needed if you change the move tables.

    python build_data.py ..          (the overlay's folder; needs melee==0.49.0)
"""
import json
import sys

sys.path.insert(0, sys.argv[1])
import moves                                                    # noqa: E402
from melee import Action, Character, FrameData                  # noqa: E402

frames = FrameData().framedata
out = {}
for char in moves.SPECIALS:
    keys = dict(moves._NORMAL_KEY)
    keys.update(moves._LATER_STATES.get(char, {}))
    for key, ids in moves._SPECIAL_KEYS.get(char, {}).items():
        keys.update({i: key for i in ids})
    keys.update(moves._CHARACTER_KEY.get(char, {}))
    if char in (Character.FOX, Character.FALCO):                # the whole of each special
        keys.update({i: k for k, r in (("neutralb", range(341, 347)), ("sideb", range(347, 353)),
                                       ("upb", range(353, 360)), ("downb", range(360, 370)))
                     for i in r})
    boxes = {}
    for state in keys:
        try:
            rows = frames[char].get(Action(state)) or {}
        except ValueError:
            continue
        late = state in moves.STANDARD_GRABS and char != Character.PEACH    # recorded 1 early
        table = {}
        for f, row in rows.items():
            hit = [[round(row[f"hitbox_{k}_{c}"], 2) for c in ("x", "y", "size")]
                   for k in range(1, 5) if row[f"hitbox_{k}_status"]]
            if hit:
                table[int(f) + late] = hit
        if table:
            boxes[state] = table
    out[char.value] = {"name": char.name, "keys": keys, "boxes": boxes}
json.dump(out, open("data.json", "w"), separators=(",", ":"))
print(len(out), "characters")
