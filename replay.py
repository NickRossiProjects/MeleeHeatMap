"""Read one .slp file into plain arrays, one Side per player."""
import json
import os
import unicodedata

import numpy as np
import peppi_py

DATA = {int(k): v for k, v in json.load(
    open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data.json"))).items()}
NAMES = {"CPTFALCON": "Falcon", "GAMEANDWATCH": "Game & Watch", "DOC": "Dr. Mario", "DK": "DK",
         "YLINK": "Young Link", "GANONDORF": "Ganondorf", "POPO": "Ice Climbers",
         "NANA": "Ice Climbers", "JIGGLYPUFF": "Jigglypuff"}
LOOK = "LOOK:"                 # marks a player picked by appearance rather than connect code
MOVE_NAMES = {
    "jab": "Jab", "ftilt": "F-tilt", "utilt": "Up tilt", "dtilt": "D-tilt", "fsmash": "F-smash",
    "usmash": "Up smash", "dsmash": "D-smash", "nair": "Nair", "fair": "Fair", "bair": "Bair",
    "uair": "Up air", "dair": "Dair", "grab": "Grab", "dashgrab": "Dash grab",
    "neutralb": "Neutral B", "sideb": "Side B", "upb": "Up B", "downb": "Down B",
    "dashattack": "Dash attack", "ledgeattack": "Ledge attack"}


def char_name(c):
    raw = DATA[c]["name"] if c in DATA else str(c)
    return NAMES.get(raw, raw.title())


def move_name(char, key):
    if key == "downb" and char_name(char) in ("Fox", "Falco"):
        return "Shine"
    if key == "downb" and char_name(char) == "Jigglypuff":
        return "Rest"
    return MOVE_NAMES.get(key, key)


def clean_code(code):
    """Codes are stored with a full-width # sign."""
    return unicodedata.normalize("NFKC", code or "").strip().upper()


# Characters by the game's select-screen number, with their costumes in order.
LOOKS = [("Falcon", "default black red white green blue"), ("DK", "default black red blue green"),
         ("Fox", "default red blue green"), ("Game & Watch", "default red blue green"),
         ("Kirby", "default yellow blue red green white"), ("Bowser", "default red blue black"),
         ("Link", "default red blue black white"), ("Luigi", "default white blue red"),
         ("Mario", "default yellow black blue green"), ("Marth", "default red green black white"),
         ("Mewtwo", "default red blue green"), ("Ness", "default yellow blue green"),
         ("Peach", "default yellow white blue green"), ("Pikachu", "default red blue green"),
         ("Ice Climbers", "default green orange red"), ("Jigglypuff", "default red blue green yellow"),
         ("Samus", "default pink black green purple"), ("Yoshi", "default red blue yellow pink cyan"),
         ("Zelda", "default red blue green white"), ("Sheik", "default red blue green white"),
         ("Falco", "default red blue green"), ("Young Link", "default red blue white black"),
         ("Dr. Mario", "default red blue green black"), ("Roy", "default red blue green yellow"),
         ("Pichu", "default red blue green"), ("Ganondorf", "default red blue green purple")]


def look(player):
    """How a player looks, such as "FOX GREEN", with their name tag if they set one."""
    name, colours = LOOKS[player.character] if player.character < len(LOOKS) else ("?", "")
    colours = colours.split()
    colour = colours[player.costume] if player.costume < len(colours) else str(player.costume)
    tag = clean_code(player.name_tag)
    return f"{name} {colour}".upper() + (f" [{tag}]" if tag else "")


class Side:
    def __init__(self, data, keep):
        pre, post = data.pre, data.post

        def get(a, kind=float):
            return np.nan_to_num(np.asarray(a.to_numpy(zero_copy_only=False), float))[keep].astype(kind)
        self.state, self.age = get(post.state, int), get(post.state_age)
        self.x, self.y, self.face = get(post.position.x), get(post.position.y), get(post.direction)
        self.pct, self.hitlag = get(post.percent), get(post.hitlag)
        self.air, self.lcancel = get(post.airborne, int), get(post.l_cancel, int)
        self.stun = (get(post.state_flags[3], int) & 2) > 0
        self.vy = get(post.velocities.self_y)
        self.sx, self.sy = get(pre.joystick.x), get(pre.joystick.y)
        self.buttons = get(pre.buttons_physical, int)
        self.char = int(np.bincount(get(post.character, int)).argmax())
        table = DATA.get(self.char, {"keys": {}, "boxes": {}})
        self.keys = {int(k): v for k, v in table["keys"].items()}
        self.boxes = {int(s): {int(f): b for f, b in t.items()} for s, t in table["boxes"].items()}
        s = self.state
        self.hurt = self.stun | ((s >= 75) & (s <= 91))
        self.held = ((s >= 223) & (s <= 232)) | ((s >= 239) & (s <= 243))
        self.down = ((s >= 183) & (s <= 204)) | (s == 38)
        self.gone = s <= 13
        self.ledge = (s >= 252) & (s <= 263)


def load(path, code):
    """(me, opponent, info), or (None, None, reason) if the game cannot be used."""
    game = peppi_py.read_slippi(path)
    start = game.start
    if len(start.players) != 2:
        return None, None, "not singles"
    if any(p.type != 0 for p in start.players):
        return None, None, "CPU"
    if game.frames is None or start.slippi.version < (3, 8, 0):
        return None, None, "too old"
    if code.startswith(LOOK):                             # by appearance, for games without codes
        codes = [LOOK + look(p) for p in start.players]
    else:
        codes = [clean_code(p.netplay.code) if p.netplay else "" for p in start.players]
    if code not in codes or codes[0] == codes[1]:
        return None, None, "player not in game"
    ids = np.asarray(game.frames.id)
    if len(ids) < 1200:
        return None, None, "under 20 seconds"
    # Online rollbacks write a frame more than once: the last version is what happened.
    last = len(ids) - 1 - np.unique(ids[::-1], return_index=True)[1]
    keep = last[ids[last] >= 0]
    me = codes.index(code)
    sides = [Side(game.frames.ports[i].leader, keep) for i in (me, 1 - me)]
    return sides[0], sides[1], {"stage": start.stage, "opp_code": codes[1 - me]}
