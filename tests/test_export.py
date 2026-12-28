"""导出的已知答案：每条都是能照着教科书核对的小例子。python tests/test_export.py [--图]（有 MuseScore 时另排一张总图）"""
import os
import re
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from fractions import Fraction as F
from pathlib import Path

import mido
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from yue import export as X                     # noqa: E402
from yue import readback as R                   # noqa: E402
from yue.ir import Note, SNote, curve, sample_curve    # noqa: E402
from yue.kit import kit                         # noqa: E402
from yue.sampler import sf                      # noqa: E402
from yue.grid import YueError                   # noqa: E402
from yue.song import Song                       # noqa: E402
from yue.theory import Key, parse_chord         # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="yue_export_"))
SHORT = {"whole": "w", "half": "h", "quarter": "q", "eighth": "e", "16th": "s", "32nd": "t", "64th": "x", "breve": "W"}


def xml(tracks, meta=None, **k):
    return ET.parse(X.to_musicxml(tracks, meta or {}, TMP / "a.musicxml", **k)).getroot()


def rhythm(*durs, meter="4/4", nested=False):
    """时值（负数为休止）→ 符面：[ ] 一组符尾，~ 连音线，n:m( ) 连音，r 休止，R 整小节休止"""
    p, rows = F(0), []
    for d in map(F, durs):
        if d > 0: rows.append((p, d, ["C5"], .6, []))
        p += abs(d)
    r = xml([dict(name="a", gm_program=73, measured=rows)], {"meters": [(0, meter)], "_end": p}, nested=nested)
    out = []
    for m in r.iter("measure"):
        s = ""
        for n in m.findall("note"):
            t = SHORT.get(n.findtext("type"), "") + "." * len(n.findall("dot"))
            if n.find("rest") is not None: t = "R" if n.find("rest").get("measure") else "r" + t
            if n.find("tie[@type='start']") is not None: t += "~"
            b = n.findtext("beam[@number='1']")
            for q in reversed(n.findall("notations/tuplet[@type='start']")):
                a, z = (q.findtext("tuplet-actual/tuplet-number"), q.findtext("tuplet-normal/tuplet-number")) if len(q) else (n.findtext("time-modification/actual-notes"), n.findtext("time-modification/normal-notes"))
                t = f"{a}:{z}({t}"
            t += ")" * len(n.findall("notations/tuplet[@type='stop']"))
            s += ("[" if b == "begin" else "") + t + ("] " if b == "end" else " ")
        out.append(s.strip())
    return " | ".join(out)


def names(root, part=0):
    out = []
    for n in root.findall("part")[part].iter("note"):
        if n.find("pitch") is not None and n.find("tie[@type='stop']") is None and n.find("grace") is None:
            out.append(n.findtext("pitch/step") + {None: "", "1": "#", "-1": "b", "2": "##", "-2": "bb", "0.5": "+", "-0.5": "-"}[n.findtext("pitch/alter")] + n.findtext("pitch/octave"))
    return " ".join(out)


def song(key="C", meter="4/4", idiom="pop", tempo=100, form="A:1", chords="I", **k):
    s = Song("例", idiom=idiom, key=key, meter=meter, tempo=tempo, form=form, human=0, **k)
    if chords: s.chords("*", chords)
    return s


def score(s, transposed=False, **k):
    t, m, _ = X.song_tracks(s)
    t, m = X.score_parts(t, m)
    return xml(t, m, transposed=transposed, **k)


def line(text, src="flute", role="lead", at="C5", transposed=False, art=None, dyn=None, lyrics=None, **k):
    s = song(**k)
    s.track("a", sf(src), role, at=at).play("A", text, art=art, dyn=dyn, lyrics=lyrics)
    return score(s, transposed)


CASES = []


def case(name):
    def deco(f): CASES.append((name, f)); return f
    return deco


def eq(got, want): assert got == want, f"\n   得到 {got}\n   应为 {want}"


# ── 节奏 ──
@case("连音按音型总长取格")
def _():
    T = "2/3"
    eq(rhythm(T, T, T, T, T, T), "3:2(q q q) 3:2(q q q)")
    eq(rhythm(*["1/3"] * 6, 2), "[3:2(e e e)] [3:2(e e e)] h")
    eq(rhythm(*["1/6"] * 6, 3), "[6:4(s s s s s s)] h.")
    eq(rhythm(*["2/5"] * 5, 2), "[5:4(e e e e e)] h")
    eq(rhythm(*["4/3"] * 3), "3:2(h h h)")
    eq(rhythm(*["4/7"] * 7), "7:4(q q q q q q q)")
    eq(rhythm(T, "1/3", T, "1/3", 2), "3:2(q e) 3:2(q e) h")
    eq(rhythm("1/3", "1/3", "10/3"), "[3:2(e e e~)] h.")
    eq(rhythm(*["3/5"] * 5, meter="3/4"), "5:3(q q q q q)")


@case("嵌套连音：照写，或摊平成等值的九连音")
def _():
    d = ("2/3", "2/9", "2/9", "2/9", "2/3", 2)
    eq(rhythm(*d, nested=True), "3:2(q [3:2(e e e)] q) h")
    eq(rhythm(*d), "[9:8(e. s s s e.)] h")


@case("4/4 中线：切分拆成连音线，惯用写法不拆")
def _():
    eq(rhythm(".5", 1, 1, 1, ".5"), "e q e~ e q e")
    eq(rhythm(1, 2, 1), "q h q")
    eq(rhythm(1, "3/2", "3/2"), "q q~ e q.")
    eq(rhythm("3/2", "3/2", 1), "q. e~ q q")
    eq(rhythm(".5", 2, "3/2"), "e q.~ e q.")
    eq(rhythm("7/4", ".25", 2), "q.. s h")
    eq(rhythm(1, "7/4", ".25", 1), "q q~ [e. s] q")
    eq(rhythm(4, 4), "w | w")
    eq(rhythm(3, 3, 2), "h. q~ | h h")


@case("复拍子：拍点处拆开，二连四连写附点")
def _():
    eq(rhythm(2, 1, meter="6/8"), "q.~ e q")
    eq(rhythm(1, 1, 1, meter="6/8"), "q e~ e q")
    eq(rhythm("3/4", "3/4", "3/2", meter="6/8"), "[e. e.] q.")
    eq(rhythm(*["3/8"] * 4, "3/2", meter="6/8"), "[s. s. s. s.] q.")
    eq(rhythm("3/2", 3, "3/2", meter="12/8"), "q. h. q.")
    eq(rhythm("9/2", meter="9/8"), "h.~ q.")


@case("加法拍与五拍子露出分组线")
def _():
    eq(rhythm("7/2", meter="2+2+3/8"), "h~ q.")
    eq(rhythm(1, 1, ".5", meter="3+2/8"), "q e~ [e e]")
    eq(rhythm(5, meter="5/4"), "h.~ h")
    eq(rhythm(2, 2, 2, meter="6/4"), "h q~ q h")


@case("休止不跨中线，三拍子不写二分休止")
def _():
    eq(rhythm(1, -2, 1), "q rq rq q")
    eq(rhythm(1, -3), "q rq rh")
    eq(rhythm(1, -2, meter="3/4"), "q rq rq")
    eq(rhythm(-1, ".5", ".5", -1, meter="6/8"), "rq e e re re")
    eq(rhythm(4, -4), "w | R")


@case("连尾按拍号分组")
def _():
    eq(rhythm(*[".5"] * 8), "[e e e e] [e e e e]")
    eq(rhythm(*[".5"] * 6, meter="3/4"), "[e e] [e e] [e e]")
    eq(rhythm(*[".5"] * 6, meter="6/8"), "[e e e] [e e e]")
    eq(rhythm(*[".5"] * 7, meter="2+2+3/8"), "[e e] [e e] [e e e]")
    eq(rhythm(*[".5"] * 7, meter="3+2+2/8"), "[e e e] [e e] [e e]")
    eq(rhythm(*[".5"] * 3, meter="3/8"), "[e e e]")
    eq(rhythm(*[".5"] * 8, meter="2/2"), "[e e e e] [e e e e]")
    eq(rhythm(".5", ".25", ".25", ".5", ".5", 2), "[e s s] [e e] h")


# ── 音名与调号 ──
@case("音名随级数，不随 MIDI 猜")
def _():
    eq(names(line("1 #5 6 #4")), "C5 G#5 A5 F#5")
    eq(names(line("1 b6 5 b3")), "C5 Ab5 G5 Eb5")
    eq(names(line("1 #4 5 3", key="A minor", at="A4")), "A4 D#5 E5 C5")
    eq(names(line("1 7 1' #4", key="F# major", at="F#4")), "F#4 E#5 F#5 B#4")
    eq(names(line("Cb5 B#4 F##5 Ebb5")), "Cb5 B#4 F##5 Ebb5")


@case("和弦音按几度拼写")
def _():
    s = song(chords="V7/vi V7/iii viio7/V V7b9")
    s.track("a", sf("grand_piano"), "chords", at="C4").play("A", "h3 h3 h7 h9")
    got = re.sub(r"\d", "", names(score(s))).split()
    eq(got, ["G#", "D#", "Eb", "Ab"])


@case("任何音阶都有调号")
def _():
    want = {"C": 0, "A minor": 0, "Eb": -3, "F# minor": 3, "D dorian": 0, "E phrygian": 0, "F lydian": 0, "G mixolydian": 0,
            "A harmonic_minor": 0, "A melodic_minor": 0, "G harmonic_minor": -2, "C 宫": 0, "D 商": 0, "E 角": 0, "G 徵": 0, "A 羽": 0, "D 宫": 2, "D 徵": 1,
            "C 雅乐宫": 0, "C 燕乐宫": 0, "G 清乐徵": 0, "D phrygian_dominant": -2, "C blues": -3, "C whole_tone": 0, "C chromatic": 0, "C bhairav": 0,
            "D miyako_bushi": -2, "A hirajoshi": 0, "C rast": 0, "C lydian": 1, "C hungarian_minor": -3, "E yo": None}
    for k, f in want.items():
        got = X.signature(Key.parse(k))[0]
        assert f is None or got == f, f"{k}：得到 {got}，应为 {f}"
    eq(X.signature(Key.parse("G# major")), (-4, "major", 1))
    for sc in __import__("yue.theory", fromlist=["x"]).SCALES:
        assert abs(X.signature(Key.parse("Bb " + sc))[0]) <= 7, sc


