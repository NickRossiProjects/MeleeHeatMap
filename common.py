"""Command line options and colouring shared by the overlay and the replay viewer."""
import cv2
import numpy as np

import bubble
import moves
import reach

VERSION = "33.79"                     # see CHANGELOG.md

# The earliest frames in --contrast high when several characters are on screen.
EARLY_COLOURS = {1: (255, 70, 200), 2: (40, 225, 240), 3: (255, 125, 20), 4: (190, 245, 50)}
# No DI, the two strongest DI choices, the stick as held now, and the path once DI is done.
DI_COLOURS = {"none": (255, 255, 255), "max": (150, 154, 164), "stick": (255, 240, 0),
              "path": (255, 90, 200),                  # pink
              "ko": (255, 30, 30)}                     # red: ends past a blast zone
# The path flown is coloured by the stun left: violet as it runs out, pink, then yellow for plenty.
STUN_COLOURS = ((0, (125, 75, 255)), (15, (255, 90, 200)), (30, (255, 225, 60)))
ECB_COLOUR = (60, 255, 120)
GRAB_COLOUR = (164, 88, 226)          # a soft purple, so it does not take over the picture
FINE_WINDOW = 8                       # longest look-ahead with the finest pixels
SMOOTH_WINDOW = 10                    # longest look-ahead with finer edges; a little beyond it they are softened
ALPHA = 110                            # the heatmap and the inside of the bubble at 100% opacity, 0-255
USUAL = {"alpha": 70, "di_opacity": 90, "range_opacity": 90, "bubble_opacity": 70}       # percent
PORT_COLOURS = {1: (235, 55, 55), 2: (60, 125, 255), 3: (245, 195, 30), 4: (45, 200, 90)}


def add_arguments(ap):
    ap.add_argument("--window", type=int, default=7, help="frames to look ahead (default 7)")
    ap.add_argument("--stun", action="store_true",
                    help="show how many frames each stunned character has left before they can act")
    ap.add_argument("--combo", action="store_true",
                    help="say whether the opponent can hit them before that runs out")
    ap.add_argument("--trail", action="store_true",
                    help="leave the hitboxes and the path of each true combo on screen, where it happened")
    ap.add_argument("--trail-keep", type=float, default=1.0,
                    help="seconds a finished combo stays (default 1), or 0 for until the next one")
    for name, what in (("di", "the DI lines and true combos"), ("range", "the full DI range"), ("bubble", "the player bubble")):
        ap.add_argument(f"--{name}-opacity", type=int, default=USUAL[f"{name}_opacity"],
                        help=f"opacity of {what} in percent (default %(default)s)")
    ap.add_argument("--di-none", action="store_true",
                    help="with --di-lines or --trail: also show where each hit would go without DI")
    ap.add_argument("--trail-range", action="store_true",
                    help="with --trail: also keep everywhere DI could have taken them, for each move")
    ap.add_argument("--trail-alone", action="store_true",
                    help="hide the reach heatmap while a true combo is on screen")
    ap.add_argument("--check-hitboxes", action="store_true",
                    help="compare the recorded hitboxes of every move used with the game's own")
    ap.add_argument("--display", choices=("heatmap", "bubble", "both"), default="heatmap",
                    help="the reach heatmap, your own bubble, or both")
    ap.add_argument("--region", choices=("all", "overlap", "exclusion"), default="all",
                    help="heatmap: everything, only where both characters can hit, or only where one can and the other cannot")
    ap.add_argument("--me", type=int, choices=(1, 2, 3, 4), default=1, help="port the bubble goes on (default 1)")
    ap.add_argument("--player", default="me",
                    help="whose data shapes the bubble: me, or a connect code the Bubble Theory SLP Analyzer was run for")
    ap.add_argument("--second", type=int, choices=(0, 1, 2, 3, 4), default=0,
                    help="port for a second bubble, 0 for none (default)")
    ap.add_argument("--player2",
                    help="whose data shapes the second bubble (default: the other player measured)")
    ap.add_argument("--react", type=int, default=bubble.TYPICAL, help="a typical reaction in frames (default 20)")
    ap.add_argument("--react-first", type=int, default=bubble.QUICK, help="a quick reaction in frames (default 15)")
    ap.add_argument("--bubble", choices=("habits", "payoff", "style", "time"), default="habits",
                    help="what it shows: your spacing habits, how you bring your attacks, or the distance needed to react")
    ap.add_argument("--no-radius", dest="radius", action="store_false", help="do not write the radius on the bubble's rings")
    ap.add_argument("--no-matchups", dest="matchups", action="store_false",
                    help="spacing habits: the same rings against everyone, even with enough games of a matchup")
    ap.add_argument("--ports", type=int, nargs="+", choices=(1, 2, 3, 4), default=[1, 2, 3, 4],
                    help="ports to draw, e.g. --ports 1 2 (default: all)")
    ap.add_argument("--disable", nargs="+", default=[], metavar="OPTION",
                    choices=reach.OPTIONS + ("all",),
                    help="turn off: " + " ".join(reach.OPTIONS) + " all")
    ap.add_argument("--contrast", choices=("normal", "high", "bands", "border"), default="normal",
                    help="how strongly early and late frames differ; border: like high, with an edge that stands out on any stage")
    ap.add_argument("--show", choices=("fill", "outline", "both"), default="both",
                    help="the heatmap, only the edge of the threat range, or both")
    ap.add_argument("--outline-width", type=int, default=1, help="edge thickness, 1-12")
    ap.add_argument("--di-lines", action="store_true",
                    help="draw the predicted path of characters in hitstun (also while paused)")
    ap.add_argument("--di-ports", type=int, nargs="+", choices=(1, 2, 3, 4), default=[1, 2, 3, 4],
                    help="whose DI lines to draw (default: all)")
    ap.add_argument("--di-range", action="store_true",
                    help="with --di-lines: also show everywhere that DI could take them")
    ap.add_argument("--di-step", type=int, default=5,
                    help="mark and number DI lines every this many frames of flight, 0 for none")
    ap.add_argument("--disable-moves", nargs="+", default=[], metavar="MOVE",
                    choices=moves.CATEGORY_KEYS + moves.MOVE_KEYS,
                    help="leave out moves or whole categories: "
                         + " ".join(moves.CATEGORY_KEYS + moves.MOVE_KEYS))
    ap.add_argument("--no-grab-colour", dest="grab_colour", action="store_false",
                    help="colour grabs like other attacks instead of purple")
    ap.add_argument("--cell", type=float, default=reach.CELL,
                    help="heatmap pixel size in game units; smaller is sharper and slower")
    ap.add_argument("--outline-cell", type=float, default=0.1,
                    help="edge pixel size, 0.1-3; finer than --cell smooths the edges")


