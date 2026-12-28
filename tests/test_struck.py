"""键盘、拨弦、音条、钟、管风琴、接了音箱的吉他：松键和踏板、长音留响、微分音与推弦、音栓、和弦一起失真。量波形。python tests/test_struck.py"""
import sys, warnings
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1])); sys.stdout.reconfigure(encoding='utf-8'); warnings.simplefilter('ignore')
import numpy as np
from yue import *
from yue import calibrate as C, render as R
from yue.ir import SR, Note, curve
from yue.sampler import _loud

RING = ('acoustic_grand_piano', 'electric_piano', 'harp', 'guzheng', 'yangqin', 'qanun', 'vibraphone', 'marimba', 'glockenspiel', 'tubular_bells', 'hand_chimes', 'clean_guitar', 'jazz_guitar', 'fingered_bass')


def curve_db(y, w=.05):
    k = int(w * SR); n = len(y) // k; return 10 * np.log10((y[:n * k].reshape(n, k, -1) ** 2).mean(1).sum(-1) + 1e-14)


def hold(n, m, sec, v=.62): return sf(n).render(Note(0, sec, curve(float(m)), v, p=dict(humanize=0)))


def f0(y, near):
    """near 上下一个半音里最高的谱峰 → 音高"""
    x = y.sum(1); N = 1 << 19; X = np.abs(np.fft.rfft(x * np.hanning(len(x)), N)); a, b = (int(440 * 2 ** ((near + d - 69) / 12) * N / SR) for d in (-1, 1)); return 69 + 12 * np.log2((a + int(np.argmax(X[a:b]))) * SR / N / 440)


def test_keys_release():
    """松键：中低音区很快止住；最高的十几个键没有止音器，接着响"""
    for m, most in ((40, .75), (60, .45), (76, .4)):
        d = curve_db(hold('piano', m, 1.)); at = d[18]; stop = np.argmax(d[20:] < at - 30) * .05; assert 0 < stop < most, f"{m} 号键松手 {stop:.2f} 秒才落 30 dB"
    long, short = (curve_db(hold('piano', 98, s)) for s in (2., .1)); n = min(len(long), len(short), 20); assert np.abs(long[3:n] - short[3:n]).max() < 1.5, "最高音区松手不该止住"


def test_pedal():
    """踏板按和弦换：和弦里的音一直响到换和弦，换过去以后很快干净"""
    out = {}
    for p in (None, 'chord'):
        s = Song('t', idiom='classical', key='C', form='A:2', tempo=60, human=0); s.chords('A', 'I | V'); t = s.track('a', sf('piano'), 'chords', at='C4', dry=True, pedal=p).play('A', '1 . . . | . . . .'); out[p] = curve_db(R.dry(s, t, R.performed(s, t)[1], 0., 6 * SR))
    a, b = out[None], out['chord']; assert b[70] - a[70] > 30, f"踩着踏板第 3.5 秒只比不踩响 {b[70] - a[70]:.0f} dB"; assert b[95] < b[76] - 25, f"换和弦一秒后还剩 {b[95] - b[76]:.0f} dB"


