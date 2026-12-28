"""照谱读得对不对：弯音、律动字样、力度终点、挤在一行里的休止、分部缩写。要排版软件的在后半，没装 MuseScore 就跳过。python -m pytest tests/test_paper.py"""
import io
import random
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from yue import *                               # noqa: E402,F403
from yue import engrave as G, export as X       # noqa: E402
from yue.readback import proof, read            # noqa: E402
from yue.theory import Key, parse_chord         # noqa: E402

needs = pytest.mark.skipif(not X.musescore(), reason="没装 MuseScore 4")


def paper(s, tmp, name="a", **k):
    """→ (文件, 照谱读到的, [对不上的话])"""
    t, m, _ = G.song_tracks(s)
    p = X.to_musicxml(*G.score_parts(t, m), tmp / f"{name}.musicxml", **k); r = read(p)
    return p, r, [q[2] for q in proof(r, t, m)]


def one(text, src="harmonica", key="E major", at="E4", dyn=None, form=None, **k):
    s = Song("t", idiom="blues", key=key, tempo=100, form=form or f"A:{text.count('|') + 1}"); s.track("h", sf(src), "lead", at=at, **k).play("A", text, dyn=dyn); return s


dyns = lambda r, i=0: [(round(d.beat, 3), d.name or {"cresc": "<", "dim": ">", "stop": "|"}[d.kind]) for d in r.dyns[r.parts[i]]]


# ───────── 弯音 ─────────
@pytest.mark.parametrize("curve,want", [
    ("0 1 .2 1 1 .1", "♯G ↘ G"), ("0 -1 .5 0 1 0", "♯F ↗ G"),                                  # 从上方压下来、从下方推上来
    ("0 0 1 2", "↗ A"), ("0 0 1 -1", "↘ ♯F"), ("0 0 .5 1 1 0", "↗ ♯G，再回"), ("0 0 .5 -1 1 0", "↘ ♯F，再回"),
    ("0 0 .3 1 .6 -1 1 0", "↗ ♯G ↘ ♯F，再回"), ("0 1 1 -1", "♯G ↘ ♯F"),                       # 两头都拐
    ("0 0 .8 .5 1 .5", "↗ 约 50 音分"), ("0 0 .8 -.5 1 -.5", "↘ 约 50 音分"), ("0 .5 .5 0 1 0", "高 50 音分 ↘ G"), ("0 0 1 .1", None)])
def test_bend_says_where_from_and_where_to(tmp_path, curve, want):
    for src in ("harmonica", "overdriven_guitar"):          # 排版软件不画推弦记号，吉他也要写字
        _, r, bad = paper(one(f"b3{{bend {curve}}} - . .", src), tmp_path)
        got = [t[3] for t in r.texts]; assert not bad and got == ([want if src == "harmonica" or want[0] not in "♯高" or "↗ G" in want else "预推 " + want] if want else [])


def test_bend_held_at_a_quarter_tone(tmp_path):
    """停得住的四分之一音写成音符，带四分之一升降号；从上方慢慢滑进来的写“从上落入”"""
    for y, name in ((.5, "G+4"), (-.5, "G-4")):
        _, r, bad = paper(one(f"b3{{bend 0 0 .3 {y} 1 {y}}} - - -"), tmp_path); assert not bad and [n.name for n in r.notes] == ["G4", name] and "slide-start" in r.notes[0].arts
    up = lambda a: read(paper(one(f"3{{{a}}} - . .", "violin"), tmp_path)[0]).notes[0].arts
    assert up("meend 2") == ("plop",) and up("meend -2") == ("scoop",) and up("zhu 1") == ("plop",)


# ───────── 律动字样 ─────────
def blues(form="A:2 D:2 E:2", **k):
    s = Song("t", idiom="blues", key="E major", tempo=100, form=form, **k); s.chords("*", "I7"); return s


def feels(s, tmp):
    p, r, bad = paper(s, tmp); assert not bad, bad[:3]; out = []
    for i, m in enumerate(ET.parse(p).getroot().find("part").findall("measure")):
        out += [(i + 1, w.text.strip()) for w in m.iter("words") if re.search("Shuffle|Swing|Straight", w.text)]
    return out, r


