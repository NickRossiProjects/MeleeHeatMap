"""pytest test_analyzer.py: checks on made-up players whose habits are known."""
from concurrent.futures import ThreadPoolExecutor

import numpy as np

import events


class P:
    """A bare player for the event code."""
    def __init__(self, n=200, **kw):
        z = np.zeros(n)
        for k in "x y age pct hitlag vy sx sy".split():
            setattr(self, k, z.copy())
        for k in "air lcancel buttons".split():
            setattr(self, k, z.astype(int))
        for k in "stun hurt held down gone ledge".split():
            setattr(self, k, z.astype(bool))
        self.state, self.face, self.char = np.full(n, 14), np.ones(n), 1
        self.keys, self.boxes = {57: "dtilt"}, {57: {f: [[10, 2, 3]] for f in (7, 8, 9)}}
        self.__dict__.update(kw)


def tilt(distance, hit=False, punished=False):
    me, op = P(), P()
    op.x[:] = distance
    me.state[50:78], me.age[50:78] = 57, np.arange(1, 29)
    if hit:
        me.hitlag[56:60] = op.hitlag[56:60] = 3
        op.pct[56:] = 9
    if punished:
        me.hitlag[85:89] = op.hitlag[85:89] = 3
        me.pct[85:] = 12
    return events.attacks(me, op, 80)[0]


def test_attack_outcomes():
    assert tilt(12, hit=True)["outcome"] == "hit"
    far = tilt(25)
    assert (far["outcome"], far["way"]) == ("whiff", "in front") and 7 < far["gap"] < 9.5
    assert tilt(25, punished=True)["punished"] and not far["punished"]


def test_wavedash_and_idle():
    me, op = P(), P()
    me.state[50:53], me.state[53:55], me.state[55:65], me.state[70:90] = 24, 236, 43, 20
    me.sx[53], me.sy[53] = .95, -.3
    e = events.execution(me, op)
    assert e["wavedash"][0][:2] == [0, 17.5]
    assert e["idle"] == [["wavedash or waveland", 5]]


def player_with_line(line, games=40, seed=0, answer=0.0):
    """Someone who commits when closer than `line`, and shields `answer` more after an attack."""
    from events import DECISIONS, SPAN, STEPS, BAND, EARLY, LATE
    rng, out = np.random.default_rng(seed), []
    for _ in range(games):
        step = rng.integers(0, STEPS, 120)
        chance = 1 / (1 + np.exp(((step + .5) * BAND - line) / 6))
        kind = np.where(rng.random(120) < chance, DECISIONS.index("attack"), DECISIONS.index("dash in"))
        near = lambda extra: [[9, 0, 1, float(rng.binomial(9, .1)), 1],
                              [17, 0, 2, float(rng.binomial(17, .1 + extra)), 2]]
        usual = np.zeros((STEPS, 3, 5))
        for s in range(STEPS):
            usual[s] = [[20, 0, 0, 0, 0], [180, 0, 20, 18, 20], [340, 0, 40, 34, 40]]
        out.append({"habits": {"time": [600] * STEPS, "mine": list(zip(step.tolist(), kind.tolist())),
                               "theirs": [[0, int(rng.integers(0, STEPS)), near(answer)] for _ in range(8)],
                               "usual": usual.tolist()}})
    assert EARLY.sum() == 9 and LATE.sum() == 17 and len(SPAN) == 33
    return out


def test_commit_line_is_found():
    import habits
    for line in (18, 27, 38):
        c, lo, hi = habits.decisions(player_with_line(line))["lines"]["commit"]
        assert abs(c - line) < 2.5 and lo < c < hi


def test_responses_only_when_real():
    import habits
    row = habits.responses(player_with_line(25, answer=.12))[0]
    assert habits.words(row) == ["shield more"]
    false = sum(bool(habits.words(r)) for s in range(10)
                for r in habits.responses(player_with_line(25, seed=s)))
    assert false <= 1


def test_look_names():
    from types import SimpleNamespace as N
    from replay import look
    assert look(N(character=2, costume=3, name_tag="")) == "FOX GREEN"
    assert look(N(character=2, costume=3, name_tag="ＡＢＣＤ")) == "FOX GREEN [ABCD]"
    assert look(N(character=15, costume=4, name_tag=None)) == "JIGGLYPUFF YELLOW"


def test_each_distance_is_judged_by_itself():
    """Good up close, bad in the middle, good again further out, and hardly any beyond that."""
    import outcomes
    rng, games = np.random.default_rng(2), []
    for g in range(40):
        rows = []
        for d in (*rng.uniform(0, 70, 60), *([72.0] if g < 9 else [])):
            good = d < 20 or 45 <= d < 65
            hit = rng.random() < (.5 if good else .15)
            rows.append({"move": "bair", "neutral": True, "dx": float(d), "dy": 0.0, "gap": 1.0,
                         "outcome": "hit" if hit else "whiff", "punished": bool(rng.random() < (.2 if good else .5))})
        games.append({"attacks": rows, "opp": 22 if g < 12 else 9 if g < 21 else None})
    found = outcomes.for_overlay(games)
    levels = [row[0] for row in found["bands"]]
    assert all(v > 0 for v in levels[:3] + levels[10:12]) and all(v < 0 for v in levels[5:8])
    assert levels[16:] == [None, None] and found["bands"][14][3] == 9
    assert list(found["versus"]) == ["22"] and found["versus"]["22"]["games"] == 12      # 9 games are too few
    assert outcomes.for_overlay(games[:4]) is None
    for game in games:                                                       # as often one as the other: about even
        for k, a in enumerate(game["attacks"]):
            a["outcome"], a["punished"] = ("hit", False) if k % 2 else ("whiff", True)
    levels = [row[0] for row in outcomes.by_distance(games)[:12]]
    assert levels.count(0) >= 10 and max(map(abs, levels)) <= 1                # by chance one can look clear


