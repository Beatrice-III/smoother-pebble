"""主张说的是听到什么，就按实际响的音高核对；规则只看真正奏的那几小节。python -m pytest tests/test_heard.py"""
import sys, warnings
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1])); warnings.simplefilter('ignore')
from yue import *
from yue.rules.core import from_song, load_all, run, run_claims
from yue.view import view

def song(form='A:2', **k): return Song('t', form=form, **{'idiom': 'modal', 'key': 'C', 'tempo': 90, 'human': 0, **k})
def add(s, name, g, src='nylon_guitar', role='lead', at='C4', where='A', **k): return s.track(name, sf(src) if isinstance(src, str) else src, role, at=at, **k).play(where, g)
def false(s): return [h.msg for _, _, hs in run_claims(from_song(s)) for h in hs]
def hits(s, *ids): load_all(); return [(r.id, h.beat) for r, hs in run(from_song(s), only=set(ids)) for h in hs]
def says(tracks, *claims, **k):
    """几条轨 + 几条主张 → 哪些不属实"""
    s = song(**k)
    for n, (g, *a) in tracks.items(): add(s, n, g, *a)
    for c in claims: s.claim(*[x for x in c if not isinstance(x, dict)], **next((x for x in c if isinstance(x, dict)), {}))
    return false(s)


def test_harmonics_count_as_they_sound():
    """{harmonic n} 写的是空弦，听到的是泛音：引用、最高音、留到最后、加倍、第几级，都按听到的"""
    g = {'g': ("G3{harmonic 2} E2{harmonic 4} A2{harmonic 4} G3{harmonic 2} | C4 - - -",)}
    assert not says(g, ('tune', 'A:1', "G4 E4 A4 G4", dict(line='g'))) and says(g, ('tune', 'A:1', "G3 E2 A2 G3", dict(line='g')))
    assert not says(g, ('peak', 'A', 1)) and not says(g, ('singable', 'A')) and says(g, ('withhold', 'A:2', 'A4')) and not says(g, ('withhold', 'A:2', 'C4'))
    assert not says({'a': ("G4 E4 A4 G4 | C5 - - -", 'flute'), 'b': ("G3{harmonic 2} E2{harmonic 4} A2{harmonic 4} G3{harmonic 2} | C4{harmonic 2} - - -",)}, ('double', 'A', 'a', 'b', 0))
    s = song(); add(s, 'g', "G3{harmonic 2} . . . | .", role='chords'); add(s, 'c', "C4 - - - | .", 'cello'); v = view(s, 'A:1'); assert 'G3响G4' in v and 'G4·纯五' in v                     # 打印出来核对的也是


def test_bends_count_where_they_rest():
    """弯音停住的地方才算到了那个音；路过的、一碰就回的不算"""
    k = dict(idiom='blues', key='E major', tempo=72)
    t = {'g': ("b3{bend 0 0 .3 .5 1 .5} - - - | . . . .", 'overdriven_guitar'), 'h': (". 3{novib; bend 0 0 .3 -.5 1 -.5} - - | . . . .", 'harmonica', 'counter')}
    assert not says(t, ('meet', 'A', 'g+h'), **k) and says({**t, 'h': (". 3 - - | . . . .", 'harmonica', 'counter')}, ('meet', 'A', 'g+h'), **k)
    up = "4{bend 2} - 3 1 | 5 - 1 -"; assert says({'g': (up, 'clean_guitar')}, ('peak', 'A', 2), **k) and says({'g': (up, 'clean_guitar')}, ('withhold', 'A:2', '5'), **k)               # 推上去的 5 已经给过
    back = "4{bend 0 0 .2 2 .7 2 1 0} - - 1 | 5 - 1 -"; assert says({'g': (back, 'clean_guitar')}, ('withhold', 'A:2', '5'), **k)
    touch = "4{bend 0 0 .5 2 1 0} - - 1 | 5 - 1 -"; assert not says({'g': (touch, 'clean_guitar')}, ('withhold', 'A:2', '5'), **k)
    assert not says({'g': ("1 3 4{bend 2} - | 1 - - -", 'clean_guitar')}, ('tune', 'A', "1 3 5 - | 1 - - -"), **k)
    assert not says({'g': ("1 3 4{bend 0 0 .5 0 .55 2 1 2} - | 1 - - -", 'clean_guitar')}, ('tune', 'A', "1 3 4 - | 1 - - -"), **k)                                                    # 起音就是写的那个，弯当装饰


def test_registers_that_move_the_octave():
    """没有八尺的音栓、自带升降八度的合成音色，按响的高低；有八尺的照写的"""
    s = song(idiom='classical'); add(s, 'o', "C4 E4 G4 - | C4 - - -", 'church_organ', stops='4'); add(s, 'f', "C5 E5 G5 - | C5 - - -", 'flute', 'counter'); s.claim('double', 'A', 'f', 'o', 0); assert not false(s)
    s = song(idiom='classical'); add(s, 'o', "C4 E4 G4 - | C4 - - -", 'church_organ', stops='16 8'); add(s, 'f', "C4 E4 G4 - | C4 - - -", 'flute', 'counter'); s.claim('double', 'A', 'f', 'o', 0); assert not false(s)
    low = synth(layers=[dict(osc='saw', semi=-12)]); s = song(idiom='electronic'); add(s, 'x', "C4 E4 G4 - | C4 - - -", low); add(s, 'f', "C3 E3 G3 - | C3 - - -", 'cello', 'counter'); s.claim('double', 'A', 'f', 'x', 0); assert not false(s)


