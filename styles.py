"""Play style: how each attack is brought, live. Walling, running in, up close, or punishing a miss.

It reads movement, not intent. The same rules as `styles` in events.py.
"""
import collections

import numpy as np

import moves
import reach

STYLES = ("wall", "in", "close", "bait", "punish")
NAMES = {"wall": "Walling", "in": "Running In", "close": "Up Close", "bait": "Bait and Punish", "punish": "Whiff Punish"}
COLOURS = {"wall": (57, 135, 229), "in": (217, 89, 38), "close": (25, 158, 112), "bait": (201, 133, 0),
           "punish": (213, 81, 129)}                   # told apart by colour-blind players too, in this order
BEFORE, AFTER = 5, 10
INTO, BACK_OFF, NEARBY = 10.0, 8.0, 20.0
RETREAT, LOOK_BACK, LATER = 4.0, 20, 8
NEAR_ME, LONGEST, SPARE = 50.0, 60, 10
NO_STYLE = ("grab", "dashgrab", "downb", "neutralb")
SKIP = 20                      # a jump in the frame count this large is a replay being moved
FRESH = 3                      # an attack first seen later than the frame after this was not seen starting
SHOW = 1.2                     # seconds a label stays
NEW_GAME = 300                 # the frame count falling below this means another game has begun


def stuck(action):
    """Dead, hit, held, on the floor or on the ledge: not free to choose."""
    return (action <= 13 or action == 38 or 75 <= action <= 91 or 183 <= action <= 204
            or 223 <= action <= 232 or 239 <= action <= 243 or 252 <= action <= 263)


def attack_of(p):
    """The attack someone is in. Projectiles, landing from an aerial and get-up attacks do not count."""
    if 70 <= p.action.value <= 74 or 183 <= p.action.value <= 204:
        return None
    key = moves.move_key(p.character, [p.action.value])
    return None if key == "neutralb" else key


def style_of(travel, distance, missed, backed):
    if missed:
        return "bait" if backed > BACK_OFF else "punish"
    if travel > INTO:
        return "in"
    return "wall" if distance > NEARBY or travel < -RETREAT else "close"


def first_active(p):
    """The first frame of this state with a hitbox, or None."""
    data = reach.move_arrays(p.character, p.action.value)
    live = np.flatnonzero(data[6].any(1)) if data else ()
    return int(data[0][live[0]]) if len(live) else None


class Track:
    """Where someone has been, and their last attack."""

    def __init__(self):
        self.path = collections.deque(maxlen=90)
        self.key, self.frame, self.action = None, 0, None         # what they were doing at the last reading
        self.own = None                       # the frame their last attack began on
        self.attack = None                    # [first frame, when its hitbox came out, last frame seen in it, touched]

    def at(self, frame):
        frames, xs, ys = zip(*self.path)
        return float(np.interp(frame, frames, xs)), float(np.interp(frame, frames, ys))

    def began(self, now, p):
        """Whether they have just begun an attack."""
        key, frame, first = attack_of(p), max(int(p.action_frame), 1), self.action is None
        new = key and not first and frame <= FRESH + 1 and (key != self.key or frame < self.frame and p.hitlag_left <= 0)
        if new:
            self.own = now - (frame - 1)
        self.key, self.frame, self.action = key, frame, p.action.value
        return bool(new)

    def update(self, now, p, touching):
        self.path.append((now, p.position.x, p.position.y))
        began, old = self.began(now, p), self.attack
        if began:
            self.attack = old = [self.own, None, now, False]
        if old and (attack_of(p) or 70 <= p.action.value <= 74):
            old[2] = now
            first = first_active(p)
            if old[1] is None and first is not None and p.action_frame >= first:
                old[1] = now - (int(p.action_frame) - first)
        if old and touching:
            old[3] = True
        return began


class Styles:
    def __init__(self):
        self.reset()

    def reset(self):
        self.now, self.last = None, None                # last: (seconds, style)
        self.counts = collections.Counter()
        self.forget()

    def forget(self):
        self.mine, self.theirs, self.waiting = Track(), {}, None

    def update(self, seconds, now, me, others):
        """now: the game's own frame count. others: {key: player}. The style of an attack once it is clear, or None."""
        if self.now is not None and not 0 <= now - self.now <= SKIP:
            self.forget()                                          # moved within a replay, or a new game
            if now < NEW_GAME:
                self.counts.clear()
        elif now == self.now:
            return None
        self.now = now
        before = {k: t.attack and list(t.attack) for k, t in self.theirs.items()}
        for key, p in others.items():
            self.theirs.setdefault(key, Track()).update(now, p, me.hitlag_left > 0 and p.hitlag_left > 0)
        self.theirs = {k: t for k, t in self.theirs.items() if k in others}
        was = self.mine.action
        if self.mine.update(now, me, False) and others and not stuck(was):
            self.begin(me, others, before)
        if self.waiting and now >= self.waiting[0] + AFTER:
            start, side, distance, missed, backed = self.waiting
            self.waiting = None
            travel = side * (self.mine.at(start + AFTER)[0] - self.mine.at(start - BEFORE)[0])
            kind = style_of(travel, distance, missed, backed)
            self.counts[kind] += 1
            self.last = seconds, kind
            return kind
        return None

    def begin(self, me, others, before):
        """I have just started an attack: remember what it was up against."""
        start = self.mine.own
        key = min(others, key=lambda k: abs(others[k].position.x - me.position.x))
        them = self.theirs[key]
        if (moves.move_key(me.character, [me.action.value]) in NO_STYLE or stuck(others[key].action.value)
                or first_active(me) is None                       # such as Fox's side special: mostly movement
                or any(p.position.y < -5 or p.off_stage for p in (me, others[key])) or self.mine.path[0][0] > start - BEFORE):
            return
        (x, y), (fx, fy) = self.mine.at(start), them.at(start)
        missed, backed, hit = False, 0.0, them.attack
        if hit and hit[0] >= start:
            hit = before.get(key)                                 # theirs began with mine: look at the one before
        if hit and hit[1] is not None and hit[1] < start <= hit[2] + 1 + SPARE and start - hit[0] <= LONGEST and not hit[3]:
            f = hit[0]
            (mx, my), (tx, ty) = self.mine.at(f), them.at(f)
            missed, side = np.hypot(tx - mx, ty - my) <= NEAR_ME, np.sign(tx - mx) or 1
            backed = max(-side * (self.mine.at(f + k)[0] - self.mine.at(f + k - LOOK_BACK)[0]) for k in (0, min(LATER, start - f)))
        self.waiting = start, np.sign(fx - x) or 1, np.hypot(fx - x, fy - y), missed, backed

    def shown(self, seconds):
        """The style to show over my head, or None."""
        return self.last[1] if self.last and seconds - self.last[0] <= SHOW else None

    def mix(self):
        """({style: share of this game}, attacks counted)."""
        n = sum(self.counts.values())
        return {k: self.counts[k] / n if n else 0.0 for k in STYLES}, n
