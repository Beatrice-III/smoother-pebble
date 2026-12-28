"""键盘、拨弦、音条、钟的配方。原始录音：Splendid Grand Piano（AKAI，公有领域）、jRhodes3d（Jeff Learman，CC BY 4.0，要署名）、VCSL（Versilian Studios，CC0）、
Karoryfer 的 emilyguitar、black-and-green-guitars、pastabass（CC0）、hungarian_zither（CC0）。

文件名里的八度：钢琴和 VCSL 的音条、钟、越南筝都低一个八度，电贝斯和黑吉他高一个八度，竖琴、罗兹、emily、匈牙利齐特琴照中央 C=C4 写。每个文件都实测。
emilyguitar 是平卷弦的电吉他直接录的线路声，不是木吉他：给爵士吉他用。
"""
import re

import numpy as np

from packlib import SRC, Pack, _smooth, db, denoise, held, once, quiet, read, rms
from packring import between, gate, partials, save, tallest, tone
from packs_strings import key, lend, rel, wavs

VC = SRC / 'VCSL'; I = VC / 'Idiophones' / 'Struck Idiophones'
VCSL = 'Versilian Community Sample Library（Versilian Studios），CC0'
N = r'([A-Ga-g][#b]?-?\d)'
hz = lambda m: 440 * 2 ** ((m - 69) / 12)
at = lambda *p: lambda m: float(np.interp(m, p[::2], p[1::2]))        # at(音高, 数, 音高, 数, …)：中间按直线


def shape(P, *arts):
    """音色地图：谱包络，加上前二十几根分音各自的强弱"""
    for a in arts: P.field(a); partials(P, a)


def files(d, pat, ext='wav'):
    """文件夹（含子文件夹）里匹配的文件 → [(路径, 各组)]，按音高、名字排好。第一组是音名"""
    r = re.compile(pat, re.I); o = [(f, m.groups()) for f in sorted(d.rglob(f'*.{ext}')) if (m := r.fullmatch(f.stem))]; return sorted(o, key=lambda x: (key(x[1][0].upper()[0] + x[1][0][1:]), x[0].name.lower()))


def spread(ns, gap):
    """从录了的音高里挑：相邻的至少隔 gap(音高) 个半音，头尾都留"""
    ns = sorted(set(ns)); out = [ns[0]]
    for n in ns[1:]:
        if n - out[-1] >= gap(n): out.append(n)
    return set(out) | {ns[-1]}


def ring(P, d, pat, layer=None, octave=0, *, hp=.6, gap=None, cap=9, ext='wav', skip=(), wrong={}, most=4., low=22, high=160, **k):
    """一个文件夹里自己衰减的录音逐份做好放进包 → 样本号。layer 把第二组变成层号；octave 文件名比实际低几个八度；hp 低切是基频的几成；gap 挑音高的间隔；cap 每个音每层最多几份；skip 不要的文件；wrong {文件名: 差几个半音} 实测和文件名对不上的；k 里凡是函数的，拿音高去算"""
    ids, seen = [], {}; fs = files(d, pat, ext); name = lambda g: key(g[0].upper()[0] + g[0][1:]) + 12 * octave; keep = spread([name(g) for _, g in fs], gap) if gap else None
    for f, g in fs:
        n = name(g) + wrong.get(f.stem, 0); v = layer(g[1]) if layer else 0
        if v is None or f.stem in skip or keep and n not in keep: continue
        seen[n, v] = seen.get((n, v), 0) + 1
        if seen[n, v] > cap: continue
        q = {a: b(n, v) if callable(b) and a in ('cut',) else b(n) if callable(b) and a != 'root' else b for a, b in dict(k, most=most).items()}
        if 'root' in q: q['root'] = q['root'](n)
        ids.append(tone(P, f, rel(f), n, v, hp=float(np.clip(hp * hz(n), low, high)), **q))
    return ids


def again(P, ids, layers):
    """同样的录音再挂到别的层号上（不重复占地方）→ 新样本号"""
    out = []
    for i in ids:
        if (v := layers.get(P.S[i]['v'])) is not None: P.S.append({**P.S[i], 'v': v}); out.append(len(P.S) - 1)
    return out


