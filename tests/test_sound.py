"""声音引擎的保证：每条都量波形，不看代码。python tests/test_sound.py"""
import sys, tempfile, warnings
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1])); sys.stdout.reconfigure(encoding='utf-8'); warnings.simplefilter('ignore')
import numpy as np
from yue import *
from yue import measure as M, render as R
from yue.fx import FxError
from yue.ir import SR

bad = 0


def ok(what, cond, val=''):
    global bad
    bad += not cond; print(('通过 ' if cond else '失败 ') + what, val)


def run():
    def song(idiom='pop', form='A:4', **k): return Song('t', idiom=idiom, key='C', form=form, **{'tempo': 120, 'human': 0, **k})
    def go(s, **k): return R.render(s, quiet=True, **{'master': False, **k})
    def one(src, role='lead', play='A4 - - - | - - - -', form='A:2', kw=None, tempo=120, **p):
        s = song(form=form, tempo=tempo); s.track('p', src, role, send={'room': -80}, **(kw or {})).play('A', play, **p); return go(s)

    def sine(amp=(1, 1)): return Fn(lambda hz, t, n, r: np.stack([a * np.sin(2 * np.pi * np.cumsum(hz) / SR) * np.minimum(1, t / .01) for a in amp], 1))
    def tone(x, f):
        m = x.mean(1)[SR // 4:SR * 2]; X = np.abs(np.fft.rfft(m * np.hanning(len(m)), 2 ** 19)); q = np.fft.rfftfreq(2 ** 19, 1 / SR); return 20 * np.log10(X[(q > f * .97) & (q < f * 1.03)].max() + 1e-9)

    # 低切不碰左手
    a, b = (one(sf('piano'), play='A1 - - - | - - - -', tempo=60, kw=dict(dry=d))[0] for d in (False, True)); d = (tone(a, 55) - tone(a, 110)) - (tone(b, 55) - tone(b, 110)); ok('独奏钢琴 A1 的基频几乎不损失', d > -1.5, f'{d:.1f} dB')
    # 力度
    v = {k: one(sf('piano'), 'chords', '1 3 5 3 | 1 3 5 1', dyn=k) for k in ('pp', 'mf', 'ff')}; L = {k: M.lufs(x) for k, (x, _) in v.items()}; ok('pp < mf < ff，且 mf 落在角色目标上', L['pp'] < L['mf'] - 6 and L['ff'] > L['mf'] + 3 and abs(L['mf'] + 28) < .3, {k: round(q, 1) for k, q in L.items()})
    # 工作电平
    i = one(sf('violin'), play='1 3 5 3 | 1 3 5 1', kw=dict(fx=[E.comp()]))[1]['p']['fx'][0]; ok('默认阈值的压缩器有动作', i['gr99'] > 1, i)
    # 声像
    for name, amp in (('居中素材', (1, 1)), ('只有左声道的素材', (1, 0)), ('左右各自独立', (1, .5))):
        q = [M.lufs(one(sine(amp), kw=dict(pan=p))[0]) for p in (-1, -.5, 0, .5, 1)]; ok(f'声像不改响度、不丢内容：{name}', np.ptp(q) < .3, np.round(q, 2))
    # 连音当场跳：写了 glide=0，换音那一刻前后两毫秒就是两个音高，相位不断、没有咔嗒；不写的照旧滑过去
    def slur(**k):
        x = one(synth([{'osc': 'sine', 'phase': 0, 'env': {'a': .002, 's': 1, 'r': .01}}], **k), play="[1 5 1' 5]~ 1 - - | - - - -", tempo=60)[0]; j = int((R.PRE + .25) * SR); f = lambda a, b: np.diff(np.flatnonzero(np.diff(np.sign(x[j + int(a * SR):j + int(b * SR), 0])))).mean(); return SR / 2 / f(-.03, -.001), SR / 2 / f(.001, .03), len(M.find_clicks(x))
    a, b, c = slur(glide=0); ok('glide=0 的连音当场跳到位，不留爆音', abs(a - 261.6) < 6 and abs(b - 392) < 8 and not c, np.round((a, b, c), 1)); a, b, c = slur(); ok('不写 glide 的连音照旧滑过去', b < 380 and not c, np.round((a, b, c), 1))
    # 突变
    x, i = one(sine(), form='A:4', tempo=60, play='A4 - - - | - - - - | - - - - | - - - -', kw=dict(gain=at('A=0 A:3=0 A:3=-40'))); j = int((8 + R.PRE) * SR); r = [20 * np.log10(np.abs(x[k:k + 4800]).max()) for k in (j - 9600, j + 300)]
    ok('自动化突变没有咔嗒，且到点已是新值', not len(M.find_clicks(x)) and abs(r[0] - r[1] - 40) < 1, np.round(r, 1))
    # 变速回声
    s = song(); s.tempo('A:3-4', 60); s.track('p', Fn(lambda hz, t, n, r: (t < .002) * 1., tail=.01), 'lead', dry=True, fx=[E.delay(time='1/4', mix=1, feedback=0, highcut=20000)]).play('A:4', '1 . . .'); x, i = go(s)
    k = int(np.argmax(np.abs(x[:, 0]))) / SR - R.PRE; ok('变速后的回声仍落在拍上', abs(k - s.tm(13)) < .003, (round(k, 3), s.tm(13)))
    # 尾巴
    s = song(form='A:1'); s.track('p', sf('piano'), 'lead', fx=[E.reverb(type='cathedral', decay=12, mix=.3)]).play('A', '1 - - -'); x, i = go(s, master=True); ok('12 秒的混响响得完', i['_']['end_db'] < -55, (i['_']['end_db'], i['_']['dur']))
    ok('文件头是静的', np.abs(x[0]).max() < .001, float(np.abs(x[0]).max()))
    # 循环
    s = song('ambient', tempo=100, loop=True); s.chords('A', 'I | V | vi | IV'); s.track('pad', synth('pad_warm'), 'pad').play('A', 'x - - -'); x, i = go(s, master=True); y = np.concatenate([x[-9600:], x[:9600]]); st = np.percentile(np.abs(np.diff(y, axis=0)), 99); j = np.abs(x[0] - x[-1]).max()
    ok('循环接缝连续，长度精确', j < 3 * st and not len(M.find_clicks(x, True)) and abs(len(x) / SR - 9.6) < 1e-4, (round(float(j), 4), round(float(st), 4)))
    # 分轨之和
    with tempfile.TemporaryDirectory() as td:
        import soundfile as wav
        s = song(form='A:1'); s.bus('g', E.comp()); s.track('a', sf('piano'), 'lead').play('A', '1 3 5 3'); s.track('b', sf('cello'), 'pad', out='g').play('A', '1 - 5, -'); x, i = go(s, stems=True, out=Path(td) / 'x.wav'); t = {k: wav.read(p)[0] for k, p in i['_']['stems'].items()}
        y = t['a'] + t['bus_room'] + t['bus_g']; m = min(len(x), len(y)) - SR // 2; ok('分轨加总线等于母带前混音', np.abs(x[:m] - y[:m]).max() < 1e-4, sorted(t))
    # 升调不混叠
    t = np.arange(SR) / SR; c = Clip(np.stack([np.sin(2 * np.pi * 9000 * t) * .5] * 2, 1).astype(np.float32), keep_pitch=False, root=60); from yue.ir import Note
    y = c.render(Note(0, .3, np.array([[0, 79.]]), .7), SR, None); ok('9 kHz 采样升 19 半音后不折回', np.abs(y[2000:10000]).max() < .01, float(np.abs(y[2000:10000]).max()))
    # 一听就假的几件事，逐条量
    from yue.render import performed, crowd
    def raw(name, play, role='lead', at='C4', lv='mf', players=1, idiom='classical'):
        s = Song('t', idiom=idiom, form='A:2', tempo=120, level=lv); t = s.track('a', sf(name) if isinstance(name, str) else name, role, at=at, players=players).play('A', play); _, ns = performed(s, t); return crowd(s, t, ns, -.05, int(8 * SR)), ns
    def spec(x): X = np.abs(np.fft.rfft(x.mean(1), 2 ** 15)) ** 2; f = np.fft.rfftfreq(2 ** 15, 1 / SR); e = np.geomspace(60, 14000, 41); return 10 * np.log10([X[(f >= a) & (f < b)].sum() + 1e-9 for a, b in zip(e, e[1:])])
    def rep(name, **k):
        x, ns = raw(name, '5 5 5 5 5 5 5 5', **k); S = [spec(x[int((n.t + .05) * SR):int((n.t + .21) * SR)]) for n in ns]; return float(np.median([np.std((a - b)[np.maximum(a, b) > max(a.max(), b.max()) - 40]) for a, b in zip(S, S[1:])]))
    v = {n: rep(n, at=a) for n, a in (('piano', 'C4'), ('rhodes', 'C3'), ('guitar', 'C3'), ('bass', 'E1'), ('violin', 'C5'), ('trumpet', 'C4'))}; ok('同音连弹每一下都不同（谱差 1.2–6 dB）', all(1.2 < q < 6 for q in v.values()), {k: round(q, 1) for k, q in v.items()})
    def hf(x, f0): X = np.abs(np.fft.rfft(x.mean(1))) ** 2; f = np.fft.rfftfreq(len(x), 1 / SR); return 10 * np.log10(X[(f > max(700, 4 * f0)) & (f < 18000)].sum() / X[f > 30].sum())
    v = {n: hf(raw(n, '1 3 5 3 | .', at=a, lv='ff')[0][:2 * SR], h) - hf(raw(n, '1 3 5 3 | .', at=a, lv='pp')[0][:2 * SR], h) for n, a, h in (('piano', 'C4', 330), ('strings', 'C4', 330), ('flute', 'C5', 660), ('trumpet', 'C4', 330), ('clean_guitar', 'C3', 165))}
    ok('奏得重也更亮（pp→ff 高频多 2.5 dB 以上）', all(q > 2.5 for q in v.values()), {k: round(float(q), 1) for k, q in v.items()})
    def still(name, at): x, _ = raw(name, '3 - - - | - - - .', at=at); y = x[int(.9 * SR):int(3.2 * SR)]; L = 10 * np.log10([(y[i:i + 2400] ** 2).mean() + 1e-12 for i in range(0, len(y) - 2400, 1200)]); k = np.arange(len(L)); return float((L - np.polyval(np.polyfit(k, L, 1), k)).std())
    v = {n: still(n, a) for n, a in (('clarinet', 'C4'), ('trumpet', 'C4'), ('cello', 'C3'), ('french_horn', 'C3'))}; ok('长音不是一条直线（起伏 0.3 dB 以上）', all(q > .3 for q in v.values()), {k: round(q, 2) for k, q in v.items()})
    s = Song('t', idiom='classical', form='A:2'); t = s.track('a', sf('violin'), at='G4', players=3).play('A', '1 3 5 -'); a, b = (performed(s, t, i)[1] for i in (0, 1)); ok('群奏里每人各奏各的：起音与揉弦都不同', np.std([x.t - y.t for x, y in zip(a, b)]) > .002 and not np.array_equal(a[2].pitch, b[2].pitch), round(float(np.std([x.t - y.t for x, y in zip(a, b)])) * 1000, 1))
    s = Song('t', idiom='classical', form='A:2', human=0); t = s.track('a', sf('violin'), at='G4').play('A', '1~ 2~ 3 4{pizz} | 1~ 2~ 3 -'); x = R.dry(s, t, performed(s, t)[1], 0, 5 * SR); s2 = Song('t', idiom='classical', form='A:2', human=0); t2 = s2.track('a', sf('violin'), at='G4').play('A', '1~ 2~ 3 . | 1~ 2~ 3 -'); y = R.dry(s2, t2, performed(s2, t2)[1], 0, 5 * SR); ok('夹一个拨奏，前后的连奏不断', np.corrcoef(x[4800:60000, 0], y[4800:60000, 0])[0, 1] > .9)
    s = Song('t', idiom='classical', form='A:1', a4=415); s.track('a', sine(), dry=True).play('A', 'A4 - - -'); x, _ = go(s); X = np.abs(np.fft.rfft(x[:, 0], 2 ** 20)); ok('a4=415 时 A4 就是 415 Hz', abs(np.argmax(X) * SR / 2 ** 20 - 415) < .3, round(float(np.argmax(X) * SR / 2 ** 20), 2))
    # 拨弦的弦体：低音要有基频，坦布拉不断
    from yue.instruments import INSTR; from yue.sampler import _loud
    def low(name, m):
        y = sf(name).render(Note(0, 1.2, np.array([[0, float(m)]]), .62), SR, np.random.default_rng(0)).mean(1)[:int(.35 * SR)]; X = np.abs(np.fft.rfft(y * np.hanning(len(y)), 2 ** 17)); f = np.fft.rfftfreq(2 ** 17, 1 / SR); f0 = 440 * 2 ** ((m - 69) / 12)
        p = [20 * np.log10(X[(f > f0 * (k - .4)) & (f < f0 * (k + .4))].max() + 1e-9) for k in range(1, 9)]; return max(p[0], p[1]) - max(p)
    v = {f'{n} {m}': low(n, m) for n in ('sanxian', 'pipa', 'shamisen', 'guqin', 'guzheng') for m in {int(INSTR[n].best_lo), 50, 57}}; ok('三弦、琵琶、筝、古琴低音区：基频或二次分音不低于最强分音 12 dB', all(q > -12 for q in v.values()), {k: round(float(q), 1) for k, q in v.items() if q <= -12})
    v = {m: _loud(sf('sanxian').render(Note(0, .5, np.array([[0, float(m)]]), .7), SR, np.random.default_rng(0))) for m in (43, 52, 60, 67, 74)}; ok('垫弦体之后音区之间一样匀（差 6 dB 以内）', max(v.values()) - min(v.values()) < 6, {k: round(float(q), 1) for k, q in v.items()})
    s = Song('t', idiom='raga', form='A:4', key='D raga marwa', tempo=60); s.track('tp', sf('tanpura'), 'pad', at='D3', human=.5).play('*', '7, 1 1 1,', cycle=4.8); x = R.render(s, master=False, quiet=True)[0].mean(1); h = SR // 10
    e = 10 * np.log10((x[:15 * SR].reshape(-1, h) ** 2).mean(1) + 1e-12)[2:]; v = max(e[k:k + 14].max() - e[k:k + 14].min() for k in range(len(e) - 14)); ok('坦布拉一轨就不断（任意 1.4 秒里起伏 9 dB 以内，原来是 15）', v < 9, round(float(v), 1))
    # 越界当场报错
    for what, f in {'E.reverb(decay=99)': lambda: E.reverb(decay=99), 'E.delay(time="1/8x")': lambda: E.delay(time='1/8x'), '自动化越界': lambda: E.comp(threshold=at('A=-20 A.end=5')), '不能走曲线的参数': lambda: E.reverb(decay=at('A=1 A.end=2')), '枚举写错': lambda: E.reverb(type='hal'),
                    'modal 的 amps 写成 dB': lambda: synth([{'osc': 'modal', 'ratios': [1, 2], 'amps': [0, -6]}])}.items():
        try: f(); ok(f'{what} 当场报错', False)
        except YueError as e: ok(f'{what} 当场报错', True, str(e)[:60])

    print('全部通过' if not bad else f'{bad} 处不对'); return bad


def test_sound(): assert run() == 0, "看上面打印的“失败”各行"


if __name__ == '__main__': sys.exit(run() > 0)
