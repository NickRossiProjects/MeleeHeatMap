"""Your habits by spacing: what you choose at each distance, and what makes you change."""
from collections import Counter

import numpy as np

from events import BAND, COMMITS, DECISIONS, MEASURES, OPTIONS, STEPS

MIN_DECISIONS, MIN_EVENTS, DRAWS = 300, 60, 600
# Rings of their own for a matchup: how many games that takes, and how many decisions per distance step the usual
# habits count for. With this much of the usual mixed in, unseen games were described best.
MIN_VERSUS, BLEND = 10, 50
MID = (np.arange(STEPS) + .5) * BAND
# Distance groups for responses: finer ones would leave too few examples of each option.
GROUPS = ((0, 20), (20, 35), (35, 55), (55, 90))
# How a change reads: (measure, went up, went down)
WORDS = {"stick towards them": ("lean in", "lean away"), "attacking": ("attack more", "attack less"),
         "shielding": ("shield more", "shield less"), "backing off": ("back off more", "back off less")}
SMALLEST = {"stick towards them": .08, "attacking": .05, "shielding": .04, "backing off": .04}


def _weights(n, seed=5):
    rng = np.random.default_rng(seed)
    return np.vstack([np.ones(n), rng.multinomial(n, np.full(n, 1 / n), DRAWS)])


def _smooth(a):
    p = np.pad(a, [(0, 0)] * (a.ndim - 1) + [(1, 1)], mode="edge")
    return p[..., :-2] * .25 + p[..., 1:-1] * .5 + p[..., 2:] * .25


def crossing(share, level):
    """The distance where a falling share passes below a level for good."""
    above = np.flatnonzero(share >= level)
    if not above.size or above[-1] == len(share) - 1:
        return None
    k = above[-1]
    return float(MID[k] + BAND * (share[k] - level) / (share[k] - share[k + 1]))


def decisions(games, usual=None):
    """Shares of each decision by distance, and the two lines the overlay draws.

    usual: the result for all games, to lean on where `games`, one matchup, has little to say.
    """
    counts = np.zeros((len(games), len(DECISIONS), STEPS))
    for g, game in enumerate(games):
        for step, kind in game["habits"]["mine"]:
            counts[g, kind, step] += 1
    total = counts.sum(0)
    if total.sum() < MIN_DECISIONS:
        return None
    W = _weights(len(games))
    drawn = _smooth(np.tensordot(W, counts, 1))
    if usual is not None:
        lean = _smooth(usual["counts"])
        drawn = drawn + BLEND * lean / np.maximum(lean.sum(0), 1e-9)
    every = np.maximum(drawn.sum(1), 1e-9)
    going = drawn[:, [DECISIONS.index(c) for c in COMMITS]].sum(1) / every
    enough = _smooth(total.sum(0)) >= 25                  # far distances are seldom seen
    last = len(enough) if enough.all() else int(np.argmin(enough))
    if usual is not None:
        last = usual["last"]
    lines = {}
    for name, level in (("commit", 1 / 2), ("mixed", 1 / 3)):
        found = [crossing(s[:last], level) for s in going]
        good = [f for f in found[1:] if f is not None]
        if found[0] is not None and len(good) > .9 * DRAWS:
            lines[name] = [found[0], *np.percentile(good, [2.5, 97.5]).tolist()]
    seconds = np.array([g["habits"]["time"] for g in games]).sum(0) / 60
    return {"counts": total, "seconds": seconds, "last": last, "lines": lines,
            "going": going[0], "low": np.percentile(going[1:], 2.5, 0), "high": np.percentile(going[1:], 97.5, 0)}


def versus(games, usual):
    """{opponent's character: (games, decisions as above)} for the matchups with enough games for their own lines."""
    out = {}
    for opp, n in Counter(g.get("opp") for g in games).most_common():
        if opp is None or n < MIN_VERSUS:
            continue
        d = decisions([g for g in games if g["opp"] == opp], usual)
        if d and "commit" in d["lines"]:
            out[opp] = n, d
    return out


