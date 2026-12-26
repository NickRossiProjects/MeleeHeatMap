"""A bubble around you, sized by how you actually play. The numbers come from the SLP Analyzer.

habits (default): rings at the distances where your own decisions change.
    red      closer than your commit line: more than half of what you start is an attack or grab
    amber    mixed: between a half and a third
    outside  you mostly move
Against a character you have enough games with, the rings are those of that matchup.
    With it, in words: what you usually do at this distance, and how you usually respond when the
opponent starts something.

style: no rings. How each attack was brought: walling, running in, up close, or punishing a miss, and the
mix this game next to the usual one.

payoff: how your own attacks from each distance have gone.
    green    they clearly hit more often than you were punished
    amber    about even
    red      clearly the other way round
    nothing  too few attacks from there to tell

time: how close the nearest opponent can be before you cannot react, from typical reaction times and
what they can do from their current state.
    red      they can land something before even a quick reaction
    amber    a quick reaction would be in time, a typical one would not
    outside  you have time to react
"""
import json
import os
import sys
from pathlib import Path

import cv2
import numpy as np

import moves
import reach

CELL = 0.6                      # coarse is enough for an outline
CHEST = 8.0                     # height of the point that is tested, above the feet
BODY = 3.5                      # touching the edge of the body is enough to be hit
ANGLES = np.linspace(0, 2 * np.pi, 72, endpoint=False)
RAYS = np.stack([np.cos(ANGLES), np.sin(ANGLES)], 1)
GROW, SHRINK = 0.35, 0.55       # share of the change applied per 1/60 s: calm, but quick to close
GONE = BODY + 4.0               # smaller than this is not drawn
ME = "me"
QUICK, TYPICAL = 15, 20         # reactions in frames, the same for everyone
STATES = {"time": ("too close to react", "might react", "time to react"),
          "habits": ("commit range", "mixed range", "movement range")}
SPACIES = (1, 22)                                   # Fox and Falco: their specials span many states
NOTE = 1.5                      # seconds a response stays on screen
HAPPENS = {"attack": "attacks", "grab": "grabs", "dash in": "dashes in", "dash away": "dashes away",
           "jump": "jumps", "shield": "shields", "dodge": "rolls or dodges", "projectile": "shoots"}
COLOURS = ((255, 60, 60), (255, 190, 40), (110, 220, 130))
HOME = Path(os.path.expanduser("~"))
FILES = (HOME / ".bubble-theory" / "ranges.json",
         HOME / ".melee-lab" / "ranges.json",           # where versions before 33.12 looked
         Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent / "ranges.json")


def read(files=FILES):
    """What the SLP Analyzer saved, or {}."""
    for f in files:
        try:
            data = json.loads(Path(f).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict):
            return data
    return {}


def players(files=FILES):
    """{name: what the SLP Analyzer saved}: "me", then anyone else it was run for, by connect code."""
    found = {ME: read(files)}
    for folder in reversed([Path(f).parent / "players" for f in files]):       # newest run wins
        for f in sorted(folder.glob("*.json")):
            data = read([f])
            if data.get("code"):
                found[str(data["code"])] = data
    return found


def habits_in(data):
    """{character id: habits} for the characters there are enough games with."""
    found = data.get("habits")
    return {int(c): h for c, h in found.items()} if isinstance(found, dict) else {}


def styles_in(data, char):
    """{style: usual share} for this character, or {}."""
    found = data.get("styles")
    found = found.get(str(char)) if isinstance(found, dict) else None
    return found if isinstance(found, dict) else {}


def label(kind, state, outer_known=True):
    """What the ring the opponent is in means. Without an outer ring, only the inner one is known."""
    if kind == "habits" and state == 2 and not outer_known:
        return "outside commit range"
    return STATES[kind][state]


def harmless(char):
    """Moves there is no need to react to: Fox's laser does not stun."""
    return frozenset(["neutralb"]) if char.name == "FOX" else frozenset()


def habits_for(saved, char):
    """(habits, borrowed from): this character's, or those of the one you have most data for."""
    if char in saved or not saved:
        return saved.get(char), None
    most = max(saved, key=lambda c: sum(r[3] for r in saved[c]["responses"] if r[1:3] == [0, 90]))
    return saved[most], most


def against(habits, char):
    """(habits, note): with this matchup's own rings if there are enough games of it, and which ones they are."""
    own, name = habits.get("versus"), char.name
    if not isinstance(own, dict):
        return habits, None                            # saved by an analyzer that did not tell matchups apart
    if str(char.value) not in own:
        return habits, f"Rings: all matchups together (too few games against {name})"
    own = own[str(char.value)]
    return {**habits, **own}, f"Rings: against {name}, from {own['games']} games"


def payoff_in(data, me, them, matchups=True):
    """(how my attacks go from each distance, step, note), or None. them: the opponent's character, or None."""
    found = data.get("payoff")
    found = found.get(str(me.value)) if isinstance(found, dict) else None
    if not isinstance(found, dict):
        return None
    own = found["versus"].get(str(them.value)) if matchups and them else None
    if own:
        return own["bands"], found["step"], f"Results: against {them.name}, from {own['games']} games"
    few = f" (too few games against {them.name})" if matchups and them else ""
    return found["bands"], found["step"], f"Results: all matchups together{few}"


