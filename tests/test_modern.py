"""集合论、音列、律制：都拿书上查得到的答案来考。python -m pytest tests/test_modern.py"""
import itertools, math, sys
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from yue import sets as S
from yue.render import Fn
from yue.rules.core import CLAIMS, from_song, load_all, run, run_claims, snippet
from yue.song import Song
from yue.theory import interval_vector, prime_form

OP25 = "E F G Db Gb Eb Ab D B C A Bb"                        # 勋伯格 op.25
OP21 = "A F# G Ab E F B Bb D C# C Eb"                        # 韦伯恩 op.21
OP24 = "B Bb D Eb G F# G# E F C C# A"                        # 韦伯恩 op.24
OP33A = "Bb F C B A F# C# D# G Ab D E"                       # 勋伯格 op.33a


def test_set_classes():
    assert len(S.CLASSES) == 208 and [sum(k.startswith(f"{c}-") for k in S.CLASSES) for c in range(3, 10)] == [12, 29, 38, 50, 38, 29, 12]
    forms = set(S.CLASSES.values())
    assert all(tuple(prime_form(c)) in forms for k in range(3, 10) for c in itertools.combinations(range(12), k))
    assert sum("Z" in k for k in S.CLASSES) == 46              # 23 对 Z 伙伴
    assert {n: S.forte(x) for n, x in dict(major=[0, 4, 7], viennese="016", dom7=[0, 4, 7, 10], allint="0146", petrushka=[0, 4, 7, 6, 10, 1], mystic=[0, 6, 10, 4, 9, 2], diatonic=[0, 2, 4, 5, 7, 9, 11], penta=[0, 2, 4, 7, 9], octa=[0, 1, 3, 4, 6, 7, 9, 10], hexatonic="014589").items()} == \
        dict(major="3-11", viennese="3-5", dom7="4-27", allint="4-Z15", petrushka="6-30", mystic="6-34", diatonic="7-35", penta="5-35", octa="8-28", hexatonic="6-20")
    assert S.z_partner("4-Z15") == "4-Z29" and S.set_class("4-29") == (0, 1, 3, 7) and interval_vector([0, 1, 4, 6]) == [1] * 6
    assert S.set_class("5-20") == S.set_class("01378") == (0, 1, 5, 6, 8)      # 两家写法都认
    for a, v in S.CLASSES.items():                              # 补集定理：补集的向量逐项相差 12-2n（ic6 减半）
        n = len(v); d = [y - x for x, y in zip(interval_vector(v), interval_vector(S.complement(v)))]; assert d == [12 - 2 * n] * 5 + [6 - n], a


def test_transformations():
    dia = [0, 2, 4, 5, 7, 9, 11]
    assert [S.common_tones(dia, f"T{n}") for n in range(1, 7)] == interval_vector(dia)[:5] + [2 * interval_vector(dia)[5]]       # 共同音定理
    assert S.symmetry([0, 2, 4, 6, 8, 10]) == (6, 6) and S.symmetry([0, 4, 8]) == (3, 3) and S.symmetry([0, 1, 4]) == (1, 0)
    assert S.contains("0146", "016") and not S.contains("0146", "048") and S.multiply(range(3), 5) == [0, 5, 10]


def test_limited_transposition():
    assert [S.transpositions(S.mlt(k)) for k in range(1, 8)] == [2, 3, 4, 6, 6, 6, 6] and S.transpositions(S.mlt("augmented")) == 4
    from yue.grid import YueError
    with pytest.raises(YueError): S.mlt("dorian")


def test_rows():
    r = S.series(OP25)
    assert r == [4, 5, 7, 1, 6, 3, 8, 2, 11, 0, 9, 10] and S.row_form(r, "I10") == [10, 9, 7, 1, 8, 11, 6, 0, 3, 2, 5, 4] and S.row_form(r, "R4") == r[::-1]
    assert len(S.row_forms(OP25)) == 48 and len(S.row_forms(OP21)) == 24        # op.21 的列自身回文，只有 24 式
    assert S.derived(OP24, 3) == "3-3" and S.derived(OP25, 3) is None
    assert "I3" in S.combinatorial(OP33A)                       # op.33a：P10 与下五度的 I3 六音组合


def tones(tuning, chords, a="x - - -", key="C"):
    s = Song("t", idiom="classical", key=key, tuning=tuning, form=f"A:{chords.count('|') + 1}", human=0); s.chords("A", chords)
    s.track("a", Fn(lambda hz, t, n, r: hz * 0), "chords", at="C4").play("A", a); out = {}
    for n in s.tracks["a"].snotes(): out.setdefault(n.beat, []).append(n)
    return [sorted(g, key=lambda n: n.midi) for _, g in sorted(out.items())], s


def size(g, letters, semis):
    """和弦里拼成 letters 个字母、名义 semis 半音的音程实际多少音分"""
    return [round((y.midi - x.midi) % 12 * 100, 1) for x in g for y in g if x is not y and x.dia is not None and y.dia is not None and (y.dia - x.dia) % 7 == letters and (round(y.midi) - round(x.midi)) % 12 == semis]


@pytest.mark.parametrize("n,third,fifth", [(19, 6, 11), (31, 10, 18), (22, 7, 13), (17, 6, 10), (53, 17, 31)])
def test_edo_intervals_constant(n, third, fifth):
    """等分律里同名音程处处一样大：副属和弦的大三度也不例外（22 平均按五度链是 8 步、按 5/4 是 7 步，两种都行，但要统一）"""
    got3, got5 = set(), set()
    for g in tones(f"{n}edo", "I | V7/vi | V7/iii | V7 | V7/ii")[0]: got3 |= set(size(g, 2, 4)); got5 |= set(size(g, 4, 7))
    assert len(got3) == 1 and len(got5) == 1, (got3, got5)
    assert abs(got5.pop() - 1200 * fifth / n) < .2