def test_tihai_counts_its_cycle_from_the_section():
    """前面有别的拍号时，圈从所在段落（或罩着它的 tala 主张）的起点数，不从全曲第一拍数"""
    def bad(*cs):
        s = song("A:1 B:4", idiom='raga', key='D raga megh', tempo=60); s.meter('A', '3/4'); add(s, 'fl', "1 - -", 'bansuri', at='D4').play('B', "2 - 1 - | 4 2 1 4 | 2 1 4 2 | 1 - - -"); s.track('d', kit('std'), 'drums').play('*', {'tabla_na': 'x'})
        for c in cs: s.claim(*c[:-1], **c[-1])
        return any('同一句三遍' in m for m in false(s))
    T = lambda **k: ("tihai", "B:2-3", "fl", k)
    assert not bad(T()) and not bad(T(cycle=4)) and not bad(T(cycle=12)) and bad(T(cycle=8)) and bad(T(cycle=5)); assert not bad(("tala", "B:2-3", "keherwa", {}), T(cycle=8))


def test_ringing_tail_is_not_a_solo():
    """别的声部停下，只剩钢琴先前弹下的余音：不是独奏的一句；停下之后又弹起来的才是。拉奏的长音按着也算"""
    from yue.rules.sound import _spans
    def alone(top, src): s = song('A:2', idiom='romantic'); add(s, 'top', top, src); [add(s, n, "3 - - - | . . . .", 'piano', 'counter', a) for n, a in (('a', 'C3'), ('b', 'C4'))]; return sum(b - a for a, b, on, _ in _spans(from_song(s)) if on == {'top'})
    assert alone("1 - - - | - - - -", 'piano') == 0 and alone("1 - - - | - - 2 -", 'piano') == 2 and alone("1 - - - | 2 - - -", 'piano') == 4 and alone("1 - - - | - - - -", 'violin') == 4


def test_open_strings():
    """拨弦可以隔着弦拨；弓只压得到相邻的弦；空弦上的泛音要写成泛音"""
    g = lambda x, **k: says({'g': (x, 'nylon_guitar', 'chords')}, ('open_strings', 'A', 'g', k)); v = lambda x: says({'v': (x, 'violin')}, ('open_strings', 'A', 'v'))
    assert not g("(G3 E4) - (E2 B3 E4) - | (G3 E4) - - -") and v("(G3 E5) - - - | .") and not v("(G3 E5){pizz} - - - | .") and not v("(G3 D4) - - - | .")
    h = "G3{harmonic 2} - E2{harmonic 3} - | ."; assert g(h) and not g(h, harmonics=True) and g("G4 - - - | .", harmonics=True)              # 没写泛音的 G4 是按出来的


def test_covered_plays_are_not_judged():
    """A' 整段另写了，规则就不拿 A 里那一句去和 A' 比"""
    s = song("A:2 A':2", idiom='jazz', tempo=120, level='mf'); s.chords('A', "C6 | G7"); s.level("A'", 'f'); t = s.track('p', sf('piano'), 'chords', at='C3').play('A', ". . x . | x . . .", dyn='p')
    assert hits(s, 'dyn_far_from_level') == [('dyn_far_from_level', 8.0)]                                                                     # 沿用下来的 p 真的在 f 段里奏
    t.play("A'", ". . x . | x . . .", dyn='mf'); assert not hits(s, 'dyn_far_from_level')
    t.play("A':2", "x . . .", dyn='p'); assert hits(s, 'dyn_far_from_level') == [('dyn_far_from_level', 12.0)]
    s = song("A:2 A':2", idiom='electronic', tempo=90); s.tempo("A'", 170); d = s.track('d', kit('808'), 'drums').play('A', groove('boom_bap')); assert hits(s, 'groove_tempo'); d.play("A'", {'kick': 'x . . .'}); assert not hits(s, 'groove_tempo')


def test_claims_written_again_for_the_varied_section():
    """A' 另写了 tala，A 的那条就不再管 A'"""
    from yue.rules.world import tala_spans
    s = song("A:4 A':4", idiom='raga', key='C raga bhupali'); add(s, 'l', "1 2 3 5 | 6 5 3 2 | 3 - 2 - | 1 - - -"); s.claim('tala', 'A', 'keherwa'); s.claim('tala', "A'", 'tintal')
    assert [(n, a, b) for n, _, a, b in tala_spans(from_song(s))] == [('keherwa', 0, 16), ('tintal', 16, 32)]


def test_noise_has_no_pitch():
    """只有噪声的合成轨（风、浪）没有音高：不算给过那个音，也不进纵向音程；有一层带音高就照算"""
    n = {"osc": "noise", "env": {"a": .5, "d": 1, "s": 0}}
    def one(layers): s = song(); s.track('w', synth(layers), 'texture', at='C4').play('A', "1 - - - | ."); add(s, 'v', "2 - - - | 1 - - -", 'violin'); s.claim('withhold', 'A:2', 'C4', least=0); return s
    assert not false(one([n])) and false(one([n, {"osc": "sine"}])) and '纵向' not in view(one([n]), 'A:1') and '纵向' in view(one([n, {"osc": "sine"}]), 'A:1')


def test_canon_is_called_by_its_name():
    """同时开始、时值放大或缩小的叫比例卡农，翻过来的才叫镜像"""
    from yue import say
    s = song('A:4'); s.claim('canon', 'A', 'a', 'b', 0, form='aug'); s.claim('canon', 'A', 'a', 'b', 0, form='inv'); t = [say.claim(s, *c) for c in s.claims]; assert '比例卡农' in t[0] and '镜像卡农' in t[1]