def test_feel_from_a_groove_is_printed(tmp_path):
    """律动来自鼓型、织体、s.feel，和写在 Song(feel=) 里一样要印；中途换了也印，作者自己写过字的不重复"""
    EIGHTHS = "[1 1] [3 3] [5 5] [6 5]"
    s = blues(); d = s.track("d", kit("std"), "drums"); d.play("A E", groove("shuffle")); d.play("D", groove("bo_diddley")); s.track("b", sf("fingered_bass"), "bass", at="E1").play("*", EIGHTHS)
    assert feels(s, tmp_path)[0] == [(1, "Shuffle"), (3, "Straight 16ths"), (5, "Shuffle")]
    s.text("D:1", "Straight 16ths"); assert feels(s, tmp_path)[0] == [(1, "Shuffle"), (3, "Straight 16ths"), (5, "Shuffle")]
    s = blues(feel="swing_auto"); s.feel("D", "straight"); s.tempo("E", 130); s.track("b", sf("fingered_bass"), "bass", at="E1").play("*", EIGHTHS); assert feels(s, tmp_path)[0] == [(1, "Swing"), (3, "Straight 8ths"), (5, "Swing")]
    s = blues(); s.track("p", sf("piano"), "chords", at="E3").play("A", comp("blues_shuffle")); s.track("l", sf("trumpet"), "lead", at="E4").play("D E", "1 2 3 5"); assert feels(s, tmp_path)[0] == [(1, "Shuffle")]      # 后面没有分得出平摇的音
    s = blues(feel="laidback"); s.track("b", sf("fingered_bass"), "bass", at="E1").play("*", EIGHTHS); assert feels(s, tmp_path)[0] == []                      # 微摇写不出来
    s = blues(feel="shuffle"); s.track("b", sf("fingered_bass"), "bass", at="E1").play("*", EIGHTHS); s.track("g", sf("clean_guitar"), "chords", at="E3", feel="straight").play("D", "[. 1] 1 1 1")
    got, r = feels(s, tmp_path); assert got == [(1, "Shuffle")] and [t[1:] for t in r.texts] == [(8.5, 1, "straight 8ths")]                                   # 一条轨自己不一样：写在它自己那一行


# ───────── 力度的终点 ─────────
def test_dynamics_arrive_where_written(tmp_path):
    s = Song("t", idiom="modal", key="C", tempo=90, meter="3+3+2+2+2/8", form="A:2"); g = s.track("g", sf("nylon_guitar"), "chords", at="C4")
    g.play("A:1", ". . . . . . . . . . . [C4 D4 E4]", dyn="p<mf"); g.play("A:2", "G4 - - - - - - - - - - -", dyn="f")
    _, r, bad = paper(s, tmp_path); assert not bad and dyns(r) == [(5.5, "mf"), (6, "f")]                  # 小节末几个音已经到了 mf，下一小节直接 f：不画会读成一路走到 f 的线
    _, r, bad = paper(one("1 . . [2 3 4] | 5 - - -", "nylon_guitar", dyn="p<mf | ff"), tmp_path); assert not bad and dyns(r)[-3:] == [(3.667, "|"), (3.667, "mf"), (4, "ff")]
    _, r, bad = paper(one("1 2 3 4{dim} | - . . . | . . . 5", "flute", dyn="f>p | p | pp"), tmp_path); assert not bad and max(b for b, w in dyns(r) if w == "|") < 5      # 音自己的渐弱止在这个音上，不画过后面的休止
    s = one("1 2 3 5 .", "flute", form="A:1"); s = Song("t", idiom="film", key="C", tempo=60, form="A:2"); s.track("a", sf("violin"), at="C5").play("A", "[. 1] 1 . 3 | . . . 5", dyn="pp<ff | pp"); assert not paper(s, tmp_path)[2]


def test_one_player_several_layers(tmp_path):
    """一人几层：渐强到 ff，一层正响、一层已经歇下的，ff 只印一次；同一处不会叠着写两种力度；一层的线里自己没有音也不卡死"""
    s = Song("t", idiom="modal", key="C", tempo=90, form="A:2"); k = dict(player="吉他", label="吉他")
    s.track("a", sf("nylon_guitar"), "lead", at="C5", **k).play("A", "1 2 3 . | 5 4 3 2", dyn="f<ff | mf<f"); s.track("b", sf("nylon_guitar"), "chords", at="C4", **k).play("A", "1 1 1 [1 1 1] | . . . .", dyn="f<ff | f")
    s.track("c", sf("nylon_guitar"), "bass", at="C3", **k).play("A", ". . . . | 1 - - -", dyn="f"); _, r, bad = paper(s, tmp_path); assert not bad and [w for _, w in dyns(r)].count("ff") == 1


