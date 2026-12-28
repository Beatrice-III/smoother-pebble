"""对账：源码写的、声音里的、谱上印的是同一首曲子。先证明对账抓得住走样，再拿随手乱写的曲子证明引擎不走样。python -m pytest tests/test_ledger.py"""
import copy, random, sys, warnings
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1])); warnings.simplefilter('ignore')
import numpy as np
import pytest
from yue import *
from yue import ledger, render
from yue.ir import SR
from yue.perform import tied


def song(idiom='film', form='A:2', **k): return Song('t', idiom=idiom, form=form, **{'key': 'C', 'tempo': 120, 'human': .6, **k})
def one(g, src='violin', role='lead', play=None, song_=None, **k):
    s = song(**(song_ or {})); t = s.track('v', sf(src) if isinstance(src, str) else src, role, **{'at': 'C4', **k}).play('A', g, **(play or {})); return s, t
def played(s, t): return render.performed(s, t)[1]
def kinds(s): return {g.kind for g in ledger.audit(s)}


# ───────── 第二轮的硬伤，一条一条 ─────────
def test_pedal_is_not_a_tie():
    """踏板拖长的音碰到下一个同音，仍要重新敲"""
    s, t = one(P("1 [2 1] 7, 6, | 1 2 1 -").slur(), 'piano', pedal='bar', song_=dict(idiom='romantic')); ns = played(s, t)
    assert len(ns) == 8 and not ledger.audit(s)
    s, t = one("1~ - 1 2 | 3 - - -", 'piano', pedal='bar'); assert len(played(s, t)) == 3                    # 真写了延音线的照样并


def test_rolled_chords_arrive_in_turn():
    """琶音、扫弦里第几个音就该晚几份：展开得再慢也不算错位；没展开、方向反了、快了一倍都要说"""
    from yue import perform
    C = "(E2 A2 D3 G3 C4 F4)"; go = lambda g, tempo=60, **k: one(g, 'harp', 'arp', at='C2', song_=dict(idiom='atonal', key='C chromatic', meter='3/4', tempo=tempo), **k)[0]
    for g, tempo, k in [(C + "{arp up 120} - -", 60, {}), (C + "{arp down 200} - -", 60, {}), ("A4 - - | " + C + "{arp up 100 1} - -", 60, {}), (C + "{arp updown 120} - -", 60, {}), (C + "{arp up 200} . .", 120, {}), (C + "{arp up 200} . .", 120, dict(pedal='bar')),
                        (C + "{strum down 400} . .", 200, {}), ("(E2 A2 D3 G3{arp up 200} C4 F4) - -", 60, {}), (C + "{arp up 120; late 200} - -", 60, {}), (f"{C} {C} {C}", 60, dict(art='arp up 120'))]: assert not ledger.audit(go(g, tempo, **k)), g
    A = perform.ARTS['arp']; keep = A.fn
    try:
        for f in (lambda e, a, c: e, lambda e, a, c: keep(e, {**a, 'dir': 'down'}, c), lambda e, a, c: keep(e, {**a, 'ms': 30}, c)): A.fn = f; assert '起音错位' in kinds(go(C + "{arp up 120} - -"))
    finally: A.fn = keep


def test_runs_into_the_beat_are_expected():
    """短倚音、上冲音、刮奏抢在拍前，主音仍落在拍上：不算错位；前一个音短，装饰就挤进它的后七成，不把它掐掉。没有抢、抢多了一倍都要说"""
    from yue import perform
    go = lambda src, at, a, tempo, sl='': one(f"1 [2{sl} 5{{{a}}}] - 3{{{a}}} | [1 2 3{sl} 5{{{a}}}] [3{sl} 5{{{a}}}] 1{{{a}}} .", src, at=at, song_=dict(tempo=tempo))[0]
    for src, at, arts in (('french_horn', 'C4', ('rip 200', 'rip 500', 'scoop 2 300', 'doit', 'fall')), ('violin', 'C5', ('grace', 'grace [-2,-1] 150', 'hua -12 300')), ('nylon_guitar', 'C4', ('grace', 'hua -12 300', 'rake')), ('piano', 'C4', ('grace', 'hua -12 300')), ('流行女声', 'C5', ('grace', 'scoop'))):
        for a in arts:
            for tempo in (80, 160):
                for sl in ('', '~'): assert not (g := ledger.audit(go(src, at, a, tempo, sl))), (src, a, tempo, sl, g[:2])
    A = perform.ARTS['rip']; keep = A.fn
    try:
        for f in (lambda e, a, c: e, lambda e, a, c: keep(e, {**a, 'ms': 1000}, c)): A.fn = f; assert '起音错位' in kinds(one("1 - - . | 5{rip 400} - - -", 'french_horn', song_=dict(tempo=160))[0])
    finally: A.fn = keep


