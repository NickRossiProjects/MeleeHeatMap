"""Turn one game into lists of events. All times are in frames (60 per second)."""
import numpy as np

from replay import load

WAIT, SQUAT, AIRDODGE, LAND_SPECIAL = 14, 24, 236, 43
DASH = 20
AERIAL_LANDINGS = {70: "nair", 71: "fair", 72: "bair", 73: "uair", 74: "dair"}
GRABS = ("grab", "dashgrab")
RESTARTS = {44, 50, *range(51, 70), 212, 214, 360, 365}   # same move again when its clock resets
BODY_R, BODY_H = 3.5, 10.0     # opponent modelled as an upright capsule
AIMED = 10.0                   # a miss by more than this was not aimed at the opponent
PUNISH = 15                    # frames after recovery that still count as punished
LAGS = np.arange(-10, 46)
XY = 0x400 | 0x800


def onsets(mask):
    mask = np.asarray(mask, bool)
    return np.flatnonzero(mask & ~np.r_[False, mask[:-1]])


def struck(a, b):
    """Frames on which `a` starts being hit or grabbed by `b` (projectiles left out)."""
    rise = np.r_[False, np.diff(a.pct) > 0]
    contact = (a.hitlag > 0) & (b.hitlag > 0)
    return np.union1d(onsets(contact & (rise | np.r_[False, rise[:-1]])), onsets(a.held))


def instances(p):
    """(key, first frame, first frame after) of each attack."""
    keys = [p.keys.get(int(s)) for s in p.state]
    out, i, n = [], 0, len(keys)
    while i < n:
        if keys[i] is None:
            i += 1
            continue
        j = i + 1
        while j < n and keys[j] == keys[i] and not (
                p.state[j] in RESTARTS and p.age[j] < p.age[j - 1] - 1 and p.hitlag[j] == 0):
            j += 1
        out.append((keys[i], i, j))
        i = j
    return out


def in_neutral(me, op, i, edge):
    return not (op.hurt[i] or op.held[i] or op.down[i] or op.gone[i] or op.ledge[i] or me.hurt[i]
                or me.gone[i] or me.held[i] or me.ledge[i] or abs(op.x[i]) > edge or op.y[i] < -5
                or abs(me.x[i]) > edge or me.y[i] < -5)


EDGE = {2: 63.4, 3: 87.8, 8: 56.0, 28: 77.3, 31: 68.4, 32: 85.6}


def nearest_gap(me, op, s, e):
    """Smallest distance from an active hitbox to the opponent's body, and which way it missed.

    Returns None when no hitbox came out.
    """
    best = None
    for i in range(s, e):
        if me.hitlag[i] > 0 and i > s and me.hitlag[i - 1] > 0:
            continue
        for bx, by, r in me.boxes.get(int(me.state[i]), {}).get(int(round(me.age[i])), ()):
            hx, hy = me.x[i] + me.face[i] * bx, me.y[i] + by
            low, high = op.y[i] + BODY_R, op.y[i] + BODY_H - BODY_R + 1.5
            vx = (op.x[i] - hx) * me.face[i]
            vy = low - hy if hy < low else high - hy if hy > high else 0.0
            gap = float(np.hypot(vx, vy)) - r - BODY_R
            if best is None or gap < best[0]:
                way = ("above" if vy > 0 else "below") if abs(vy) > abs(vx) else (
                    "in front" if vx > 0 else "behind")
                best = (gap, way)
    return best