def careless(k):
    """随手写的力度：节奏稀、弱起多、一个人几层，各层的线各走各的"""
    R = random.Random(k); L = ["pp", "p", "mp", "mf", "f", "ff"]; meter = R.choice(["4/4", "4/4", "3/4", "6/8", "3+3+2+2+2/8"]); n = R.choice([3, 4, 6]); beats = {"4/4": 4, "3/4": 3, "6/8": 6}.get(meter, 12)
    s = Song(f"f{k}", idiom=R.choice(["modal", "film", "jazz", "romantic"]), key="C", tempo=90, meter=meter, form=f"A:{n}")
    one_, ins, layers = R.random() < .6, R.choice(["nylon_guitar", "piano", "violin", "flute", "harp", "cello", "clarinet"]), R.choice([1, 1, 2, 3])

    def bar():
        out, late = [], R.random() < .2
        for b in range(beats):
            x, d = 0 if late and b < beats - 1 else R.random(), lambda: R.randint(1, 5)
            out.append("." if x < .25 else "-" if x < .5 and out and out[-1] != "." else f"[{d()} {d()}]" if x < .65 else f"[. {d()}]" if x < .72 else f"[{d()} {d()} {d()}]" if x < .77 and "/4" in meter else str(d()))
        return " ".join(out)

    def dyn():
        a, b = R.randrange(6), R.randrange(6); return L[a] if R.random() < .5 or a == b else L[a] + "<>"[a > b] + L[b]
    share = [dyn() for _ in range(n)]
    for t in range(layers):
        ds = share if R.random() < .5 else [dyn() for _ in range(n)]
        s.track(f"t{t}", sf(ins), ["lead", R.choice(["chords", "counter", "bass"]), "bass"][t], at=(["C4", "G3", "C3"] if ins == "cello" else ["C5", "G4", "C4"])[t], **(dict(player="甲", label="甲") if one_ else {})).play("A", " | ".join(bar() for _ in range(n)), dyn=" | ".join(ds))
    return s


@pytest.mark.parametrize("seed", range(0, 200, 20))
def test_careless_dynamics_read_back(tmp_path, seed):
    for k in range(seed, seed + 20):
        try: p, _, bad = paper(careless(k), tmp_path)
        except X.ExportError: continue                    # 四个声部也排不下的不算
        assert not bad, (k, bad[:3])


# ───────── 自由时值、邻音 ─────────
def free(meter, ev, bars=1, src="vibraphone"):
    s = Song("t", idiom="minimal", key="A mixolydian", tempo=90, meter=meter, form=f"A:{bars} B:1"); v = s.track("v", sf(src), "lead", at="A3"); v.play("A", gen.events(ev, bars)); v.play("B", "1"); return s, v


@pytest.mark.parametrize("ks", [range(7, -1, -1), [24, 22, 21, 19, 17, 16, 14, 12, 10, 9, 7, 5, 4, 2, 0]])
def test_free_timing_is_printed_whole(tmp_path, ks):
    """gen.events 写的自由时值：谱面就近取格，一个音不丢，差不过 .07 拍；本来写得出的节奏照原样印"""
    import math
    t = [math.acos(k / max(ks)) / (math.pi / 2) for k in ks]; s, v = free("12/8", [(a, b - a, str(i % 7 + 1)) for i, (a, b) in enumerate(zip(t, t[1:]))]); _, r, bad = paper(s, tmp_path)
    assert not bad and len(r.notes) == len(v.snotes()) and all(abs(a.beat - b.beat) <= .07 and a.midi == b.midi for a, b in zip(r.notes, v.snotes()))
    s, v = free("4/4", [(k / 5, 1 / 5, "1") for k in range(5)]); _, r, bad = paper(s, tmp_path); assert not bad and [round(n.beat, 3) for n in r.notes[:5]] == [0, .8, 1.6, 2.4, 3.2]


