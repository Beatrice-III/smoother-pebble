"""音高与写法：写下什么就响什么。凡能对全部音阶、任意一条谱都成立的，就对全部查。"""
import random
from fractions import Fraction as F
import numpy as np, pytest
from yue import *
from yue import theory
from yue.grid import YueError, note_num, pat
from yue.kit import find, moves
from yue.song import Track
from yue.theory import Key

NAMES = [f"{l}{a}{o}" for o in (3, 4, 5) for l in 'CDEFGAB' for a in ('', 'b', '#', 'qb', 'qs')]
MODES = sorted(theory.SCALES); LAWS = {'just_major', 'just_minor'}                    # 纯律大小调是一套律制：音名就是它的键


def song(form='A:1', **k): return Song('t', **{**dict(idiom='film', key='C', form=form, human=0), **k})
def play(g, form='A:1', dyn=None, at='C4', src='violin', role='lead', chords=None, **k):
    s = song(form, **k)
    if chords: s.chords('*', chords)
    return s, s.track('v', sf(src), role, at=at).play('*', g, dyn=dyn)
def midi(g, n=None, **k): return [x.midi for x in play(g, meter=f"{n or len(g.split())}/4", **k)[1].snotes()]
def ev(p, it=0): return [(e.t, e.d, e.tok.kind, e.tok.n, e.tok.acc, e.tok.oct, e.slur) for e in sorted(p.query(it), key=lambda e: (e.t, e.voice, e.stack, e.tok.n))]


# —— 音高 ——
@pytest.mark.parametrize('tonic', ['C', 'F#', 'Eqb'])
def test_names_are_pinned_in_every_mode(tonic):
    """绝对音名进、同一音高出：全部音阶，连中立音"""
    want = [note_num(x) for x in NAMES]; assert want[NAMES.index('Bqb3')] == 58.5
    for m in MODES:
        if m in LAWS: continue
        got = midi(' '.join(NAMES), key=f"{tonic} {m}"); assert np.allclose(got, want, atol=1e-6), (m, [(n, g) for n, g, w in zip(NAMES, got, want) if abs(g - w) > 1e-6][:4])


def test_degrees_are_never_pulled_onto_a_neighbour():
    """级数加升降也写什么是什么：全部音阶逐级；中立级的 b #  到相邻的半音"""
    for m in MODES:
        if m in LAWS: continue
        k = Key.parse(f"C {m}"); ok = []
        for d in range(1, k.scale.ndeg + 1):
            for a in (0, -1, 1):
                try: ok.append((('', '#', 'b')[a] + str(d), k.note(d, a)[0]))
                except YueError: pass
        w = [t for t, _ in ok if len(t.strip('#b')) == 1]; got = midi(' '.join(w), key=f"C {m}"); want = [x for t, x in ok if t in w]
        assert np.allclose(got, want, atol=1e-6), (m, [z for z in zip(w, got, want) if abs(z[1] - z[2]) > 1e-6][:4])
    assert midi("b7 #3 7 3", key='C rast') == [70, 64, 70.5, 63.5] and midi("b2 #2 2", key='D bayati', at='D4') == [63, 64, 63.5]


def test_own_table_of_a_few_notes():
    """tuning 写成七个音的表：级数落到表上，音名和临时升降不被拉走；十二个音的表是律制，音名是它的键"""
    t = "cents:0,200,350,500,700,900,1050"; assert midi("1 3 7 b7 #4 Bb4 B3 E4 Bqb3", tuning=t) == [60, 63.5, 70.5, 70, 66, 70, 59, 64, 58.5]
    t = "cents:0,76,193,310,386,503,580,697,773,890,1007,1083"
    for k in (dict(tuning=t), dict(key=f"C {t}")): assert np.allclose(midi("E4 Bb4", **k), [63.86, 70.07])


def test_chords_still_follow_the_mode():
    """和弦音照旧落到调自带的律上；临时升降和下行音列里的音不被拉走"""
    assert midi("h1 h3 h5", chords='I', key='C rast') == [60, 63.5, 67] and midi("#h1 h1", chords='I', key='D bayati', at='D4') == [63, 62] and midi("h1", chords='bVII', key='C rast') == [70] and midi("bh3", chords='I', key='C rast') == [63]


def test_ornaments_use_the_neutral_neighbour():
    """带中立音的调：倚音、颤音、波音不写音程时，邻音是调里那一个，不是最近的整半音"""
    from yue.render import performed
    ms = [m for m in MODES if theory.SCALES[m].period == 12 and any(x % 1 == .5 for x in theory.SCALES[m].steps)]; assert len(ms) > 15
    for m in ms:
        sc = theory.SCALES[m]; w = [str(l) for l in sc.labels if isinstance(l, int)]
        for art in ('grace', 'trill', 'mordent_up', 'mordent_down'):
            s, t = play(' '.join(f"{x}{{{art}}}" for x in w), key=f"C {m}", meter=f"{len(w)}/4", tempo=60)
            for n, d in zip(performed(s, t)[1], w):
                hi, lo = max(n.pitch[:, 1]), min(n.pitch[:, 1]); assert all(min(abs((x - y + 6) % 12 - 6) for y in sc.steps) < .02 for x in (hi, lo)) and .5 < hi - lo < 4.1, (m, art, d, lo, hi)


