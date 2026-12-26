# Bubble Theory

A live overlay for Super Smash Bros. Melee on Slippi Dolphin. It draws on top of the game to show:

- **Reach:** everywhere each character could hit in the next few frames
- **DI, stun and combos:** where a hit can send someone, how long they are stuck, and whether a follow-up is true
- **Your habits:** the distances where you usually commit, as a bubble around your character

It works in replays, local versus, training and event mode. **It draws nothing online.**

**[Download](https://github.com/NickRossiProjects/Bubble-Theory-SSBM/releases)** · [Get started](#get-started) ·
[Reach heatmap](#reach-heatmap) · [DI, stun and combos](#di-stun-and-combos) · [Player bubble](#player-bubble) ·
[Fixing problems](#fixing-problems) · [Changelog](CHANGELOG.md)

## Get started

You need Windows and Melee NTSC 1.02.

1. Download **Bubble Theory** from the [Releases page](https://github.com/NickRossiProjects/Bubble-Theory-SSBM/releases)
   and unzip it. Keep the folder together.
2. Open the program inside. It is not signed, so Windows may warn you: choose **More info**, then **Run anyway**.
3. Start a replay or a match in Slippi Dolphin, windowed or borderless. The overlay opens by itself.

You change everything in the settings window. It stays open, where you put it, from one replay to the next. Closing it
quits the overlay.

**Presets** keep your settings. Set things up as you like, press **Save** at the top and give it a name. Choose it under
**Preset** to go back to it; the one you chose last is used again next time. **Default** is always the original settings.
Presets leave out **Delay** and **Window and Scaling**, so switching never moves the overlay.

**Display** at the top chooses between the reach heatmap, the player bubble, or both.

## Reach heatmap

The colored area is everywhere a character could hit within **Frames Ahead** (7 to begin with).

- **One character:** red is soonest, yellow is latest.
- **Several characters:** each has its port color, stronger where it is sooner.
- **Purple:** grabs.

Each spot is one movement (such as a dash, wavedash or jump) followed by one attack. A clear spot means none of those
reach it, not that it is safe.

| Setting | What it does |
|---|---|
| **Ports** | whose reach to show |
| **Reach** | *Show Overlap Only*: where both characters can hit. *Show Exclusion Only*: where one can and the other cannot |
| **Contrast** | how strongly early and late frames differ. *Border-High* adds an edge that stands out on any stage |
| **Outline/Fill** | show the edge, the inside, or both |
| **Moves Counted** | leave out attacks or ways of moving, for example to see up smash alone, or only grabs |

## DI, stun and combos

All of these start switched off.

### DI lines

**Show DI Lines in Hitstun** draws where a hit is sending someone. Pause during hitlag to see where their DI would take them:

| Color | Meaning |
|---|---|
| Yellow | the DI they are holding now |
| White | no DI |
| Red | this path is a KO |

**Show Trajectory for No DI** keeps the white line on screen, to compare with where they really went. It works for
true combos too. Without it, you only see white when they are holding no DI.

Once hitlag ends, their DI is decided and one colored line is left. It goes from yellow to pink to violet as their stun runs out. The
small stick shows the DI they used: *DI 100%* bent the launch as far as possible, *DI 0%* did nothing.

### Full DI range

**Show Full DI Range** fills in everywhere DI could take them. It needs the DI lines to be on.

- **Gray:** they survive.
- **Red:** they are KO'd.
- **Faint curves:** where they could be on the same frame, every 5 frames (set by **Mark Every**).

It stays, fainter, until their stun is over, so you can compare where they went with where they could have gone.

- **Throws** have no hitlag, so their range appears as the throw lets go, already in the fainter gray.
- **Hits that leave them standing**, such as shine at low knockback, show a flat strip along the ground. DI cannot
  bend a slide. Holding the stick only shifts it a little to either side.

SDI counts once it has happened, but SDI still to come is not predicted. Neither are platforms, walls and ceilings.

### Stun and follow-ups

**Frames of Stun Remaining** counts down until they can act. **Can a Follow-Up Hit in Time?** compares that with the
nearest opponent's reach:

| It says | Meaning |
|---|---|
| true, 5f to spare | something hits whatever their DI, with 5 frames to spare |
| depends on DI | only some DI can be hit |
| not true, 3f late | the fastest option is 3 frames too slow |
| out of reach | nothing gets there in time |
| no gap | the same as true, on shield |

"True" assumes perfect play. Only moves ticked under **Moves Counted** are considered, so untick **Neutral Special** to
ignore Fox's laser.

### True combos

**Leave True Combos on Screen** keeps a combo where it happened, with each move's name, the path and the DI. It stays
for 1 second, or as long as you set under **Keep For**.

**Keep the Full DI Range Too** adds everywhere DI could have taken them, for each move. It works without the DI lines.

## Player bubble

A bubble around your character. Choose what it is based on under **Shows**.

*Spacing Habits*, *Where Attacks Pay Off* and *Play Style* come from your own replays. Run the
[Bubble Theory SLP Analyzer](slp-analyzer/README.md) once to read them, then restart the overlay. *Reaction Time* works
without it.

The number on each ring is its distance from you, in game units.

### Spacing Habits

- **Inside the red ring:** you mostly attack or grab.
- **Inside the amber ring:** a mix.
- **Outside both:** you mostly move.

The text in the corner says what you usually do at that distance, and how you usually respond to what the opponent starts.

**Matchups:** with 10 or more games against a character, you get separate rings for them. Otherwise the rings come from
all your games. The text says which you are seeing.

These are your habits in neutral. They do not show your character's reach, or what you should do.

### Where Attacks Pay Off

How your own attacks in neutral have gone, by how far away the opponent was when you started them:

- **Green:** they hit clearly more often than you were punished for them. The stronger the colour, the bigger the gap.
- **Amber:** about even.
- **Red:** you were punished clearly more often than you hit.
- **Nothing:** too few attacks from there to tell.

Each distance is judged by itself. The zone the opponent is in has an outline. With 10 or more games against a character
the colours are from that matchup. It needs SLP Analyzer 1.17 or later. It shows how your attacks went, not what the
right play is.

### Play Style

Names each attack in neutral, and compares this game with your usual mix (the white tick):

| Style | The attack came |
|---|---|
| Walling | from range, while holding ground or backing off |
| Running In | while moving towards them |
| Up Close | when already near |
| Whiff Punish | after their attack missed |
| Bait and Punish | after you backed off and their attack missed |

It reads movement, not intent. Grabs, shines and projectiles are left out.

### Reaction Time

- **Inside the red ring:** the opponent can hit you before you could react.
- **Inside the amber ring:** only a quick reaction is in time.
- **Outside both:** you have time to react.

It follows what the opponent could do right now, so it changes while you stand still, and its number is the distance on
their side. It uses 15 frames for a quick reaction and 20 for a typical one. Both can be changed.

### Someone else's bubble

Run the Analyzer with their connect code, then pick them under **Player**. Set a port under **Second Player** to see two
bubbles at once.

## Fixing problems

| Problem | Try |
|---|---|
| The overlay does not line up with the game, even when paused | **Picture > Window and Scaling > Reset Alignment** |
| It runs ahead of moving characters | raise **Delay** by 1 |
| It trails behind moving characters | lower **Delay** by 1 |
| The heatmap is choppy | lower **Frames Ahead**, or untick a port |
| The edge is hard to see | set **Contrast** to *Border-High*, or raise the heatmap under **Overlay Opacities** |
| Something covers too much of the game | lower it under **Picture > Overlay Opacities**. The heatmap, DI lines, full DI range and player bubble each have their own. They start at 70% (heatmap and bubble) and 90% (DI lines and range) |
| No separate rings for a matchup | run the latest Analyzer again. It takes 10 games against that character |
| Nothing is drawn | check that you are not online, and that Dolphin is not in exclusive fullscreen |

## More detail

<details>
<summary><b>How exact is it?</b></summary>

- **Projectiles** in flight are followed for everyone. Before they are fired, they are predicted for Fox, Falco, Mario,
  Dr. Mario, Luigi, Pikachu, Pichu, Ness (PK Fire) and Sheik. Homing, returning and exploding ones are not foreseen.
- **Movement:** landing on a platform from above, shield pushback, teetering and sloped edges are left out. Walk
  acceleration, wavedash speed and most ledge jump timings are approximate. Aerials still to land are taken to
  be L-cancelled.
- **Endlag** of the move you are in counts, hitlag, landing lag and auto-cancels included. A few special moves have no
  recorded length, and count as over at once. A jab can sometimes follow another a frame sooner than it says.
- **Missing or partial moves:** the angle of Fire Fox and Fire Bird before they launch (they are taken to go up), charged
  neutral specials, Kirby's Hammer in the air, Thunder's self-hit and Kirby's copied abilities.
- **Hitboxes** come from recorded data, and are drawn flat, without depth. A move without any is learned once the overlay
  has seen all of it, which can take a few uses.
- **DI lines** run through the middle of the body. The green diamond is the collision box the game uses for landing. What
  KOs is worked out from the point the game itself uses, at their feet.

</details>

<details>
<summary><b>Run from the source, and command-line options</b></summary>

With Python 3.12 installed, run `run.bat`. The first run installs what it needs into `.bubble-theory` in your user folder.

    .\run.bat --help                      every option
    .\run.bat --window 12 --ports 1       starting values for the settings
    .\run.bat --check                     print what it reads from the game
    .\run.bat --check-hitboxes            compare each move used with the game's own hitboxes

`--check-hitboxes` writes `hitbox-check.txt` and `checked-moves.json` in `.bubble-theory` in your user folder.

`python live.py --replay game.slp` draws the heatmap in its own window instead. It uses approximate movement values and
leaves out projectiles in flight and edge cancels.

Tests: `pip install pytest`, then `pytest`. GitHub [builds the standalone programs](.github/workflows/standalone.yml)
from this repository.

</details>