def test_a_staccato_is_not_held():
    """断奏的长音谱上印成短音加休止，写着渐弱的小节里也不算按住"""
    from yue.build import readable
    s, _ = one("[1 2!{stacc}] - - - | 3 - - -", 'flute', at='C5', play=dict(dyn='mf>pp | mf')); g = []; assert not readable(s, g) and not g, g


def test_vibrato_does_not_hide_a_hairpin():
    """气颤让强弱来回摆：渐弱照样看得出来，真没有渐弱也照样查得出来"""
    for v in ('', '{vib 5 25}', '{vib 4 40}'):
        for tempo in (60, 90, 120):
            for d in ('f>mf | p', 'mf<f | p', 'f>p | p'): s, t = one(f"5{v} - - [3~ 2~] | 1 - - -", 'flute', at='C5', play=dict(dyn=d), song_=dict(tempo=tempo)); assert not ledger.audit(s), (v, tempo, d)


def test_free_loop_with_a_written_section(tmp_path):
    """坦布拉按秒循环铺全曲，又给某一段单独写了一句：谱上循环只印一遍、那一段照印，对得上账；循环那一遍漏印了也要说"""
    from yue import engrave, export
    s = song('raga', 'A:4 B:1 C:3', key='D raga megh', tempo=60); s.track('fl', sf('bansuri'), 'lead', at='D4').play('*', "2 - 4 1"); t = s.track('tp', sf('tanpura'), 'pad', at='D3').play('*', "5, 1 1 1,", cycle=4.8); t.play('B', "5, 1 1 1,")
    def book(): tr, meta, _ = engrave.song_tracks(s); return export.to_musicxml(*engrave.score_parts(tr, meta), tmp_path / 'x.musicxml')
    x = book(); assert not ledger.audit(s, x)
    keep = engrave._once
    try: engrave._once = lambda *a: keep(*a)[1:]; x = book()
    finally: engrave._once = keep
    assert '谱上少了起音' in {g.kind for g in ledger.audit(s, x)}


def test_accent_restrikes():
    """同音连线，后一个带重音就重敲，不管前一个带没带；只加揉弦、渐弱的还是一个音"""
    for g, n in [("1!~ - 1! 2 | 1 - - -", 4), ("1~ - 1! 2 | 1 - - -", 4), ("1!~ - 1 2 | 1 - - -", 3), ("1~ - 1{let_ring} 2 | 1 - - -", 3), ("1~ - 1{stacc} 2 | 1 - - -", 4)]:
        for src in ('piano', 'violin'):
            s, t = one(g, src); ns = [x for x in played(s, t) if not x.tie]; assert len(ns) == n, (g, src); assert not ledger.audit(s)
    s, t = one("1~ - 1{vib 6 40} - | 1 - - -"); a, b = played(s, t)[:2]; assert b.tie and abs(a.t + a.dur - b.t) < .02      # 接着奏，不重起
    s, t = one("1 1 1 1 | 1 - - -", art='legato'); assert not any(x.tie for x in played(s, t))                              # 整轨连奏里的同音反复也要一下一下
    a, b, c = one("1~ 1{lv} 2 -")[1].snotes()[:3]; assert tied(a, b) and not tied(b, c)


