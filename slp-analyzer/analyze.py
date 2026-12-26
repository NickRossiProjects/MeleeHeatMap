"""Reads Slippi replays and saves what the overlay shows of a player. Run with --help for the options."""
import argparse
import gzip
import hashlib
import json
import os
import re
import shutil
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from pathlib import Path

import peppi_py

from events import extract
from ranges import VERSION, save
from replay import LOOK, char_name, clean_code

HERE = Path(__file__).resolve().parent
DATA_DIR = Path.home() / ".bubble-theory"          # profiles, shared with the overlay
CACHE = DATA_DIR / "analyzer" / "cache"
OLD_DIR = Path.home() / ".melee-lab"               # the name before 1.8


def carry_over():
    """Bring profiles and already read replays over from the old folder, without replacing newer ones."""
    old = [OLD_DIR / "ranges.json", *sorted((OLD_DIR / "players").glob("*.json"))]
    for f in old:
        new = DATA_DIR / f.relative_to(OLD_DIR)
        if f.is_file() and not new.exists():
            new.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, new)
    if (OLD_DIR / "cache").is_dir() and not CACHE.exists():
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        try:
            (OLD_DIR / "cache").rename(CACHE)
        except OSError:
            pass                                       # then the replays are simply read again


def default_folder():
    for p in (Path.home() / "OneDrive/Documents/Slippi", Path.home() / "Documents/Slippi"):
        if p.is_dir():
            return p
    return None


def date_of(path):
    m = re.search(r"(20\d\d)(\d\d)(\d\d)T", path.name)
    return "-".join(m.groups()) if m else datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d")


def find_code(files):
    """The connect code that turns up in most of the recent games."""
    seen = Counter()
    for f in files[-60:]:
        try:
            players = peppi_py.read_slippi(str(f), skip_frames=True).start.players
        except (Exception, SystemExit):
            continue
        seen.update({clean_code(p.netplay.code) for p in players if p.netplay and p.netplay.code})
    return seen.most_common(1)[0][0] if seen else None


def one(job):
    path, code, folder = job
    info = os.stat(path)
    saved = Path(folder) / (hashlib.sha1(f"{path}|{info.st_size}|{int(info.st_mtime)}".encode()).hexdigest() + ".gz")
    try:
        return json.loads(gzip.decompress(saved.read_bytes()))
    except (OSError, ValueError, EOFError):
        pass
    try:
        result = extract(path, code)
    except (KeyboardInterrupt, MemoryError):
        raise
    except BaseException as e:                     # the parser panics on damaged files
        result = {"skip": "unreadable", "error": f"{type(e).__name__}: {e}"[:200]}
    result["date"] = date_of(Path(path))
    saved.write_bytes(gzip.compress(json.dumps(result, separators=(",", ":")).encode(), 3))
    return result


def parser():
    ap = argparse.ArgumentParser(description="Saves your spacing habits, attack results and play style for the Bubble Theory overlay")
    ap.add_argument("--version", action="version", version=f"Bubble Theory SLP Analyzer {VERSION}")
    ap.add_argument("folder", nargs="?", help="replay folder, subfolders included (default: your Slippi folder)")
    ap.add_argument("--code", help="connect code, e.g. ABCD#123 (default: whoever is in most games)")
    ap.add_argument("--look", help='pick a player by character and colour instead, e.g. "fox green", for '
                                   'recordings without connect codes. Add a name tag as "fox green [ABCD]"')
    ap.add_argument("--since", help="only games from this date on, YYYY-MM-DD")
    ap.add_argument("--until", help="only games up to this date, YYYY-MM-DD")
    return ap


def main():
    def progress(done, total, left):
        print(f"\r  {done:,} of {total:,}, about {left / 60:.0f} min left   ", end="" if done < total else "\n", flush=True)

    analyse(parser().parse_args(), print, progress)


def analyse(args, say, progress, cancelled=lambda: False):
    """Read the replays and save the overlay's data. Returns the path of the file.

    say(sentence) and progress(done, total, seconds left) tell the user what is happening. Raises SystemExit
    with a sentence if it cannot be done, or once cancelled() is true.
    """
    folder = Path(args.folder) if args.folder else default_folder()
    if not folder or not folder.is_dir():
        sys.exit("Replay folder not found. Give it as the first argument, in quotes.")
    files = sorted(folder.rglob("*.slp"), key=lambda p: p.name)
    if args.since or args.until:
        files = [f for f in files if (args.since or "") <= date_of(f) <= (args.until or "9999")]
    if not files:
        sys.exit(f"No .slp files found in {folder}")
    owner = find_code(files)
    code = LOOK + clean_code(args.look) if args.look else clean_code(args.code) if args.code else owner
    name = code.removeprefix(LOOK)
    name = name.title() if args.look else name
    if not code:
        sys.exit("Could not work out your connect code. Add --code ABCD#123")

    # Someone else's results are kept apart, so they never replace yours.
    mine_too, safe = code == owner, re.sub(r"[^A-Z0-9]+", "-", name.upper()).strip("-")

    # A change to the reading code makes the saved results out of date.
    version = hashlib.sha1(b"".join((HERE / f).read_bytes() for f in ("events.py", "replay.py", "data.json")))
    store = CACHE / f"{re.sub(r'[^A-Z0-9]', '-', code)}-{version.hexdigest()[:10]}"
    carry_over()
    store.mkdir(parents=True, exist_ok=True)
    say(f"Bubble Theory SLP Analyzer {VERSION}")
    say(f"Reading {len(files):,} replays for {name}")
    results, start = [], time.time()
    with ProcessPoolExecutor() as pool:
        jobs = [(str(f), code, str(store)) for f in files]
        for k, r in enumerate(pool.map(one, jobs, chunksize=8), 1):
            results.append(r)
            if k % 50 == 0 or k == len(jobs):
                progress(k, len(jobs), (time.time() - start) / k * (len(jobs) - k))
            if cancelled():
                pool.shutdown(wait=False, cancel_futures=True)
                sys.exit("Stopped. The replays read so far are kept, so the next run is quicker.")
    skipped = Counter(r["skip"] for r in results if "skip" in r)
    if skipped:
        say("Left out: " + ", ".join(f"{n:,} {why}" for why, n in skipped.most_common()))
    games = [r for r in results if "skip" not in r]

    if not games:
        sys.exit("No usable singles games found.")
    say(f"{len(games):,} singles games")
    kept = DATA_DIR / ("ranges.json" if mine_too else f"players/{safe}.json")
    chars = save(games, kept, name)
    say(f"Saved for the overlay: {', '.join(map(char_name, chars)) or 'not enough games with any character yet'}")
    say("Restart the overlay to use it.")
    return kept


if __name__ == "__main__":
    main()