@pytest.mark.parametrize("seed", range(8))
def test_free_timing_any_meter(tmp_path, seed):
    """随手撒的起止，什么拍号都写得出、不丢音；叠到四个声部排不下、同一个音又敲的才截短"""
    from yue.ledger import audit
    r = random.Random(seed); bars = 2; ts = sorted(r.random() * bars for _ in range(20)); ts = [b for a, b in zip([-1, *ts], ts) if b - a > .02]
    s, v = free(["4/4", "12/8", "2+2+3/8", "3/2", "5/4", "3/8", "2+2+2+3/8", "6/8"][seed], [(a, min(r.uniform(.05, .6), bars - a), r.choice("1234567") + r.choice(["", "'", ","])) for a in ts], bars, "piano")
    p, got, bad = paper(s, tmp_path); assert not bad and len(got.notes) == len(v.snotes()) and not [g for g in audit(s, p) if g.kind.startswith("谱")]


def grace_of(key, g, **k):
    s = Song("t", idiom=k.pop("idiom", "classical"), key=key, form="A:1"); s.track("v", sf(k.pop("src", "violin")), "lead", at=k.pop("at", "C4")).play("A", g); return s


def test_auto_neighbour_is_the_note_that_sounds(tmp_path):
    """自动取的邻音：五声里隔着三度就写那个音，不硬写在相邻的字母上；{grace down} 是下邻音"""
    up = lambda *a, **k: [n.grace for n in paper(grace_of(*a, **k), tmp_path)[1].notes if n.grace]
    assert up("D raga megh", "2 5{grace} 5{grace 3} 5{grace down}", idiom="raga", src="bansuri", at="D4") == [("C5",), ("C5",), ("G4",)]
    assert up("D 宫", "3{grace} 5{grace} 6{grace} 1", idiom="chinese", src="dizi", at="D5") == [("A4",), ("B4",), ("D5",)]
    assert up("C harmonic minor", "6{grace} 1{grace down} 1{grace} 1") == [("Bb4",), ("B3",), ("D4",)]


def test_ornament_accidentals(tmp_path):
    """颤音、波音、回音的邻音不在调号里就写临时记号，移调谱上跟着移；隔着三度、差四分之一音的写成字；调号里有的中立音不另写"""
    def got(*a, transposed=False, **k): return [([x for x in n.arts if x[:6] in ("above-", "below-")], n.words) for n in paper(grace_of(*a, **k), tmp_path, transposed=transposed)[1].notes]
    assert got("C harmonic minor", "7{trill} 1{mordent_down} 1{turn_up} 1{trill 1}") == [([], ()), (["below-natural"], ()), (["below-natural"], ()), (["above-flat"], ())]
    assert got("F", "3{trill 2} - 3 -", src="alto_sax")[0][0] == ["above-natural"] and got("F", "3{trill 2} - 3 -", src="alto_sax", transposed=True)[0][0] == ["above-sharp"]
    assert got("G 清乐宫", "3{trill 3} - 3{trill 1.5} -", idiom="chinese") == [([], ("上邻音隔小三度",)), ([], ("上邻音隔 150 音分",))]
    assert got("D bayati", "1{trill} 2{trill} 3{mordent_down} 1", idiom="maqam", src="oud", at="D3") == [([], ())] * 4


@needs
def test_ornament_accidentals_reach_the_pdf(tmp_path):
    """MuseScore 读谱时会丢掉颤音旁的临时记号：排出来要有，漏了对账要说"""
    s = Song("t", idiom="maqam", key="Ab hijaz_kar", tempo=60, form="A:2 B:4 C:1"); s.track("cl", sf("clarinet"), "lead", at="Ab4").play("A", "A4 7,{trill 2} 7,{trill 2} 7,{trill} | 7,{mordent_up 2} 1{mordent_down} 7,{turn_down} -").play("C", "7,{trill 2} - - -")
    s.track("vn", sf("violin"), "counter", at="Ab4").play("A", [P("5{trill 1} - 5 - | 4 - - -"), P("1{trill 2} - 1{trill 1} - | 7,{trill 2} - - -")]).play("B", "1 - - -"); t, m, _ = G.song_tracks(s); st, m = G.score_parts(t, m)
    ps = [X.to_musicxml(st, m, tmp_path / "all.musicxml"), *(X.to_musicxml([q], m, tmp_path / f"{i}.musicxml", transposed=True) for i, q in enumerate(st))]; assert any("<multiple-rest" in p.read_text("utf-8") for p in ps)      # 分谱里歇着的几小节并成一条，后面的记号照样落在自己的音上
    assert "accidental-mark" in ps[0].read_text("utf-8") and X.typeset(ps) == []
    keep, X._aided = X._aided, lambda bar, row, b: b
    try: assert any("above-natural" in w for w in X.typeset(ps[:1]))
    finally: X._aided = keep