def attacks(me, op, edge):
    hurt_at, moves, out = struck(me, op), instances(me), []
    mine = onsets((me.hitlag > 0) & (op.hitlag > 0))
    n = len(me.state)
    for k, (key, s, e) in enumerate(moves):
        if e >= n - 2 or s < 1 or not any(me.boxes.get(int(x)) for x in set(me.state[s:e])):
            continue
        b = s - 1                    # just before: a shine has already hit on its first frame
        end = e                                          # end of recovery, landing lag included
        while end < n - 1 and me.state[end] in AERIAL_LANDINGS:
            end += 1
        limit = min(end + PUNISH, moves[k + 1][1] if k + 1 < len(moves) else n, n - 1)
        limit = max(limit, end)
        hits = hurt_at[(hurt_at >= s) & (hurt_at <= limit)]
        outcome, when = None, None
        if key in GRABS:
            if me.state[e] in (213, 215, 216):
                outcome, when = "hit", e
        else:
            for i in mine[(mine >= s) & (mine < e)]:
                if op.pct[min(i + 1, n - 1)] > op.pct[i - 1]:
                    outcome, when = "hit", i
                    break
                if 178 <= op.state[i] <= 182:
                    outcome, when = "shield", i
                    break
        near = nearest_gap(me, op, s, e)
        if outcome is None:
            if near is None:
                early = hits[hits <= e + 1]
                if not len(early):
                    continue                             # cancelled, or no hitbox data
                outcome = "beaten"
            else:
                outcome = "whiff"
        out.append({
            "move": key, "f": int(s), "end": int(end), "outcome": outcome,
            "neutral": bool(in_neutral(me, op, b, edge)),
            "dx": round(float((op.x[b] - me.x[b]) * me.face[s]), 1),
            "dy": round(float(op.y[b] - me.y[b]), 1),
            "gap": None if near is None else round(near[0], 1),
            "way": None if near is None else near[1],
            "punished": bool(len(hits)), "pct": round(float(op.pct[b])),
        })
    return out


def execution(me, op):
    n, st = len(me.state), me.state
    out = {"lcancel": [], "wavedash": [], "late_dodge": 0, "jumps": [], "idle": [], "shine": []}
    started = np.flatnonzero(np.diff(st) != 0) + 1

    for i in onsets(me.lcancel > 0):
        key = AERIAL_LANDINGS.get(int(st[i]))
        if key:
            before = me.hitlag[max(0, i - 7):i]
            out["lcancel"].append([key, int(me.lcancel[i] == 1), int((before > 0).any())])

    squats = onsets(st == SQUAT)
    for a in squats:
        b = a
        while b < n and st[b] == SQUAT:
            b += 1
        if b >= n - 12 or me.hurt[b] or me.held[b]:
            continue
        nxt = st[b:b + 12]
        dodge = np.flatnonzero(nxt == AIRDODGE)
        land = np.flatnonzero(nxt == LAND_SPECIAL)
        if len(land) and (land[0] == 0 or (len(dodge) and st[b + land[0] - 1] == AIRDODGE)):
            d = b + (dodge[0] if len(dodge) else 0)
            g = b + land[0]
            sx, sy = abs(me.sx[d]), me.sy[d]
            out["wavedash"].append([int(d - b), round(float(np.degrees(np.arctan2(-sy, sx))), 1),
                                    round(float(abs(me.x[min(g + 10, n - 1)] - me.x[d - 1])), 1)])
            continue
        if len(dodge):
            if dodge[0] <= 8 and me.sy[b + dodge[0]] < -.2:
                out["late_dodge"] += 1
            continue
        if me.air[b] != 1:
            continue                                      # up smash or grab out of the crouch
        first = a if me.buttons[a] & XY else a - 1        # button jumps only
        if not me.buttons[first] & XY:
            hold = None
        else:
            hold = 0
            while first + hold < n and me.buttons[first + hold] & XY:
                hold += 1
        aerial = next((k for k in range(0, 40) if b + k < n and 65 <= st[b + k] <= 69), None)
        out["jumps"].append([round(float(me.vy[b]), 2), hold, int(b - a), aerial])

    groups = {**{s: "aerial landing" for s in AERIAL_LANDINGS}, LAND_SPECIAL: "wavedash or waveland",
              **{s: "grounded attack" for s in range(44, 65)}, 212: "missed grab", 214: "missed grab",
              **{s: "throw" for s in range(219, 223)},
              **{s: "roll, spot dodge or tech" for s in (*range(199, 202), 233, 234, 235)}}
    for i in started:
        group = groups.get(int(st[i - 1]))
        if group is None or groups.get(int(st[i])) == group or st[i] in (213, 215, 216):
            continue
        if me.hurt[i] or me.held[i] or me.gone[i] or me.air[i] or op.gone[i]:
            continue
        if abs(op.x[i] - me.x[i]) > 70:
            continue
        j = i
        while j < n and st[j] in (WAIT, 39, 40, 41):     # standing or crouching
            j += 1
        if j < n and not (me.hurt[j] or me.held[j]):
            out["idle"].append([group, int(min(j - i, 60))])

    if me.char in (1, 22):                               # Fox and Falco: jumping out of shine
        for i in onsets((st == 360) | (st == 365)):
            t, j = 0, i
            while j < n and 360 <= st[j] <= 369:
                t += me.hitlag[j] <= 0
                j += 1
            if j < n and st[j] in (SQUAT, 27, 28):
                hit = (me.hitlag[i:j] > 0).any()          # the first frame then counts as hitlag
                out["shine"].append([int(max(0, t - (2 if hit else 3))), int(st[i] == 360)])
    return out