def test_long_ring():
    """按住十秒：一路落下去，不断、不鼓、不一圈圈地晃（管钟录音自己就有几根分音打拍，放宽）"""
    bad = []
    for n in RING:
        x = sf(n); lo, hi = x.best
        for m in (lo, (lo + hi) // 2, (lo + 2 * hi) // 3):
            d = curve_db(np.pad(hold(n, m, 10.), ((0, SR), (0, 0))), .1); k = int(d.argmax()); d = d[k:]; live = d > d[0] - 55; end = int(np.argmin(live))
            if end < 95 - k and d[max(0, end - 4)] > d[0] - 38: bad.append(f"{n} {m}：{end * .1:.1f} 秒处忽然断了")
            d = d[:max(6, int(np.argmin(live)) if not live.all() else len(d))]; q = np.convolve(d, np.ones(3) / 3, 'valid')
            if (r := float(np.max(q - np.minimum.accumulate(q)))) > (8.5 if 'bells' in n else 5.5): bad.append(f"{n} {m}：响着响着又鼓起来 {r:.1f} dB")
            if (r := float(np.min(np.diff(q[3:]), initial=0))) < -9 and d[-1] > d[0] - 40: bad.append(f"{n} {m}：忽然掉下去 {r:.1f} dB")
    assert not bad, '\n'.join(bad)


def test_microtone_and_bend():
    """写在两个键中间的音、推弦、滑过去的音，响在该响的地方"""
    bad = []
    for n in ('guzheng', 'clean_guitar', 'jazz_guitar', 'fingered_bass', 'qanun', 'harp', 'electric_piano'):
        s = sf(n); m = (s.best[0] + s.best[1]) // 2
        for a in (.25, .5, -.37):
            if abs(e := 100 * (f0(s.render(Note(0, 1.2, curve(m + a), .62, p=dict(humanize=0)))[:SR], m + a) - m - a)) > 8: bad.append(f"{n} 写 {m + a}，偏 {e:+.0f} 音分")
    y = sf('clean_guitar').render(Note(0, 2.4, curve([[0, 60.], [.5, 60.], [.7, 62.], [2.4, 62.]]), .62, p=dict(humanize=0))); a, b = f0(y[:int(.45 * SR)], 60), f0(y[SR:2 * SR], 62)
    if abs(a - 60) > .12 or abs(b - 62) > .08: bad.append(f"推弦：{a:.2f} → {b:.2f}")
    assert not bad, '\n'.join(bad)


def test_stops():
    """管风琴音栓：只拉 8 尺没有低八度，拉 16 尺低八度就在，只拉 4 尺本音不响。采样是带着 4 尺的合奏音栓，每一列往上都带高八度，往下切得干净"""
    def play(st): s = Song('t', idiom='classical', key='C', form='A:1', tempo=60, human=0); t = s.track('o', sf('church_organ'), at='C4', dry=True, stops=st).play('A', '1 - - -'); x = R.dry(s, t, R.performed(s, t)[1], 0., 3 * SR)[SR:2 * SR].sum(1); return np.abs(np.fft.rfft(x * np.hanning(SR))) ** 2
    e = lambda P, m: 10 * np.log10(P[int(440 * 2 ** ((m - 69) / 12)) - 3:][:7].sum())
    a, b, c = play('8'), play('16'), play('4'); assert e(a, 60) > e(a, 48) + 25 and e(a, 60) > e(a, 72), "8 尺应响在原位"; assert e(b, 48) > e(b, 60) and e(b, 48) > e(a, 48) + 25, "16 尺应低八度"; assert e(c, 72) > e(c, 60) + 25, "4 尺应高八度"


def test_amp():
    """接了音箱的吉他：和弦是一起失真的（不等于一个个音失真再相加），重一级响一级、也更脏"""
    for n in ('overdriven_guitar', 'distortion_guitar'):
        s = sf(n); ns = [Note(0, 1.5, curve(float(m)), .7, p=dict(humanize=0)) for m in (40, 47, 52)]; r = lambda q: s.render_track(q, SR, np.random.default_rng(1))[:SR].sum(1); both, each = r(ns), sum(r([q]) for q in ns); x, y = (np.abs(np.fft.rfft(z * np.hanning(SR))) for z in (both, each)); c = float((x @ y) / np.sqrt((x @ x) * (y @ y))); assert c < .97, f"{n}：和弦没有一起失真 {c:.2f}"
        L = [_loud(s.render(Note(0, 1.2, curve(50.), v, p=dict(humanize=0)))) for v in (.26, .38, .5, .62, .75, .87)]; assert min(np.diff(L)) > .8, f"{n} 力度 {np.round(L, 1)}"
        q = [Note(i * .5, .5, curve(50.), v, p=dict(humanize=0)) for i, v in enumerate((.87, .38, .87))]; z = s.render_track(q, SR, np.random.default_rng(1)); a, b, c = (_loud(z[int((i * .5 + .03) * SR):int((i * .5 + .45) * SR)]) for i in range(3)); assert a - b > 5 and c - b > 5, f"{n}：整条里一重一轻听不出来 {a:.1f} {b:.1f} {c:.1f}"


if __name__ == '__main__':
    n = 0
    for k, f in list(globals().items()):
        if k.startswith('test_'):
            try: f(); print('✓', k, (f.__doc__ or '').split('：')[0])
            except AssertionError as e: n += 1; print('✗', k, e)
    sys.exit(n > 0)