@case("中途换调，调号与音名都换；升降号太多时换同音异名")
def _():
    s = song(form="A:1 B:1", chords=None); s.key("B", "Eb major")
    s.track("a", sf("flute"), at="C5").play("*", "1 4 7 1")
    r = score(s)
    eq([k.text for k in r.iter("fifths")], ["0", "-3"])
    eq(names(r), "C5 F5 B5 C5 Eb5 Ab5 D6 Eb5")
    eq(names(line("1 3 7 1", key="G# major", at="G#4")), "Ab4 C5 G5 Ab4")


@case("临时记号：同小节一次，回原音加括号提示")
def _():
    r = line("#4 #4 5 1 | 4 1 1 1", form="A:2")
    eq([(n.findtext("pitch/step"), n.findtext("accidental"), n.find("accidental").get("parentheses")) for n in r.iter("note") if n.find("accidental") is not None], [("F", "sharp", None), ("F", "natural", "yes")])


@case("四分之一音")
def _(): eq(names(line("1 3 7 1", key="C rast", chords=None)), "C5 E-5 B-5 C5")


# ── 和弦 ──
@case("和弦写成标准符号：种类、根音、低音、延伸")
def _():
    def h(tok, key="A minor"):
        c = X._harmony(parse_chord(tok, Key.parse(key)), "x")
        d = " ".join(g.findtext("degree-type")[:3] + g.findtext("degree-value") + "/" + g.findtext("degree-alter") for g in c.findall("degree"))
        nm = lambda t: (c.findtext(f"{t}/{t}-step") or "") + {None: "", "1": "#", "-1": "b"}[c.findtext(f"{t}/{t}-alter")]
        return " ".join(x for x in (nm("root"), c.findtext("kind"), nm("bass") and "/" + nm("bass"), d) if x)
    for tok, want in {"V7": "E dominant", "V/3": "E major /G#", "viio7": "G# diminished-seventh", "bVII7#11": "G dominant add11/1", "V7b9": "E dominant add9/-1",
                      "iiø7": "B half-diminished", "imaj7": "A major-minor", "V7sus4": "E suspended-fourth add7/0", "iv9": "D minor-ninth"}.items(): eq(h(tok), want)
    for tok, want in {"Cmaj13": "C major-13th", "C13#11": "C dominant-13th add11/1", "C6": "C major-sixth", "C69": "C major-sixth add9/0", "C7#5": "C dominant alt5/1", "C7alt": "C other", "C13b9": "C dominant-13th alt9/-1", "C7b9b13": "C dominant add9/-1 add13/-1", "C11": "C dominant-11th", "Caug": "C augmented", "Cdim7": "C diminished-seventh",
                      "C7b5": "C dominant alt5/-1", "Cadd9": "C major add9/0", "C5": "C power", "Csus2": "C suspended-second", "Bbm7b5/E": "Bb half-diminished /E", "C/D": "C major /D"}.items(): eq(h(tok, "C"), want)


@case("罗马数字不进乐谱，调号不因和弦丢失")
def _():
    r = line("1 3 5 7", key="A major", at="A4", chords="I V7")
    eq([c.findtext("root/root-step") + c.find("kind").get("text") for c in r.iter("harmony")], ["A", "E7"])
    eq(next(r.iter("fifths")).text, "3")


# ── 移调 ──
@case("移调分谱：写谱音、调号、和弦一起移")
def _():
    r = line("1 2 3 1", src="clarinet", transposed=True)
    eq(names(r), "D5 E5 F#5 D5"); eq(next(r.iter("fifths")).text, "2"); eq(r.findtext(".//transpose/chromatic"), "-2"); eq(r.findtext(".//harmony/root/root-step"), "D")
    eq(names(line("1 2 3 1", src="french_horn", at="C4", transposed=True)), "G4 A4 B4 G4")
    eq(names(line("1 2 3 1", src="alto_sax", transposed=True)), "A5 B5 C#6 A5")
    eq(names(line("1 2 3 1", src="tenor_sax", at="C4", transposed=True)), "D5 E5 F#5 D5")
    r = line("1 2 3 7", src="alto_sax", key="F# major", at="F#4", transposed=True)
    eq((next(r.iter("fifths")).text, names(r)), ("-3", "Eb5 F5 G5 D6"))
    eq(names(line("1 2 3 1", src="clarinet")), "C5 D5 E5 C5")


@case("八度移调乐器：总谱里也按习惯的八度写")
def _():
    for src, at, want, o in (("contrabass", "C2", "C3", "-1"), ("nylon_guitar", "C3", "C4", "-1"), ("piccolo", "C6", "C5", "1"), ("glockenspiel", "C7", "C5", "2")):
        r = line("1 1 1 1", src=src, at=at)
        eq((names(r).split()[0], r.findtext(".//transpose/octave-change")), (want, o))


@case("谱号：中提琴中音谱号，大提琴高把位换谱号")
def _():
    clefs = lambda r: [c.findtext("sign") + (c.findtext("line") or "") for c in r.iter("clef")]
    eq(clefs(line("1 2 3 1", src="viola", at="C4")), ["C3"])
    got = clefs(line("1 2 3 1 | 1' 2' 3' 5' | 5' 4' 3' 2' | 1 2 3 1", src="cello", at="C3", form="A:4"))
    eq((got[0], got[-1], len(got)), ("F4", "F4", 3))


# ── 记号 ──
@case("装饰音与演奏法")
def _():
    tags = lambda r, g: [x.tag for o in r.iter(g) for x in o]
    eq(tags(line("1{mordent_up} 1{mordent_down} 1{turn_up} 1{turn_down}"), "ornaments"), ["inverted-mordent", "mordent", "turn", "inverted-turn"])
    eq(tags(line("1{stacc} 1{accent} 1{tenuto} 1{marcato}"), "articulations"), ["staccato", "accent", "tenuto", "strong-accent"])
    m = X.from_snotes([SNote(0, 1, 64, key=Key.parse("C"), dia=30, marks=[("trill", [2.0])]), SNote(1, 1, 64, key=Key.parse("C"), dia=30, marks=[("trill", [])])])
    eq([r[4] for r in m], [["trill:#"], ["trill"]])
    eq(X.from_snotes([SNote(0, 1, 60, key=Key.parse("C"), dia=28, marks=[("grace", [])])])[0][4], ["acciaccatura:D4"])


@case("连线成对，乐句处断开；同音相连是延音线")
def _():
    r = line("1~ 2~ 3 4 | 1~ 1 3~ 4", form="A:2")
    eq([(s.get("type"), s.get("number")) for s in r.iter("slur")], [("start", "1"), ("stop", "1"), ("start", "2"), ("stop", "2")])
    eq(names(r), "C5 D5 E5 F5 C5 E5 F5")
    r = line("1 2 3 4 || 5 4 3 2", form="A:2", art="legato")
    eq([s.get("type") for s in r.iter("slur")], ["start", "stop"] * 2)


@case("力度与渐强渐弱照谱写")
def _():
    r = line("1 2 3 4 | 5 4 3 2 | 1 1 1 1", form="A:3", dyn="p<f | f>p | mf")
    got = [(x[0].tag if x.tag == "dynamics" else x.get("type")) for x in r.iter() if x.tag in ("dynamics", "wedge")]
    eq(got, ["p", "crescendo", "stop", "f", "diminuendo", "stop", "p", "mf"])


@case("歌词：中文逐字，英文分音节，一字多音")
def _():
    r = line("1 2 3~ 4 | 1 2 3~ 4", src="choir_aahs", role="voice", at="C4", form="A:2", lyrics="月亮代 hel- lo you")
    eq([(l.findtext("syllabic"), l.findtext("text"), (l.find("extend").get("type") if l.find("extend") is not None else None)) for l in r.iter("lyric")],
       [("single", "月", None), ("single", "亮", None), ("single", "代", "start"), (None, None, "stop"), ("begin", "hel", None), ("end", "lo", None), ("single", "you", "start"), (None, None, "stop")])


@case("速度记号用写的音符；延长号；排练号；反复")
def _():
    s = song(meter="6/8", tempo="q.=60", form="A:1 B:1", loop=True, chords=None); s.hold("B", 1)
    s.track("a", sf("flute"), at="C5").play("*", "1 2 3 4 5 6")
    r = score(s)
    m = next(r.iter("metronome")); eq((m.findtext("beat-unit"), m.find("beat-unit-dot") is not None, m.findtext("per-minute")), ("quarter", True, "60"))
    eq(next(r.iter("sound")).get("tempo"), "90")
    eq([x.text for x in r.iter("rehearsal")], ["A", "B"]); eq([x.get("direction") for x in r.iter("repeat")], ["forward", "backward"])
    eq([n.findtext("pitch/step") for n in r.iter("note") if n.find("notations/fermata") is not None], ["C"])
    s = song(meter="2/2", tempo="h=72"); s.track("a", sf("flute"), at="C5").play("*", "1 2 3 4")
    eq((next(score(s).iter("metronome")).findtext("beat-unit"), next(score(s).iter("per-minute")).text), ("half", "72"))


@case("弱起写成不完全小节")
def _():
    s = song(form="p:1 A:2", chords=None); s.track("a", sf("flute"), at="C5").play("A", "1 2 3 4", pickup=". . . 5,")
    ms = score(s).find("part").findall("measure")
    eq([(m.get("number"), m.get("implicit"), len(m.findall("note"))) for m in ms], [("0", "yes", 1), ("1", None, 4), ("2", None, 4)])