ROLLS = {200: "tech", 201: "tech", 199: "tech", 183: "tech", 191: "tech",
         188: "getup", 189: "getup", 196: "getup", 197: "getup", 186: "getup", 194: "getup",
         233: "roll", 234: "roll", 235: "roll"}
MOVING = {200, 201, 188, 189, 196, 197, 233, 234}


def stimuli(me, op):
    """Moments when the opponent picks a direction, with my stick around each of them."""
    out, n, st = [], len(me.state), op.state
    for i in np.flatnonzero(np.diff(st) != 0) + 1:
        kind = ROLLS.get(int(st[i]))
        if kind is None or i < 12 or i + LAGS[-1] >= n:
            continue
        if me.hurt[i - 5:i + 30].any() or me.held[i - 5:i + 30].any() or me.gone[i] or me.ledge[i]:
            continue
        if abs(op.x[i] - me.x[i]) > 80 or abs(op.y[i] - me.y[i]) > 45:
            continue
        way = 0
        if st[i] in MOVING:
            moved = op.x[i + 18] - op.x[i]
            if abs(moved) < 5:
                continue                                  # against a wall or an edge
            way = int(np.sign(moved))
        out.append([kind, way, round(float(op.x[i] - me.x[i]), 1), round(float(op.x[i]), 1),
                    round(float(op.x[i] - op.x[i - 5]), 1), round(float(me.x[i] - me.x[i - 5]), 1),
                    [int(round(100 * v)) for v in me.sx[i + LAGS]]])
    return out


def next_action(me, op, i, horizon=60):
    """(what I do next, frames until I start it) from frame i on."""
    n, st = len(me.state), me.state
    passive = None                       # crouching and walking count only if nothing follows soon
    for j in range(i, min(i + horizon, n - 12)):
        if passive and j - passive[1] > 12:
            return passive[0], passive[1] - i
        s = int(st[j])
        if me.hurt[j] or me.held[j]:
            return "got hit", j - i
        if me.gone[j]:
            return None, 0
        key = me.keys.get(s)
        if key:
            if key in GRABS:
                return "grab", j - i
            return "shine" if key == "downb" and me.char in (1, 22) else (
                "aerial" if 65 <= s <= 69 else "special" if key.endswith("b") and key != "jab"
                else "grounded attack"), j - i
        if s == SQUAT:
            b = j
            while b < n and st[b] == SQUAT:
                b += 1
            after = st[b:b + 12]
            if me.keys.get(int(st[min(b, n - 1)])) in ("usmash", "grab"):
                return ("grab" if st[b] == 212 else "grounded attack"), j - i
            if (after == AIRDODGE).any() or (after == LAND_SPECIAL).any():
                return "wavedash", j - i
            if ((after >= 65) & (after <= 69)).any():
                return "jump, quick aerial", j - i
            return "jump", j - i
        if s == DASH:
            toward = (op.x[j] - me.x[j]) * me.face[j] > 0
            return "dash in" if toward else "dash away", j - i
        if 178 <= s <= 182:
            return "shield", j - i
        if s in (233, 234):
            return "roll", j - i
        if s == 235:
            return "spot dodge", j - i
        if s in (27, 28) or 341 <= s <= 345 and me.char == 15:
            return "double jump", j - i
        if s in (39, 40, 15, 16, 17):
            passive = passive or ("crouch" if s >= 39 else "walk", j)
        if s == AIRDODGE:
            return "air dodge", j - i
        if s == 244:
            return "drop through platform", j - i
        if s == 252:
            return "grab ledge", j - i
        if s in (29, 30, 31, 32, 33, 34) and j - i > 12:
            return "fall", j - i
    return "wait", horizon


LEDGE = {254: "get up", 255: "get up", 256: "ledge attack", 257: "ledge attack", 258: "ledge roll",
         259: "ledge roll", 260: "ledge jump", 261: "ledge jump", 262: "ledge jump",
         263: "ledge jump"}
FLOOR = {199: "tech in place", 200: "tech roll", 201: "tech roll", 183: "missed tech",
         191: "missed tech"}
THROWS = {219: "forward throw", 220: "back throw", 221: "up throw", 222: "down throw"}