def responses(games):
    """[(option, low, high, events, [(measure, before, after, change, sure)])], matched on distance.

    For each option they start, compare me with ordinary moments at the same distance, early (before
    I could have reacted) and late. Only a difference that appears late counts as a response.
    """
    G = len(games)
    ev_n = np.zeros((G, len(OPTIONS), STEPS))
    ev = np.zeros((G, len(OPTIONS), STEPS, 2, 5))
    for g, game in enumerate(games):
        for option, step, w in game["habits"]["theirs"]:
            ev_n[g, option, step] += 1
            ev[g, option, step] += w
    usual = np.array([g["habits"]["usual"] for g in games])
    W = _weights(G)
    un = np.tensordot(W, usual[:, :, 1:, :], 1)           # draws x step x window x 5
    wide = np.zeros_like(un)                              # neighbours, so thin steps are steady
    for k in range(STEPS):
        wide[:, k] = un[:, max(0, k - 1):k + 2].sum(1)
    base = wide[..., 1:] / np.maximum(wide[..., :1], 1e-9)
    out = []
    for o, option in enumerate(OPTIONS):
        for lo, hi in ((0, 90), *GROUPS):
            s = slice(lo // BAND, hi // BAND)
            seen = int(ev_n[:, o, s].sum())
            if seen < MIN_EVENTS:
                continue
            e = np.tensordot(W, ev[:, o, s], 1)
            frames = np.maximum(e[..., 0].sum(1), 1e-9)                   # draws x window
            want = (base[:, s] * e[..., :1]).sum(1) / frames[..., None]
            shift = e[..., 1:].sum(1) / frames[..., None] - want          # draws x window x measure
            change = shift[:, 1] - shift[:, 0]
            z = np.abs(change[0]) / np.maximum(change[1:].std(0), 1e-9)
            late = shift[:, 1]
            stays = np.abs(late[0]) / np.maximum(late[1:].std(0), 1e-9)
            out.append((option, lo, hi, seen, [
                (m, float(shift[0, 0, k]), float(shift[0, 1, k]), float(change[0, k]),
                 # Drifting back to normal is not a response, so the late difference must be real too.
                 bool(z[k] > 3 and stays[k] > 2.5 and late[0, k] * change[0, k] > 0
                      and min(abs(change[0, k]), abs(late[0, k])) >= SMALLEST[m]))
                for k, m in enumerate(MEASURES)]))
    return out


def words(row):
    """The clear changes in one response, as text, largest first."""
    sure = sorted((m for m in row[4] if m[4]), key=lambda m: -abs(m[3]))
    return [WORDS[m][0 if change > 0 else 1] for m, _, _, change, _ in sure]


def for_overlay(games):
    """The compact form the live overlay reads, or None."""
    d = decisions(games)
    if d is None or "commit" not in d["lines"]:
        return None
    return {**rings(d), "versus": {str(opp): {**rings(v, d), "games": n} for opp, (n, v) in versus(games, d).items()},
            "responses": [[o, lo, hi, n, words(r)] for r in responses(games) for o, lo, hi, n, _ in [r]]}


def rings(d, usual=None):
    """The two lines, and the commonest decisions at each distance."""
    bands = []
    for k in range(d["last"]):
        near = slice(max(0, k - 1), k + 2)
        c = d["counts"][:, near].sum(1)
        if usual is not None:
            lean = usual["counts"][:, near].sum(1)
            c = c + BLEND * lean / max(lean.sum(), 1e-9)
        top = np.argsort(-c)[:3]
        bands.append([[DECISIONS[t], round(float(c[t] / c.sum()), 2)] for t in top if c[t] >= 5])
    return {"step": BAND, "bands": bands, "commit": round(d["lines"]["commit"][0], 1),
            "mixed": round(d["lines"]["mixed"][0], 1) if "mixed" in d["lines"] else None}