def path_colour(kind, left):
    """Colour of a DI line where `left` frames of stun remain. Choices are one plain colour."""
    if kind != "path":
        return DI_COLOURS[kind]
    frames = [f for f, _ in STUN_COLOURS]
    return tuple(int(np.interp(left, frames, [c[i] for _, c in STUN_COLOURS])) for i in range(3))


def moves_off(args):
    return moves.expand(args.disable_moves)


def cell(args):
    """Pixel size to compute with: longer windows are coarsened to stay within a game frame."""
    floor = 0.15 if args.window <= FINE_WINDOW else 0.2 if args.window <= reach.ROUND_WINDOW else 0.3
    return max(args.cell, floor)


def detail(args):
    """How many outline pixels fit across one heatmap pixel."""
    if args.window > SMOOTH_WINDOW:              # no time to spare for that: heat_rgba's `soft` is used instead
        return 1
    return max(1, min(4, int(np.ceil(2 * cell(args) / args.outline_cell - 0.02)) / 2))


def soft(window):
    """Whether to soften the outline instead. Even longer windows have no time for that either."""
    return SMOOTH_WINDOW < window <= reach.ROUND_WINDOW


def line_width(args):
    """Outline width in heatmap pixels, so a width of 1 stays 0.3 game units thick."""
    return max(1, min(12, args.outline_width)) * max(1, round(0.3 / cell(args)))


def enabled(args):
    return frozenset() if "all" in args.disable else reach.ALL - set(args.disable)


def _moved(grid, dx, dy):
    """A grid as seen from someone standing dx cells to the left and dy below."""
    height, width = grid.shape
    out = np.full_like(grid, reach.NEVER)
    rows, cols = slice(max(dy, 0), min(height + dy, height)), slice(max(dx, 0), min(width + dx, width))
    if rows.start < rows.stop and cols.start < cols.stop:
        out[rows, cols] = grid[rows.start - dy:rows.stop - dy, cols.start - dx:cols.stop - dx]
    return out


def contested(reaches, k, window, cell):
    """Where another player can also hit within the window, on the grid of the k-th one. reaches: as for overlap."""
    mine, x0, y0, grid = reaches[k]
    out = np.zeros(grid.shape, bool)
    for port, x, y, other in reaches:
        if port != mine:
            out |= _moved(other, round((x - x0) / cell), round((y - y0) / cell)) <= window
    return out


