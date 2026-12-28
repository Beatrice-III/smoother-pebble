"""型库与出处：型、raga、木卡姆、音阶、塔拉、iqa、锣圈都拿抄本逐点比对；规则认的型就是型库里的型。python -m pytest tests/test_patterns.py"""
import sys
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from yue import modes, patterns as pt, sources as S
from yue.grid import YueError
from yue.rules import rhythm
from yue.rules.core import load_all, run, run_claims, snippet

load_all()
hits = lambda **d: {r.id: v for r, v in run(snippet(dict(idiom="latin", tempo=184, **d)))}


def test_every_entry_matches_its_source():
    assert not (b := S.check()), b


def test_check_catches_drift():
    """把任何一个核对过的型挪一格、调头，都要被抓出来"""
    caught = total = 0
    for k, g in pt.GROOVES.items():
        for row in {x for r in (S._entry(S.GROOVE, k)[1] or (0, 0, {}))[2] for x in r.split('+')}:
            p = pt.P(g[row]); n = p.counts[0]
            if n < 3 or len(p.query(0)) in (n * p.bars, 0): continue            # 填满的行挪一格还是它自己
            total += 1; caught += bool(S.compare({**g, row: p.shift(f"1/{n}")}, k))
    assert total > 200 and caught == total, (caught, total)


@pytest.mark.parametrize("sec", ["二侧在前", "三侧在前"])
def test_shell_side(sec):
    """三份谱例里鼓壳踩正拍的一小节都在二侧；型库、规则、主张说的是同一侧"""
    a = "_23" if sec == "二侧在前" else "_32"; two = 0 if a == "_23" else 1
    for g, row in (("salsa", "cascara"), ("campaneo", "mambo_bell"), ("salsa_mambo", "cowbell"), ("guaguanco", "cascara"), ("rumba_clave", "cascara"), ("mozambique", "cowbell")):
        b = S.proven(g + a, row); assert {0, 2, 4} <= b[two] and not b[two] & {1, 3} and b[1 - two] & {1, 3} and b[two] in rhythm.CAS2 and (b[1 - two] in rhythm.CAS3 or g == "salsa_mambo"), (g, b)


def test_right_shell_passes_and_reversed_fails():
    for g, row in (("salsa", "cascara"), ("campaneo", "mambo_bell"), ("salsa_mambo", "cowbell")):
        for a, d in (("_23", "2-3"), ("_32", "3-2")):
            lib = pt.GROOVES[g + a]; good = {"clave": lib["clave"], row: lib[row]}; bad = {**good, row: '|'.join(lib[row].split('|')[::-1])}
            c = [("clave", "*", d)]
            assert "cascara_clave_align" not in hits(form="A:4", drums=good) and "cascara_clave_align" in hits(form="A:4", drums=bad), (g, a)
            if row == "cascara": assert not [h for *_, v in run_claims(snippet(dict(idiom="latin", form="A:4", drums=good, claims=c))) for h in v] and [h for *_, v in run_claims(snippet(dict(idiom="latin", form="A:4", drums=bad, claims=c))) for h in v]


def test_one_bar_bell_has_no_side():
    """一小节一循环的手铃两侧同形，中间夹了停顿小节也不许说它放反"""
    d = {"clave": pt.GROOVES["salsa_23"]["clave"], "cowbell": "X.xxX.xx|X.xxX.xx|X.xxX.xx|X.xX....|X.xxX.xx|X.xxX.xx|X.xxX.xx|X.xX...."}
    assert "cascara_clave_align" not in hits(form="A:8", drums=d) and "cascara_clave_align" not in hits(form="A:8", drums={**d, "cowbell": "X.xxX.xx|X.xX...."})


def test_every_two_sided_groove_is_clean():
    """型库里带 clave 方向的型，自己过得了 clave 的全部规则"""
    for k, g in pt.GROOVES.items():
        if g.clave and g.meter.text == "4/4" and g.bars == 2: assert not {"cascara_clave_align", "clave_direction_flip", "clave_mix", "bell_bongo_swap"} & set(hits(form="A:8", drums=dict(g))), k