def zones(bands, step):
    """[(level, from, to)]: steps next to each other that go alike as one, without those that cannot be told."""
    out = []
    for k, (level, *_) in enumerate(bands):
        if level is None:
            continue
        if out and out[-1][0] == level and out[-1][2] == k * step:
            out[-1] = level, out[-1][1], (k + 1) * step
        else:
            out.append((level, k * step, (k + 1) * step))
    return out


def ring(distance, me):
    """Where the opponent's chest is when they are this far from me."""
    return around_me(np.full(len(RAYS), float(distance)), me)


def usually(habits, distance):
    """What I tend to start at this distance, as text."""
    bands = habits["bands"]
    k = int(distance // habits["step"])
    if k >= len(bands) or not bands[k]:
        return "too few examples this far away"
    return ", ".join(f"{kind} {share:.0%}" for kind, share in bands[k])


def option(p, was, other):
    """What `p` has just started, given the action they were in, or None. Matches the SLP Analyzer."""
    now = p.action.value
    if now == was:
        return None
    key = moves.move_key(p.character, [now])
    if key and (was is None or moves.move_key(p.character, [was]) != key):
        return ("grab" if key in ("grab", "dashgrab") else "projectile" if key == "neutralb"
                else "attack")
    if now == 20:
        toward = (other.position.x - p.position.x) * (1 if p.facing else -1) > 0
        return "dash in" if toward else "dash away"
    if now in (178, 179) and not (was is not None and 178 <= was <= 182):
        return "shield"
    return "jump" if now == 24 else "dodge" if now in (233, 234, 235) else None


def response(habits, kind, distance, who="you"):
    """How I usually answer an option at this distance, as text."""
    rows = [r for r in habits["responses"] if r[0] == kind and r[1] <= distance < r[2]]
    if not rows:
        return "too few examples"
    clear = [r for r in rows if r[4]]
    if not clear:
        return "no clear response"
    return f"{who} usually " + ", ".join(min(clear, key=lambda r: r[2] - r[1])[4])


def radii(grid, window, cell=CELL):
    """How far a character reaches from the chest along each ray, wrapped tight. 0 if not at all."""
    ys, xs = np.nonzero(grid <= window)
    if not xs.size:
        return np.zeros(len(RAYS))
    pts = np.stack([reach.X_MIN + xs * cell, reach.Y_MIN + ys * cell - CHEST], 1)
    pts = np.concatenate([pts, [(0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)]])     # chest is inside
    hull = cv2.convexHull(pts.astype(np.float32))[:, 0].astype(float)
    side = np.roll(hull, -1, 0) - hull
    normal = np.stack([side[:, 1], -side[:, 0]], 1)
    offset = (normal * hull).sum(1)
    normal, offset = normal * np.sign(offset)[:, None], np.abs(offset)
    along = RAYS @ normal.T
    with np.errstate(divide="ignore", invalid="ignore"):
        r = np.where(along > 1e-9, offset / along, np.inf).min(1)
    return sum(np.roll(r, k) * w for k, w in ((-2, .1), (-1, .2), (0, .4), (1, .2), (2, .1))) + BODY


def blend(old, new, seconds):
    """Ease from one shape to the next, by elapsed time so any refresh rate looks the same."""
    if old is None:
        return new
    share = np.where(new > old, GROW, SHRINK)
    return old + (new - old) * (1 - (1 - share) ** (min(seconds, 0.25) * 60))


def around_me(r, me):
    """Where the opponent's chest would have to be for their reach `r` to touch me, in the world.

    If they can hit a point 30 to their left, they threaten me from 30 to my right: the same shape,
    turned round. Below the stage does not count while I stand on it.
    """
    pts = np.array((me.position.x, me.position.y + CHEST)) - RAYS * r[:, None]
    if me.on_ground and me.position.y < 1:
        pts[:, 1] = np.maximum(pts[:, 1], me.position.y)
    return pts


def spot_on(r, me, toward=None):
    """(x, y, radius) of a ring's label: straight up, or on the side of `toward`, where the size depends on the side."""
    x, y = (0.0, 1.0) if toward is None else (toward[0] - me.position.x, toward[1] - me.position.y - CHEST)
    k = int(np.argmin(RAYS @ (x, y)))                       # the ring is their reach turned round, so the opposite ray
    return (*around_me(r, me)[k], float(r[k]))


def contains(points, spot):
    """Is a spot inside a closed outline?"""
    outline = np.asarray(points, np.float32).reshape(-1, 1, 2)
    return cv2.pointPolygonTest(outline, (float(spot[0]), float(spot[1])), False) >= 0


def nearest(me, others):
    """Key of the closest other character, or None. others: {key: player}."""
    return min(others, default=None, key=lambda k: np.hypot(
        others[k].position.x - me.position.x, others[k].position.y - me.position.y))