def test_just_chords():
    g = tones("just", "I | V7 | IV")[0]
    assert abs(size(g[0], 2, 4)[0] - 386.3) < .2 and abs(size(g[0], 4, 7)[0] - 702) < .2
    f = lambda c: [n.midi % 12 for n in c if round(n.midi) % 12 == 5][0]
    assert abs(f(g[1]) - f(g[2])) < .01, "V7 的七音与 IV 的根音应是同一个 F（16/9）"
    d = tones("just", "viio")[0][0]; assert min(abs(x - y) for x in size(d, 4, 6) for y in (609.8, 631.3)) < .3, "减五度是 64/45 或 36/25"
    a = tones("just", "I+")[0][0]; assert abs(size(a, 4, 8)[0] - 772.6) < .3, "增五度是 25/16"


def test_septimal_only_on_dominant():
    a = tones("just7", "V7")[0][0]; assert abs(size(a, 6, 10)[0] - 968.8) < .3
    b = tones("just7", "ii7")[0][0]; assert all(abs(x - 702) < .3 for x in size(b, 4, 7)), "ii7 里的两个纯五度都要纯"


def test_tuning_rules_on_songs():
    load_all()
    def hits(chords, tuning, key="C"): _, s = tones(tuning, chords, key=key); return {r.id for r, _ in run(from_song(s)) if r.area == "modern"}
    assert not hits("I | IV | V | I", "just") and not hits("I | IV | V7 | I", "meantone") and not hits("I | IV", "12tet")


def test_webern_canon():
    """韦伯恩 op.16 之二是严格的倒影卡农：人声晚四拍，以 G4 为轴"""
    pytest.importorskip("music21")
    from music21 import corpus as mc
    sys.path.insert(0, str(Path(__file__).parent)); import corpus as C
    load_all(); w = C.to_work(mc.parse("webern/webern_dormi_jesu_op_16_no_2"), "atonal", "dormi"); w.lines[0].of, w.lines[1].of = "voice", "clarinet"
    f = lambda **k: list(CLAIMS["mirror"].fn(w, 0, w.end, CLAIMS["mirror"].bind((), dict(lines="clarinet voice", **k))))
    assert not f(axis="G4", lag=4) and len(f(axis="G4", lag=3)) > 20 and len(f(axis="A4", lag=4)) > 20


# —— 拿名作考主张：真的要认，动一个音要能抓出来 ——
def claimed(want, **d):
    load_all(); h = [x.msg for _, _, v in run_claims(snippet(d)) for x in v]; assert bool(h) != want, h


def rot(c, k): c = c.split() if " " in c else list(c); return " ".join(c[k:] + c[:k])


def test_reich():
    pp = "1 2 5 6 7 2 1 6 5 2 7 6"; clap = "xxx.xx.x.xx."; full = [k % 12 for k in range(13)]
    f = lambda ks: dict(idiom="minimal", key="E dorian", meter="12/16", a=" | ".join([rot(pp, 0)] * len(ks)), b=" | ".join(rot(pp, k) for k in ks), claims=[("phase", "A", "a", "b")])
    claimed(True, **f(full)); claimed(False, **f([0, 1, 2, 4])); claimed(False, **f([0, 0, 0]))
    g = lambda ks: dict(idiom="minimal", meter="12/8", a={"clap": " | ".join([rot(clap, 0)] * len(ks))}, b={"clap": " | ".join(rot(clap, k) for k in ks)}, claims=[("phase", "A", "a", "b", dict(step=.5))])
    claimed(True, **g(full)); claimed(False, **g([0, 2, 4]))


def test_rzewski_and_loops():
    """《羊群》：1、12、123…加到头，再从开头逐个减"""
    m = "1 2 3 4 5 6 7 1' 2' 3'".split(); q = sum((m[:k] for k in range(1, 11)), []) + sum((m[k:] for k in range(1, 10)), []); q += ["."] * (-len(q) % 8)
    claimed(True, idiom="minimal", a=" | ".join(" ".join(q[i:i + 8]) for i in range(0, len(q), 8)), claims=[("process", "A", "arch", 1)])
    claimed(False, idiom="minimal", a=" | ".join(["1 2 3 4 5 6 7 1'"] * 4), claims=[("process", "A", "additive")])


def test_rows_in_music():
    row = "G Bb D F# A C E G# B C# Eb F"                     # 贝尔格小提琴协奏曲
    claimed(True, idiom="atonal", key="C chromatic", a="G3 Bb3 D4 F#4 | A4 C5 E5 G#5 | B5 C#6 Eb6 F6", claims=[("row", "A", row)])
    claimed(False, idiom="atonal", key="C chromatic", a="G3 Bb3 D4 F#4 | A4 C5 G#5 E5 | B5 C#6 Eb6 F6", claims=[("row", "A", row)])
    claimed(True, idiom="atonal", key="C chromatic", a="E5 [F5 G5 F5 G5] Db5 [Gb5 Eb5 Gb5 Eb5] | [Ab5 D5] [B4 C5] [A4 Bb4] .", claims=[("row", "A", OP25)])


def test_keyboard_meantone():
    load_all(); hit = lambda key: {r.id for r, _ in run(from_song(tones("meantone12", "I", key=key)[1])) if r.area == "modern"}
    assert hit("Ab") == {"ji_wolf_fifth", "tempered_third_harsh"} and hit("B") == {"tempered_third_harsh"} and not hit("D") and not hit("G")