@pytest.mark.parametrize('law', ['24edo', '24edo@C'])
def test_quarter_tone_law_agrees_with_quarter_tone_modes(law):
    """主音本身是中立音的调，写不写 24 平均都是同一套音"""
    for m in MODES:
        sc = theory.SCALES[m]
        if sc.period != 12 or any(abs(2 * x - round(2 * x)) > 1e-6 for x in sc.steps): continue
        g = ' '.join(str(l) for l in sc.labels if isinstance(l, int) and l < 10)
        for t in ('C', 'Eqb', 'F#', 'Bqb'): assert np.allclose(midi(g, key=f"{t} {m}", tuning=law), midi(g, key=f"{t} {m}"), atol=1e-6), (law, t, m)


GRAMMARS = [m for m in MODES if Key.parse(f"C {m}").grammar]


def test_every_named_mode_has_a_scale():
    from yue import modes
    assert not [n for n in [*modes.RAGA, *modes.RAGA2, *modes.MAQAM, *modes.JAPAN] if n not in theory.SCALES]


@pytest.mark.parametrize('tonic', ['C', 'Eqb'])
def test_find_gives_playable_lines(tonic):
    """find 给的每一条走法、特征句照抄进网格，响出来就是说明里的音"""
    assert len(GRAMMARS) > 100
    for m in GRAMMARS:
        k = Key.parse(f"{tonic} {m}"); s, t = play('1', key=f"{tonic} {m}"); s.build(); base = t._tonic(k)
        for zh, lines, rows in moves(k):
            for g, r in zip(lines, rows): assert np.allclose(midi(g, key=f"{tonic} {m}"), [base + x for x in r], atol=1e-6), (m, zh, g, r)
    for m in ('marwa', 'huzam', '拉斯特', 'nahawand'):
        t = find(m); assert all(g in t for _, ls, _ in moves(Key.parse(f"C {m}")) for g in ls)
    assert "特征句：6, 7, 2 3 2" in find('marwa')


# —— 延音 ——
def scribble(r, bars):
    """一条乱写但合法的谱：有跨小节的延音、和弦、连音、断句"""
    out, live = [], False
    for _ in range(bars):
        w = []
        for _ in range(4):
            x = r.choice(['1', '3', "5'", '#4', '(1 3)', '[2 3 5]', '[6 -]', '-', '-', '.', '7,~'])
            if x == '-' and not live: x = '.'
            live = x != '.'; w.append(x)
        out.append(' '.join(w))
    return r.choice([' | ', ' || ']).join(out)


def test_cut_and_rejoin_is_the_same_line():
    """在任何小节线上切开再接回去，一个音不少、一拍不短；半截延音单独拿来用就报错"""
    r = random.Random(7); broke = 0
    for _ in range(200):
        n = r.randint(2, 5); p = P(scribble(r, n)); k = r.randint(1, n - 1); b = p.cut(k + 1, n)
        assert ev(p.cut(1, k) | b) == ev(p) == ev(p.cut(1, k) + b)
        if any(e.t < k < e.t + e.d for e in p.query(0)):
            broke += 1
            with pytest.raises(YueError) as x: play(b, f'A:{n - k}')[1].snotes()
            assert '.cut' in str(x.value)
        else: assert play(b, f'A:{n - k}')[1].snotes() is not None
    assert broke > 20


def test_covered_bars_do_not_swallow_a_tie():
    s, t = play("5 - - - | 1 - - - | - - 2 -", 'A:3')
    on = lambda: [(n.beat, n.beats, n.midi) for n in t.snotes()]
    t.play('A:2', "3 - - -"); assert on() == [(0, 4, 67), (4, 6, 64), (10, 2, 62)]                      # 盖上去的响到小节末：接着它延
    for g in ("3 - - .", None):
        t.play('A:2', g)
        with pytest.raises(YueError) as x: t.snotes()
        assert 'A 第 3 小节' in str(x.value) and '盖掉' in str(x.value)
    t.play('A:3', ". . 2 -"); assert len(on()) == 2


# —— P ——
def test_strings_join_from_either_side():
    a, b = "1 2 3 4", "5 - - -"; want = ev(P(a + ' | ' + b))
    for p in (P(a) + b, a + P(b), P(a) | b, a | P(b)): assert ev(p) == want
    ph = lambda p: [n.phrase[0] for n in play(p, f'A:{p.bars}')[1].snotes()]
    assert ph(P(a) + b) == ph(P(a + ' || ' + b)) == [0, 0, 0, 0, 1] and ph(P(a) | b) == ph(P(a + ' | ' + b)) == [0] * 5 and ph(P("1 2 3{breath} .") | b) == [0, 0, 0, 1]