@case("鼓谱：手脚两声部，短击写满到拍")
def _():
    s = song(); s.track("d", kit("std"), "drums").play("A", {"hat": "x.x.x.x.x.x.x.x.", "snare": "....x.......x...", "kick": "x.......x.x....."})
    r = score(s)
    v = lambda k: [n.findtext("type") if n.find("rest") is None else "r" for n in r.iter("note") if n.findtext("voice") == k and n.find("chord") is None]
    eq(v("1"), ["eighth"] * 8); eq([x for x in v("2") if x != "r"], ["quarter", "eighth", "eighth"])


@case("拨奏在 MIDI 里换音色，踏板有 CC64")
def _():
    s = song(chords="I IV"); s.track("v", sf("violin"), at="G4").play("A", "1{pizz} 2{pizz} 3 4")
    s.track("p", sf("grand_piano"), "chords", at="C4", pedal="chord").play("A", "x x x x")
    t, m, _ = X.song_tracks(s); f = mido.MidiFile(X.to_midi(t, m, TMP / "a.mid"))
    pc = [q.program for q in f.tracks[1] if q.type == "program_change"]; eq(pc[-2:], [45, 40])
    eq([q.value for q in f.tracks[2] if q.type == "control_change" and q.control == 64], [127, 0, 127, 0])


@case("总谱读回与演奏的音一致")
def _():
    s = song(key="Eb major", form="A:2 B:2", chords="I | vi7 V7/V | V7 | I")
    s.track("a", sf("alto_sax"), at="Eb4").play("*", "1 [2 3] [1 2 3]@2 | 5 - [- 4] 3", dyn="p<f")
    s.track("p", sf("grand_piano"), "chords", at="Eb3", pedal="chord").play("*", "(1 5) x x x")
    for tr in (False, True):
        t, m, _ = X.song_tracks(s); back, _m = X.from_musicxml(X.to_musicxml(t, m, TMP / "a.musicxml", transposed=tr))
        for a, b in zip(t, back):
            f = lambda q: sorted((round(float(s), 4), round(float(d), 4), round(X.midi_of(p), 1)) for s, d, ps, *_ in q["measured"] for p in ps)
            eq(f(b), f(a))


@case("随机节奏 40 首读回不差一个音")
def _():
    rng = np.random.default_rng(7)
    cells = {F(1): [[1], [F(1, 2)] * 2, [F(1, 3)] * 3, [F(2, 3), F(1, 3)], [F(1, 4)] * 4, [F(3, 4), F(1, 4)], [F(1, 5)] * 5, [F(1, 6)] * 6, [F(1, 4), F(1, 2), F(1, 4)], [F(1, 3), F(1, 9), F(1, 9), F(1, 9), F(1, 3)]],
             F(2): [[2], [F(2, 3)] * 3, [F(1, 2), 1, F(1, 2)], [F(3, 2), F(1, 2)], [F(2, 5)] * 5], F(1, 2): [[F(1, 2)], [F(1, 4)] * 2, [F(1, 6)] * 3, [F(1, 8)] * 4]}
    meters = ["4/4", "2+2+3/8", "3+2/8", "3/4", "6/8", "5/4", "3+3+2/8", "2/2", "12/8"]
    flat = lambda me: sorted((round(float(s), 4), round(float(d), 4), round(X.midi_of(p), 2)) for s, d, ps, _, _ in me for p in ps)
    for trial in range(40):
        ms, t0, rows, pos = [], F(0), [], F(0)
        for _ in range(8):
            m = meters[rng.integers(len(meters))]; ms.append((float(t0), m)); t0 += F(X._meter(m).bar).limit_denominator(64)
        while pos < t0:
            size = [F(1), F(2), F(1, 2)][rng.integers(3)] if pos.denominator == 1 else F(1, 2)
            size = F(1, 2) if pos + size > t0 else size
            for d in cells[size][rng.integers(len(cells[size]))]:
                if rng.random() < .8: rows.append([pos, F(d), int(rng.integers(48, 84))])
                pos += d
        for a, b in zip(rows, rows[1:]):
            if rng.random() < .3 and b[0] - a[0] <= 4: a[1] = b[0] - a[0]
        src = [(float(a), float(d), [p, p + 7], .6, []) for a, d, p in rows]
        p = X.to_musicxml([dict(name="随机", gm_program=[0, 73][trial % 2], measured=src)], dict(meters=ms), TMP / "f.musicxml", nested=trial % 3 == 0)
        eq(flat(X.from_musicxml(p)[0][0]["measured"]), flat(src))
        r = ET.parse(p).getroot(); div = int(r.findtext(".//divisions"))
        for i, me in enumerate(r.iter("measure")):               # 每个声部时值恰好填满小节
            if i < len(ms): eq(sum(int(n.findtext("duration")) for n in me.findall("note") if n.find("chord") is None and n.findtext("voice") == "1") in (0, int(X._meter(ms[i][1]).bar * div)), True)


@case("MIDI 弯音、滑音、强弱读回")
def _():
    t = np.linspace(0, 1.2, 60)
    ns = [Note(1.0, 1.2, np.c_[t, 60 + 4 * t / 1.2], .8, np.c_[[0, .6, 1.2], [-18, 0, -12]], np.c_[[0, 1.2], [-.5, .8]]), Note(1.1, 1.2, np.c_[t, 67.5 + .4 * np.sin(2 * np.pi * 5.5 * t)], .6),
          Note(2.31, .5, curve(72.14), .7), Note(2.81, .5, curve(74), .7, tie=True), Note(3.4, .3, np.c_[[0, .08], [70, 72]], .9)]
    for mpe in (False, True):
        back = X.from_midi(X.to_midi([dict(name="主", gm_program=80, notes=ns)], {"tempo": [(0, 96), (4, 132)], "holds": [(2, .8)]}, TMP / "m.mid", mpe=mpe))[0][0]["notes"]
        eq(len(back), len(ns))
        for u, v in zip(sorted(ns, key=lambda n: n.t), sorted(back, key=lambda n: n.t)):
            g = np.linspace(0, u.dur * .98, 50)
            assert abs(u.t - v.t) < 1e-3 and abs(u.dur - v.dur) < 2e-3 and abs(u.vel - v.vel) < .005 and np.abs(sample_curve(u.pitch, g) - sample_curve(v.pitch, g)).max() < .05


@case("歌词去读音，弱音器写明哪一种，不移调就不写")
def _():
    s = Song("t", idiom="pop", form="A:1"); s.track("v", sf("flute"), "voice", at="C5").play("A", "1 2 3 4", lyrics="行:hang2 ˈgo- ing 月")
    s.track("h", sf("trombone"), at="C3").play("A", "1{mute cup} 2{mute} 3 4"); s.track("w", sf("violin"), at="C4").play("A", "1{mute} 2 3 4")
    t, m, _ = X.song_tracks(s); st, sm = X.score_parts(t, m); said = lambda i: [d[2] for x in st for d in x["dirs"] if d[1] == "text" and x["sources"] == [t[i]["id"]]]
    eq([k for r in t[0]["measured"] for k in r[4] if k.startswith("lyric")], ["lyric:行", "lyric:go-", "lyric:ing", "lyric:月"]); eq(said(1), ["cup mute", "straight mute", "open"]); eq(said(2), ["con sord.", "senza sord."])
    r = ET.parse(X.to_musicxml(t, m, TMP / "a.musicxml", transposed=True)).getroot(); eq(len(list(r.iter("transpose"))), 0)


@case("标准音高写进主调音，音符号照谱面")
def _():
    s = Song("t", idiom="classical", form="A:1", a4=415, human=0); s.track("v", sf("violin"), at="C4").play("A", "1 2 3 4"); t, m, _ = X.song_tracks(s)
    p = X.to_midi(t, m, TMP / "a.mid"); eq([q.note for q in mido.MidiFile(p).tracks[1] if q.type == "note_on" and q.velocity], [60, 62, 64, 65]); assert abs(X.from_midi(p)[1]["a4"] - 415) < .05


@case("每件移调乐器：写谱音 = 实音按表换算")
def _():
    from yue.instruments import BY_GM
    for g in BY_GM.values():
        if not any(g.transpose) or g.family == "drums": continue
        k = round((g.best_lo + g.best_hi) / 2); s = Song("t", idiom="classical", form="A:1", human=0); s.track("v", sf(g.name), at=k).play("A", "1 - - -"); t, m, _ = X.song_tracks(s)
        r = ET.parse(X.to_musicxml(t, m, TMP / "a.musicxml", transposed=True)).getroot(); q = r.find(".//pitch"); st = int(q.findtext("octave")) * 12 + 12 + dict(C=0, D=2, E=4, F=5, G=7, A=9, B=11)[q.findtext("step")] + int(q.findtext("alter") or 0)
        x = r.find(".//transpose"); real = st + (int(x.findtext("chromatic")) + 12 * int(x.findtext("octave-change") or 0) if x is not None else 0)
        assert real % 12 == round(t[0]["notes"][0].pitch[0, 1]) % 12, (g.name, st, real)


@case("写错要报错")
def _():
    one = [dict(name="a", measured=[(0, 1, ["C4"], .5, [])])]
    for bad in (lambda: X.to_midi(one, {"tempos": 1}, TMP / "x"), lambda: X._mark("stacato", "测试"), lambda: X.parse_pitch("H4"), lambda: X._Bars({"meters": [(0, "4/4"), (3, "3/4")]}, 9),
                lambda: X.parse_chord("Hm7"), lambda: X.signature("Q major"), lambda: X.to_musicxml([], {}, TMP / "x")):
        try: bad()
        except X.YueError: continue
        raise AssertionError("该报错却没有")


# ── 编排：谁是一个人、叫什么、怎么排 ──
def parts(s):
    t, m, _ = X.song_tracks(s)
    return X.score_parts(t, m)


def labels(s): return [x["name"] for x in parts(s)[0]]
def dirs(r, part=0):
    """一个分部里的力度、渐强渐弱、文字，按先后"""
    return [x[0].tag if x.tag == "dynamics" else x.get("type")[:4] if x.tag == "wedge" else x.text.strip() for x in r.findall("part")[part].iter() if x.tag in ("dynamics", "wedge", "words")]


