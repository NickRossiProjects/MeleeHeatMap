# Bubble Theory SLP Analyzer

Reads your saved Slippi replays and gives the [Bubble Theory](../README.md) overlay what it shows about a player. It only
reads replays, and everything stays on your computer.

## Get started

1. Download **Bubble Theory SLP Analyzer** from the
   [Releases page](https://github.com/NickRossiProjects/Bubble-Theory-SSBM/releases), unzip it and open the program inside.
2. Choose your replay folder and the player, then press **Analyze**. The first run can take a few minutes with thousands
   of games. Later runs only read new ones.
3. Restart the overlay, and choose what to see under **Player Bubble**.

## What it saves

| In the overlay | What it is |
|---|---|
| Spacing Habits | the distances where you start to commit, and what you respond to |
| Where Attacks Pay Off | how your attacks from each distance have gone |
| Play Style | how often you wall, run in, stay close, bait or punish a miss |

Each is saved for every character with enough games. Spacing habits and attack results are also saved for each matchup
with **10 or more games**.

Left out: doubles, CPU games, offline games without a connect code, games under 20 seconds, and replays from before
Slippi 3.8.

## Someone else's play

Set **Player** to *Connect Code* and enter theirs to see how they play against you. It can only use games in your own replay folder. Their results
are kept apart from yours, and you can pick them in the overlay under its own **Player** setting.

Console and tournament recordings have no connect codes. For those, choose *Character and Color* and enter
something like `fox green`. It takes only players without a name tag; add one as `fox green [ABCD]`. Anyone else using the
same color without a tag is mixed in, so check that it is one person.

## More detail

<details>
<summary><b>Run from the source, and command-line options</b></summary>

With Python 3.12 installed, double-click `run.bat`. It finds your Slippi folder and connect code by itself.

    .\run.bat --since 2026-10-01
    .\run.bat --code ABCD#123
    .\run.bat "D:\Tournament replays" --look "fox green"

| Option | Meaning | Default |
|---|---|---|
| folder | where the replays are, subfolders included | your Slippi folder |
| `--code` | connect code | the one in most recent games |
| `--look` | a character and costume color instead of a code | |
| `--since`, `--until` | date range, YYYY-MM-DD | all |

</details>

<details>
<summary><b>How each part works</b></summary>

**Spacing habits**

- **Commit line:** the distance where half of what you start in neutral is an attack, aerial or grab.
- **Matchups:** with 10 or more games against a character, the lines are also worked out for that matchup alone. Each
  distance leans on your usual habits as if they were 50 more decisions, which described unseen games better than either
  on its own.
- **Responses:** for each option an opponent starts, your play 16-32 frames later is compared with
  ordinary moments at the same distance. The first 9 frames, too early to be a reaction, are used to
  remove whatever was already different. Whole games are resampled 600 times, and only changes well
  beyond chance are named. "No clear response" can simply mean too few examples.

**Where attacks pay off**

Every attack you start in neutral either hits, or misses or gets shielded and may then get you hit or grabbed. Each step
of 5 units is judged by its own attacks, with the steps beside it counting for half. It gets a color only if resampling
your games 300 times leaves little doubt which side is ahead, and no color at all with too few attacks.

**Play style**

Each attack you start in neutral is one of five styles. If their attack's hitbox came out within 50 units and missed, yours is
a *whiff punish*, or a *bait and punish* if you had backed off more than 8 units first. Otherwise it is *running in* if you
move more than 10 units towards them from 5 frames before it starts to 10 after, *up close* if you were within 20 units, and
*walling* if you were farther away or backing off. These limits are choices (`events.py`), so trust the mix more than any
single attack.

</details>

<details>
<summary><b>Known limits</b></summary>

- Projectiles are not counted, neither as hits nor as punishes.
- Characters whose specials lack hitbox data miss those moves.

</details>

<details>
<summary><b>Where things are kept</b></summary>

Everything is in `.bubble-theory` in your user folder:

- `ranges.json` and `players`: the results the overlay uses
- `analyzer\cache`: results for each replay, safe to delete

Hitboxes and move names come from Bubble Theory and libmelee; `build_data.py` rebuilds `data.json` from them.

</details>