def test_unproven_cannot_be_a_must():
    for name, row in (("songo", "cowbell"), ("salsa_32", "maracas"), ("rock_basic", "kick"), ("没有的型", "clave")):
        with pytest.raises(YueError): S.proven(name, row)
    assert rhythm.SON3 == {0, 3, 6} and rhythm.RUM3 == {0, 3, 7} and rhythm.TWO == {2, 4} and rhythm.BOSSA2 == {2, 5}


def test_bell_bongo_swap():
    m = "x x x x x x . x"; o = ". . . . . . x ."; b = "x . x x x . x x"
    swap = lambda bongo, low, bell, **k: "bell_bongo_swap" in hits(form="A:4", drums=dict(bongo_hi=bongo, bongo_lo=low, cowbell=bell), **k)
    assert swap(f"{m} | {m} | . | .", f"{o} | {o} | . | .", f". | . | {b} | {b}") and swap(f". | . | {m} | {m}", f". | . | {o} | {o}", f"{b} | {b} | . | .")
    assert not swap(f"{m} | x x x x . . . . | . | .", f"{o} | . | . | .", f". | . | {b} | {b}")
    assert not swap(m, o, b)                                  # 从头交织到尾，是两个人


def test_varieties_of_iqa():
    """同一个 iqa 的两种谱例都认；少一个骨架 tek 不认"""
    f = lambda name, **d: [h for *_, v in run_claims(snippet(dict(idiom="maqam", key="D bayati", d=d.pop("d"), claims=[("iqa", "*", name)], **d))) for h in v]
    k = dict(meter="2/4", lead="1 2 | 3 1")
    assert not f("fallahi", d=dict(darbuka_dum="X...X...", darbuka_tek=".x.x..x."), **k) and not f("fallahi", d=dict(darbuka_dum="X...X...", darbuka_tek="..x...x.", darbuka_ka=".x.x...."), **k) and f("fallahi", d=dict(darbuka_dum="X...X...", darbuka_tek="......x."), **k)


@pytest.mark.parametrize("claim,name,tempo", [("backbeat", "rock_basic", 120), ("four_floor", "house", 124), ("one_drop", "reggae_one_drop", 140), ("dembow", "reggaeton", 92), ("samba", "samba", 100), ("baiao", "baiao", 105), ("half_time", "rock_halftime", 140),
                                              ("dnb", "dnb", 174), ("two_step", "uk_garage", 130), ("bo_diddley", "bo_diddley", 104), ("tresillo", "tresillo", 120), ("habanera", "habanera", 72), ("waltz", "waltz", 150), ("polonaise", "polonaise", 96)])
def test_claimed_groove_is_the_library_one(claim, name, tempo):
    """说“这是某型”的主张，用型库里同名的型去写必须属实"""
    g = pt.GROOVES[name]; assert not [h for *_, v in run_claims(snippet(dict(idiom="latin", form="A:4", meter=g.meter.text, tempo=tempo, drums=dict(g), chords="C", claims=[("groove", "*", claim)], **({"p": (". x x", dict(role="chords"))} if claim == "waltz" else {})))) for h in v]


def test_find_shows_source():
    from yue.kit import find
    t = pt.show("salsa_23"); assert "〔核实〕" in t and "https://" in t and "〔自拟〕" in t            # 加花、推进是自编的，不能沾主型的光
    assert "未核实" in pt.show("songo") and "tanarang.com" in find("bageshri")


def test_raga_rests_only_judged_when_sourced():
    g = {**modes.RAGA, **modes.RAGA2}; assert g["bageshri"].known and not g["malahari"].known and g["vibhas"].vadi == 8 and g["gujari_todi"].samvadi == 1 and g["megh"].vadi is None