def decisions(me, op, moves):
    out, n, st = [], len(me.state), me.state

    def add(where, i, choice, delay):
        if choice is None:
            return
        j = min(i + 90, n - 1)
        dealt = np.clip(np.diff(op.pct[i:j + 1]), 0, None).sum()
        taken = np.clip(np.diff(me.pct[i:j + 1]), 0, None).sum()
        out.append([where, choice, int(delay), round(float(dealt - taken), 1)])

    def follow(where, i):
        if i < n - 80 and not (op.gone[i] or me.gone[i] or me.hurt[i] or me.held[i]):
            add(where, i, *next_action(me, op, i))

    for a in moves:
        if a["neutral"] and a["move"] in AERIAL_LANDINGS.values() and st[a["end"] - 1] in AERIAL_LANDINGS:
            if a["outcome"] in ("hit", "shield") or a["outcome"] == "whiff" and a["gap"] <= AIMED:
                label = {"hit": "Landed an aerial that hit", "shield": "Landed an aerial on shield",
                         "whiff": "Landed an aerial that missed"}[a["outcome"]]
                follow(label, a["end"])
    ends = lambda mask: np.flatnonzero(mask[:-1] & ~mask[1:]) + 1
    for i in ends(st == 181):
        if st[i] == 181 or i >= n - 80:
            continue
        j = i                                            # what comes after the shield itself
        while j < n - 80 and 178 <= st[j] <= 180:
            j += 1
        if st[j] == 181:
            continue
        if not (me.hurt[j] or me.gone[j] or me.held[j]):
            choice, wait = next_action(me, op, j)
            add("Shield was hit", i, choice, wait + j - i)
    for i in onsets((st == 253) | (st == 252)):
        for j in range(i, min(i + 240, n - 1)):
            if st[j] not in (252, 253):
                if not me.gone[j]:
                    choice = "got hit" if me.hurt[j] else LEDGE.get(int(st[j]))
                    if choice is None and j < n - 80:
                        choice = "drop, then " + str(next_action(me, op, j)[0])
                    add("Holding the ledge", j, choice, j - i)
                break
    for i in np.flatnonzero(np.diff(st) != 0) + 1:
        s = int(st[i])
        if s in FLOOR:
            add("Knocked to the floor", i, FLOOR[s], 0)
        elif s in THROWS:
            add("Holding a grab", i, THROWS[s], 0)
        elif st[i - 1] == LAND_SPECIAL and abs(op.x[i] - me.x[i]) < 60:
            follow("Finished a wavedash or waveland", i)
    for i in onsets((op.state >= 178) & (op.state <= 180)):
        if abs(op.x[i] - me.x[i]) < 35 and abs(op.y[i] - me.y[i]) < 15 and not me.air[i] \
                and me.keys.get(int(st[i])) is None and not 178 <= st[i] <= 182:
            follow("Opponent shields nearby", i + 1)
    return out


# -- habits by spacing ---------------------------------------------------------

FREE = [*range(14, 22), 39, 40, 41]                      # standing, walking, dashing, crouching
DECISIONS = ("attack", "aerial", "grab", "dash in", "dash away", "wavedash", "jump", "shield", "dodge",
             "projectile")
COMMITS = ("attack", "aerial", "grab")
OPTIONS = ("attack", "grab", "dash in", "dash away", "jump", "shield", "dodge", "projectile")
MEASURES = ("stick towards them", "attacking", "shielding", "backing off")
BAND = 5                                                  # width of a distance step, in units
STEPS = 18                                                # up to 90 units
SPAN = np.arange(0, 33)                                   # frames around an option that are kept
EARLY, LATE = SPAN <= 8, SPAN >= 16                       # before and after a reaction is possible