def test_swing_keeps_equal_notes_equal():
    """一拍里有十六分或连音，这一拍照写的奏平；连进连音的音两头用同一把尺子"""
    k = dict(song_=dict(idiom='jazz', feel='swing_medium', human=0))
    s, t = one("[1 2 3 4] [5 6] [7 1' 7] [5 3] | 1 - - -", 'tenor_sax', **k); q = [round(x.t * 2, 3) for x in played(s, t)]
    assert q[:4] == [0, .25, .5, .75] and q[4:6] == [1, 1.667] and q[6:9] == [2, 2.333, 2.667] and q[9:11] == [3, 3.667]
    s, t = one("[1 2 -] [- - 3] [- 1 7,] [1 2] | [3 4] [- 4 5] 1 -", 'tenor_sax', **k); ns = played(s, t)
    assert all(-1e-3 < b.t - a.t - a.dur < .02 for a, b in zip(ns, ns[1:]))                                      # 不叠也不缺


def test_open_hat_survives():
    """同一刻写着开镲和闭镲：开镲照响，到下一次闭镲才止"""
    for seed in range(6):
        s = song('electronic', 'A:4', seed=seed); d = s.track('d', kit('808'), 'drums', human=.8).play('A', {'hat': 'xxxx' * 4, 'openhat': '..x.' * 4})
        opens = [n for n in played(s, d) if n.p['drum'] == 'openhat']; assert len(opens) == 16 and min(n.p['choke'] for n in opens) > .06; assert not ledger.audit(s)


def test_held_note_follows_the_hairpin():
    """能持续的乐器只按一个音，写了 < > 也真的变；忽然变和音里自写的起伏不算"""
    def lv(g, dyn, src='violin', **k):
        s, t = one(g, src, play=dict(dyn=dyn), **k); assert not ledger.audit(s); n = played(s, t)[0]
        return [float(np.interp(n.dur * q, n.gain[:, 0], n.gain[:, 1])) for q in (.1, .5, .97)] if n.gain is not None else [0, 0, 0], t.snotes()
    (a, b, c), sn = lv("1 - - - | - - - -", "p<f"); assert b - a > 3 and c - b > 3 and sn[0].p['line'][-1] == (8.0, pytest.approx(.75, abs=1e-3))
    (a, b, c), _ = lv("1 - - - | - - - -", "p<f | f>p"); assert b - a > 7 and b - c > 7
    (a, b, c), sn = lv("1 - - - | - - - -", "p | f"); assert abs(c - a) < 2.5 and 'line' not in sn[0].p
    assert 'line' not in lv("1{swell 6 .5} - - - | - - - -", "p<f")[1][0].p and 'line' not in lv("1 - - - | - - - -", "p<f", 'piano')[1][0].p
    s, t = one("1 - - - | - - - -"); s.level('A', 'pp<p>pp'); assert [round(v, 2) for _, v in t.snotes()[0].p['line']] == [.26, .38, .26]          # level 半路的折点也在
    s, t = one("1~ - 1 - | 2 - - -", play=dict(dyn='p<f')); assert len(played(s, t)) == 2 and not ledger.audit(s)                                 # 延音线两头的渐变接成一条
    s, t = one("1 - - - | - - - -", play=dict(dyn='pp<f'), song_=dict(tempo=60)); x, _ = render.render(s, master=False, quiet=True); e = lambda a, b: 10 * np.log10((x[int(a * SR):int(b * SR)] ** 2).mean())
    assert e(6.5, 7.5) - e(.5, 1.5) > 8                                                                           # 真的听得出，不只是曲线


def test_cells_hold_their_level():
    """dyn 里 | 分开的格子：单写一个力度，整格都是它；要滑写 < >，没写全当场报错"""
    s, t = one("1 1 1 1 | 2 2 2 2", play=dict(dyn='ff | f>mf')); v = [n.vel for n in t.snotes()]; assert v[:4] == [.87] * 4 and v[4] == .75 and v[4] > v[5] > v[6] > v[7] > .62
    s, t = one("1 1 1 1 | 2 2 2 2"); s.level('A', 'p | f'); assert [n.vel for n in t.snotes()] == [.38] * 4 + [.75] * 4
    for d in ('p f', 'p<', '<f', 'p<<f'):
        with pytest.raises(YueError): one("1 1 1 1", play=dict(dyn=d))
        with pytest.raises(YueError): song().level('A', d)


