"""真录音鼓组的保证，逐条量波形：每一件都响得及时、响度对得上表；重一级就更响更亮，换录音、换力度听不出接缝；连着打不重样；开镲合得上；滚奏、扫圈、渐强镲真的换了录音；同样的谱逐样本相同。
python tests/test_drums.py [鼓组名 …]"""
import sys, warnings
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1])); sys.stdout.reconfigure(encoding='utf-8'); warnings.simplefilter('ignore')
import numpy as np
from yue import *
from yue import drums as D, render as R
from yue.ir import SR, Note, curve
from yue.pack import GRID, _weight
from yue.sampler import _loud

LEVEL, STEP, SEAM, ONSET, TAKES = 1.5, 1.2, 4.0, 80, 3.0       # 响度离表 dB；力度九级逐级至少响几 dB；力度差一点点、换了录音，听感加权的谱最多差几 dB；毫秒；同样力度各下响度最多差几 dB
VS = (.05, .16, .26, .38, .5, .62, .75, .87, 1.)
db = lambda x: 10 * np.log10(np.maximum(x, 1e-20))


def one(x, v, seed=0, dur=.4, art=None, choke=None, h=1.):
    n = Note(0, dur, curve(60.), v, p={'humanize': h}); n.art, n.choke = art, choke; return x.render(n, SR, np.random.default_rng(seed))


def bands(y, sec=.4):
    """三分之一倍频程的谱，听感加权，总和归零（dB）"""
    y = y[:int(sec * SR)]; P = np.concatenate([[0], np.cumsum((np.abs(np.fft.rfft(y, 1 << 15, axis=0)) ** 2).sum(1))]); f = np.arange(len(P)) * SR / (1 << 15); a, b = (np.searchsorted(f, np.minimum(GRID * k, 22000)) for k in (2 ** (-1 / 6), 2 ** (1 / 6)))
    e = db(P[b] - P[a]) + _weight(GRID); return e - db((10 ** (e / 10)).sum())


def gap(p, q): w = 10 ** (np.maximum(p, q) / 20); return float((np.abs(p - q) * w).sum() / w.sum())          # 越响的频段越算数
def cen(y): e = bands(y); w = 10 ** (e / 10); return float((w * np.log2(GRID)).sum() / w.sum())
def hi(y, c): e = 10 ** (bands(y) / 10); return float(db(e[GRID > c].sum()) - db(e[GRID <= c].sum()))      # 分界以上（重心的一倍半以上）比以下，差几 dB
def onset(y): e = np.convolve((y ** 2).sum(1), np.ones(240) / 240, 'full')[::48]; return int(np.argmax(e > .25 * e[:int(.45 * SR / 48)].max()))      # 毫秒