# ───────── 休止、名字、和弦 ─────────
def test_third_voice_entering_late(tmp_path):
    """大谱表一行挤着三个声部，第三个从小节后半进来：前面空着的拍子说得清"""
    s = Song("t", idiom="romantic", key="F major", tempo="q.=36", meter="6/8", form="A:2"); pf = lambda n, role, at, **k: s.track(n, sf("piano"), role, at=at, player="钢琴", **k)
    pf("sop", "lead", "F4").play("A", "1 - 3 5 - - | 1 - - - - -"); pf("ten", "counter", "F3").play("A:1", ". . . 3 2 -"); pf("mid", "arp", "F3", pedal="chord").play("A", ". . (A3 C4) . (Bb3 D4) - | . . (A3 C4) - (A3 C4) -"); pf("bell", "bass", "F2", pedal="chord").play("A", "F2 - - - - -")
    s.chords("A", "I"); assert not paper(s, tmp_path)[2]


def test_rest_printed_when_a_voice_stops_early(tmp_path):
    """连着几小节的几个声部里，有一小节只剩两个：先收住的那个末拍要印休止"""
    s = Song("t", idiom="film", key="Bb lydian", tempo=72, form="S:2 A:4"); v = s.track("lt", sf("violin"), "texture", at="G3", players=4, art="harmonic 4; novib")
    v.play("S", ["E5 - - - | - - - -", ". A4 - - | - - - -", ". . D4 - | - - - -", ". . . G3 | - - - -"], dyn="pp")
    v.play("A", ["- - - - | - - - . | E5 - - - | - - - .", "- - - - | - - - . | . . . . | A4 - - -", "- - - - | - - - - | - - - . | D4 - - -", "- - - - | - - - . | . . . . | . . . ."], dyn="pp")
    p, r, bad = paper(s, tmp_path); assert not bad and [n.findtext("duration") for n in ET.parse(p).getroot().findall("part/measure")[4].findall("note") if n.find("rest") is not None and n.get("print-object") != "no"]


def test_abbreviations_keep_the_number(tmp_path):
    for a, b in {"中音萨克斯二": "中萨二", "长笛 2、3": "长笛 2,3", "圆号 1、3": "圆号 1,3", "第一小提琴": "一提", "二胡": "二胡", "三弦": "三弦", "二胡一": "二胡一", "小提琴泛音": "小提泛音", "Violin II": "Violin II", "单簧管 12": "单簧 12", "钢琴甲": "钢琴甲", "MIDI": "MIDI"}.items(): assert G._short(a) == b
    s = Song("t", idiom="jazz", key="C", tempo=120, form="A:2")
    for i, (l, k) in enumerate((("中音萨克斯一", "alto_sax"), ("中音萨克斯二", "alto_sax"), ("小号三", "trumpet"), ("小号三（弱音器）", "trumpet"), ("圆号 2、4", "french_horn"))): s.track(f"a{i}", sf(k), "counter", at="C5", label=l, **(dict(players=2) if "、" in l else dict(player=l))).play("A", "1 2 3 5")
    for i in (1, 2): s.track(f"h{i}", sf("french_horn"), "counter", at="C4", players=2).play("A", "1 2 3 5")
    ps = G.score_parts(*G.song_tracks(s)[:2])[0]; ab = [x["abbr"] for x in ps]; assert len(set(ab)) == len(ab), ab
    assert {x["name"]: x["abbr"] for x in ps} == {"中音萨克斯一": "中萨一", "中音萨克斯二": "中萨二", "小号三": "小号三", "小号三（弱音器）": "小号三（弱音器）", "圆号 2、4": "圆号 2,4", "圆号 I、II": "圆号 I,II", "圆号 III、IV": "圆号 III,IV"}      # 作者编过号的不再编一遍