def test_exact_inversion_of_names():
    """半音倒影：音名与级数同一个结果，翻两次回到原处，拼写也回来"""
    r = random.Random(3); on = lambda p, **k: [(n.midi, n.dia) for n in play(p, meter='6/4', **k)[1].snotes()]
    for _ in range(40):
        g = ' '.join(r.choice([x for x in NAMES if 'q' not in x]) for _ in range(6)); ax = r.choice(NAMES); assert on(P(g).inv(ax, exact=True).inv(ax, exact=True)) == on(g)
        d = [r.choice([1, 2, 3, 4, 5, 6, 7]) for _ in range(6)]; name = lambda x: 'CDEFGAB'[x - 1] + '4'
        for k in ({}, dict(axis=3)): assert on(P(' '.join(map(str, d))).inv(exact=True, **k)) == on(P(' '.join(map(name, d))).inv(exact=True, **k))
    assert midi(P("A3 C4 Eb4 G4").inv("A4", exact=True), 4) == [81, 78, 75, 71] and midi(P("#1 2 3 4").inv(exact=True), 4) == [61, 60, 58, 57]
    assert midi(P("1' 5 1 3").inv(exact=True), 4, key='C chromatic') == [72, 80, 84, 82]                   # 十二音的调里高八度是 12 格，不是 7 格
    for f, say in ((lambda: P("A3 C4 E4 G4").inv(3), 'exact=True'), (lambda: P("h1 h3").inv(exact=True), '和弦音'), (lambda: P("A3 C4").answer('tonal', head=1), '级数')):
        with pytest.raises(YueError) as x: f().query(0)
        assert say in str(x.value)
    assert midi(P("C4 E4 G4 A4").answer(), 4) == [67, 71, 74, 76]


def test_augmented_line_meets_another_meter():
    s = song('A:3'); s.meter('A:3', '3/2'); t = s.track('v', sf('violin'), 'lead', at='C4').play('A', P("5 5 7 [- 6]").aug(2) + "5 - - - - -"); assert [n.beat for n in t.snotes()] == [0, 2, 4, 7, 8]
    with pytest.raises(YueError) as x: play(P("1 2 3").aug(2), 'A:2')[1].snotes()
    assert '分不匀' in str(x.value)
    with pytest.raises(YueError) as x: play((P("1 2 3 4") & "1 - - -") + "1 2 3", 'A:2')[1].snotes()                  # 叠过的一截核对不了，不连累后一截
    assert '3 格' in str(x.value)


# —— 力度、音栓写到拍 ——
def test_dynamics_on_the_beat():
    lv = dict(zip('p mp mf f ff'.split(), (.38, .5, .62, .75, .87))); on = lambda d, bars=2, **k: [round(n.vel, 4) for n in play("1 2 3 4 | 5 4 3 2" if bars == 2 else "1 2 3 4", f'A:{bars}', dyn=d, **k)[1].snotes()]
    assert on("mp - - ff | mf") == [.5] * 3 + [.87] + [.62] * 4 == on("mp@3 ff | mf") == on("mp--ff | mf") and on("mp - - ff", 1) == [.5] * 3 + [.87]
    a = on("p p<f - - | ff"); assert a[:2] == [.38, .38] and np.allclose(np.diff(a[1:4]), .37 / 3, atol=1e-3) and a[4:] == [.87] * 4
    assert on("p<f | -") == on("p<f") and on("p < f") == on("p<f")                                              # 老写法不变
    s = song('A:2'); s.level('A', "mp - - ff | mf"); assert [n.vel for n in s.track('v', sf('violin'), 'lead', at='C4').play('A', "1 2 3 4 | 5 4 3 2").snotes()] == [.5] * 3 + [.87] + [.62] * 4
    for d, say in (("mp - - ff", '|'), ("- p | f", '没有力度可延续'), ("p - f | f", '分不匀'), ("p . f f | f", '认不出'), ("p |", '空的')):
        with pytest.raises(YueError) as x: on(d)
        assert say in str(x.value), d
    with pytest.raises(YueError): song('A:2').level('A', "mp - - ff")


def test_organ_changes_stops_on_the_beat():
    s, t = play("1 1 1{stops 16 8 2.67} 1 | 1 1 1{stops 8} 1", 'A:2', dyn="mp - ff - | ff - mp<f -", src='church_organ', idiom='classical'); n = t.snotes()
    assert [x.vel for x in n] == [.5, .5, .87, .87, .87, .87, .5, .5] and [len(x.p.get('stops') or ()) for x in n] == [0, 0, 3, 3, 3, 3, 1, 1]
    with pytest.raises(YueError): play("1{stops 8} 1 1 1")[1].snotes()