def overlap(reaches, cell):
    """The frame by which at least two players can hit each point, on the first one's grid.

    reaches: (port, x, y, grid of the earliest frame each point can be hit). Ice Climbers share a port.
    """
    _, x0, y0, first = reaches[0]
    ports = {}
    for port, x, y, grid in reaches:
        moved = _moved(grid, round((x - x0) / cell), round((y - y0) / cell))
        ports[port] = np.minimum(ports[port], moved) if port in ports else moved
    soonest = second = np.full_like(first, reach.NEVER)
    for grid in ports.values():
        soonest, second = np.minimum(soonest, grid), np.minimum(second, np.maximum(soonest, grid))
    return second


def select(strikes, grabs, purple):
    """The (grid, grabs) pair that heat_rgba should draw for these settings."""
    if not purple:
        return np.minimum(strikes, grabs), None
    return strikes, grabs


def _ramp(t, stops):
    pos = np.linspace(0, 1, len(stops))
    return np.stack([np.interp(t, pos, [s[i] for s in stops]) for i in range(len(stops[0]))], 1)


def colour_table(window, style, port=None, alpha=110):
    """RGBA for each frame 1..window. port=None means only one character is on screen."""
    t = np.linspace(0, 1, window)
    if style == "bands":
        t = np.minimum((t * 4).astype(int), 3) / 3
    a = float(alpha)
    if port is None:
        if style == "normal":
            stops = [(255, 30, 30, a), (255, 230, 30, a)]
        else:          # hot and solid early, cool and faint late
            stops = [(255, 0, 0, a * 1.5), (255, 140, 0, a * 1.25),
                     (255, 245, 60, a), (40, 110, 255, a * .7)]
    else:
        base = np.array(PORT_COLOURS[port], float)
        light, dark = base + (255 - base) * .6, base * .45
        if style == "normal":
            stops = [(*base, a * 1.2), (*light, a * .8)]
        else:
            stops = [(*EARLY_COLOURS[port], a * 1.5), (*base, a * 1.35), (*base, a * .8),
                     (*dark, a * .5)]
    lut = np.zeros((window + 2, 4), np.uint8)          # ends stay transparent
    lut[1:window + 1] = np.clip(_ramp(t, stops), 0, 255).astype(np.uint8)
    return lut