CHORDS = """C Cm C5 C6 C69 C7 C9 C11 C13 Cmaj7 Cmaj9 Cmaj11 Cmaj13 Cmaj7#11 Cmaj7#5 Cmaj9#11 Cm6 Cm69 Cm7 Cm9 Cm11 Cm13 Cmmaj7 Cmmaj9 Cm7b5 Cm9b5 Cdim Cdim7 Cø7 Co7 Caug C+7 C+maj7 Csus2 Csus4 Csus24 C7sus4 C9sus4
 C13sus4 C7susb9 Cmaj7sus4 C7sus C7b9 C7#9 C7b5 C7#5 C7b13 C7#11 C13b9 C13#9 C13#11 C13b9#11 C7alt C7alt#11 Cadd6 Cadd9 Cmadd9 Cadd11 Cadd#11 C7add13 C7b9b13 C7b9#9 C7#9#5 C7#9b13 C7b9#11 C9#5 C9b13 Cmaj7no3 C7no5 CΔ9 C-7 C6add9
 Eb13b9 F#7alt Bb7(b9,b13) Bm7b5/F C7/Bb E7alt/B Ebm(maj7)/Gb B7b9/D#""".split()


@needs
def test_chord_symbols_printed_as_written(tmp_path):
    """本工具认得的和弦种类逐个排一遍：PDF 上印的字就是写下的字。总谱和移调分谱都看"""
    cs = [parse_chord(c, Key.parse("C")) for c in CHORDS]; n = len(cs); meta = dict(chords=[(4.0 * i, c) for i, c in enumerate(cs)], _end=4.0 * n)
    ps = [X.to_musicxml([dict(name="a", gm_program=65, measured=[(4.0 * i + k, 1.0, ["C5"], .6, []) for i in range(n) for k in range(4)])], meta, tmp_path / f"{t}.musicxml", transposed=t) for t in (False, True)]
    assert not X.typeset(ps); pymupdf = pytest.importorskip("pymupdf"); acc = {0xe260: "b", 0xe262: "#", 0xed60: "b", 0xed62: "#", 0x266d: "b", 0x266f: "#", 0xe870: "o", 0xe872: "+", 0xe873: "Δ", 0xe874: "-", 0xe871: "ø"}
    for p in ps[:1]:
        page = "".join(re.sub(r"\s", "", "".join(acc.get(c[0], chr(c[0])) for s in g.get_texttrace() if not (s["font"].endswith("Leland") and c_only(s)) for c in s["chars"])) for g in pymupdf.open(p.with_suffix(".pdf")))
        for bad in ("add13", "no3b"): assert page.count(bad) == sum(c.count(bad) for c in CHORDS), bad
        assert page.count("7alt") == sum("7alt" in c for c in CHORDS) and page.count("13b9") == sum("13b9" in c for c in CHORDS) and "7b9add13" not in page
    import zipfile
    for p in ps:
        z = tmp_path / f"{p.stem}.mscz"; X._run([(p, [z])]); X._dress(z, p)
        with zipfile.ZipFile(z) as q: d = q.read(next(f for f in q.namelist() if f.endswith(".mscx"))).decode("utf-8")
        got = [h.findtext(".//name") or "" for h in ET.fromstring(d).iter("Harmony")]; want = [re.sub(r"^[A-G][#b]?|/[A-G][#b]?$", "", c) for c in CHORDS]
        assert got == want, [x for x in zip(want, got) if x[0] != x[1]][:5]


def c_only(s): return all(0xe000 <= c[0] < 0xe260 or 0xe270 < c[0] for c in s["chars"])


# ───────── 版面 ─────────
@needs
@pytest.mark.parametrize("n", [27, 45])
def test_score_starts_on_page_one(tmp_path, n):
    """行数再多，首页也有谱，谱也不伸出纸外"""
    import matplotlib.image as im
    s = Song("t", idiom="film", key="C major", tempo=80, form="A:8")
    for i in range(n): s.track(f"t{i}", sf("clarinet"), "counter", at="C4", label=f"单簧管 {i + 1}").play("A", "1 2 3 1 | 2 - 1 - | 3 2 1 2 | 1 - - -", dyn="p<f | mf")
    p = paper(s, tmp_path)[0]; assert not X.typeset([p], png=True, dpi=40)
    for i, f in enumerate(sorted(tmp_path.glob("a-*.png"))):
        a = im.imread(f); ink = (a[..., 3] if a.shape[-1] == 4 else 1 - a[..., :3].min(-1)) * (a[..., :3].min(-1) < .6) > .2; rows = ink.any(1).nonzero()[0] / len(a)
        assert rows.max() < .98 and (i or ((rows > .3) & (rows < .9)).sum() > .3 * len(a)), (n, i, rows.max())