@case("一架钢琴拆成几条轨也只印一个大谱表；写明两架的才分开")
def _():
    s = song(idiom="romantic", form="A:2", chords="i | V7", key="A minor")
    for n, role, at, x in (("rh", "lead", "A4", "1 2 3 4 | 5 - - -"), ("lh", "bass", "A2", "1 - 5 - | 5, - - -"), ("mid", "chords", "A3", "[. 5] [3 5] [. 5] [3 5] | [. 5] [4 5] [. 5] [4 5]")):
        s.track(n, sf("piano"), role, at=at, pedal="chord").play("A", x, art="una_corda" if n != "lh" else None)
    r = score(s); eq((labels(s), r.findtext(".//staves"), len(list(r.iter("part")))), (["钢琴"], "2", 1))
    eq([p.get("type") for p in r.iter("pedal")], ["start", "stop"] * 2); eq(dirs(r).count("una corda"), 1); eq(list(r.iter("harmony")), [])
    back = X.from_musicxml(X.to_musicxml(*parts(s), TMP / "a.musicxml"))[0][0]["measured"]; got = lambda me: sorted((round(b, 3), round(d, 3), round(X.midi_of(p))) for b, d, ps, *_ in me for p in ps)
    eq(got(back), sorted(set(q for x in X.song_tracks(s)[0] for q in got(x["measured"]))))
    s = song(idiom="classical"); s.track("piano1", sf("piano"), at="C4", player="甲").play("A", "1 2 3 4"); s.track("piano2", sf("piano"), at="C3", player="乙").play("A", "1 2 3 4"); eq(labels(s), ["钢琴 I", "钢琴 II"])


@case("管风琴写三行谱；十六尺是音栓，MIDI 里低八度、也是管风琴")
def _():
    from yue.synth import synth
    s = song(idiom="counterpoint", form="A:2", chords=None, key="C minor"); org = sf("church_organ")
    s.track("soprano", org, "voice", at="C5").play("A", "1 2 3 4 | 5 - - -"); s.track("tenor", org, "voice", at="C3").play("A", "1 - 5 - | 1 - - -"); s.track("pedal", org, "bass", at="C2").play("A", "1 - - - | 5, - - -")
    s.track("pedal16", synth([{"osc": "additive", "semi": -12, "harm": [1, .3]}]), "bass", at="C2").play("A", "1 - - - | 5, - - -"); s.level("A", "mf<ff")
    r = score(s); eq((labels(s), r.findtext(".//staves"), [c.findtext("sign") for c in r.iter("clef")]), (["管风琴"], "3", ["G", "F", "F"]))
    w = dirs(r); assert "16′ + 8′" in w and not {"dynamics", "cres", "mf"} & set(w), w
    t = X.song_tracks(s)[0][3]; eq((t["gm_program"], round(X.midi_of(t["measured"][0][2][0]))), (19, 24))


@case("总谱：中文叫法、独奏与人数、木管铜管打击弦乐的次序")
def _():
    s = song(idiom="film", chords=None)
    for n, src, at, k in (("v1", "string_ensemble", "C5", {}), ("v2", "string_ensemble", "C4", {}), ("vc", "cello", "C3", {}), ("ce", "string_ensemble", "C3", {}), ("va", "viola", "C4", dict(players=6)), ("hn", "french_horn", "C4", dict(players=4)), ("ob", "oboe", "C5", {})):
        s.track(n, sf(src), at=at, **k).play("A", "1 2 3 4")
    s.track("gc", kit("orchestra"), "perc").play("A", {"grancassa": "x . . ."})
    eq(labels(s), ["双簧管", "圆号 I–IV", "大鼓", "独奏大提琴", "第一小提琴", "第二小提琴", "中提琴（6 人）", "大提琴"])
    r = score(s); eq([c.findtext("sign") for c in r.iter("clef")], ["G", "G", "percussion", "F", "G", "G", "C", "F"]); assert "a 4" in dirs(r, 1) and any("实音总谱" in (w.text or "") for w in r.iter("credit-words"))
    s = song(idiom="classical", chords=None)
    for n in ("violin", "viola", "cello", "piano"): s.track(n, sf(n), at={"violin": "C5", "viola": "C4", "cello": "C3", "piano": "C4"}[n]).play("A", "1 2 3 4")
    eq(labels(s), ["小提琴", "中提琴", "大提琴", "钢琴"])


@case("谱号合流派：拉丁的长号只用低音谱号；实音总谱的上低音萨克斯用低音谱号，分谱用高音谱号")
def _():
    cl = lambda r: [c.findtext("sign") + (c.findtext("clef-octave-change") or "") for c in r.iter("clef")]
    hi = "1' 2' 3' 4' | 5' 4' 3' 2' | 1' 2' 3' 4' | 5' 4' 3' 2'"
    eq(cl(line(hi, src="trombone", at="C3", idiom="latin", form="A:4")), ["F"]); eq(cl(line("1 2 3 4", src="baritone_sax", at="C3")), ["F"]); eq(cl(line("1 2 3 4", src="baritone_sax", at="C3", transposed=True)), ["G"])
    eq(cl(line("1 2 3 4", src="tenor_sax", at="C4")), ["G-1"])


@case("古典总谱不印和弦名；爵士谱的和弦名与音符用同一套拼法")
def _():
    eq(list(line("1 2 3 4", idiom="classical").iter("harmony")), [])
    r = line("h1 h3 h5 h7", idiom="jazz", key="Ab", chords="bII7", at="A4"); h = next(r.iter("harmony"))
    eq((h.findtext("root/root-step"), h.findtext("root/root-alter"), re.sub(r"\d", "", names(r))), ("A", None, "A C# E G"))


@case("渐强渐弱：慢到每小节只差一点也画；按住的一个音不画；不重叠；逐音的从弱处写起")
def _():
    eq(dirs(line(" | ".join(["1 2 3 4"] * 12), form="A:12", dyn="p<mp", chords=None)), ["p", "crescendo"[:4], "stop", "mp"])
    eq(dirs(line("1 - - - | - - - - | . . . .", form="A:3", dyn="p<f", chords=None)), ["p", "cres", "stop", "mf"])      # 长笛按住的音真的在变强：画到音快完处，写明走到多响
    eq(dirs(line("1 - - - | - - - - | . . . .", src="piano", form="A:3", dyn="p<f", chords=None)), ["p"])                      # 钢琴按住的音只会衰减，不画
    eq(dirs(line("1{cresc 14} - - - | 5 - - -", form="A:2", dyn="ff", chords=None)), ["p", "cres", "stop", "ff"])
    s = song(form="A:2", chords=None); s.level("A", "p<f"); s.track("a", sf("alto_sax"), at="C4", art="swell").play("A", "1 - 2 - | 3 - 5 -"); d = dirs(score(s)); eq([x for x in d if x in ("cres", "dimi", "stop")], ["cres", "stop"]); assert "长音自然起伏" in d


@case("状态文字成对恢复：拨弦、触弦位置、揉弦各管各的")
def _():
    w = lambda *a, **k: [x for x in dirs(line(*a, src="violin", at="G4", idiom="film", chords=None, **k)) if x not in ("mf", "p")]
    eq(w("1{sul_tasto} 2{pizz} 3 4"), ["sul tasto", "pizz.", "arco, pos. ord."])
    eq(w("1{novib} - 2 - | 3{pizz} . 4 -", form="A:2"), ["non vib.", "vib.", "pizz.", "arco"])
    eq(w("1{vib 5 20} - 2 -"), []); eq(w("1 2 3 4{bend 0 0 1 -.6}"), ["↘ 约 60 音分"])


@case("换气在弱起之前，不切断连线")
def _():
    seed = ". 1 - [5 5] || 6 - - - | . 1 - [5 5] || 6 - - -"
    mark = lambda r: [int(m.get("number")) * 100 + i for m in r.iter("measure") for i, n in enumerate(m.findall("note")) if n.find("notations/articulations/breath-mark") is not None]
    r = line(". . . . | . 1 - [5 5]", src="oboe", form="A:2", chords=None); eq(mark(r), [])
    s = song(form="A:4", chords=None, tempo=60); s.track("a", sf("oboe"), at="C5").play("A", "1 2 3 2 | 1 - - [5 5] || 6 - 5 - | 1 - - -"); r = score(s); eq(mark(r), [200])
    s = song(form="A:4", chords=None, tempo=60); s.track("a", sf("oboe"), at="C5").play("A", "1 2 3 2 | 1~ - - [5~ 5~] || 6 - 5 - | 1 - - -"); assert not mark(score(s))


@case("推弦的多少与方向：不把时间当音高")
def _():
    b = lambda t, src="sitar": [x.text for x in line(t, src=src, at="D4", chords=None).iter("bend-alter")]
    eq(b("1{bend 0 0 .34 0 .66 -1 1 -1} 2 3{bend 0 0 .6 .75 1 0} 4"), ["-1", "0.75"]); eq(b("1{bend 2} 2 3 4", "steel_guitar"), ["2"]); eq(b("1{bend 0 0 1 -.6} 2 3 4", "violin"), [])


@case("散板不印拍号和速度数字，回到正板再写；渐变之后写明速度")
def _():
    s = song(idiom="chinese", key="D 徵", form="S:2 A:2", chords=None); s.claim("banshi", "S", "散板"); s.claim("banshi", "A", "慢板"); s.tempo("S", 50); s.tempo("A", 54)
    s.track("erhu", sf("erhu"), at="D4").play("*", "1 2 4 5 | 1 - - -"); r = score(s)
    eq([t.get("print-object") for t in r.iter("time")], ["no", None]); eq([x for x in dirs(r) if "板" in x], ["散板（廾）", "慢板"]); eq([x.text for x in r.iter("per-minute")], ["54"]); assert any(b.text == "dashed" for b in r.iter("bar-style"))
    s = song(form="A:2 B:2 C:2", chords=None, tempo=75); s.tempo("B", "75>90"); s.tempo("C", 74); s.track("a", sf("flute"), at="C5").play("*", "1 2 3 4"); r = score(s)
    eq([x.text.strip() for x in r.iter("words") if x.text], ["accel. → 90"]); eq([x.text for x in r.iter("per-minute")], ["75", "74"])