def heat_rgba(grid, window, style, port=None, alpha=110, show="fill", width=3, grabs=None,
              detail=1, crop_only=False, soft=False):
    """Grid (row 0 = bottom) to an RGBA image (row 0 = top).

    With `grabs` given, `grid` holds strikes only and the grab range is drawn in purple on top.
    With `detail` above 1 the image is that many times finer than the grid, and the outlines are
    smoothed and drawn at the finer size.
    With `soft`, the outlines blend into what is beside them, which hides the stair steps without the cost of `detail`.
    With `crop_only`, returns (image, x, y, width, height): just the used part, where it goes and
    the size of the whole picture, which is much quicker at fine sizes.
    """
    reachable = grid if grabs is None else np.minimum(grid, grabs)
    k = detail
    strong = style == "border"
    spare = 2 + 2 * width * strong                         # room around it, also for the dark edge
    full_h, full_w = round(grid.shape[0] * k), round(grid.shape[1] * k)
    hit = reachable <= window
    rows, cols = np.flatnonzero(hit.any(axis=1)), np.flatnonzero(hit.any(axis=0))
    if not rows.size:
        if crop_only:
            return np.zeros((0, 0, 4), np.uint8), 0, 0, full_w, full_h
        return np.zeros((full_h, full_w, 4), np.uint8)
    top, left = max(rows[0] - spare, 0) // 2 * 2, max(cols[0] - spare, 0) // 2 * 2    # even: k may be 1.5
    crop = (slice(top, rows[-1] + spare + 1), slice(left, cols[-1] + spare + 1))
    grid, reachable = grid[crop], reachable[crop]                # ignore the empty world
    grabs = None if grabs is None else grabs[crop]

    # One 32-bit number per pixel is several times quicker to fill than four bytes.
    img = np.zeros(grid.shape, np.uint32)
    edges = []                                             # (area, colour) of each outline
    if show != "outline":
        table = np.ascontiguousarray(colour_table(window, style, port, alpha)).view(np.uint32).ravel()
        img = table.take(cv2.min(grid, window + 1))
        if style == "bands":                               # dark line between bands
            band = np.where(grid <= window, (np.maximum(grid, 1) - 1) * 4 // window, 4)
            edge = np.zeros(band.shape, bool)
            edge[1:] |= band[1:] != band[:-1]
            edge[:, 1:] |= band[:, 1:] != band[:, :-1]
            np.putmask(img, edge & (grid <= window), _packed((20, 20, 20), min(255, alpha * 2)))
        if grabs is not None:
            held = grabs <= window
            fade = 1.3 - 0.5 * (grabs[held] - 1.0) / max(window - 1, 1)     # early = stronger
            rgba = np.empty((len(fade), 4), np.uint8)
            rgba[:, :3] = GRAB_COLOUR
            rgba[:, 3] = np.clip(alpha * fade, 0, 255).astype(np.uint8)
            img[held] = rgba.view(np.uint32).ravel()
    if k > 1:
        size = (round(img.shape[1] * k), round(img.shape[0] * k))
        img = cv2.resize(_bytes(img), size, interpolation=cv2.INTER_NEAREST)
        img = img.view(np.uint32).reshape(size[1], size[0])
    area = _finer(reachable <= window, k)
    if k > 1:
        img = cv2.copyTo(_bytes(img), area).view(np.uint32)[..., 0]       # trim the stair steps off the fill
    if show != "fill" or strong:
        edges.append((area, (255, 60, 40) if port is None else PORT_COLOURS[port]))
        if grabs is not None:
            edges.append((_finer(grabs <= window, k), GRAB_COLOUR))
    width = round(width * k)                              # width counts grid pixels
    for area, colour in edges:
        (_strong_edge if strong else _draw_edge)(img, area, colour, alpha, width, soft and k == 1)
    y, x = round(top * k), round(left * k)
    img = _bytes(img[:full_h - y, :full_w - x])
    if crop_only:                       # row 0 goes to the top, so y counts down from there
        return (cv2.flip(img, 0), x, full_h - y - img.shape[0], full_w, full_h)
    out = np.zeros((full_h, full_w, 4), np.uint8)
    out[y:y + img.shape[0], x:x + img.shape[1]] = img
    return np.ascontiguousarray(out[::-1])


def _bytes(img):
    """The packed picture as height x width x RGBA."""
    img = np.ascontiguousarray(img)
    return img.view(np.uint8).reshape(img.shape + (4,))


def _packed(colour, alpha):
    return np.array([(*colour, alpha)], np.uint8).view(np.uint32)[0, 0]


def _finer(mask, k):
    """The mask (as bytes, 0 or 255) at k times the resolution, with the stair steps smoothed off."""
    big = mask.view(np.uint8) * np.uint8(255)
    if k == 1:
        return big
    big = cv2.resize(big, (round(mask.shape[1] * k), round(mask.shape[0] * k)), interpolation=cv2.INTER_LINEAR)
    blur = 2 * int(k) + 1
    return cv2.threshold(cv2.GaussianBlur(big, (blur, blur), 0), 127, 255, cv2.THRESH_BINARY)[1]


def _round(width):
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * width + 1, 2 * width + 1))


def _draw_edge(img, area, colour, alpha, width, soft=False):
    """A band just inside the border of an area."""
    inner = cv2.erode(area, _round(width), borderType=cv2.BORDER_CONSTANT, borderValue=0)
    _band(img, area, inner, colour, min(255, alpha * 2), soft)


def _band(img, outer, inner, colour, alpha, soft):
    """Colour what is in `outer` and not in `inner`."""
    if not soft:
        np.putmask(img, outer != inner, _packed(colour, alpha))
        return
    share = cv2.subtract(_covered(outer), _covered(inner))         # how much of each pixel is in the band
    at = np.flatnonzero(share)
    pixels = img.reshape(-1)[at].view(np.uint8).reshape(-1, 4).astype(np.float32)
    share = share.ravel()[at].astype(np.float32) / 255
    old, new = pixels[:, 3] * (1 - share), alpha * share           # opacity from each of the two
    total = old + new
    mixed = np.empty((len(at), 4), np.float32)
    mixed[:, :3] = (pixels[:, :3] * old[:, None] + np.float32(colour) * new[:, None]) / np.maximum(total, 1e-6)[:, None]
    mixed[:, 3] = total
    img.reshape(-1)[at] = (mixed + .5).astype(np.uint8).view(np.uint32).ravel()


def _covered(area):
    """How much of each pixel an area covers once its stair steps are smoothed, 0-255. The edge fades over one pixel."""
    blurred = cv2.GaussianBlur(area, (5, 5), 0)
    return cv2.addWeighted(blurred, 2.75, blurred, 0, -223)


def _strong_edge(img, area, colour, alpha, width, soft=False):
    """A bright band inside the border and a black one outside, so that one of them shows up on any stage."""
    solid = min(255, alpha * 3)
    outer = cv2.dilate(area, _round(width), borderType=cv2.BORDER_CONSTANT, borderValue=0)
    _band(img, outer, area, (0, 0, 0), solid, soft)
    _draw_edge(img, area, tuple(round(c + (255 - c) * .45) for c in colour), solid, width, soft)