def starts(p, other):
    """(frame, kind) of each new thing a player does."""
    st, out, n = p.state, [], len(p.state)
    change = np.flatnonzero((np.diff(st) != 0) | ((st[1:] == DASH) & (np.diff(p.face) != 0))) + 1
    for i in change:
        s, was, key = int(st[i]), int(st[i - 1]), p.keys.get(int(st[i]))
        if p.hurt[i] or p.held[i] or p.gone[i]:
            continue
        if key and p.keys.get(was) != key:
            if was == SQUAT:
                continue                                  # counted when the crouch began
            kind = ("grab" if key in GRABS else "aerial" if 65 <= s <= 69 else
                    "projectile" if key == "neutralb" else "attack")
        elif s == DASH:
            kind = "dash in" if (other.x[i] - p.x[i]) * p.face[i] > 0 else "dash away"
        elif s == SQUAT:
            b = i
            while b < n and st[b] == SQUAT:
                b += 1
            after, first = st[b:b + 15], p.keys.get(int(st[min(b, n - 1)]))
            kind = ("grab" if first in GRABS else "attack" if first == "usmash" else
                    "wavedash" if np.isin(after[:10], (AIRDODGE, LAND_SPECIAL)).any() else
                    "aerial" if ((after >= 65) & (after <= 69)).any() else "jump")
        elif s in (178, 179) and not 178 <= was <= 182:
            kind = "shield"
        elif s in (233, 234, 235):
            kind = "dodge"
        else:
            continue
        out.append((int(i), kind))
    return out