@case("苦音、欢音的调号随宫；短的离调不换调号")
def _():
    eq([X.signature(Key.parse(k))[0] for k in ("D 苦音", "D 欢音", "D 徵", "G 苦音")], [1, 1, 1, 0])
    s = song(idiom="classical", form="A:16", chords=None, key="G major"); s.key("A:9-11", "V"); s.track("a", sf("flute"), at="G4").play("A", "1 2 3 1"); eq([k.text for k in score(s).iter("fifths")], ["1"])


@case("没有音高的合成打击用打击谱号；廷巴架上的铃是曼波铃")
def _():
    from yue.synth import synth
    s = song(idiom="electronic", chords=None); s.track("tick", synth([{"osc": "modal", "hz": 1150, "ratios": [1, 2.6]}]), "perc", at="Bb4").play("A", ". 1 . 1"); r = score(s)
    eq((r.findtext(".//clef/sign"), len(list(r.iter("unpitched"))), len(list(r.iter("pitch"))), r.findtext(".//staff-lines")), ("percussion", 2, 0, "1")); f = mido.MidiFile(X.to_midi(*X.song_tracks(s)[:2], TMP / "a.mid")); eq({(q.channel, q.note) for q in f.tracks[1] if q.type == "note_on"}, {(9, 76)})
    s = song(idiom="latin", chords=None); s.track("timbales", kit("std"), "drums").play("A", {"timbale_lo": "x . . .", "agogo_lo": ". x x x"}); r = score(s); eq(labels(s), ["廷巴鼓"]); assert "曼波铃" in dirs(r) or any(x.text == "曼波铃" for x in r.iter("instrument-name"))


@case("坠音、滑音的 MIDI 键号就是谱上写的音")
def _():
    s = song(idiom="jazz", tempo=120); s.track("a", sf("trumpet"), at="C5").play("A", "1{fall} . 5{slide_in -2} 3{doit}"); f = mido.MidiFile(X.to_midi(*X.song_tracks(s)[:2], TMP / "a.mid"))
    eq([q.note for q in f.tracks[1] if q.type == "note_on"], [72, 79, 76])


@case("混音里的突变写成文字，MIDI 里给控制器")
def _():
    from yue.render import E
    from yue.song import at
    s = song(idiom="film", form="A:2", chords=None); s.track("ob", sf("oboe"), at="C5", gain=at("start=0 A:2=0 A:2=4"), fx=[E.filter(type="lp", cutoff=at("start=700 A:2=700 A:2=15000"))]).play("A", "1 2 3 4 | 5 - - -")
    d = dirs(score(s)); assert any("忽然移近" in x for x in d) and any("远而闷" in x for x in d), d
    f = mido.MidiFile(X.to_midi(*X.song_tracks(s)[:2], TMP / "a.mid")); cc = lambda k: [q.value for q in f.tracks[1] if q.type == "control_change" and q.control == k]; assert len(set(cc(7))) == 2 and max(cc(74)) - min(cc(74)) > 40, (cc(7), cc(74))


# ── 照谱读回来，和写的对账 ──
def again(s):
    """→ (照谱读到的, 自检说的毛病, 并好的分部)"""
    t, m, _ = X.song_tracks(s); st, sm = X.score_parts(t, m); r = R.read(X.to_musicxml(st, sm, TMP / "b.musicxml"))
    return r, [q[2] for q in R.proof(r, t, m)], st


def fugue(k=4):
    """管风琴几部，有进有出、有跨小节的延音、有力度换级"""
    s = song(idiom="counterpoint", form="A:8", chords=None, key="C minor")
    s.level("A:1-4", "mf"); s.level("A:5-6", "mp"); s.level("A:7-8", "f")
    for n, at, x in [("soprano", "C5", ". . . . | . . . . | 5, 1 - [- #7,] | 1 2 3 2 | 1 - #7, - | 1 - - - | 5 4 3 2 | 1 - - -"), ("alto", "C4", ". 1' - [- [#7 4]] | 7 [- [#6 3]] [6 [5 4]] [2 #7, 1 2] | 3 - 4 5 | 6 5 4 5 | 3 4 5 - | 5 - - - | 1' 7 5 4 | 3 - - -"),
                     ("tenor", "C3", ". . . . | . . . . | . . . . | . 1' 2' 7 | 1' - 2' - | 1' - . . | 3' 2' 1' 7 | 5 - - -"), ("fifth", "C3", ". . . . | . . . . | . . . . | . . . . | . . 5, - | 1 - - - | 1 5, 1 5, | 1 - - -")][:k]:
        s.track(n, sf("church_organ"), "voice", at=at, player="风", stops="8").play("*", x)
    return s


@case("赋格：每条线自己的符干和休止，不并成和弦；一只手能不张开就不张开过大九度")
def _():
    r, bad, _p = again(fugue()); eq(bad, []); eq({n.chord for n in r.notes}, {1})
    assert all(n.hand == "右" for n in r.notes if n.track == "alto" and n.beat < 8), "独奏的主题不拆到两行"
    for b in sorted({n.beat for n in r.notes}):
        on = [(n.midi, n.hand) for n in r.notes if n.beat <= b < n.beat + n.beats - 1e-3]; w = lambda ps: max(ps) - min(ps) if ps else 0; m = sorted(p for p, _ in on)
        assert max(w([p for p, h in on if h == x]) for x in "右左") <= max(16, min(max(w(m[:k]), w(m[k:])) for k in range(len(m) + 1))), (b, on)
    rows = {}
    for n in r.notes: rows.setdefault((n.bar, n.staff, n.voice), set()).add(n.track)
    assert all(len(v) == 1 for v in rows.values()), rows


@case("分手：枚举得到的分法不比逐个试差")
def _():
    from itertools import product
    from yue.engrave import _hands
    rng = np.random.default_rng(3); wide = lambda ps: max(0, max(ps) - min(ps) - 14) if ps else 0
    for _k in range(30):
        base = np.sort(rng.integers(40, 80, 4))[::-1]; L = [[(float(t), float(t + 1), [int(b + rng.integers(-4, 5))], None) for t in range(6)] for b in base]
        got = _hands(L, {}, True, (), [0, 4, 8])
        for t in range(6):
            ps = [L[i][t][2][0] for i in range(4)]; w = lambda a: max(wide([p for p, h in zip(ps, a) if h == 1]), wide([p for p, h in zip(ps, a) if h == 2]))
            assert w([got[i][t] for i in range(4)]) <= min(map(w, product((1, 2), repeat=4))) + 1e-9


@case("管风琴：音栓没动而力度换级，印换键盘；回来也印")
def _():
    r, bad, _p = again(fugue()); w = [(b, t) for _, b, _, t in r.texts]
    eq(w, [(1, "8′"), (16, "副键盘"), (24, "主键盘，加联键器")])


@case("钢琴几层各有力度：每个起音处读到的都等于写的；歇过一小节重写；第一个音就有")
def _():
    s = song(idiom="romantic", form="A:6", chords=None, key="A minor", meter="3/4")
    pf = lambda n, role, at: s.track(n, sf("piano"), role, at=at, pedal="chord", player="钢琴")
    pf("sop", "lead", "A4").play("A", ". 1 [2 3] | 4 - . | . . . | . 1 [2 3] | 4 - . | 1 - -", dyn="p | p>pp | p | p | f | mf>p")
    pf("ten", "counter", "A3").play("A", ". . . | . . [5 4] | 3 - 2 | 1 - . | . 5 4 | 3 - -", dyn="p | mp | mp>p | p | f | p")
    pf("mid", "chords", "A3").play("A", "[. (1 3)] - - | [. (2 4)] - - | [. (1 3)] - - | [. (1 3)] - - | [. (2 4)] - - | (1 3) - -", dyn="pp"); pf("bas", "bass", "A2").play("A", "1 - - | 5, - - | 1 - - | 1 - - | 5, - - | 1 - -", dyn="p")
    r, bad, _p = again(s); eq(bad, []); first = [n for n in r.notes if n.beat < 1]; assert all(n.dyn is not None for n in first)
    ten = [n for n in r.notes if n.track == "ten" and n.beat == 5]; eq([n.mark for n in ten], ["mp"]); assert len({(n.staff, n.voice, n.beat) for n in r.notes if n.track in ("sop", "ten", "bas")}) == len({(n.track, n.beat) for n in r.notes if n.track in ("sop", "ten", "bas")}), "三条线各有各的符干"
    s = song(form="A:4", chords=None); s.track("cl", sf("clarinet"), at="C5").play("A", "1 2 3 4 | . . . . | 5 4 3 2 | 1 - . .", dyn="mf | mf | mf | mf>p"); r, bad, _p = again(s); eq(bad, [])
    eq([(d.beat, d.name or d.kind) for d in r.dyns["单簧管"]][:3], [(0, "mf"), (8, "mf"), (12, "dim")]); assert all(d.start for d in r.dyns["单簧管"] if d.kind == "dim")


@case("自检真的查得出：删一个力度、改一处连线、并一个和弦都要报")
def _():
    s = song(idiom="romantic", form="A:4", chords=None); a = s.track("a", sf("piano"), "lead", at="C5", player="钢琴"); a.play("A", "1~ 2~ 3~ 4 | 5 4 3 2 | 1 - - - | 1 2 3 4", dyn="p | f | p | f"); s.track("b", sf("piano"), "counter", at="C4", player="钢琴").play("A", "1 7, 6, 5, | 1 2 3 4 | 5 - - - | 1 2 3 4", dyn="p | f | p | f")
    t, m, _ = X.song_tracks(s); f = X.to_musicxml(*X.score_parts(t, m), TMP / "c.musicxml"); src = f.read_text("utf-8"); eq(R.proof(R.read(f), t, m), [])
    def broken(a, b, n=1):
        x = src.replace(a, b, n); assert x != src, a; f.write_text(x, "utf-8"); return [q[2] for q in R.proof(R.read(f), t, m)]
    assert any("写的是 f" in q for q in broken("<f />", "<p />")); assert any("连线" in q for q in broken('<slur type="stop"', '<slur type="start"')); assert any("谱上没有这个音" in q for q in broken("<step>D</step>", "<step>F</step>"))
    assert any("速度" in q for q in broken("<per-minute>100</per-minute>", "<per-minute>60</per-minute>"))