# ───────── 对账抓得住走样 ─────────
def cut(ns): ns[3].dur = .002
def drop(ns): ns.pop(3)
def twice(ns): ns.insert(4, copy.copy(ns[3]))
def shove(ns): ns[3].t += .4
def smear(ns): ns[3].dur += .2
def limp(ns): ns[5].t += .12
def flat(ns): ns[-1].gain = None
def shout(ns): ns[3].vel = 1.0


@pytest.mark.parametrize('hurt,kind', [(cut, '被掐断'), (drop, '少了起音'), (twice, '多了起音'), (shove, '起音错位'), (smear, '重叠'), (limp, '长短走样'), (flat, '渐变没有发生'), (shout, '力度走样')])
def test_audit_catches(monkeypatch, hurt, kind):
    s, t = one("1 2 3 4 | [5 6] [7 1'] 2' 1' | 5 - - - | - - - -", 'oboe', song_=dict(form='A:4'), play=dict(dyn='p | p | p<f | f')); assert not ledger.audit(s)
    real = render.performed
    def bad(*a, **k): sn, out = real(*a, **k); hurt(out); return sn, out
    monkeypatch.setattr(render, 'performed', bad); assert kind in kinds(s)


def lose(r): r.notes.pop(3)
def extra(r): x = copy.copy(r.notes[3]); x.midi += 5; r.notes.append(x)
def soft(r): r.notes[3].dyn = .16
def mute(r): r.notes[0].dyn = None
def plain(r): r.level = lambda *a: (.38, 'p')
def slow(r): r.tempo = lambda b: 100


@pytest.mark.parametrize('hurt,kind', [(lose, '谱上少了起音'), (extra, '谱上多了起音'), (soft, '谱上力度不符'), (mute, '谱上没有力度'), (plain, '谱上没画渐变'), (slow, '谱上速度不符')])
def test_audit_catches_on_paper(monkeypatch, hurt, kind):
    from yue import readback
    from yue.build import readable
    s, t = one("1 2 3 4 | 5 - 1' - | 5 - - - | - - - -", 'oboe', song_=dict(form='A:4'), play=dict(dyn='mp | mf | p<f | f')); g = []; assert not readable(s, g) and not g
    real = readback.read
    def bad(p): r = real(p); r.notes.sort(key=lambda n: n.beat); hurt(r); return r
    monkeypatch.setattr(readback, 'read', bad); g = []; readable(s, g); assert kind in {x.kind for x in g}


# ───────── 随手乱写，三样也对得上 ─────────
def scribble(r):
    """一首乱写但合法的曲子：节奏、连线、重音、装饰、力度、律动、踏板随机"""
    idiom, src, role, k = r.choice([('romantic', 'piano', 'lead', dict(pedal=r.choice([None, 'bar']))), ('film', 'violin', 'lead', {}), ('film', 'oboe', 'lead', {}), ('jazz', 'tenor_sax', 'lead', dict(feel=r.choice(['swing_medium', 'swing_hard', 'laidback', None]))),
                                    ('film', 'cello', 'lead', dict(art=r.choice([None, 'legato', 'portato']))), ('jazz', 'jazz_guitar', 'lead', dict(feel='swing_auto')), ('chinese', 'pipa', 'lead', {}), ('film', 'french_horn', 'lead', dict(late=r.choice([0, 20])))])
    s = song(idiom, 'A:4 B:4', tempo=r.choice([60, 92, 140, "70>110"]), human=r.choice([0, .4, 1]), seed=r.randrange(99))
    def beat():
        def tok():
            x = str(r.choice([1, 1, 2, 3, 5, 6])) + r.choice(['', '', "'", ','])
            return x + r.choice(['', '', '', '', '!', '{stacc}', '{tenuto}', '{v .5}', '{grace}'] if x[-1] != "'" else [''])
        n = r.choice([1, 1, 1, 2, 2, 3, 4]); w = [tok() + r.choice(['', '', '~']) for _ in range(n)]
        for i in range(1, n):
            if r.random() < .15 and '{' not in w[i - 1]: w[i - 1], w[i] = w[i - 1].rstrip('~'), '-'
        return w[0] if n == 1 else '[' + ' '.join(w) + ']'
    bars = lambda: ' | '.join(' '.join(beat() for _ in range(4)) for _ in range(3)) + ' | ' + r.choice(["1 - - -", "5 - 1 -", "1 - - ."])
    dyn = lambda: r.choice(['p', 'p<f', 'f>p', 'p<f>p', 'p | mf | p<f | f>mp', 'mf | f | ff | f>mf', 'mp - - f | ff | p p<f - - | f>p', 'p<f | - | mp - ff - | - - p -'])
    t = s.track('v', sf(src), role, at='C4', **k); t.play('A', bars(), dyn=dyn()); t.play('B', bars()); s.level('B', r.choice(['p', 'mp<f', 'f>pp', 'p | f | mf>p | p'])); return s