def together(y, sr):
    """两支话筒隔得远，同一根分音到左右两边的相位乱七八糟，合成单声道（手机外放）时有的音整个抵消，一个音响一个音轻。右边改用左边（取响的那边）的波形，照右边原来每根分音的强弱走：
    左右各分音谁强谁弱还是原来的样子，合起来不再抵消。音头那几十毫秒只按三分之一倍频程的粗细调，免得把起音抹糊"""
    if y.shape[1] < 2: return y
    k = int((y[:, 1] ** 2).sum() > (y[:, 0] ** 2).sum()); a, b = y[:, k], y[:, 1 - k]; N, H = 4096, 512; w = np.sqrt(np.hanning(N + 1)[:-1]).astype(np.float32); n = (len(y) + N) // H + 1; cut = lambda c: np.lib.stride_tricks.sliding_window_view(np.pad(c, (N, 2 * N)), N)[::H][:n + 4]
    X, Z = np.fft.rfft(cut(a) * w, axis=1).astype(np.complex64), np.fft.rfft(cut(b) * w, axis=1).astype(np.complex64); P, Q = np.abs(X) ** 2, np.abs(Z) ** 2; T = lambda p: sum(np.roll(p, d, 0) * g for d, g in ((-2, .5), (-1, 1.), (0, 1.), (1, 1.), (2, .5)))
    f = np.arange(N // 2 + 1); lo, hi = np.maximum(0, (f * .89 - 2).astype(int)), np.minimum(N // 2 + 1, (f * 1.12 + 3).astype(int)); wide = lambda p: (lambda c: c[:, hi] - c[:, lo])(np.concatenate([np.zeros((len(p), 1)), np.cumsum(p.astype(float), 1)], 1)); near = lambda p: np.roll(p, 1, 1) + 2 * p + np.roll(p, -1, 1); out = []
    for F in (wide, near):
        g = np.sqrt(np.clip(F(T(Q)) / np.maximum(F(T(P)), 1e-16), 1 / 64, 64)).astype(np.float32); r = np.fft.irfft(X * g, axis=1).astype(np.float32) * w; o = np.zeros(len(y) + 4 * N, np.float32)
        for i in range(len(r)):
            if i * H + N <= len(o): o[i * H:i * H + N] += r[i]
        out.append(o[N:N + len(y)] * (2 * H / N))
    v = db(rms(y, sr)); on = int(np.argmax(v > v.max() - 20) * .005 * sr); m = np.clip((np.arange(len(y)) - on - .015 * sr) / (.06 * sr), 0, 1).astype(np.float32); z = y.copy(); z[:, 1 - k] = out[0] * (1 - m) + out[1] * m; return z


def unspike(y, sr):
    """弦打在拾音器上，录音里留下一两个样点宽的尖刺（满刻度，来回跳）：不是弦的声音，是咔嗒。找出来，用两边的波形补平"""
    y = y.copy()
    for c in range(y.shape[1]):
        for _ in range(4):
            x = y[:, c]; d = np.abs(np.convolve(x, [1, -2, 1], 'same')); d[[0, -1]] = 0; w = int(.004 * sr); k = np.minimum(d, .1 * np.abs(x).max()); near = np.convolve(np.pad(k, w, 'edge'), np.ones(2 * w + 1) / (2 * w + 1), 'valid'); hit = d > np.maximum(5 * near, .12 * np.abs(x).max())
            if not hit.any(): break
            hit = np.convolve(hit, np.ones(5), 'same') > 0; hit[0] = hit[-1] = False; i = np.arange(len(x)); y[hit, c] = np.interp(i[hit], i[~hit], x[~hit])
    return y


def tidy(y, sr): return together(unspike(y, sr), sr)


BOTH = lambda _: together                      # ring(…, pre=BOTH)：两支话筒录的，左右并成不会抵消的
one = lambda f: (lambda y, sr: (together(y, sr), sr))(*read(f))


# ───────────────────────── 键盘 ─────────────────────────
def sing(m):
    """这套钢琴中高音区的录音哑得太快：G4 弹下去一秒就落了 27 dB（好的三角琴十来 dB），慢歌的旋律唱不起来。音头不动，往后按一条随时间慢慢抬起来的音量把它拉回平常的快慢，最多抬 15 dB。
    平常的快慢：先快后慢两段（几根同音弦先一起使劲，后来各自为政），前段每秒落的 dB 随音高变"""
    def slow(y, sr):
        ref = float(db(rms(y, sr)).max()); q = quiet(y, sr, ref - 30); y = denoise(y, sr, q) if q is not None and len(q) > 4096 else gate(y, sr, between(y, sr))      # 先压底噪再抬，不然底噪跟着上来
        v = _smooth(db(rms(y, sr, .02, 3)), 4); pk = int(v.argmax()); L = np.maximum.accumulate(v[pk:][::-1])[::-1] - v[pk]; t = np.arange(len(L)) * .02; r = np.interp(m, [21, 36, 48, 60, 72, 84, 96, 108], [5, 6.5, 8, 11, 16, 28, 50, 75])
        want = 10 * np.log10(.96 * 10 ** (-r * t / 10) + .04 * 10 ** (-.4 * r * t / 10)); g = np.clip(want - L, 0, 15) * np.clip((L + 62) / 12, 0, 1) * np.clip(t / .15, 0, 1); g = _smooth(np.concatenate([np.zeros(pk), g]), 8)
        return y * (10 ** (np.interp(np.arange(len(y)) / sr, (np.arange(len(g)) + .5) * .02, g) / 20))[:, None].astype(np.float32)
    both = lambda y, sr: together(slow(y, sr), sr); both.__name__ = f'sing3 {m} 合'; return both


def piano():
    """AKAI 的施坦威，四层力度。最高的十几个键真琴没有止音器，松手照样响"""
    said = lambda w: f'没有{w}的录音，用三角钢琴的录音代替'
    P = Pack('piano', credit='Splendid Grand Piano（AKAI 2000 年放弃版权的施坦威录音，kinwie 整理），公有领域', instr=dict(acoustic_grand_piano=dict(main='sus', arts={}), upright_piano=dict(main='sus', arts={}, standin=said('立式钢琴') + '，音色不是真的立式钢琴'),
             bright_piano=dict(main='sus', arts={}, params=dict(bright=.22), standin='没有另录一架明亮的钢琴，用同一架三角钢琴的录音提亮')))
    ids = []
    for f, n, v in sorted((f, key(f.stem[3:]) + 12, ('PP', 'MP', 'MF', 'FF').index(f.stem[:2].upper())) for f in (SRC / 'SplendidGrandPiano' / 'Samples').glob('*.flac')):
        ids.append((n, v, f))
    keep = spread([n for n, *_ in ids], lambda m: 3 if m < 45 or m > 90 else 2); long = at(21, 9., 48, 6.6, 60, 5., 72, 3.8, 84, 2.5, 108, 1.6)
    ids = [tone(P, f, rel(f), n, v, hp=float(np.clip(.6 * hz(n), 22, 150)), most=long(n), turn=2., pre=sing(n), clean=False) for n, v, f in sorted(ids, key=lambda x: x[:2]) if n in keep]
    P.art('sus', ids, 'ring', (.3, .5, .68, .9), rel=[[21, 1.3], [36, .95], [50, .75], [64, .6], [89, .5], [90, 40], [108, 40]], vb=.25, pull=.35, borrow=1.2); shape(P, 'sus'); save(P)


def epiano():
    """1977 年的罗兹 Mark I，从琴里直接接出来录的。文件名的 1 是最重的一层，5 是最轻的；高音区只录了两三层"""
    P = Pack('epiano', credit='jRhodes3d（Jeff Learman 录的 1977 年 Rhodes），CC BY 4.0，https://github.com/sfzinstruments/jlearman.jRhodes3d；作者另写明：拿它奏出来的音乐不要求署名', instr=dict(electric_piano=dict(main='sus', arts={})))
    ids = ring(P, SRC / 'jlearman.jRhodes3d' / 'jRhodes3d-st', r'A_\d+__([A-G]\d)_(\d)-ST', lambda v: 5 - int(v), ext='flac', hp=.55, most=at(28, 5., 60, 3.5, 84, 2.5, 100, 1.4)); P.art('sus', ids, 'ring', (.24, .4, .56, .73, .92), rel=.3, vb=.25, pull=.5, borrow=1.2); shape(P, 'sus'); save(P)


# ───────────────────────── 竖琴、筝、齐特琴 ─────────────────────────
def harp():
    said = lambda w: f'没有{w}的录音，用竖琴的录音代替，音色不是真的{w}'
    P = Pack('harp', credit=VCSL + '（Concert Harp）', instr=dict(harp=dict(main='sus', arts={}), konghou=dict(main='sus', arts={}, standin=said('箜篌')), kora=dict(main='sus', arts={}, standin=said('科拉琴'))))
    ids = ring(P, VC / 'Chordophones' / 'Composite Chordophones' / 'Concert Harp', rf'KSHarp_{N}_(p|mp|mf|f)\d', dict(p=0, mp=0, mf=0, f=1).get, pre=BOTH, most=at(24, 7., 48, 5., 72, 3.5, 100, 2.)); P.art('sus', ids, 'ring', (.42, .8), rel=[[24, 3.], [104, 3.]], vb=.5, pull=.35, borrow=1.2); shape(P, 'sus'); save(P)


def zheng():
    """越南筝（十六弦、钢弦、可移动的码，古筝的近亲），三层力度，五声定弦的每根弦都录了"""
    P = Pack('zheng', credit=VCSL + '（Dan Tranh）', instr=dict(guzheng=dict(main='sus', arts={}, standin='没有古筝的录音，用越南筝（同一族、个头小、钢弦）的录音代替，A2 以下是移低的，不是真的古筝')))
    ids = ring(P, VC / 'Chordophones' / 'Zithers' / 'Dan Tranh' / 'Normal', rf'{N}_(mf|f|ff)_1', dict(mf=0, f=1, ff=2).get, 1, ch=0, most=at(47, 5., 83, 2.5)); P.art('sus', ids, 'ring', (.42, .66, .9), rel=1.4, vb=.3, pull=.35, borrow=1.2, tame=13.); shape(P, 'sus'); save(P)


def zither():
    """匈牙利齐特琴的旋律弦：G4–C7 每个半音三份，一层力度；再低用越南筝补"""
    said = lambda w, y: f'没有{w}的录音，用匈牙利齐特琴（{y}；F#4 以下用越南筝）的录音代替，音色不是真的{w}'
    P = Pack('zither', credit='Hungarian zither（sfzinstruments），CC0；F#4 以下借越南筝（VCSL，CC0）', instr=dict(yangqin=dict(main='sus', arts={}, standin=said('扬琴', '钢弦，拨的不是敲的')), qanun=dict(main='sus', arts={}, params=dict(release=1.5), standin=said('卡农琴', '钢弦')))); d = SRC / 'hungarian_zither' / 'Samples' / 'mel'
    ids = ring(P, d, rf'prime_zither_{N}_mel_rr\d', ext='flac', ch=0, most=at(67, 3.5, 96, 1.6), cap=2); P.art('sus', lend(P, 'zheng', 'sus', {1: 0}, lo=0, hi=66) + ids, 'ring', (.68,), rel=4., vb=1.3, pull=.35, borrow=1.2, tame=13.); shape(P, 'sus'); save(P)


# ───────────────────────── 音条、钟、玻璃杯 ─────────────────────────
def marimba():
    P = Pack('marimba', credit=VCSL + '（Marimba）', instr=dict(marimba=dict(main='sus', arts={}), gambang=dict(main='sus', arts={}, standin='没有甘邦的录音，用马林巴的录音代替，音色不是真的甘邦')))
    ids = ring(P, I / 'Marimba', rf'Marimba_hit_Outrigger_{N}_(soft|med|loud)_01', ('soft', 'med', 'loud').index, 1, H=1, hp=.55, high=900, pre=BOTH, most=5.); P.art('sus', ids, 'ring', (.3, .58, .87), rel=[[36, 5.5], [60, 4], [96, 1]], vb=.3, pull=1, borrow=1.2); shape(P, 'sus'); save(P)


def vibraphone():
    """软槌两层、硬槌两层：平常按力度从软槌走到硬槌，写 {soft_mallet} {hard_mallet} 就只用那一种"""
    said = lambda w: dict(main='sus', arts=dict(hard_mallet='hard', soft_mallet='soft'), standin=f'没有{w}的录音，用颤音琴的录音代替，音色不是真的{w}')
    P = Pack('vibraphone', credit=VCSL + '（Vibraphone）', instr=dict(vibraphone=dict(main='sus', arts=dict(hard_mallet='hard', soft_mallet='soft')), slenthem=said('斯伦腾'), gender=said('根德'), gender_panerus=said('高音根德'), demung={**said('德蒙'), 'main': 'hard'}, saron={**said('萨隆'), 'main': 'hard'}))
    k = dict(H=1, hp=.6, high=500, most=5., skip=('Vibes_soft_F2_v1_rr1_Main', 'Vibes_soft_F2_v2_rr1_Main', 'Vibes_hard_F2_v2_rr1_Main', 'Vibes_hard_F2_v3_rr1_Main')); d = I / 'Vibraphone'      # F3 那根条按着没放开，半秒就哑了，不用
    s = ring(P, d / 'Soft Mallets', rf'Vibes_soft_{N}_v(\d)_rr\d_Main', lambda v: int(v) - 1, 1, **k); h = ring(P, d / 'Hard Mallets', rf'Vibes_hard_{N}_v(\d)_rr\d_Main', lambda v: int(v) - 2, 1, **k); r = dict(rel=.9, vb=.4, pull=1, borrow=1.2)
    P.art('sus', s + again(P, h, {0: 2, 1: 3}), 'ring', (.3, .5, .7, .9), **r); shape(P, 'sus'); P.art('soft', s, 'ring', (.4, .8), **r); shape(P, 'soft'); P.art('hard', h, 'ring', (.4, .8), **r); shape(P, 'hard'); save(P)


def glockenspiel():
    P = Pack('glockenspiel', credit=VCSL + '（Glockenspiel）', instr=dict(glockenspiel=dict(main='sus', arts={}), peking=dict(main='sus', arts={}, standin='没有佩金的录音，用钟琴的录音代替，音色不是真的佩金')))
    ids = []
    for v, w in enumerate(('soft', 'medium', 'loud')): ids += ring(P, I / 'Glockenspiel', rf'glock_{w}_{N}()_\d\d', lambda _, v=v: v, 1, H=1, hp=.6, high=1500, most=4.)
    P.art('sus', ids, 'ring', (.32, .58, .86), rel=[[79, 2.9], [108, 1.8]], vb=.3, pull=1, borrow=1.2); shape(P, 'sus'); save(P)


def xylophone():
    """硬槌 G4 轻的那份敲的其实是旁边的 F#4，照实测的用；软槌 G4 轻的那份只有基音，跟重的那份接不上，不用"""
    P = Pack('xylophone', credit=VCSL + '（Xylophone）', instr=dict(xylophone=dict(main='sus', arts=dict(hard_mallet='hard', soft_mallet='soft'))))
    for art, w in (('sus', 'Medium'), ('hard', 'Hard'), ('soft', 'Soft')): P.art(art, ring(P, I / 'Xylophone', rf'Xylo_{w}_{N}_(pp|ff)_01_far', ('pp', 'ff').index, 1, H=1, hp=.55, high=1500, pre=BOTH, most=3., wrong=dict(Xylo_Hard_G3_pp_01_far=-1), skip=('Xylo_Soft_G3_pp_01_far',)), 'ring', (.4, .85), rel=1.4, vb=.4, pull=1, borrow=1.2); shape(P, art)
    save(P)


def balafon():
    P = Pack('balafon', credit=VCSL + '（Balafon）', instr=dict(balafon=dict(main='sus', arts=dict(hard_mallet='hard', soft_mallet='soft'), flaw='录了 C#4 到 F6 六根条，C#4 以下是移低的')))
    for art, w in (('sus', 'trad'), ('hard', 'hard'), ('soft', 'soft')): P.art(art, ring(P, I / 'Balafon', rf'EthnicXylo_{w}M_{N}_vl(\d)_rr\d_Mid', lambda v: int(v) - 1, 1, H=1, hp=.55, high=900, pre=BOTH, most=1.6), 'ring', (.32, .58, .86), rel=1.5, vb=.3, pull=1, borrow=1.2); shape(P, art)
    save(P)


def kalimba():
    """拇指琴用肯尼亚的，姆比拉用坦桑尼亚的（个头大、音低）。只录了一层力度，每个音一份"""
    one = '只录了一层力度，轻重的明暗是算出来的'; P = Pack('kalimba', credit=VCSL + '（Kalimba, Kenya / Tanzania）', instr=dict(kalimba=dict(main='sus', arts={}, flaw=one + '；A5 以上是移高的'), mbira=dict(main='mbira', arts={}, standin='没有绍纳人的姆比拉的录音，用坦桑尼亚的拇指琴代替：同一类琴，不是同一种'))); d = VC / 'Idiophones' / 'Plucked Idiophones'
    ids = ring(P, d / 'Kalimba, Kenya', rf'Mbira6_Normal_MainSpirit_{N}_k\d+_vl3_rr2', None, 1, H=1, hp=.6, high=400, most=2.5, skip=('Mbira6_Normal_MainSpirit_B4_k15_vl3_rr2',)); P.art('sus', ids, 'ring', (.65,), rel=.9, vb=1.4, pull=1, borrow=1.2); shape(P, 'sus')
    ids = ring(P, d / 'Kalimba, Tanzania', rf'MBira3_pluck_Main_{N}_k\d+(?:alt)?_50_100_rr2', None, 1, H=1, hp=.6, high=400, most=3., skip=('MBira3_pluck_Main_D#4_k20_50_100_rr2',)); ids = [i for i in ids if P.S[i]['m'] < 72.5]      # 再高的铁片又短又轻，响的全是别的铁片
    P.art('mbira', ids, 'ring', (.65,), rel=.9, vb=1.4, pull=1, borrow=1.2); shape(P, 'mbira'); save(P)


def bells():
    """管钟听到的音高不在谱里：第四、五、六个分音成 2:3:4，耳朵补出低一个八度的那个音。根音按第四分音低一个八度算"""
    strike = lambda n: lambda y, sr: tallest(y[int(.05 * sr):], sr, n + 12) - 12
    P = Pack('tubular_bells', credit=VCSL + '（Tubular Bells 1）', instr=dict(tubular_bells=dict(main='sus', arts={})))
    ids = ring(P, I / 'Tubular Bells 1', rf'chimes_{N}_(pp|p|f|ff|fff)_rr\d', dict(pp=0, p=0, f=1, ff=1, fff=1).get, 1, H=1, root=strike, hp=.8, high=400, pre=BOTH, most=6., turn=2.); P.art('sus', ids, 'ring', (.4, .82), rel=3.3, vb=.4, pull=1, borrow=1.2); shape(P, 'sus'); save(P)


def chimes():
    P = Pack('hand_chimes', credit=VCSL + '（Hand Chimes）', instr=dict(hand_chimes=dict(main='sus', arts={}, flaw='只录了一层力度，轻重的明暗是算出来的')))
    ids = ring(P, I / 'Hand Chimes', rf'sus_{N}_r01_main', None, 1, H=1, hp=.6, high=900, pre=lambda _: tidy, most=4.); P.art('sus', ids, 'ring', (.65,), rel=.8, vb=1.3, pull=1, borrow=1.2); shape(P, 'sus'); save(P)


def glasses():
    """四只酒杯，手指沾水沿杯口擦：快擦、慢擦各一遍，当两份轮着用"""
    def rub(y, sr, **k):                                                    # 手指绕着杯口走，响度一圈圈地晃：从已经响稳的地方切进来，45 毫秒淡入
        v = db(rms(y, sr, .01, 9)); m = np.median(v[len(v) // 4:3 * len(v) // 4]); at = next(i for i in range(20, len(v) - 40) if v[i] > m - .5 and v[i:i + 25].min() > m - 3); y = y[int((at * .01 - .045) * sr):].copy(); n = int(.045 * sr); y[:n] *= (np.arange(n) / n)[:, None].astype(np.float32); return held(y, sr, **k)
    P = Pack('wine_glasses', credit=VCSL + '（Wine Glasses）', instr=dict(wine_glasses=dict(main='sus', arts={}, flaw='只录了四只杯子（Eb5 F#5 Bb5 D6），别的音是移过去的；只有一层力度，轻重的明暗是算出来的'))); ids = []
    for f, (g, v) in files(VC / 'Idiophones' / 'Friction Idiophones' / 'Wine Glasses' / 'Sustains', rf'glass\d_{N}_(Slow|Fast)_[1]_Main'):      # D6 慢擦的那份响度晃得厉害，不用
        k = dict(solo=False, hp=.6 * hz(key(g) + 12), near=key(g) + 12, want=5., xf=.35, first=.6, lift=14., soft=0.); ids.append(P.add(once(lambda: rub(*one(f), **k), 'rub', 3, rel(f), k), 0, rel(f)))
    P.art('sus', ids, 'held', (.65,), rel=1.2, vb=1.3, pull=1); shape(P, 'sus'); save(P)


# ───────────────────────── 吉他、贝斯 ─────────────────────────
def black():
    """黑色 Hofner Club，直接录的线路声：清音直接用；过载、失真是清音整条过一遍音箱（pack.Amped）。文件末尾一秒是剪辑的人做的淡出：只拿来循环，不照它量衰减"""
    P = Pack('electric_guitar', credit='Black And Green Guitars（Karoryfer Lecolds，演奏 Brian Wood），CC0', instr=dict(clean_guitar=dict(main='sus', arts={}, params=dict(bright=.5)), overdriven_guitar=dict(main='sus', arts={}, amp='drive'), distortion_guitar=dict(main='sus', arts={}, amp='dist'))); d = SRC / 'karoryfer.black-and-green-guitars' / 'Samples' / 'black'
    ids = ring(P, d / 'ord', rf'twang_{N}_(p|mf|f)_rr\d', ('p', 'mf', 'f').index, -1, ch=0, gap=lambda m: 2, cap=2, cut=.3, faded=.65, most=3.); P.art('sus', ids, 'ring', (.36, .62, .87), rel=.26, vb=.35, pull=.6, borrow=1.2, tame=11.); shape(P, 'sus')
    save(P)


def emily():
    P = Pack('jazz_guitar', credit='Emilyguitar（Karoryfer Lecolds，演奏 D. Smolken），CC0', instr=dict(jazz_guitar=dict(main='sus', arts={})))
    ids = ring(P, SRC / 'karoryfer.emilyguitar' / 'notes', rf'{N}_(p|mp|mf|f)_rr\d', ('p', 'mp', 'mf', 'f').index, ch=0, cap=2, cut=.5, most=3.4); P.art('sus', ids, 'ring', (.3, .5, .69, .9), rel=.25, vb=.3, pull=.4, borrow=1.2, tame=11.); shape(P, 'sus'); save(P)


def bass():
    P = Pack('electric_bass', credit='Pastabass 的 fetuccine（Karoryfer Samples，演奏 spacecoyote），CC0', instr=dict(fingered_bass=dict(main='sus', arts={})))
    ids = ring(P, SRC / 'karoryfer.pastabass' / 'samples' / 'fetuccine', rf'{N}_vl(\d)_rr\d', lambda v: int(v) - 1, -1, ch=0, cap=2, cut=.3, most=at(28, 4.5, 72, 3.), pre=lambda n: unspike); P.art('sus', ids, 'ring', (.3, .5, .69, .9), rel=.18, vb=.3, pull=.4, borrow=1.2, tame=11.); shape(P, 'sus'); save(P)


PACKS = dict(piano=piano, epiano=epiano, harp=harp, zheng=zheng, zither=zither, marimba=marimba, vibraphone=vibraphone, glockenspiel=glockenspiel, xylophone=xylophone, balafon=balafon, kalimba=kalimba, tubular_bells=bells, hand_chimes=chimes,
             wine_glasses=glasses, electric_guitar=black, jazz_guitar=emily, electric_bass=bass)