@case("拍子里的空隙印休止；带长休止的三连音不跨拍")
def _():
    s = song(idiom="romantic", form="A:1", chords=None, meter="3/4"); s.track("rh", sf("piano"), "lead", at="C5", player="钢琴").play("A", "1 - -"); s.track("mid", sf("piano"), "chords", at="C4", player="钢琴").play("A", "[. 1 3 5] [1' 5 3 1] ."); s.track("lh", sf("piano"), "bass", at="C2", player="钢琴").play("A", "1 - -")
    r, bad, _p = again(s); eq(bad, []); assert any(k == "休" and d == .25 for c in r.cells.values() for a, d, k in c if a == 0)
    eq(rhythm("-4/3", "1/3", "1/3", 2), "rq 3:2(re [e e)] h"); eq(rhythm("4/3", "1/3", "1/3", 2), "q~ [3:2(e e e)] h"); eq(rhythm("2/3", "2/3", "2/3", 2), "3:2(q q q) h")


@case("留响逐音画，整轨的写一次、遇到不留的写止音")
def _():
    r = line("1{let_ring 3} 2{let_ring 3} 3{let_ring 3} 4", src="sanxian", at="D3", key="D", chords=None); eq(len(r.findall(".//tied[@type='let-ring']")), 3); assert not any("l.v." in x or "余音" in x for x in dirs(r))
    s = song(form="A:1 B:1", chords=None, idiom="film"); t = s.track("h", sf("harp"), at="C4", art="let_ring 4"); t.play("A", "1 2 3 4"); r = score(s); eq([x for x in dirs(r) if "l.v" in x], ["l.v. sempre"])


@case("指定弦只管那一个音：胡琴写内、外，不写恢复；够不着的不写")
def _():
    r = line("1 5,{内弦} 5{外弦} 2", src="erhu", at="A4", key="A", idiom="chinese", chords=None); eq([x for x in dirs(r) if x in ("内", "外", "不拘弦", "loco")], ["内", "外"])
    r = line("1{string 4} 2{string 4} 3{string 4} 5'", src="violin", at="G3", key="G", chords=None); eq([x for x in dirs(r) if x[:3] == "sul"], ["sul G"]); eq([x.get("type") for x in r.iter("dashes")], ["start", "stop"])


@case("断奏点不压在延音线和长音上：按实际响的长短写成短音加休止")
def _():
    for t in ("[1 2{stacc}] - 3 4", "1{stacc} - 3 4", "[. 1{stacc}] [- 3] 4 5"):
        s = song(chords=None); s.track("a", sf("violin"), at="C5").play("A", t); r, bad, _p = again(s); eq(bad, [])
        for n in r.notes: assert not any(a.startswith("stacc") for a in n.arts) or not n.dotted_tie and n.beats <= 1, (t, n)


@case("速度：明写的都印，到达的速度读得出来，回原速写 a tempo；照谱读和文件里的都跟得上")
def _():
    for seg in (("A", 66), ("B", "66>56"), ("C", "62>54")), (("A", "q.=54>92"), ("B", 60), ("C", 60)), (("A", "132>148"), ("B", "140>152"), ("C", 100)), (("A", 100), ("B", "100>70"), ("C", 100)), (("A", "80>118"), ("B", 118), ("C", "118>80")):
        s = song(form="A:4 B:4 C:4", chords=None, tempo=66, meter="6/8" if "." in str(seg[0][1]) else "4/4")
        for w, v in seg: s.tempo(w, v)
        s.track("a", sf("flute"), at="C5").play("*", "1 2 3 4 5 6" if "." in str(seg[0][1]) else "1 2 3 4"); r, bad, _p = again(s); eq(bad, [])
        for a, L in r.bars: assert abs(r.tempo(a + L / 2) / s.tm.bpm(a + L / 2) - 1) < .04 and abs(r.sound(a) / s.tm.bpm(a) - 1) < .05, (seg, a, r.tempo(a), s.tm.bpm(a))
    s = song(form="A:2 B:2 C:2", chords=None, tempo=100); s.tempo("B", "100>70"); s.track("a", sf("flute"), at="C5").play("*", "1 2 3 4"); eq([m.text for m in again(s)[0].marks], ["", "rit. → 70", "a tempo"])


@case("打击：高鼓在上；两件不会同线同符头、键号也不同；重音和轻击都印")
def _():
    from yue.patterns import DRUMS
    for names in (["conga_hi", "conga_lo", "conga_slap", "conga_mute"], ["bongo_hi", "bongo_lo"], ["timbale_hi", "timbale_lo", "cascara", "kick", "snare", "mambo_bell"], ["tabla_na", "tabla_te", "tabla_tin", "baya_ge", "baya_ke"], ["kick", "kick808", "snare", "snare808", "rim", "clap", "hat", "openhat"], list(DRUMS)[:24]):
        names = [n for n in names if n in DRUMS]; s = song(idiom="latin", form="A:2", chords=None); s.track("d", kit("std"), "drums").play("A", {n: " ".join("X" if i % 8 == j % 8 else "." for i in range(8)).replace(" ", "") + "|" + "." * 8 for j, n in enumerate(names)})
        r, bad, _p = again(s); eq([b for b in bad if "分不开" in b], []); at = {}
        for n in r.notes: at.setdefault(n.name, n.pos)
        eq(len(set(at.values())), len(at)); h = {k: "CDEFGAB".index(v[0]) + 7 * v[1] for k, v in at.items()}
        for a in names:
            if a.endswith("_hi") and a[:-3] + "_lo" in names: assert h[DRUMS[a].zh] > h[DRUMS[a[:-3] + "_lo"].zh], (a, h)
        x = ET.parse(TMP / "b.musicxml").getroot(); u = [q.text for q in x.iter("midi-unpitched")]; eq(len(set(u)), len(u))
    s = song(idiom="latin", chords=None); s.track("c", kit("std"), "drums").play("A", {"conga_hi": "x X o x"}); eq([[a for a in n.arts if a in ("accent", "ghost")] for n in again(s)[0].notes], [[], ["accent"], ["ghost"], []])


@case("弯音停住的地方写成音：先认本曲律制的音级，不是音级的写四分之一音")
def _():
    s = song(key="D phrygian", form="A:2", chords=None, idiom="film", tuning="just"); s.track("a", sf("violin"), at="D4").play("A", "1 - - 2{bend 0 0 .1 0 .2 -1.12 1 -1.12} | - - - -"); r, bad, _p = again(s); eq(bad, [])
    eq([(n.name, n.beat) for n in r.notes][-2:], [("Eb4", 3), ("D4", 4)]); assert "slide-start" in r.notes[-2].arts and r.notes[-1].slur
    s = song(key="C chromatic", form="A:2", chords=None, idiom="atonal"); s.track("a", sf("violin"), at="C4").play("A", ". . Bb4{bend 0 0 .3 0 .6 -.5 1 -.5} - | - - - ."); r, bad, _p = again(s); eq(bad, []); eq([(n.midi, n.beat, n.beats, n.faces) for n in r.notes], [(70, 2, 3.0, (1.5, .5, 1)), (69.5, 5, 2.0, (2.0,))])


@case("几个人共用一行：从双音、长休止回到单音都写明几个人吹")
def _():
    s = song(form="A:6", chords=None, idiom="film"); s.track("tb", sf("trombone"), at="C3", players=2).play("A", "1 2 3 4 | (1 3) - (2 4) - | 5 4 3 2 | . . . . | 1 - 2 - | 1 - - -"); r, bad, _p = again(s); eq([(b, t) for _, b, _, t in r.texts], [(0, "a 2"), (8, "a 2"), (16, "a 2")])


@case("分谱文件夹：上次留下、这次不生成的旧谱清掉，别人的文件不动")
def _():
    from yue import engrave as G
    d = TMP / "例_分谱"; d.mkdir(exist_ok=True); old = X.to_musicxml([dict(name="旧", measured=[(0, 1, ["C4"], .5, [])])], {}, d / "旧小提琴.musicxml"); (d / "旧小提琴.pdf").write_bytes(b"x"); (d / "我的笔记.txt").write_text("x"); (d / "别家.musicxml").write_text("<score-partwise/>")
    keep, G.X.musescore = G.X.musescore, lambda: None
    try:
        s = song(chords=None); s.track("a", sf("flute"), at="C5").play("A", "1 2 3 4"); s.track("b", sf("oboe"), at="C5").play("A", "1 2 3 4"); G.export_song(s, TMP / "例", parts=True)
    finally: G.X.musescore = keep
    eq(sorted(p.name for p in d.iterdir()), sorted(["双簧管.musicxml", "长笛.musicxml", "我的笔记.txt", "别家.musicxml"]))


@case("分谱：歇着的小节不印和弦名，长休止并成一条；打击分谱不印和弦名")
def _():
    s = song(form="A:8", chords="I | IV V7 | I | IV V7 | I | IV V7 | I | V7", idiom="latin"); s.track("tp", sf("trumpet"), at="C5").play("A", ". . . . | . . . . | . . . . | . . . . | . . . . | 1 2 3 4 | 1 2 3 4 | 1 - - -"); s.track("cg", kit("std"), "drums").play("A", {"conga_hi": "x x x x"})
    t, m, _ = X.song_tracks(s); st, sm = X.score_parts(t, m); tp, cg = (xml([next(x for x in st if n in x["name"])], sm, transposed=True) for n in ("小号", "康加"))
    eq([x.text for x in tp.iter("multiple-rest")], ["5"]); eq([[m.get("number") for h in m.iter("harmony")] for m in tp.iter("measure")][4:7], [[], ["6", "6"], ["7"]]); eq(list(cg.iter("harmony")), [])