GLYPH = {**{c: "符头" for c in range(0xe0a0, 0xe0ff)}, **{c: "休止" for c in range(0xe4e3, 0xe4ee)}, **{c: "力度" for c in range(0xe520, 0xe54a)}}


def overlaps(pdf):
    """PDF 上哪些符头、休止、力度字压在一起（按字形外框）"""
    pymupdf = pytest.importorskip("pymupdf"); from fontTools.ttLib import TTFont; out = []; d = pymupdf.open(pdf)
    for g in d:
        q = []
        for f in g.get_fonts():
            if f[3].split("+")[-1] != "Leland": continue
            t = TTFont(io.BytesIO(d.extract_font(f[0])[3])); shape, names, u = t["glyf"], t.getGlyphOrder(), t["head"].unitsPerEm
            for s in g.get_texttrace():
                if s["font"].split("+")[-1] == "Leland":
                    k = s["size"] / u; q += [(GLYPH[c], x + (b := shape[names[i]]).xMin * k, y - b.yMax * k, x + b.xMax * k, y - b.yMin * k) for c, i, (x, y), _ in s["chars"] if c in GLYPH]
        for i, a in enumerate(q):
            for b in q[i + 1:]:
                w, h = min(a[3], b[3]) - max(a[1], b[1]), min(a[4], b[4]) - max(a[2], b[2])
                if {a[0], b[0]} in ({"符头", "休止"}, {"力度"}, {"休止"}) and w > 0 and h > 0 and w * h > .3 * min((z[3] - z[1]) * (z[4] - z[2]) for z in (a, b)): out.append((a[0], b[0], round(a[1]), round(a[2])))
    return out


@needs
def test_layers_on_one_staff_stay_legible(tmp_path):
    """吉他一行谱写三四层：休止不压在别的声部的音头上，同一刻两层不同的力度上下错开"""
    s = Song("t", idiom="modal", key="F# phrygian", tempo=100, meter="3+3+2+2+2/8", form="A:4"); k = dict(player="吉他", label="吉他")
    s.track("canto", sf("nylon_guitar"), "lead", at="F#4", **k).play("A", "2 - 7, 3 - 2 7, - 2 - 1 - | 2 - 7, 3 - 4 5 - 6 - 5 - | 6 - 4 5 - 3 4 - 3 - 2 - | 3 - 2 4 - 3 2 - - - 1 -", dyn="mp<mf")
    s.track("aire", sf("nylon_guitar"), "arp", at="F#3", **k).play("A", ". B3 . . G3 . . . . G3 . B3", dyn="p"); s.track("bajo", sf("nylon_guitar"), "bass", at="F#2", **k).play("A", "D3 - - C#3 - - B2 - - - A2 - | G2 - - C3 - - - - F#2 - . C3", dyn="mp | mp | mp | mp<f")
    s.track("rasg", sf("nylon_guitar"), "chords", at="F#3", **k).play("A:4", ". . . . . . . . . . . (A3 D4)", dyn="mf")
    p, r, bad = paper(s, tmp_path); assert not bad and not X.typeset([p]) and {"f", "mf"} <= {w for b, w in dyns(r) if b == 23.5}; assert not (hit := overlaps(p.with_suffix(".pdf"))), hit


def test_two_home_made_drums(tmp_path):
    """一条鼓轨里放两件自己起名的：各印各的位置，照谱读回来对得上"""
    n = synth([{"osc": "noise", "env": {"a": .5, "d": 1, "s": 0}}]); s = Song("t", idiom="film", key="C", tempo=90, form="A:2")
    s.track("w", kit("std", up=n, down=n), "perc").play("A", {"up": "x . . .", "down": ". . x .", "kick": "x . x ."}); p, r, bad = paper(s, tmp_path); assert not bad
    at = [(e.findtext("unpitched/display-step"), e.findtext("unpitched/display-octave"), e.findtext("notehead")) for e in ET.parse(p).getroot().iter("note") if e.find("unpitched") is not None]; assert len(set(at)) == 3
