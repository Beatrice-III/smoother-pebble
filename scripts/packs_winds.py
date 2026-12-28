"""木管、铜管、萨克斯、竖笛、口琴的配方。原始录音：VSCO-2-CE 与 VCSL（Versilian Studios，CC0）、MTG.SoloSax（Music Technology Group、kinwie，CC BY 4.0，要署名）。

VSCO 的管乐文件名一律比实际低一个八度；单簧管写着 F#5 的那几份实际是 F6（低半音），照实测的用。
都是一个人对着两支分得很开的话筒吹：每份录音只取一支（见 clear），单声道。
"""
import io
import re
from types import SimpleNamespace

import numpy as np
import soundfile as sf

from packlib import GRID, OUT, SRC, Pack, db, envelope, harm, held, hush, kshort, loud_of, once, read, refine, rms, struck, true_up, _table, _track_pitch, _warp
from packs_strings import VSCO, key, rel, wavs

W, B = SRC / 'VSCO-2-CE' / 'Woodwinds', SRC / 'VSCO-2-CE' / 'Brass'
AE = SRC / 'VCSL' / 'Aerophones'
VCSL = 'Versilian Community Sample Library（Versilian Studios），CC0'
MTG = 'MTG Solo Saxophones：Universitat Pompeu Fabra 的 Music Technology Group 录音（freesound.org），kinwie 剪辑成 SFZ，CC BY 4.0'
N = r'([A-G]#?\d)'
SHORT = dict(stacc='stac', staccatissimo='stac')
ONE, TWO, THREE = (.7,), (.36, .8), (.33, .56, .84)


def clear(path, m):
    """两支话筒里挑一支：前四根分音（dB）平均起来高的那支。哪支落在某根分音的驻波节点上，那根就缺着，平均一下就低了"""
    y, sr = read(path); return y[:, [int(np.argmax([harm(y[:, c:c + 1], sr, float(m))[:4].mean() for c in range(y.shape[1])]))]], sr


def tone(y, sr, to, **k):
    """吹奏的长音：held 之后，分音之间的底噪再压一道，压到比分音低 -to dB。簧管、铜管的音里本来几乎没有气声，剩下的都是录音间的，压到 -40；长笛、竖笛、口琴的气声是音色的一部分，只把特别沙的几份拉到和别的一样（-37）"""
    r = held(y, sr, **k); r['y'] = hush(r['y'], sr, r['m'], to, .12); s = r['y'][r['ls']:r['le']]; r.update(S=envelope(s, sr, r['m']), H=harm(s, sr, r['m']), pow=kshort(r['y'][:int(1.2 * sr)], sr, .4)); return r