@case("随机的钢琴、四部、独奏：写的、印的一处不差")
def _():
    rng = np.random.default_rng(int(os.environ.get("SEED", 5))); lv = ["pp", "p", "mp", "mf", "f"]
    def bar(k):
        out = []
        while sum(w for w, _ in out) < 4:
            w = int(rng.choice([1, 1, 2, 1])); w = min(w, 4 - sum(q for q, _ in out)); x = str(rng.integers(1, 7)); out.append((w, "." if rng.random() < .2 else f"({x} {int(x) + 2})" if k == "chords" and int(x) < 5 else x if rng.random() < .7 else None))
        return " ".join((f"[{rng.integers(1, 6)} {rng.integers(1, 6)}]" if x is None else x) + (" ." if x == "." else " -") * (w - 1) for w, x in out)
    dyn = lambda n: " | ".join(str(rng.choice(lv)) if rng.random() < .6 else (lambda a, b: f"{lv[a]}{'<' if b > a else '>'}{lv[b]}")(*(int(q) for q in rng.choice(5, 2, replace=False))) for _ in range(n))
    for k in range(24):
        n = 4; s = song(idiom=str(rng.choice(["romantic", "classical", "film"])), form=f"A:{n}", chords=None, tempo=60)
        kind = ("piano", "winds", "strings")[k % 3]
        for i, (role, at) in enumerate([("lead", "C5"), ("counter", "C4"), ("chords", "G3"), ("bass", "C2")]):
            src = {"piano": "piano", "winds": ["flute", "oboe", "clarinet", "bassoon"][i], "strings": ["violin", "violin", "viola", "cello"][i]}[kind]
            s.track(f"t{i}", sf(src), role if kind == "piano" or role != "chords" else "counter", at=at, **(dict(pedal="chord", player="钢琴") if kind == "piano" else {})).play("A", " | ".join(bar(role if kind == "piano" else "") for _ in range(n)), dyn=dyn(n))
        r, bad, _p = again(s); assert not bad, (k, bad[:4])


# ── 第四轮：写什么印什么 ──
def marks(r, part=0): return [(d.beat, d.name or {"cresc": "<", "dim": ">", "stop": "|"}[d.kind]) for d in r.dyns[r.parts[part]]]


def one(text, dyn=None, src="flute", at="C5", k=None, **p):
    s = song(chords=None, **{"form": f"A:{text.count('|') + 1}", "idiom": "film", "tempo": 60, **(k or {})}); s.track("a", sf(src), at=at, **p).play("A", text, dyn=dyn)
    r, bad, _st = again(s); assert not bad, bad[:3]; return r


@case("力度写什么印什么：伴奏差一档也印，换段重写，歇完重写，起点终点都在真正的音上")
def _():
    s = song(idiom="romantic", form="A:4 B:4", chords=None); s.level("A B", "mf")
    s.track("rh", sf("piano"), at="C5", player="琴").play("*", "1 2 3 4"); s.track("lh", sf("piano"), "chords", at="C3", player="琴").play("*", "(1 3) - (1 5) -", dyn="mp"); r, bad, _p = again(s); eq(bad, [])
    eq({(d.beat, d.name) for d in r.dyns[r.parts[0]]}, {(0, "mf"), (0, "mp"), (16, "mf"), (16, "mp")})          # 换段再写一遍；左手低一档照写
    eq(marks(one("1 2 3 4 | . 5 6 7", "mf | p<f")), [(0, "mf"), (5, "mp"), (5, "<"), (7, "|"), (7, "f")])        # 起点落在休止上：写在第一个音下，写它进来时的力度
    eq(marks(one("1 2 3 . | . . . .", "f>p | p")), [(0, "f"), (0, ">"), (2, "|"), (2, "mp")])                         # 终点不印在休止上
    eq(marks(one("1 2 . . | 5 - - -", "p<mp | mp", src="piano")), [(0, "p"), (0, "<"), (1, "|"), (4, "mp")])      # 走不到一档也画线
    eq(marks(one("1 - - - | 2 - - -", "p | f")), [(0, "p"), (4, "f")]); eq(marks(one("1 - - 2 | - - 3 -", "p | f")), [(0, "p"), (6, "f")])      # 换级的小节以延音开头：写在下一个起音
    eq(marks(one("1 2 3 . | 5 6 7 1'", "p<f | f")), [(0, "p"), (0, "<"), (2, "|"), (2, "mf"), (4, "f")])          # 歇满一拍，线断开


@case("音里鼓一下（swell）只画 < >，不改这里的力度；渐变走完时末一个音还按着，终点写在走完的地方")
def _():
    eq(marks(one("1!{swell 2.5} - - 3 | 1 2 3 5", "f", src="baritone_sax", at="C3")), [(0, "f"), (0, "<"), (1.8, "|"), (1.8, ">"), (3, "|"), (3, "f")])      # 重音底下没有多余的 mf
    r = one("5 6 5 - | 1{growl; swell} - [- 3!{stacc}] . | 1 2 3 5 | 1 2 3 5", "p | f", src="baritone_sax", at="C3"); eq({n.mark for n in r.notes if n.beat > 6}, {"f"})      # 起伏一拍半走到顶的长度，这里的 f 不能跟着丢
    eq(marks(one("1 - - [- 7,] | - - - [- 1] | 1 2 3 5", "p<mf | mf", src="violin")), [(0, "p"), (0, "<"), (3.5, "|"), (3.5, "mf")])
    eq(marks(one("1 - - - - - | [2 1] . 5!{cresc} - - .", "mf | mf<f", k=dict(meter="6/8")))[:3], [(0, "mf"), (4, "p"), (4, "<")])                           # 线走到半路、长音又从弱处起：前一个音还没走出一档，那一小截不画


@case("一位奏者的几条轨力度不一样，各写各的；一样的只写一份，换段都重写")
def _():
    s = song(form="A:2 B:2", chords=None); k = dict(player="鼓手")
    s.track("d1", kit("std"), "drums", **k).play("*", {"kick": "x . x .", "snare": ". x . x"}); s.track("d2", kit("std"), "drums", **k).play("B", {"hat": "x x x x"}); r, bad, _p = again(s); eq(bad, []); eq(marks(r), [(0, "mf"), (8, "mf")])
    s = song(form="A:2 B:2", chords=None); s.level("A", "mf<ff"); s.level("B", "f<ff"); s.track("d1", kit("std"), "drums", **k).play("*", {"kick": "x . x .", "snare": ". x . x"}); s.track("d2", kit("std"), "drums", **k).play("B", {"hat": "x x x x"}); r, bad, _p = again(s); eq(bad, []); eq({d.scope for d in r.dyns[r.parts[0]]}, {()})      # 后一条轨还没进来，前一条走到 ff 也不分声部写
    s = song(form="A:2 B:2", chords=None); s.track("d1", kit("std"), "drums", **k); s.track("d2", kit("std"), "drums", **k).play("B", {"hat": "x x x x"}); s.tracks["d1"].play("*", {"kick": "x . x .", "snare": ". x . x"}, dyn="f"); r, bad, _p = again(s); eq(bad, []); eq({(n.track, n.voice, n.mark) for n in r.notes if n.beat >= 8}, {("d1", 2, "f"), ("d2", 1, "mf")})
    for a, b in (("f", "mf"), ("f", "f")):
        s = song(form="A:2 B:2", chords=None); k = dict(player="爵士吉他"); s.track("gtr", sf("jazz_guitar"), "lead", at="C4", **k).play("*", "1 2 3 5 | 6 - 5 3", dyn=a); s.track("gtr8", sf("jazz_guitar"), "counter", at="C3", **k).play("*", "1 2 3 5 | 6 - 5 3", dyn=b)
        r, bad, _p = again(s); eq(bad, []); eq({(n.track, n.mark) for n in r.notes}, {("gtr", a), ("gtr8", b)}); eq(len(marks(r)), 4 if a != b else 2)


@case("几条轨走同一条渐变，只印一份；起拍不同不重复印")
def _():
    s = song(idiom="romantic", form="A:2", chords=None)
    for n, at, x in (("sop", "C5", "1 2 3 [4 5] | 6 - - -"), ("alt", "C4", ". 3 - 2 | 1 - - -"), ("bas", "C3", "1 - 5, - | 1 - - -")): s.track(n, sf("piano"), "voice", at=at, player="琴").play("A", x, dyn="p<f | f")
    r, bad, _p = again(s); eq(bad, []); eq(marks(r), [(0, "p"), (0, "<"), (4, "|"), (4, "f")])


@case("状态文字按演奏者记：另一条轨上夹的弱音器要写去掉；掌闷与平常交替；离开指板不等于恢复揉弦")
def _():
    words = lambda r: [t[3] for t in r.texts]
    s = song(idiom="film", form="A:2 B:2", chords=None); s.track("v2", sf("violin"), at="C4", player="二提", art="mute").play("A", "1 2 3 4"); s.track("v2b", sf("violin"), at="C4", player="二提").play("B", "1 2 3 4")
    r, bad, _p = again(s); eq(bad, []); eq(words(r), ["con sord.", "senza sord."])
    s = song(form="A:2", chords=None); s.track("g1", sf("clean_guitar"), at="E3", player="吉他", art="palm").play("A:1", "1 1 . 1"); s.track("g2", sf("clean_guitar"), at="C4", player="吉他").play("A:1", ". . 5 .").play("A:2", "1 2 3 4")
    r, bad, _p = again(s); eq(bad, []); eq(words(r), ["P.M.", "ord.", "P.M.", "ord."])
    eq(words(one("1{novib; sul_tasto} - 2{novib} - | 3 - 4 -", src="violin", at="C4")), ["sul tasto, non vib.", "pos. ord., sempre non vib.", "vib."])
    eq(words(one("1{vib 6 50} - 2 - | 3 - 4 -", src="erhu", at="D4", k=dict(idiom="chinese"))), ["大揉", "常揉"])


