"""Where your attacks work, and how you bring them.

For every attack you start in neutral: did it hit, or did it miss or get shielded and leave you hit or
grabbed? The difference between the two, by the distance at which the move starts, shows where attacking pays off.
"""
from collections import defaultdict

import numpy as np

from events import BAND, STEPS, STYLES

MIN_VERSUS = 10                # games a matchup needs for its own
MIN_ATTACKS, MIN_NEAR, DRAWS = 300, 25, 300


def counts(games):
    """games x distance x [attacks, hits, punished]."""
    out = np.zeros((len(games), STEPS, 3))
    for g, game in enumerate(games):
        for a in game["attacks"]:
            k = int(np.hypot(a["dx"], a["dy"]) // BAND)
            if a["neutral"] and k < STEPS:
                hit = a["outcome"] == "hit"
                out[g, k] += 1, hit, a["punished"] and not hit
    return out


def by_distance(games):
    """How attacks from each distance go, each judged by itself: [[level, hit, punished, attacks]].

    level: 1 to 3 where they clearly hit more than they are punished, -1 to -3 where it is clearly the other way
    round, by how much; 0 about even; None too few to tell. Only the steps next to it count too, for half, so a good
    distance far out is not hidden by a bad one before it.
    """
    each = counts(games)
    beside = np.eye(STEPS) + (np.eye(STEPS, k=1) + np.eye(STEPS, k=-1)) / 2
    near = np.einsum("jk,gkc->gjc", beside, each)
    total, rng = near.sum(0), np.random.default_rng(7)
    net = lambda n: (n[:, 1] - n[:, 2]) / np.maximum(n[:, 0], 1e-9)
    draws = np.array([net(near[rng.integers(0, len(games), len(games))].sum(0)) for _ in range(DRAWS)])
    out = []
    for k, (n, hit, lost) in enumerate(total):
        level, by = None, net(total)[k]
        if n >= MIN_NEAR:
            sure = (np.sign(draws[:, k]) == np.sign(by)).mean() >= .975          # a 95% range, from both ends
            level = int(np.sign(by)) * (1 if abs(by) < .1 else 2 if abs(by) < .2 else 3) if sure else 0
        out.append([level, *(round(float(v / max(n, 1e-9)), 2) for v in (hit, lost)), int(each[:, k, 0].sum())])
    return out


def for_overlay(games):
    """by_distance() for all games, and for each matchup with enough of them, or None with too few attacks."""
    if counts(games)[..., 0].sum() < MIN_ATTACKS:
        return None
    against = defaultdict(list)
    for game in games:
        against[game["opp"]].append(game)
    return {"step": BAND, "games": len(games), "bands": by_distance(games),
            "versus": {str(opp): {"games": len(g), "bands": by_distance(g)}
                       for opp, g in against.items() if opp is not None and len(g) >= MIN_VERSUS}}


def play_style(games):
    """{style: [share, low, high, times, share that hit, share punished]}, or None with too few attacks."""
    each = np.zeros((len(games), len(STYLES), 3))
    for g, game in enumerate(games):
        for k, hit, lost in game["styles"]:
            each[g, k] += 1, hit, lost
    total = each.sum(0)
    if total[:, 0].sum() < MIN_ATTACKS:
        return None
    rng = np.random.default_rng(6)
    draws = [each[rng.integers(0, len(games), len(games)), :, 0].sum(0) for _ in range(DRAWS)]
    low, high = np.percentile([d / max(d.sum(), 1) for d in draws], [2.5, 97.5], 0)
    return {k: [float(v) for v in (n / total[:, 0].sum(), low[i], high[i], n, hit / max(n, 1), lost / max(n, 1))]
            for i, (k, (n, hit, lost)) in enumerate(zip(STYLES, total))}