def lane(k, n):
    x = D.Lane(k, n); d = x.spec; bad, tag, slow = [], f"{k}/{n}", d.get('how'); dur = 1.6 if slow else .4
    y7 = [one(x, .7, s, dur) for s in range(8)]; L = [_loud(y) for y in y7]
    if not slow and (t := max(map(onset, y7))) > ONSET: bad.append(f"{tag}：{t} 毫秒才响起来")
    if abs(np.mean(L) - d['lv']) > LEVEL: bad.append(f"{tag}：力度 0.7 响 {np.mean(L):.1f}，表里是 {d['lv']}")
    if np.ptp(L) > TAKES + .5 * bool(slow): bad.append(f"{tag}：同样的力度，几下之间响度差 {np.ptp(L):.1f} dB")
    if any(np.array_equal(a[:9600], b[:9600]) for a, b in zip(y7, y7[1:])): bad.append(f"{tag}：两下一模一样")
    ys = [one(x, v, 0, dur, h=0) for v in VS]; Lv = [_loud(y) for y in ys]; Cv = [cen(y) for y in ys]
    if min(np.diff(Lv)) < STEP: bad.append(f"{tag}：力度逐级响度 {np.round(Lv, 1)}")
    B = [hi(y, x.cut) for y in ys]
    if B[-2] < B[1] + .5 or min(np.diff(B)) < -2: bad.append(f"{tag}：力度重了没有更亮（高频占比逐级 {np.round(B, 1)} dB）")
    j = [] if slow else [gap(bands(one(x, v - .012, 0, h=0)), bands(one(x, v + .012, 0, h=0))) for v in np.linspace(.15, .95, 17)]
    r = [] if slow else [gap(bands(a), bands(b)) for a, b in zip(y7, y7[1:])]
    if j and max(j) > SEAM: bad.append(f"{tag}：力度差一点点，换了录音，谱跳 {max(j):.1f} dB")
    if r and max(r) > SEAM + 1: bad.append(f"{tag}：连着两下，谱差 {max(r):.1f} dB")
    head = max(float(np.abs(y[0]).max() / np.abs(y).max()) for y in y7); end = max(float(np.abs(y[-48:]).max() / np.abs(y).max()) for y in y7)
    if max(head, end) > .003: bad.append(f"{tag}：头尾不是从零开始、收到零（{max(head, end):.4f}），有咔嗒")
    m = float(np.mean([db((y.sum(1) ** 2).sum()) - db((y ** 2).sum() * 2) for y in y7]))
    if m < -4: bad.append(f"{tag}：并成单声道少 {-m:.1f} dB")
    for a in x.arts:
        z = one(x, .7, 0, 1.6 if a == 'roll' else dur, a)
        if a == 'roll':
            e = db((z[int(.3 * SR):int(1.5 * SR)] ** 2).sum(1).reshape(-1, 4800).mean(1))
            if np.ptp(e) > 9: bad.append(f"{tag}：滚奏里强弱忽上忽下 {np.ptp(e):.1f} dB")
        elif _loud(z) > np.mean(L) + 1: bad.append(f"{tag}：{{{a}}} 比平常还响")
    return bad, (tag, onset(y7[0]), np.mean(L), np.ptp(L), min(np.diff(Lv)), 2 ** Cv[1], 2 ** Cv[-2], max(j, default=0), max(r, default=0), m)


def played(k, rows, tempo=120, seed=3, **kw):
    s = Song('t', idiom='jazz' if k in ('jazz', 'brush') else 'pop', form='A:1', tempo=tempo, human=0, seed=seed); t = s.track('d', kit(k, **kw), 'drums'); t.play('A', rows); s.build(); ns = R.performed(s, t)[1]; return R.dry(s, t, ns, -.1, int(4 * SR)), R.rolls(ns, lambda x: 'roll' in getattr(t.source[x.p['drum']], 'arts', ()))


