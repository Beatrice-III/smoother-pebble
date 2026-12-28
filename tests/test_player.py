"""奏者与引擎的保证：一个人几轨、接缝上的延续、按秒循环、管风琴音栓、蒙图诺抢拍、曼波铃。python tests/test_player.py"""
import sys, warnings
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1])); sys.stdout.reconfigure(encoding='utf-8'); warnings.simplefilter('ignore')
import numpy as np
from yue import *
from yue import render as R
from yue.grid import P, YueError
from yue.ir import SR
from yue.rules import core

core.load_all(); bad = 0


def ok(what, cond, val=''):
    global bad
    bad += not cond; print(('通过 ' if cond else '失败 ') + what, val if not cond else '')


def run():
    def song(idiom='classical', form='A:2', **k): return Song('t', idiom=idiom, form=form, **{'key': 'C', 'tempo': 120, 'human': 0, **k})
    def hits(s, *ids): return {r.id: h for r, h in core.run(core.from_song(s), only=ids)}
    def fails(f, part):
        try: f(); return False
        except YueError as e: return part in str(e)
    def peak(x, lo, hi):
        X = np.abs(np.fft.rfft(x.mean(1) * np.hanning(len(x)), 2 ** 18)); f = np.fft.rfftfreq(2 ** 18, 1 / SR); return 20 * np.log10(X[(f > lo) & (f < hi)].max() + 1e-9)

    # 一架琴拆成几轨
    def two(**k):
        s = song(idiom='romantic'); s.track('rh', sf('piano'), 'chords', at='C4', **k).play('A', '(E4 A4 C6) - - -'); s.track('lh', sf('piano'), 'bass', at='C2', **k).play('A', '(C2 E3) - - -'); return s
    s = two(); ok('独奏钢琴两轨自动合起来查两手', 'keyboard_hands' in hits(s, 'keyboard_hands'))
    s = two(); s.track('vn', sf('violin'), 'lead').play('A', 'C5 - - -'); h = hits(s, 'keyboard_hands', 'keyboard_split'); ok('有别的乐器、没写 player：提示拆开的琴弹不了', 'keyboard_hands' not in h and 'keyboard_split' in h, h)
    s = two(player='钢琴'); s.track('vn', sf('violin'), 'lead').play('A', 'C5 - - -'); ok('写了 player 就按一个人查', 'keyboard_hands' in hits(s, 'keyboard_hands'))
    s = song(idiom='romantic'); s.track('a', sf('piano'), 'chords', player='甲').play('A', '(E4 A4 C6) - - -'); s.track('b', sf('piano'), 'bass', player='乙').play('A', '(C2 E3) - - -'); ok('两个人两架琴不合并', not hits(s, 'keyboard_hands', 'keyboard_split', 'player_unstated'))
    s = song(idiom='romantic', tempo=60); s.track('a', sf('piano'), 'chords').play('A:1', 'C4 - - -'); s.track('b', sf('piano'), 'bass').play('A:1', '. . C4 -')
    p = R.one_keyboard(s, {k: R.performed(s, t)[1] for k, t in s.tracks.items()}); ok('同一个键再弹，先前那声止住', abs(p['a'][0].t + p['a'][0].dur - p['b'][0].t) < 1e-6)
    s = song(idiom='romantic'); s.track('a', sf('piano'), 'chords').play('A:1', 'C4 - - -'); s.track('b', sf('piano'), 'bass').play('A:1', 'C4 - - -'); p = R.one_keyboard(s, {k: R.performed(s, t)[1] for k, t in s.tracks.items()}); ok('同刻同键只响一次', sum(map(len, p.values())) == 1)
    s = song(idiom='latin', form='A:1'); s.track('d', kit('std'), 'drums', player='鼓手').play('A', {'hat': 'x x x x', 'snare': '. x . x'}); s.track('sh', kit('std'), 'perc', player='鼓手').play('A', {'shaker': 'x x x x'}); ok('一名鼓手的两条轨合起来数手', 'three_hands' in hits(s, 'three_hands'))
    s = song(idiom='latin', form='A:1'); s.track('d', kit('std'), 'drums').play('A', {'hat': 'x x x x', 'snare': '. x . x'}); s.track('sh', kit('std'), 'perc').play('A', {'shaker': 'x x x x'}); ok('没写 player 的沙锤算另一个人', not hits(s, 'three_hands'))
    s = song(idiom='counterpoint', form='A:1'); s.track('man', sf('church_organ'), 'chords', at='C4').play('A', '(C4 E4 G4) - - -'); s.track('踏板', sf('church_organ'), 'bass', at='C2', stops='16 8').play('A', 'C2 - - -'); ok('管风琴手脚分开算，16 尺音栓不算踏板越界', not hits(s, 'keyboard_hands', 'organ_pedalboard', 'player_unstated'))

    # 音栓真的响在低八度、高八度
    def organ(st): s = song(form='A:1', tempo=60); s.track('o', sf('church_organ'), 'lead', at='C3', dry=True, stops=st).play('A', 'C3 - - -'); return R.render(s, quiet=True, master=False)[0][SR // 2:2 * SR]
    rel = lambda x, lo, hi: peak(x, lo, hi) - peak(x, 126, 135)
    a, b, c = organ('8'), organ('16 8'), organ('8 4'); ok('只拉 8 尺没有低八度', rel(a, 62, 69) < -20, rel(a, 62, 69)); ok('加 16 尺低八度响起来', rel(b, 62, 69) > -8, rel(b, 62, 69)); ok('加 4 尺高音更亮', rel(c, 515, 531) > rel(a, 515, 531) + 3, (rel(a, 515, 531), rel(c, 515, 531)))
    s = song(idiom='counterpoint', form='A:4'); s.level('A', 'p<f'); t = s.track('o', sf('church_organ'), 'lead').play('A', '1 2 3 4'); v = [n.vel for n in t.snotes()]; ok('管风琴的渐强按小节换级', all(len(set(v[i:i + 4])) == 1 for i in range(0, 16, 4)) and len(set(v)) > 1, v)

    # 接缝
    s = song(form='A:2 B:2'); t = s.track('v', sf('violin'), 'lead', at='C5').play('A', '1 - - - | 5 - - -').play('B', '- - 3 - | 1 - - -'); ok('长音跨段不断', [(n.beat, n.beats) for n in t.snotes()][1] == (4, 6))
    ok('接不上就报', fails(lambda: song().track('v', sf('violin'), 'lead').play('A', '[- 6] 5 - -').snotes(), '前一个音') and fails(lambda: (P('1 - - .') + '[- 6] 5 - -').query(0), '接缝'))
    s = song(form='A:2'); s.chords('A', 'I | [- V7] I'); s.build(); ok('和弦行里的 [- V7]', [round(x[0], 2) for x in s.ch] == [0, 5, 6] and s.ch[0][1] == 5, s.ch)
    s = song(form='A:4 B:2 A\':2'); s.chords('A', 'I | IV | V7 | I'); s.chords('B', 'V'); s.chords("A'", 'V7 | I'); ok("A' 整段重写和弦后不再说切断", not any(f[0] == 'phrase_truncated' for f in core.from_song(s).flags))
    s = song(form="A:8 A':8"); t = s.track('d', kit('std'), 'drums').play("A A'", {'hat': 'x x x x'}).play('A:8', None); t.snotes(); ok("A A' 之后只停了 A:8 会提醒", any("A'" in f[2] for f in t.flags), t.flags)

    # 按秒循环
    s = song(idiom='raga', key='D raga marwa', form='A:4 B:4', tempo='50>140'); s.hold('A:3', 2.0); t = s.track('tanpura', sf('tanpura'), 'pad', at='D3').play('*', '7, 1 1 1,', cycle=5); q = [n.t for n in R.performed(s, t)[1]]; ok('坦布拉不跟速度、延长号和段落', max(abs(b - a - 1.25) for a, b in zip(q, q[1:])) < .01, q)
    ok('按秒循环的错写会报', fails(lambda: t.play('A', '1 1', cycle=0), '秒数') and fails(lambda: t.play('A', '1 1', cycle=4, dyn='p<f'), '不跟小节走'))

    # 蒙图诺、曼波铃
    def mont(c, ch, form='A:4'):
        s = song(idiom='latin', key='Eb major', form=form, tempo=190); s.chords('*', ch); t = s.track('p', sf('piano'), 'chords', at='C4').play('*', comp(c)); return s, t.snotes()
    for c in ('montuno_arp_23', 'montuno_23', 'montuno_32', 'montuno_arp_32'):
        s, ns = mont(c, 'Bb7 | Bb7 | Ebm7 | Ab7'); w = [{round(n.midi) % 12 for n in ns if abs(n.beat - x) < .01} for x in (7.5, 3.5)]; e = {round(x) % 12 for x in s.chord_at(8)[0].pcs()}; b7 = {round(x) % 12 for x in s.chord_at(0)[0].pcs()}
        on = any(abs(n.beat - 8) < .01 for n in ns); ok(f'{c}：换和弦前半拍{"重新起音，不抢" if on else "抢下一个和弦"}，不换和弦不动', w[0] <= (b7 if on else e) and w[1] <= b7, w)
    s, ns = mont('montuno_arp_23', 'Bb7 | Ebm7 | Ebm7 | Ab7'); w = {round(n.midi) % 12 for n in ns if abs(n.beat - 3.5) < .01}; ok('montuno_arp_23 第一小节末也抢', w <= {round(x) % 12 for x in s.chord_at(4)[0].pcs()}, w)
    from yue import patterns as pt
    ok('曼波铃、恰恰铃有声音、有自己的名字', pt.drum('廷巴铃') == 'mambo_bell' and pt.DRUMS['mambo_bell'].gm == 56 and kit('std')['mambo_bell'] is not None and np.abs(kit('std')['cha_bell'].render(__import__('yue.ir', fromlist=['Note']).Note(0, .2, np.array([[0, 56.]]), .8), SR, np.random.default_rng(0))).max() > .05)

    print(f'失败 {bad}'); return bad


def test_player(): assert run() == 0, "看上面打印的“失败”各行"


if __name__ == '__main__': sys.exit(run() > 0)