def habits(me, op, edge):
    """What I start at each distance while free to choose, and how I change after their options."""
    n, d = len(me.state), np.hypot(op.x - me.x, op.y - me.y)
    step = np.minimum(d // BAND, STEPS).astype(int)       # the last step is dropped later
    free = np.isin(me.state, FREE) & (me.air == 0)
    for i in np.flatnonzero(free):
        free[i] = in_neutral(me, op, i, edge)
    mine = [[int(step[i - 1]), DECISIONS.index(k)] for i, k in starts(me, op) if free[i - 1]]

    fine = ~(me.hurt | me.held | me.gone)                 # being hit is not a choice
    side = np.sign(op.x - me.x)
    attack = np.array([me.keys.get(int(s)) is not None for s in me.state])
    away = ((me.state == DASH) | (me.state == 21)) & (side * me.face < 0)
    values = np.stack([me.sx * side, attack, (me.state >= 178) & (me.state <= 182), away], 1) * fine[:, None]

    def window(i):
        """For the early and late windows: frames that count, then the total of each measure."""
        rows, ok = values[i + SPAN], fine[i + SPAN]
        return [[int(ok[w].sum()), *np.round(rows[w].sum(0), 1).tolist()] for w in (EARLY, LATE)]

    last = n - SPAN[-1] - 1
    theirs = [[OPTIONS.index("attack" if k == "aerial" else "jump" if k == "wavedash" else k), int(step[i]),
               window(i)] for i, k in starts(op, me) if i < last and free[i] and step[i] < STEPS]
    usual = np.zeros((STEPS, 3, 5))                       # the same windows from ordinary moments
    for i in range(20, last, 5):
        if free[i] and step[i] < STEPS:
            w = window(i)
            usual[step[i], 0, 0] += 1
            usual[step[i], 1] += w[0]
            usual[step[i], 2] += w[1]
    return {"time": np.bincount(step[free], minlength=STEPS + 1)[:STEPS].tolist(),
            "mine": [m for m in mine if m[0] < STEPS], "theirs": theirs,
            "usual": np.round(usual, 1).tolist()}


# -- when a decision is made -----------------------------------------------------

PICKS = ("attack", "aerial", "grab", "jump", "shield", "dodge", "projectile")     # moving is not a pick
DOING = ("busy", "shielding", "jumping in", "in the air", "coming in", "backing off", "holding still")
GAP = ("closing", "steady", "opening")
RECENT = 5                                                # frames over which speeds are measured


def speed(values):
    """Change per frame over the last few frames."""
    out = np.zeros(len(values))
    out[RECENT:] = (values[RECENT:] - values[:-RECENT]) / RECENT
    return out


def doing(op, me):
    """What the opponent is doing on each frame, as an index into DOING."""
    s, side = op.state, np.sign(me.x - op.x)
    toward = speed(op.x) * side
    busy = np.array([op.keys.get(int(x)) is not None for x in s]) | np.isin(s, [42, 43, *AERIAL_LANDINGS])
    out = np.full(len(s), 6)
    out[toward > .6], out[toward < -.6] = 4, 5
    out[op.air > 0] = 3
    out[(op.air > 0) & (toward > .5)] = 2
    out[(s >= 178) & (s <= 182)] = 1
    out[busy] = 0
    return out


def picking(me, op, edge):
    """Frames I was free and still undecided, and the ones on which I picked something.

    Rows of [distance step, what they were doing, gap, frames, picks], and [distance step, pick].
    """
    d = np.hypot(op.x - me.x, op.y - me.y)
    step, gap = (d // BAND).astype(int), np.digitize(speed(d), [-1, 1])
    free = np.isin(me.state, FREE) & (me.air == 0) & (step < STEPS)
    for i in np.flatnonzero(free):
        free[i] = in_neutral(me, op, i, edge)
    what, kinds, picked = doing(op, me), [], np.zeros(len(d), bool)
    for i, k in starts(me, op):
        if k in PICKS and free[i - 1]:
            picked[i - 1] = True
            kinds.append([int(step[i - 1]), PICKS.index(k)])
    cell = np.ravel_multi_index((step[free], what[free], gap[free]), (STEPS, len(DOING), len(GAP)))
    frames = np.bincount(cell, minlength=STEPS * len(DOING) * len(GAP))
    hits = np.bincount(cell, picked[free], len(frames)).astype(int)
    rows = [[*map(int, np.unravel_index(c, (STEPS, len(DOING), len(GAP)))), int(frames[c]), int(hits[c])]
            for c in np.flatnonzero(frames)]
    return {"cells": rows, "kinds": kinds}


# -- play style: how each attack was brought ----------------------------------------
# The overlay's styles.py does the same live; test_styles.py keeps the two in step.

STYLES = ("wall", "in", "close", "bait", "punish")
BEFORE, AFTER = 5, 10          # frames around the start of an attack over which my movement is measured
INTO, BACK_OFF, NEARBY = 10.0, 8.0, 20.0     # units: moving in, backing off before a bait, already close
RETREAT, LOOK_BACK, LATER = 4.0, 20, 8       # units; frames of backing off, up to this long after they start
NEAR_ME, LONGEST, SPARE = 50.0, 60, 10       # their miss: units away, frames since it began, and after it ended
NO_STYLE = (*GRABS, "downb", "neutralb")     # shines and projectiles are not brought to anyone


def style_of(travel, distance, missed, backed):
    """travel: units I moved towards them. missed: their attack had just missed. backed: units I backed off before it."""
    if missed:
        return "bait" if backed > BACK_OFF else "punish"
    if travel > INTO:
        return "in"
    return "wall" if distance > NEARBY or travel < -RETREAT else "close"


def styles(me, op, moves):
    """[style, whether it hit, whether it was punished] for each attack I started in neutral."""
    n, out, theirs = len(me.state), [], []
    touch = (me.hitlag > 0) & (op.hitlag > 0)
    for _, s, e in instances(op):
        live = next((i for i in range(s, e) if op.boxes.get(int(op.state[i]), {}).get(int(round(op.age[i])))), None)
        if live is not None:
            while e < n - 1 and op.state[e] in AERIAL_LANDINGS:
                e += 1
            theirs.append((s, live, e))
    for a in moves:
        s = a["f"]
        if not a["neutral"] or a["move"] in NO_STYLE or s < BEFORE or s + AFTER >= n:
            continue
        side = np.sign(op.x[s] - me.x[s]) or 1
        travel = side * (me.x[s + AFTER] - me.x[s - BEFORE])
        last = next((t for t in reversed(theirs) if t[0] < s), None)
        missed, backed = False, 0.0
        if last and last[1] < s <= last[2] + SPARE and s - last[0] <= LONGEST and not touch[last[0]:s].any():
            f = last[0]
            missed = np.hypot(op.x[f] - me.x[f], op.y[f] - me.y[f]) <= NEAR_ME
            side = np.sign(op.x[f] - me.x[f]) or 1
            backed = max(-side * (me.x[f + k] - me.x[max(f + k - LOOK_BACK, 0)]) for k in (0, min(LATER, s - f)))
        hit = a["outcome"] == "hit"
        kind = style_of(travel, np.hypot(op.x[s] - me.x[s], op.y[s] - me.y[s]), missed, backed)
        out.append([STYLES.index(kind), int(hit), int(a["punished"] and not hit)])
    return out


def extract(path, code):
    me, op, info = load(path, code)
    if me is None:
        return {"skip": info}
    moves = attacks(me, op, EDGE.get(info["stage"], 80))
    return {"char": me.char, "opp": op.char, "opp_code": info["opp_code"],
            "minutes": len(me.state) / 3600, "attacks": moves, "exec": execution(me, op),
            "stimuli": stimuli(me, op), "decisions": decisions(me, op, moves),
            "habits": habits(me, op, EDGE.get(info["stage"], 80)),
            "styles": styles(me, op, moves),
            "picking": picking(me, op, EDGE.get(info["stage"], 80))}