def behaviour():
    bad = []; rms = lambda y, a, b: float(db((y[int((a + .1) * SR):int((b + .1) * SR)] ** 2).sum(1).mean()))
    for k in D.KITS:
        a, b = played(k, {'openhat': 'x...............', 'hat': '....x...........'})[0], played(k, {'openhat': 'x...............'})[0]; a0 = played(k, {'hat': '....x...........'})[0]; d = a - a0                       # 半秒处合上：开镲自己还剩多少
        if rms(d, .62, .8) > rms(b, .62, .8) - dict(room=9, power=9, jazz=18).get(k, 25): bad.append(f"{k}：闭镲没有掐断开镲（只低 {rms(b, .62, .8) - rms(d, .62, .8):.0f} dB）")
        if abs(rms(d, .3, .48) - rms(b, .3, .48)) > .1: bad.append(f"{k}：开镲在合上之前就变了")
        if np.abs(np.diff(d[int(.6 * SR):int(.75 * SR)].sum(1))).max() > 1.5 * np.abs(np.diff(b[int(.5 * SR):int(.6 * SR)].sum(1))).max(): bad.append(f"{k}：开镲合上时有咔嗒")
    u, v = (played('std', {'snare': 'xxxxxxxxxxxxxxxx'})[0] for _ in (0, 1))
    if not np.array_equal(u, v): bad.append("同样的谱两次不一样")
    if np.array_equal(u, played('std', {'snare': 'xxxxxxxxxxxxxxxx'}, seed=4)[0]): bad.append("换了种子还是同一次演奏")
    P = D.Piece.of('snare'); used = []; r = np.random.default_rng(1)
    for i in range(200): used.append(P.choose(-10 + r.normal() * 1.5, r, used))
    if any(used[i] in used[i - 3:i] for i in range(3, 200)): bad.append("军鼓：最近三下用过的录音又用了")
    if len(set(used)) < 8: bad.append(f"军鼓：同样轻重连打 200 下，只用了 {len(set(used))} 份录音")
    for n, art in (('tambourine', 'roll'), ('triangle', 'roll'), ('suscymbal', 'roll'), ('crash', 'roll'), ('triangle', 'mute'), ('bongo_hi', 'mute'), ('hat', 'mute')):
        y, ns = played('std', {n: 'x{%s}---------------' % art})
        if len(ns) != 1 or ns[0].art != art: bad.append(f"{n}{{{art}}} 没有切到专门的录音（{len(ns)} 下）")
    for d in (.8, 1.5, 3., 10.):                                   # 渐强镲：写多长，顶就在哪
        y = one(D.Lane('std', 'suscymbal'), .7, 0, d); e = np.convolve((y ** 2).sum(1), np.ones(4800) / 4800, 'same'); t = np.argmax(e) / SR
        if not d - .35 < t < d + .25: bad.append(f"悬挂镲：写 {d} 秒，顶在 {t:.2f} 秒")
    y = played('brush', {'brush_sweep': 'x---x---x---x---'})[0]; e = db((y[int(.3 * SR):int(1.9 * SR)] ** 2).sum(1)[:76800].reshape(-1, 2400).mean(1))
    if np.ptp(e) > 16: bad.append(f"扫圈断断续续：{np.ptp(e):.0f} dB")
    if type(kit('std', font='gu')['snare']).__name__ == 'Lane' or type(kit('808')['kick']).__name__ == 'Lane': bad.append("font=\"gu\"、808 不该用真录音")
    if kit('808')['conga_hi'].__class__.__name__ != 'Lane': bad.append("808 里的康加该用真录音")
    for k, st in (('std', 2), ('std', -3)):                         # 弯音、移调照旧有效
        f = lambda y: np.argmax(np.abs(np.fft.rfft(y[2400:26400].sum(1) * np.hanning(24000), 1 << 18))[150:2000]) + 150; n0 = Note(0, .4, curve(60.), .7, p={'humanize': 0}); n1 = Note(0, .4, curve(60.), .7, p={'humanize': 0, 'tune': st * 100}); a, b = (f(D.Lane(k, 'conga_hi').render(n)) for n in (n0, n1))
        if abs(12 * np.log2(b / a) - st) > .15: bad.append(f"tune={st} 半音，实测 {12 * np.log2(b / a):+.2f}")
    return bad


def run(names=()):
    bad = []; jobs = [(k, n) for k in D.KITS if not names or k in names for n in (D.KITS[k] if k != 'std' else {**D.KITS[k], **D.HAND})]
    with ThreadPoolExecutor(3) as ex: res = list(ex.map(lambda j: lane(*j), jobs))
    print(f"{'件':<22}起音ms 响度  各下差 逐级差 重心轻→重       换录音跳 连打差 并单声道")
    for b, r in res: bad += b; print(f"{r[0]:<22}{r[1]:4d} {r[2]:7.1f} {r[3]:5.1f} {r[4]:6.1f} {r[5]:6.0f} →{r[6]:6.0f} {r[7]:7.1f} {r[8]:7.1f} {r[9]:7.1f}")
    bad += behaviour() if not names else []; print('\n'.join(bad) or '全部通过'); print(f"{len(bad)} 处不对"); return len(bad)


def test_drums(): assert run() == 0, "看上面打印的各行"


if __name__ == '__main__': sys.exit(run(sys.argv[1:]) > 0)