def band(r):
    """几轨一起乱写：钢琴两手、和弦轨、管风琴、拨弦低音、鼓组、合成铺底、两声部一轨、按秒循环"""
    idiom = r.choice(['jazz', 'pop', 'classical', 'electronic', 'film']); feel = r.choice([None, 'swing_medium', 'laidback', 'dilla', 'funk16', 'samba']) if idiom != 'classical' else None
    s = song(idiom, "A:4 B:4 A':4", tempo=r.choice([72, 104, 150]), human=r.choice([0, .5, 1]), seed=r.randrange(99), feel=feel); s.chords("A B", "I vi | IV | ii V | I"); s.level('A', r.choice(['mp', 'p<f', 'mf>p | p | p<f | f'])); s.level('B', r.choice(['f', 'mf<ff>p']))
    q = lambda n: ' '.join(r.choice(['x', 'x', '.', '[x x]', '[. x]', '[x . x x]', '-']) if i else 'x' for i in range(n)).replace('. -', '. .')
    m = lambda: ' | '.join(' '.join(r.choice(['1', '3', '5', '[1 2]', '[5 6 5]', '[3 2 1 2]', "[- 1']", '(1 3)', '-']) if i else '1' for i in range(4)) for _ in range(4))
    s.track('rh', sf('piano'), 'lead', at='C5', pedal=r.choice([None, 'chord'])).play("A B", P(m()).slur() if r.random() < .5 else m()); s.track('lh', sf('piano'), 'chords', at='C3').play("A B", q(4))
    s.track('org', sf('church_organ'), 'chords', at='C4').play("A", "x - x{stops 16 8 4} -", dyn=r.choice(['p<f', 'mf', 'mf - ff - | ff | p | p - f -'])); s.track('bs', sf('fingered_bass'), 'bass', at='E1').play("A B", r.choice(["h1 - [h5 h1] -", "h1 [. h1] h5 [h3 h1]"]))
    s.track('pad', synth('pad_warm'), 'pad', at='C4').play("B", r.choice(["x - - - | - - - -", "x - x -"]), dyn=r.choice(['p<f', 'p | f | f>p | p']))
    s.track('vn', sf('violin'), 'counter', at='G4').play("A B", ["1 - - - | 5 - - - | 3 - - - | 1 - - -", "3, - 2, - | 5, 6, 7, 5, | 1 - 7, - | 5, - - -"], dyn=r.choice(['p<f', 'f>p<f', 'mp']))
    s.track('d', kit('std'), 'drums').play("A B", {'kick': 'x...x...', 'snare': '..x...x.', 'hat': r.choice(['xxxxxxxx', 'xoxoxoxoxoxoxoxo', 'x..xx..xx..x']), 'openhat': r.choice(['.......x', '..x...x.'])}); return s


@pytest.mark.parametrize('seed', range(300))
def test_scribbles_add_up(seed):
    s = (scribble if seed % 3 else band)(random.Random(seed)); g = ledger.audit(s); assert not g, '\n'.join(ledger.tell(s, g))


@pytest.mark.parametrize('seed', range(300, 330))
def test_scribbles_on_paper(seed):
    """连谱面一起对：读谱的人照印出来的奏，和声音是同一首"""
    from yue.build import readable
    s = (scribble if seed % 3 else band)(random.Random(seed)); g = []; why = readable(s, g); assert not why and not g, why or '\n'.join(ledger.tell(s, g))