@case("速度文字：a tempo 只在回到最近印的数字时用；斜率不同的渐变各写各的；散板不印；裸数字的 3/2 印四分音符")
def _():
    def go(*bars, meter="4/4", form="A:24"):
        s = song(chords=None, form=form, meter=meter, tempo=63, idiom="film"); s.track("a", sf("oboe"), at="C5").play("*", "1 2 3 4" if meter == "4/4" else "1 2 3")
        for w, v in bars: s.tempo(w, v)
        r, bad, _p = again(s); eq(bad, []); return [(m.beat, m.text or f"{m.bpm:.0f}") for m in r.marks]
    eq(go(("A:3-4", "63>69"), ("A:5-6", "69>55"), ("A:7-24", 63)), [(0, "63"), (8, "poco accel."), (16, "69"), (16, "rit. → 55"), (24, "63")])
    eq(go(("A:3-4", "60>52"), ("A:5-8", "52>44")), [(0, "63"), (8, "60"), (8, "rit."), (16, "52"), (16, "rit. → 44"), (32, "63")]); eq(go(("A:3-6", "63>50"), ("A:7-24", 63))[-1], (24, "a tempo"))
    eq(go(("alap:3-6", "60>90"), ("A", 72), form="alap:8 A:8"), [(32, "72")]); eq(go(meter="3/2"), [(0, "63")])
    rng = np.random.default_rng(4)
    for _k in range(20):                                  # 随便怎么写，照谱读出来都是写的速度
        bars, cur = [], 60
        for l, n in (("A", 8), ("taqsim", 8), ("B", 8)):
            b = 1
            while b <= n:
                z, a, e = min(n, b + int(rng.integers(1, 5))), int(rng.choice([cur, rng.integers(50, 130)])), int(rng.integers(45, 140)); bars.append((f"{l}:{b}-{z}", a if rng.random() < .5 else f"{a}>{e}")); cur, b = e, z + 1
        go(*bars, form="A:8 taqsim:8 B:8")


@case("键盘：一口气唱的主题不拆到两行；作者能指定左右手；手空着就印休止；连音里延出来的音写成一个")
def _():
    s = song(idiom="counterpoint", form="A:2", chords=None, key="C minor"); s.track("alto", sf("church_organ"), "voice", at="C4", player="风", stops="8").play("A", ". 5 - [- [#4 1]] | 4 [- [#3 7,]] [3 [2 1]] [2 #7, 1 2]"); eq({n.staff for n in again(s)[0].notes}, {1})
    r = one("1 2 3 4 | 5 4 3 2", src="piano", hand="左"); eq({n.hand for n in r.notes}, {"左"})
    s = song(form="A:2", chords=None); s.track("p", sf("piano"), at="C5").play("A:1", "1 2 3 4", hand="lh").play("A:2", "1 2 3 4"); eq([n.hand for n in again(s)[0].notes], ["左"] * 4 + ["右"] * 4)
    r = fugue(); _r, _b, st = again(r); root = xml(st, X.song_tracks(r)[1])
    for m in root.iter("measure"):                        # 每行谱上，没有音的时刻总有一个印出来的休止
        div = next(float(d.text) for d in root.iter("divisions")); cur, on, seen = 0.0, {}, {}
        for e in m:
            d = float(e.findtext("duration") or 0) / div
            if e.tag == "note" and e.find("chord") is None and e.find("grace") is None:
                if e.get("print-object") != "no": seen.setdefault(e.findtext("staff"), []).append((cur, cur + d))
            cur += -d if e.tag == "backup" else d if e.tag in ("note", "forward") and e.find("chord") is None else 0
        for st_, q in seen.items():
            for x in np.arange(.125, 4, .25): assert any(a <= x < z for a, z in q), (m.get("number"), st_, x)
    eq(rhythm("1/3", "5/3", "2"), "3:2(e q~) q h"); eq(rhythm("2", "1/3", "5/3"), "h 3:2(e q~) q")


@case("奏法：滑音线从起滑的音头画；泛音印响的音；幽灵音小音符；sfz 不和力度字叠；音栓分数与 Mixtur；扫弦")
def _():
    r = line("1 2 3{bend 0 0 .4 0 .7 .5 1 .5} - | - 1 - -", src="violin", at="C4", chords=None, form="A:2", idiom="film")
    heads = [n for n in r.iter("note") if n.find("rest") is None]; i = next(i for i, n in enumerate(heads) if n.find(".//slide[@type='start']") is not None); eq((heads[i].findtext("pitch/step"), heads[i].find("tie[@type='stop']") is not None, heads[i - 1].find("tie[@type='start']") is not None), ("E", True, True))
    r = one("A3{harmonic 2} - D3{harmonic 3} -", src="cello", at="C3"); eq([(n.name, n.arts) for n in r.notes], [("A4", ("harmonic",)), ("A4", ("harmonic",))])
    s = song(form="A:1", chords=None); s.track("d", kit("std"), "drums").play("A", {"snare": ".o..X.o.", "hat": "xxxxxxxx"}); r = score(s)
    eq([(n.findtext("unpitched/display-step"), n.find("type").get("size")) for n in r.iter("note") if n.find("type") is not None and n.find("type").get("size")], [("C", "cue"), ("C", "cue")]); eq([n for n in r.iter("notehead") if n.get("parentheses")], [])
    r = one("1{sfz} 2 3 4 | 5{fp} 6 7 1'", "ff | mf", src="cello", at="C3"); eq([(n.arts, n.words) for n in r.notes if n.arts or n.words], [(("accent",), ()), ((), ("fp",))]); eq(marks(r), [(0, "ff"), (5, "mf")])
    s = song(idiom="counterpoint", form="A:2", chords=None); s.track("o", sf("church_organ"), at="C4").play("A:1", "1 2 3 4", stops="8 4 2.67 混合").play("A:2", "1 - - -", stops="8 1.33"); eq([t[3] for t in again(s)[0].texts], ["8′ 4′ 2⅔′ Mixtur", "8′ 1⅓′"])
    s = song(form="A:1", chords=None); s.track("g", sf("steel_guitar"), "chords", at="E3").play("A", "(1 3 5){strum} (1 3 5){strum up} - -"); eq([[x.tag for x in t] for t in score(s).iter("technical")], [["down-bow"], ["up-bow"]])
    s = song(form="A:1", chords=None); s.track("g", sf("steel_guitar"), "chords", at="E3", art="strum").play("A", "(1 3 5) (1 3 5) - -"); r = score(s); eq(("strum" in dirs(r), len(list(r.iter("technical"))) + len(list(r.iter("arpeggiate")))), (True, 0))


@case("歌词保留标点；换气号不切断词")
def _():
    s = song(form="A:4", chords=None, idiom="classical", tempo=60); s.track("v", sf("女高"), "voice", at="C4").play("A", "5 - 5 - | 7 - - 6 | 5 - - - | 1 2 3 4", lyrics="De- us, i- bi “est.” 山，高 水 长！")
    r, bad, _p = again(s); eq(bad, []); eq([n.lyric for n in r.notes], ["De", "us,", "i", "bi", "“est.”", "山，", "高", "水", "长！"]); assert not any("breath-mark" in n.arts for n in r.notes if n.lyric in ("De", "i"))
    from yue.lyrics import split
    eq([str(x) for x in split("胶带撕得:de5 好")], ["胶", "带", "撕", "得:de5", "好"])


@case("中立音写进调号，移调分谱跟着移；自定的律表不整张印出来")
def _():
    sig = lambda key, src="violin", **k: (lambda r: ([x.text for x in r.find(".//key") if x.tag in ("fifths", "key-step", "key-alter")], [a.text for a in r.iter("accidental")]))(line("1 [2 3] [4 5] [6 7]", src=src, at="C4", key=key, chords=None, idiom="maqam", transposed=True, **k))
    eq(sig("C rast"), (["B", "-0.5", "E", "-0.5"], [])); eq(sig("D bayati"), (["B", "-1", "E", "-0.5"], [])); eq(sig("C rast", "clarinet"), (["F", "0.5", "C", "0.5"], [])); eq(sig("C major")[0], ["0"])
    t = "cents:0,100,204,302,386,498,590,702,800,884,1000,1088"; assert not any("302" in (w.text or "") for w in line("1 2 3 4", chords=None, tuning=t).iter("words"))


@case("作者自己写的文字和分部名；实音总谱带着移调信息；鼓的分部名")
def _():
    s = song(form="A:2", chords=None, idiom="latin"); s.track("h", sf("trumpet"), at="C5", label="领奏小号").play("A", "1 2 3 4"); s.track("r", kit("std"), "drums", label="里克").play("A", {"darbuka_dum": "x...", "darbuka_tek": "..x."})
    s.text("A", "Son 2-3"); s.text("A:2.3", "dolce", "h"); r, bad, st = again(s); eq(bad, []); eq(sorted(r.parts), ["里克", "领奏小号"]); assert ("领奏小号", 6.0, 1, "dolce") in r.texts and any("Son 2-3" in m.text for m in r.marks) and {t[3] for t in r.texts if t[0] == "里克"} == {"Dum", "Tek"}
    root = score(s); eq([[e.findtext("diatonic"), e.findtext("chromatic")] for e in root.iter("part-transpose")], [["-1", "-2"]]); assert root.find("defaults/concert-score") is not None and root.find(".//transpose") is None
    for bad_ in (lambda: s.text("A:9", "x"), lambda: s.text("A", " "), lambda: s.text("A", "x", "没有"), lambda: s.track("z", sf("piano"), hand="脚")):
        try: bad_()
        except YueError: continue
        assert False


def run(only=""):
    ok = 0
    for name, f in CASES:
        if only not in name: continue
        t0 = time.time()
        try: f(); ok += 1
        except Exception as e: print(f"✗ {name}：{type(e).__name__} {e}"); import traceback; traceback.print_exc()
        if time.time() - t0 > 2: print(f"  {name} 用了 {time.time() - t0:.1f} 秒")
    print(f"导出：{len(CASES)} 组，通过 {ok}")
    return ok == len(CASES)


def test_export(): assert run()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(not run(sys.argv[1] if len(sys.argv) > 1 else ""))