def spat(y, sr, **k):
    """短吐：struck 之后把音高拉平。吐出来的短音前后能滑二三十音分，低分音和高分音各响在不同的时候，听着像差着音；按能量平滑过（前后各 24 毫秒）的音高线拉直，各根分音就对齐了"""
    r = struck(y, sr, **k); x = r['y'][:, 0]; f0 = 440 * 2 ** ((r['m'] - 69) / 12); hop, c = _track_pitch((x * (32767 / max(1e-9, np.abs(x).max()))).astype(np.float32), sr, f0, 0, 0)
    if not c.any(): return r
    t = np.arange(0, len(x) / sr, .002); e = np.interp(t, (np.arange(len(x) // (sr // 500)) + .5) * .002, rms(r['y'], sr, .002)) ** 2 + 1e-9; w = np.hanning(27)[1:-1]; n = lambda v: np.convolve(np.pad(v, 12, 'edge'), w, 'valid')
    q = n(np.interp(t, np.arange(len(c)) * hop / sr, c) * e) / n(e); pos = np.concatenate([[0], np.cumsum(2 ** (-np.interp(np.arange(len(x)) / sr, t, q) / 12))[:-1]]); z = _warp(np.ascontiguousarray(r['y'], np.float32), pos[pos < len(x) - 1], _table(16, 8.))
    m = true_up(z, sr, refine(z[int(.04 * sr):, 0], sr, r['m']), 'ring'); b = z[:r['sp'] + int(.27 * sr)]; r.update(y=z, m=m, S=envelope(b, sr, m), H=harm(b, sr, m), pow=kshort(z, sr, k.get('sec', .1))); return r


def blown(P, d, pat, layer, how, octave=1, skip=(), wrong=None, tag='', **k):
    """一个文件夹里的录音逐份做好放进包 → 样本号。pat 第一组音名、第二组力度（没有就算层 0）；layer 把力度变成层号（None 不要）；wrong {文件名里的音名: 实际差几个半音}"""
    ids = []
    for f, g in wavs(d, pat):
        v = layer(g[1]) if len(g) > 1 else layer or 0; n = key(g[0]) + 12 * octave + (wrong or {}).get(g[0], 0)
        if v is None or f.stem in skip: continue
        ids.append(P.add(once(lambda: how(*clear(f, n), near=n, **k), how.__name__, rel(f), n, 'clear', k), v, rel(f), tag))
        if how is tone: hasten(P, ids[-1])
    return ids


def hasten(P, i, up=0, e=None, short=False):
    """起音慢过 55 毫秒的（吹得轻的；移低以后跟着变慢的），头上切掉一截，发声时从那里淡入。e：响度曲线，没有就解出刚放进包的那一份来量"""
    s = P.S[i]
    if e is None: o, n = s['b']; e = db(rms(sf.read(io.BytesIO(P.heads[s['h']] + b''.join(P.blob)[o:o + n]), dtype='float32', always_2d=True)[0], s['sr'], .0025))
    t = float(np.argmax(e > (e.max() if short else np.percentile(e[:760], 85)) - 4.5)) * .0025 - .05 * 2 ** (min(up, 0) / 12)
    if t > .004: s['skip'] = round(t, 4)


def same(zh, by, vib, why='', **arts):
    """直接用这个包的录音顶替的乐器"""
    return dict(main='sus', arts=dict(SHORT, **arts), vib=vib, standin=f'没有{zh}的录音，用{by}的录音代替{why}，不是真的{zh}')


FL = (5.2, 9, 1.9, .8)                                # 长笛的真人颤音，见 Instr.vib
V_ = lambda **m: lambda v: m.get('v' + v)              # V_(v1=0, v3=1)：文件名里的力度 → 层号
BLOW, AIR = (dict(solo=True, tongued=True, to=t) for t in (-40., -37.))


def flute():
    """长笛：不揉的 v1 v3（C6、E6 是 v1 v2）。中央 C 那两份轻得埋在底噪里，换成揉的那一份，把揉去掉"""
    P = Pack('flute', credit=VSCO, instr=dict(flute=dict(main='sus', arts=SHORT, vib=FL), xindi=same('新笛', '长笛', FL), bansuri=same('班苏里', '长笛', (5., 11, 1.9, .8)))); D = W / 'Flute'
    low = blown(P, D / 'susvib', r'.*_(C3)_v1_1', 1, tone, vib=True, hp=180, **AIR)
    P.art('sus', low + blown(P, D / 'susNV', rf'.*_{N}_v(\d)_1', V_(v1=0, v2=1, v3=1), tone, skip=('LDFlute_susNV_C3_v1_1', 'LDFlute_susNV_C3_v3_1'), hp=180, **AIR), 'held', TWO, rel=.35, vb=.5); P.field('sus')
    P.art('stac', blown(P, D / 'stac', rf'.*_{N}_v(\d)_rr\d', V_(v1=0, v2=1, v3=2, v4=2), spat, hp=180, most=.6), 'short', THREE, rel=.3, ring=.12, vb=.4); P.field('stac'); P.write()


def piccolo():
    P = Pack('piccolo', credit=VSCO, instr=dict(piccolo=dict(main='sus', arts=SHORT, vib=FL, flaw='只录了一层力度、每五六个半音一个音，轻重的明暗是算出来的'), ryuteki=same('龙笛', '短笛', FL))); D = W / 'Piccolo'
    P.art('sus', blown(P, D / 'Sus', rf'piccolo_{N}_sustain1', 0, tone, vib=True, hp=400, **AIR), 'held', ONE, rel=.2, vb=1.2); P.field('sus')
    P.art('stac', blown(P, D / 'Stac', rf'piccolo_{N}_staccato1', 0, spat, hp=400, most=.6), 'short', ONE, rel=.2, ring=.1, vb=1.2); P.field('stac'); P.write()


def oboe():
    """双簧管：短吐的 v3 多半就是 v1 那几条又存了一遍，不用；D6 没有 v2，才用 v3"""
    P = Pack('oboe', credit=VSCO, instr=dict(oboe=dict(main='sus', arts=SHORT, vib=(4.8, 6, 1.5, .8)))); D = W / 'Oboe'
    P.art('sus', blown(P, D / 'Sus', rf'.*_{N}_v(\d)_Main', V_(v1=0, v3=1), tone, hp=160, **BLOW), 'held', TWO, rel=.4, vb=.5); P.field('sus')
    P.art('stac', blown(P, D / 'Stacc', rf'.*_{N}_v(\d)_rr\d_Main', V_(v1=0, v2=1), spat, hp=160, most=.8) + blown(P, D / 'Stacc', r'.*_(D5)_v3_rr\d_Main', 1, spat, hp=160, most=.8), 'short', TWO, rel=.4, ring=.12, vb=.5); P.field('stac'); P.write()


def clarinet():
    P = Pack('clarinet', credit=VSCO, instr=dict(clarinet=dict(main='sus', arts=SHORT, vib=(5., 9, 1.3, .9)))); D = W / 'Clarinet'; w = {'F#5': -1}
    P.art('sus', blown(P, D / 'susLong', rf'.*_{N}_v(\d)_rr1_sum', V_(v1=0, v2=1, v3=2), tone, wrong=w, hp=100, **BLOW), 'held', THREE, rel=.45, vb=.3); P.field('sus')
    P.art('stac', blown(P, D / 'stac', rf'.*_{N}_v(\d)_rr\d_sum', V_(v1=0, v2=1, v3=2), spat, wrong=w, hp=100, most=.7), 'short', THREE, rel=.45, ring=.12, vb=.3); P.field('stac'); P.write()


def bassoon():
    """大管：揉与不揉各录过一遍，音不全重合；揉的去掉揉，补在不揉的中间"""
    P = Pack('bassoon', credit=VSCO, instr=dict(bassoon=dict(main='sus', arts=SHORT, vib=(5.5, 5, .9, .4)))); D = W / 'Bassoon'; v = V_(v1=0, v2=1)
    P.art('sus', blown(P, D / 'sus', rf'.*_{N}_v(\d)_1', v, tone, hp=40, **BLOW) + blown(P, D / 'vib', rf'.*_{N}_v(\d)_\d', v, tone, vib=True, hp=40, **BLOW), 'held', TWO, rel=.35, vb=.5); P.field('sus')
    P.art('stac', blown(P, D / 'stac', rf'.*_{N}_v(\d)_rr\d', v, spat, hp=40, most=.7), 'short', TWO, rel=.35, ring=.12, vb=.5); P.field('stac'); P.write()


def horn():
    P = Pack('french_horn', credit=VSCO, instr=dict(french_horn=dict(main='sus', arts=dict(SHORT, mute='mute'), vib=(4.8, 8, 1.4, 1.), flaw='C4 到 D5 之间没有录音，是两头的录音移过去的；B2 以下的录音里基频很弱'))); D = B / 'F Horn'
    P.art('sus', blown(P, D / 'sus', rf'.*_{N}_v(\d)_1', V_(v1=0, v2=1, v3=2, v4=2), tone, hp=38, **BLOW), 'held', THREE, rel=.45, vb=.3, reach=16); P.field('sus')
    P.art('stac', blown(P, D / 'stac', rf'.*_{N}_v(\d)_rr\d', V_(v1=0, v2=1, v3=2), spat, hp=38, most=.8), 'short', THREE, rel=.45, ring=.12, vb=.3, reach=16); P.field('stac')
    P.art('mute', blown(P, D / 'mute', rf'.*_{N}_v(\d)_1', V_(v1=0, v2=1, v3=1), tone, hp=75, **BLOW), 'held', TWO, rel=.35, vb=.5, reach=16); P.field('mute'); P.write()


def trumpet():
    """小号：短吐的三层都比长音亮（最轻的那层也有长音中强的亮度），力度往上挪，同一个力度里长短音才对得上"""
    vib = (5.6, 11, 1.8, 1.4); arts = dict(mute='straight', mute_harmon='harmon')
    P = Pack('trumpet', credit=VSCO, instr=dict(trumpet=dict(main='sus', arts=dict(SHORT, **arts), vib=vib), muted_trumpet=dict(main='straight', arts=dict(mute_harmon='harmon'), vib=vib), cornet=same('短号', '小号', vib, **arts))); D = B / 'Trumpet'; v = V_(v1=0, v3=1); far = (.33, .84)
    P.art('sus', blown(P, D / 'sus', rf'.*_sus_{N}_v(\d)_rr1', v, tone, hp=115, **BLOW), 'held', far, rel=.4, vb=.3, reach=16); P.field('sus')
    P.art('stac', blown(P, D / 'stac', rf'.*_{N}_v(\d)_rr\d', V_(v1=0, v2=1, v3=2), spat, hp=115, most=.8), 'short', (.5, .75, 1.), rel=.4, ring=.12, vb=.3, reach=16); P.field('stac')
    for a, d in (('straight', 'straightM-sus'), ('harmon', 'harmonM-sus')): P.art(a, blown(P, D / d, rf'.*_{N}_v(\d)_rr1', v, tone, vib=True, hp=115, **BLOW), 'held', far, rel=.35, vb=.3, reach=16); P.field(a)
    P.write()


def trombone():
    """长号：短吐的 v4 不用：3 kHz 以上比长音最响的那层还多 18 dB，同一个力度里长短音对不上"""
    P = Pack('trombone', credit=VSCO, instr=dict(trombone=dict(main='sus', arts=SHORT, vib=(4.8, 8, 1.4, 1.1)), bass_trombone=same('低音长号', '次中音长号', (4.8, 8, 1.4, 1.1)))); D = B / 'Tenor Trombone'
    P.art('sus', blown(P, D / 'sus', rf'.*_{N}_v(\d)_1', V_(v1=0, v2=1, v3=2), tone, hp=40, **BLOW), 'held', THREE, rel=.45, vb=.3, reach=16); P.field('sus')
    P.art('stac', blown(P, D / 'stac', rf'.*_{N}_v(\d)_rr?\d', V_(v1=0, v2=1, v3=2), spat, hp=40, most=.8), 'short', THREE, rel=.45, ring=.12, vb=.3, reach=16); P.field('stac'); P.write()


def tuba():
    """大号：短吐 A#0_v2_rr3 音高不稳，不用"""
    P = Pack('tuba', credit=VSCO, instr=dict(tuba=dict(main='sus', arts=SHORT, vib=(4.8, 7, 1.2, .8)))); D = B / 'Tuba'
    P.art('sus', blown(P, D / 'sus', rf'.*_{N}_v(\d)_rr1_Mid', V_(v1=0, v2=1, v3=2), tone, hp=30, **BLOW), 'held', THREE, rel=.5, vb=.3, reach=16); P.field('sus')
    P.art('stac', blown(P, D / 'stac', rf'.*_{N}_v(\d)_rr\d_Sum', V_(v1=0, v2=1), spat, skip=('Tuba3_stac_A#0_v2_rr3_Sum',), hp=30, most=.8), 'short', TWO, rel=.5, ring=.14, vb=.5, reach=16); P.field('stac'); P.write()


def sax(name, short, tiers, layers, hp):
    """MTG：每个半音一条、力度两层（上低音三层），近而干，不揉。根音照它的映射表（Data/*_rr1.txt）取，再实测"""
    D = SRC / 'MTG.SoloSax' / 'MTG Solo Saxophones'; P = Pack(name, credit=MTG, instr={name: dict(main='sus', arts={}, vib=(4.9, 11, 1.4, 1.))}); ids = []
    for v, t in enumerate(tiers):
        for l in (D / 'Data' / f'{short}_{t}_rr1.txt').read_text().splitlines():
            if not (q := re.search(r'\bkey=(\d+).*sample=(\w+)\.', l)) or re.search(r'tune=-?1\d\d', l): continue      # tune 上百音分的是拿隔壁的音顶的
            f, n = D / 'Samples' / f'{q[2]}.flac', int(q[1]); k = dict(hp=hp, **BLOW)
            if f.exists(): ids.append(P.add(once(lambda: tone(*clear(f, n), near=n, **k), 'tone', rel(f), n, 'clear', k), v, rel(f))); hasten(P, ids[-1])
    P.art('sus', ids, 'held', layers, rel=.25, vb=.9 if len(layers) == 2 else .6); P.field('sus'); P.write()


def recorder():
    """竖笛：E4 以下次中音笛，F4 以上中音笛；再高（高音笛的音区）拿中音笛的录音升上去"""
    P = Pack('recorder', credit=VCSL, instr=dict(recorder=dict(main='sus', arts=SHORT, vib=(5.2, 7, 1.7, .5), flaw='只录了一层力度，轻重的明暗是算出来的；E6 以上是中音笛的录音升上去的'), suling=same('苏灵', '竖笛', (5.2, 12, 1.7, .5), '（同是气流经过窄缝打在边棱上的直吹笛）'))); T, A = (AE / 'Edge-blown Aerophones' / f'Baroque {x} Recorder' for x in ('Tenor', 'Alto')); low = r'([CDE]3)'
    P.art('sus', blown(P, T / 'Sustain', rf'.*_{low}_rr1_Main', 0, tone, vib=True, hp=180, **AIR) + blown(P, A / 'Sustain', rf'.*_{N}_rr1_Main', 0, tone, vib=True, hp=240, **AIR), 'held', ONE, rel=.3, vb=1.); P.field('sus')
    P.art('stac', blown(P, T / 'Staccato', rf'.*_{low}_rr1_Main', 0, spat, hp=180, most=.6) + blown(P, A / 'Staccato', rf'.*_{N}_rr1_Main', 0, spat, hp=240, most=.6), 'short', ONE, rel=.3, ring=.1, vb=1.); P.field('stac'); P.write()


def harmonica():
    P = Pack('harmonica', credit=VCSL + '；Hohner Special 20，C 调', instr=dict(harmonica=dict(main='sus', arts={}, vib=(5., 5, 2.3, .3)))); D = AE / 'Free Aerophones' / 'Harmonica-Hohner-Special20-C' / 'Sustains'
    P.art('sus', blown(P, D / 'Soft', rf'.*_{N}', 0, tone, hp=180, **AIR) + blown(P, D / 'Normal', rf'.*_{N}', 1, tone, hp=180, **AIR), 'held', TWO, rel=.25, vb=.5); P.field('sus'); P.write()


# ───────────────────────── 没有录音的：借真录音，按乐器大小移 ─────────────────────────
def shrink(P, other, art, layers, up, keep=lambda m: True):
    """把 other 包里一种奏法的录音借来，当成高 up 个半音（负的是低）录的来用：整条谱连同共鸣峰一起移，正好是同一种乐器做大、做小一号的样子。layers {那边的层号: 这边的层号}"""
    from yue.pack import load
    q = load(other); out, seen = [], set()
    for i in q.arts[art]['ids']:
        x = q.S[i]; v = layers.get(x['v'])
        if v is None or (x['src'], x['v']) in seen or not keep(x['m']): continue
        seen.add((x['src'], x['v'])); out.append(P.borrow(other, x['src'], v, c=round(x['m'] + up, 4)))
        hasten(P, out[-1], up, db(rms(q.sample(i)[0][0][:, None].astype(np.float32) / 32768, x['sr'], .0025)), q.arts[art]['kind'] != 'held')
    return out


def paint(P, art, colour=None, like=None):
    """借来的录音移了音高以后的音色地图。colour(频率) → 整条谱再加几 dB；like：旧音色库里真有这件乐器的，把地图的中心（各力度层的平均）挪到它的谱包络上，层与层之间的差别仍用真录音的"""
    A = P.arts[art]; g = np.log(GRID); S = [None] * len(P.S)
    for i in A['ids']: x = P.of(i); c = P.S[i].get('c', x['m']); S[i] = dict(m=c, v=x['v'], s=np.interp(g + (x['m'] - c) * np.log(2) / 12, g, x['s']) + (0 if colour is None else colour(GRID)))
    P.field(art, (SimpleNamespace(arts={art: A}, S=S), art))
    if like is None: return
    from yue.ir import SR, Note, curve
    from yue.sampler import sf as font
    s = font(like, font='gu', humanize=0); ms = np.arange(s.range[0], s.range[1] + 1, 2); E = []
    for m in ms: e = envelope(s.render(Note(0, 1.6, curve(float(m)), .62))[int(.3 * SR):], SR, float(m)); E.append(e - loud_of(e, m))
    M = A['map']; b = np.array(M['e'])
    for j, m in enumerate(M['m']): w = np.exp(-.5 * ((ms - m) / 4) ** 2); mid = b[:, j].mean(0); b[:, j] += np.clip(w @ np.array(E) / w.sum() - (mid - loud_of(mid, m)), -8, 8)
    M['e'] = b.round(1).tolist()


def alike(name, zh, other, up, how, vib, layers=TWO, arts=('sus', 'stac'), own=None, like=None, colour=None, keep=lambda m: True, rel_=.4, vb=.5, **k):
    """一件借来的乐器。own {那边的奏法: {那边的层号: 这边的层号}}；how 替身说明的后半句"""
    from yue.pack import load
    (OUT / f'{name}.pack').unlink(missing_ok=True)                     # 旧音色库一打开会把现有的包都映射进来，自己那份占着就换不掉
    P = Pack(name, credit=load(other).meta['credit'], instr={name: dict(main='sus', arts=SHORT if 'stac' in arts else {}, vib=vib, standin=f'没有{zh}的录音，{how}，不是真的{zh}', **k)})
    for a in arts:
        q = load(other).arts[a]; n = len(q['layers']); ly = own[a] if own else {i: i for i in range(n)}; L = layers if own else q['layers']
        P.art(a, shrink(P, other, a, ly, up, keep), q['kind'], L, rel=rel_, vb=vb, **({'ring': q['ring']} if 'ring' in q else {})); paint(P, a, colour, like)
    P.write()


def film(f):
    """笛膜：两三千赫以上的分音明显抬起来（按文献里贴膜竹笛的大势，三到六千赫高出十分贝上下）"""
    return np.interp(np.log2(f), np.log2([900, 1800, 3200, 6000, 12000]), [0, 4, 9, 9, 5])


def english_horn(): alike('english_horn', '英国管', 'oboe', -5, '用双簧管的录音移低四度（管身大三分之一，共鸣峰跟着低），音色照旧音色库里英国管的谱校过', (4.8, 6, 1.5, .8), like='english_horn', rel_=.45)
def alto_flute(): alike('alto_flute', '中音长笛', 'flute', -5, '用长笛的录音移低四度', FL, rel_=.35)
def bass_flute(): alike('bass_flute', '低音长笛', 'flute', -12, '用长笛的录音移低八度', FL, rel_=.35)
def bass_clarinet(): alike('bass_clarinet', '低音单簧管', 'clarinet', -14, '用单簧管的录音移低大九度', (5., 9, 1.3, .9), vb=.3)
def eb_clarinet(): alike('eb_clarinet', '降E调单簧管', 'clarinet', 5, '用单簧管的录音移高四度', (5., 9, 1.3, .9), vb=.3)
def contrabassoon(): alike('contrabassoon', '低音大管', 'bassoon', -12, '用大管的录音移低八度', (5.5, 5, .9, .4), rel_=.45, keep=lambda m: round(m) != 51)
def flugelhorn(): alike('flugelhorn', '夫吕号', 'trumpet', -4, '用小号的录音移低大三度（号管粗、号口大，共鸣峰低，更暗更圆），强奏也不放到小号那么亮', (5.4, 10, 1.6, 1.2), layers=(.42, 1.), own=dict(sus={0: 0, 1: 1}, stac={0: 0, 1: 1}))
def euphonium(): alike('euphonium', '上低音号', 'tuba', 7, '用大号的录音移高五度（同是粗锥形号管，小一号）', (5., 9, 1.4, .9), own=dict(sus={0: 0, 1: 1, 2: 2}, stac={0: 0, 1: 2}), layers=THREE)
def xiao(): alike('xiao', '洞箫', 'flute', -3, '用长笛的录音移低小三度，音色更暗', (5., 9, 1.9, .6), rel_=.35, colour=lambda f: np.interp(np.log2(f), np.log2([1500, 3000, 6000]), [0, -2, -4]))
def dizi(): alike('dizi', '曲笛', 'flute', 7, '用长笛低音区的录音移高五度，再照贴了笛膜的样子把高频抬起来', (5.6, 12, 1.8, .8), rel_=.25, colour=film)
def bangdi(): alike('bangdi', '梆笛', 'flute', 12, '用长笛低音区的录音移高八度，再照贴了笛膜的样子把高频抬起来', (5.8, 12, 1.8, .8), rel_=.2, colour=film)
def hulusi(): alike('hulusi', '葫芦丝', 'clarinet', 12, '用单簧管低音区（同是一头闭着的直管，只响单数分音）的录音移高八度', (5., 12, 1.3, .8), arts=('sus',), keep=lambda m: m < 71, vb=.3)



PACKS = dict(flute=flute, piccolo=piccolo, oboe=oboe, clarinet=clarinet, bassoon=bassoon, french_horn=horn, trumpet=trumpet, trombone=trombone, tuba=tuba, recorder=recorder, harmonica=harmonica,
             soprano_sax=lambda: sax('soprano_sax', 'sop', 'pf', TWO, 145), alto_sax=lambda: sax('alto_sax', 'alt', 'pf', TWO, 95), tenor_sax=lambda: sax('tenor_sax', 'ten', 'pf', TWO, 70), baritone_sax=lambda: sax('baritone_sax', 'bar', 'pmf', THREE, 44),
             english_horn=english_horn, alto_flute=alto_flute, bass_flute=bass_flute, bass_clarinet=bass_clarinet, eb_clarinet=eb_clarinet, contrabassoon=contrabassoon, flugelhorn=flugelhorn, euphonium=euphonium,
             xiao=xiao, dizi=dizi, bangdi=bangdi, hulusi=hulusi)