def test_play_style():
    me, op = P(), P()
    op.x[:] = 30
    me.state[60:88], me.age[60:88] = 57, np.arange(1, 29)
    look = lambda: [events.STYLES[r[0]] for r in events.styles(me, op, events.attacks(me, op, 80))]
    assert look() == ["wall"]
    op.state[40:68], op.age[40:68] = 57, np.arange(1, 29)
    assert look() == ["punish"]
    me.x[:32] = 12                                                    # stood closer until just before their attack
    assert look() == ["bait"]


def test_play_style_shares():
    import outcomes
    games = [{"styles": [[0, 1, 0]] * 3 + [[1, 0, 1]] * 7}] * 40
    m = outcomes.play_style(games)
    assert abs(m["wall"][0] - .3) < 1e-9 and m["wall"][4] == 1 and m["in"][5] == 1 and m["bait"][0] == 0
    assert outcomes.play_style(games[:5]) is None


def test_version_is_in_the_changelog():
    import pathlib
    import ranges
    text = pathlib.Path(ranges.__file__).with_name("CHANGELOG.md").read_text(encoding="utf-8")
    assert text.split("**")[1] == ranges.VERSION


def test_old_folder_is_carried_over(tmp_path, monkeypatch):
    import analyze
    old, new = tmp_path / "old", tmp_path / "new"
    (old / "players").mkdir(parents=True)
    (old / "cache" / "x").mkdir(parents=True)
    (old / "ranges.json").write_text("mine")
    (old / "players" / "ABCD-123.json").write_text("old")
    (old / "cache" / "x" / "a.gz").write_text("read")
    (new / "players").mkdir(parents=True)
    (new / "players" / "ABCD-123.json").write_text("newer")
    monkeypatch.setattr(analyze, "OLD_DIR", old)
    monkeypatch.setattr(analyze, "DATA_DIR", new)
    monkeypatch.setattr(analyze, "CACHE", new / "analyzer" / "cache")
    analyze.carry_over()
    analyze.carry_over()                                         # harmless a second time
    assert (new / "ranges.json").read_text() == "mine" and (old / "ranges.json").exists()
    assert (new / "players" / "ABCD-123.json").read_text() == "newer"
    assert (new / "analyzer" / "cache" / "x" / "a.gz").read_text() == "read"


def test_each_matchup_gets_its_own_line():
    import habits
    def mix(*parts):
        return [{**g, "opp": opp, "char": 1} for k, (opp, line, n) in enumerate(parts)
                for g in player_with_line(line, n, seed=k)]
    games = mix((22, 20, 40), (1, 34, 20), (9, 27, 6))
    found = habits.versus(games, habits.decisions(games))
    assert set(found) == {22, 1} and found[22][0] == 40                          # 6 games are too few
    assert abs(found[22][1]["lines"]["commit"][0] - 20) < 3.5 and abs(found[1][1]["lines"]["commit"][0] - 34) < 4.5
    saved = habits.for_overlay(games)
    assert saved["versus"]["22"]["commit"] < saved["commit"] < saved["versus"]["1"]["commit"]
    assert saved["versus"]["1"]["games"] == 20 and saved["versus"]["1"]["bands"]
    same = mix((22, 27, 30), (1, 27, 12))                                        # no difference: none is made up
    found = habits.versus(same, habits.decisions(same))
    assert abs(found[22][1]["lines"]["commit"][0] - found[1][1]["lines"]["commit"][0]) < 3


def test_the_result_is_saved_for_the_overlay(tmp_path, monkeypatch):
    """The whole run, with the reading of replays replaced: nothing but the overlay's file is written."""
    import json
    import analyze
    (tmp_path / "replays").mkdir()
    for k in range(3):
        (tmp_path / "replays" / f"Game_2026010{k + 1}T000000.slp").write_bytes(b"")
    data, said = tmp_path / "data", []
    monkeypatch.setattr(analyze, "DATA_DIR", data)
    monkeypatch.setattr(analyze, "CACHE", data / "analyzer" / "cache")
    monkeypatch.setattr(analyze, "OLD_DIR", tmp_path / "none")
    monkeypatch.setattr(analyze, "find_code", lambda files: "ABCD#123")
    monkeypatch.setattr(analyze, "ProcessPoolExecutor", ThreadPoolExecutor)
    games = [{**g, "char": 1, "opp": 22, "attacks": [], "styles": []} for g in player_with_line(25, 3)]
    monkeypatch.setattr(analyze, "extract", lambda path, code: dict(games[int(path[-13]) % 3]))
    for argv, name in (([], "ranges.json"), (["--code", "WXYZ#9"], "players/WXYZ-9.json")):
        args = analyze.parser().parse_args([str(tmp_path / "replays"), *argv])
        assert analyze.analyse(args, said.append, lambda *_: None) == data / name
        assert json.loads((data / name).read_text())["games"] == 3
    assert "3 singles games" in said and not list(tmp_path.rglob("*.html"))
