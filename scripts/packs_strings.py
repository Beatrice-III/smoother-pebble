"""弦乐的配方。原始录音：VSCO-2-CE（Versilian Studios，CC0）、karoryfer-bigcat.cello（CC0）、dsmolken.double-bass（CC0）、aliexpress-erhu（CC0）。

文件名里的八度各家算法不一（VSCO 的长弓按中央 C=C4，其余多低记一个八度；bigcat 低一个八度；二胡高一个八度），这里每个文件都实测，near 只用来发现认错。
"""
import re

import numpy as np

from packlib import SRC, Pack, bite, held, once, read, struck

V = SRC / 'VSCO-2-CE' / 'Strings'
_PC = dict(C=0, D=2, E=4, F=5, G=7, A=9, B=11)
VSCO = 'VSCO 2 Community Edition（Versilian Studios），CC0'


def key(s):
    """文件名里的音名（A#0、Gb3、eb5）→ MIDI 号，照中央 C=C4 算"""
    a = re.fullmatch(r'([A-Ga-g])([#b]?)(-?\d)', s); return _PC[a[1].upper()] + {'': 0, '#': 1, 'b': -1}[a[2]] + 12 * (int(a[3]) + 1)


def wavs(d, pat):
    """文件夹里匹配的文件 → [(路径, 正则的各组)]，按音高、名字排好"""
    r = re.compile(pat, re.I); o = [(f, m.groups()) for f in sorted(d.glob('*.wav')) if (m := r.fullmatch(f.stem))]; return sorted(o, key=lambda x: (key(x[1][0]), x[0].name))


def rel(f): return f.relative_to(SRC).as_posix()


def each(P, d, pat, layer, octave, how, ch=None, cap=None, skip=(), **k):
    """一个文件夹里的录音逐个做好放进包 → 样本号。pat 的第一组是音名，第二组（有的话）是力度，layer 把它变成层号；octave 文件名比实际高低几个八度；cap 每个音每层最多几份；skip 不要的文件"""
    ids, seen = [], {}
    for f, g in wavs(d, pat):
        v = layer(g[1]) if len(g) > 1 else 0; n = key(g[0]) + 12 * octave
        if v is None or f.stem in skip: continue
        seen[n, v] = seen.get((n, v), 0) + 1
        if cap and seen[n, v] > cap: continue
        ids.append(P.add(once(lambda: (lambda y, sr: how(y, sr, near=n, **k))(*read(f, ch)), how.__name__, rel(f), n, ch, k), v, rel(f), g[2] if len(g) > 2 else ''))
    return ids


# rel（松开后落 60 dB 的秒数）照原录音弓离弦以后落 30 dB 的时间定：小提琴 0.29 秒、小提琴组 0.43、中提琴组 0.26、大提琴组 0.50、低音提琴 0.67、二胡 0.29
PF, V12, V13 = 'pf'.index, lambda v: int(v) - 1, lambda v: {'1': 0, '3': 1}[v]
VIB = '长弓录的时候都揉了弦，是先把揉弦去掉、再按谱重新揉的'
BOW = dict(pizz='pizz', snap_pizz='pizz', spiccato='spic', sautille='spic', staccatissimo='spic', tremolo='trem')


def violin():
    P = Pack('violin', credit=VSCO, instr=dict(violin=dict(main='sus', many='violin_section', arts=BOW, flaw=VIB), fiddle=dict(main='sus', arts=BOW, flaw=VIB))); D = V / 'Solo Violin'; two = (.36, .8)
    P.art('sus', each(P, D / 'Arco Vib', r'.*_([A-G]#?\d)_([pf])', PF, 0, held, 0, solo=True, hp=140, want=4.5, vib=True), 'held', two, rel=.45, vb=.5, body=2.5); P.field('sus')
    P.art('trem', each(P, D / 'Trem', r'.*_([A-G]#?\d)_v(\d)_rr1', V12, 1, held, 0, solo=False, hp=140, xf=.15, lift=14.), 'held', two, rel=.25, vb=.5); P.field('trem')
    P.art('spic', each(P, D / 'spic', r'.*_([A-G]#?\d)_v(\d)_rr\d', V12, 1, struck, 0, hp=140, most=.7), 'short', two, rel=.35, ring=.25, vb=.5); P.field('spic')
    P.art('pizz', each(P, D / 'Pizz', r'.*_([A-G]#?\d)_([pf])(?:_RR\d)?', PF, 0, struck, 0, hp=140, most=1.6, sec=.4), 'ring', two, rel=.5, ring=.25, vb=.5); P.field('pizz'); P.write()


def section(name, folder, hp, rel_, sus, trem, spic, pizz, third=False, **w):
    """VSCO 的三个弦乐组：本来就是一组人一起录的，立体声，揉弦各揉各的，原样留着"""
    P = Pack(name, credit=VSCO, instr={name: dict(main='sus', arts=BOW, over=dict(vibrato=1))}); D = V / folder; two = (.36, .8)
    P.art('sus', each(P, D / sus[0], sus[1], V13 if third else V12, 1, held, solo=False, hp=hp, want=4.), 'held', two, rel=rel_, vb=.5, **w); P.field('sus')
    P.art('trem', each(P, D / trem[0], trem[1], V12, 1, held, solo=False, hp=hp, xf=.2, want=3., lift=14.), 'held', two, rel=rel_, vb=.5, **w); P.field('trem')
    P.art('spic', each(P, D / spic[0], spic[1], V12, 1, struck, hp=hp, most=.9), 'short', two, rel=.45, ring=.28, vb=.5, **w); P.field('spic')
    P.art('pizz', each(P, D / pizz[0], pizz[1], V12, 1, struck, hp=hp, most=1.8, sec=.4), 'ring', two, rel=.6, ring=.3, vb=.5, **w); P.field('pizz'); P.write()


N = r'([A-G]#?\d)'
def violins(): section('violin_section', 'Violin Section', 140, .65, ('susVib', rf'.*_{N}_v(\d)'), ('Trem', rf'.*_{N}_v(\d)'), ('Spic', rf'.*_{N}_v(\d)_rr\d'), ('Pizz', rf'.*_{N}_v(\d)_rr\d'), width=.7)
def violas(): section('viola_section', 'Viola Section', 90, .55, ('susvib', rf'.*_{N}_v(\d)_\d'), ('trem', rf'.*_{N}_v(\d)_rr\d'), ('spic', rf'.*_{N}_v(\d)_rr\d'), ('pizz', rf'.*_{N}_v(\d)_rr\d'))
def cellos(): section('cello_section', 'Cello Section', 45, .8, ('susvib', rf'susvib_{N}_v(\d)_1'), ('trem', rf'trem_{N}_v(\d)_\d'), ('spic', rf'spic_{N}_v(\d)_RR\d'), ('pizzT', rf'pizzT_{N}_v(\d)_RR\d'), True)


def cello():
    """bigcat 大提琴：不揉弦录的，四层力度，下弓（d）上弓（g）各一份；断弓每个音每层四份，取三份（C1_f_2 音高不稳，不要）"""
    arts = dict(pizz='pizz', snap_pizz='pizz', spiccato='stac', sautille='stac', staccatissimo='stac', stacc='stac', martele='stac'); alike = lambda zh: dict(main='sus', arts=arts, standin=f'没有{zh}的录音，用大提琴的录音代替，音色不是真的{zh}')
    P = Pack('cello', credit='Karoryfer x bigcat cello（Karoryfer Lecolds、bigcat instruments，演奏 Kamila Borowiak），CC0', instr=dict(cello=dict(main='sus', many='cello_section', arts=arts, flaw='拨奏只录了一层力度，轻重的明暗是算出来的'), gehu=alike('革胡'), matouqin=alike('马头琴'))); D = SRC / 'karoryfer-bigcat.cello' / 'Samples'
    four, L = (.33, .47, .62, .82), {'p': 0, 'mp': 1, 'mf': 2, 'f': 3}.get
    ids = []; att = {}
    for f, (n, v) in wavs(D / 'staccato', r'([A-G]b?\d)_(mp|mf|p|f)_?\d'): att.setdefault((n, v), []).append(f)
    for f, (n, v, b) in wavs(D / 'sus', r'([A-G]b?\d)_(mp|mf|p|f)_([dg])'):        # 长弓录音剪掉了起音，接上断弓录音的真起弓：下弓、上弓各用各的一份
        a = att[n, v]['dg'.index(b)]; k = dict(solo=True, hp=45, want=3.6, near=key(n) + 12, soft=0.)
        ids.append(P.add(once(lambda: (lambda y, sr: bite(held(y, sr, **k), read(a)[0], sr, 45))(*read(f)), 'bite', rel(f), rel(a), k), L(v), rel(f), b))
    P.art('sus', ids, 'held', four, rel=.5, vb=.4, body=2.); P.field('sus')
    P.art('stac', each(P, D / 'staccato', r'([A-G]b?\d)_(mp|mf|p|f)_?\d', L, 1, struck, cap=3, skip=('C1_f_2',), hp=45, most=.8), 'short', four, rel=.35, ring=.2, vb=.5); P.field('stac')
    P.art('pizz', each(P, D / 'pizzcato', r'([A-G]b?\d)_\d', None, 1, struck, hp=45, most=2.2, sec=.4), 'ring', (.7,), rel=.7, ring=.35, vb=1.3); P.field('pizz'); P.write()


def contrabass():
    """弓：VSCO 独奏低音提琴，揉与不揉各录过一遍，拉平以后当两份轮着用。拨：dsmolken 的 1958 年 Rubner 琴，三层力度各四份"""
    P = Pack('contrabass', credit=VSCO + '；拨奏 D. Smolken 的 1958 Otto Rubner 低音提琴，CC0', instr=dict(contrabass=dict(main='sus', arts=BOW), acoustic_bass=dict(main='pizz', arts={}), bass_section=dict(main='sus', arts=BOW, heads=4, standin='没有低音提琴组的录音，用一把琴的录音，按四个人各奏各的叠起来')))
    D = V / 'Solo Contrabass'; two = (.36, .8); a = each(P, D / 'SusVib', rf'.*_{N}_v(\d)_rr\d', V13, 1, held, 1, solo=True, hp=28, want=3.6, vib=True); b = each(P, D / 'SusNV', rf'.*_{N}_v(\d)_rr\d', V13, 1, held, 1, solo=True, hp=28, want=3.6, vib=True)
    P.art('sus', a + b, 'held', two, rel=.8, vb=.5, body=2.); P.field('sus')
    P.art('trem', each(P, D / 'Trem', rf'.*_{N}_v(\d)_rr\d', V12, 1, held, 1, solo=False, hp=28, xf=.2, want=3., lift=14.), 'held', two, rel=.4, vb=.5); P.field('trem')
    P.art('spic', each(P, D / 'Spic', rf'.*_{N}_v(\d)_rr\d', V13, 1, struck, 1, hp=28, most=1.), 'short', two, rel=.5, ring=.3, vb=.5); P.field('spic')
    P.art('pizz', each(P, SRC / 'dsmolken.double-bass' / 'pizz', r'pizz_([a-g]b?\d)_([pmf])[a-d]', 'pmf'.index, 0, struck, hp=28, most=3.2, sec=.4), 'ring', (.35, .58, .85), rel=.7, ring=.35, vb=.5, tame=12.); P.field('pizz'); P.write()


def erhu():
    """二胡只录了一层力度；长弓录到 A5，再往上借轻弓（近指板）的 Bb5–C#6（D6 那两份不成音，不用）。两支话筒相位相反，不能相加；只取左边那支：基频足（中位 -5 dB，右边 -7，最差的音差 8 dB），相邻音之间也匀"""
    arts = dict(sul_tasto='tasto', spiccato='stac', sautille='stac', staccatissimo='stac', stacc='stac', martele='stac'); alike = lambda zh: dict(main='sus', arts=arts, standin=f'没有{zh}的录音，用二胡的录音代替，音色不是真的{zh}')
    P = Pack('erhu', credit='Aliexpress erhu（sfzinstruments），CC0', instr=dict(erhu=dict(main='sus', arts=arts, flaw='只录了一层力度，轻重的明暗是算出来的；长弓录到 A5，再高是借轻弓的录音移上去的'), gaohu=alike('高胡'), zhonghu=alike('中胡'), banhu=alike('板胡'), jinghu=alike('京胡'))); D = SRC / 'aliexpress-erhu' / 'Samples'; k = dict(ch=0, solo=True, hp=180, want=2.6, first=.3, keep=4.)
    a = each(P, D / 'sus', r'erhu_([a-g]b?\d)_sus_rr\d', None, -1, held, **k); t = each(P, D / 'st', r'erhu_((?!d7)[a-g]b?\d)_st_rr\d', None, -1, held, **k); up = [i for i in t if P.S[i]['m'] > 82.5]
    P.art('sus', a + up, 'held', (.7,), rel=.45, vb=1.4, body=2.); P.field('sus'); P.art('tasto', t, 'held', (.6,), rel=.45, vb=1.4, body=2.); P.field('tasto')
    P.art('stac', each(P, D / 'stac', r'erhu_([a-g]b?\d)_stac_rr\d', None, -1, struck, ch=0, hp=180, most=.8), 'short', (.7,), rel=.35, ring=.2, vb=1.4); P.field('stac'); P.write()


def lend(P, other, art, layers, **k):
    """把 other 包里一种奏法的录音全借来。layers：{那边的层号: 这边的层号}；k 里的 lo hi c 可以是数，也可以是拿录音音高算的函数"""
    from yue.pack import load
    q = load(other); out = []; seen = set()
    for i in q.arts[art]['ids']:
        x = q.S[i]; v = layers.get(x['v'])
        if v is None or (x['src'], v) in seen: continue
        seen.add((x['src'], v)); out.append(P.borrow(x['at'][0] if 'at' in x else other, x['src'], v, **{n: f(x['m']) if callable(f) else f for n, f in k.items()}))
    return out


def viola():
    """没有独奏中提琴的录音。最像的办法是量出来的：拿小提琴高三个半音的录音降下来（琴身的共鸣跟着降，正好是中提琴的尺寸），E3 以下拿大提琴的 C 弦、G 弦补上，再按中提琴组真录音的谱包络校音色。
    同一音高上谱包络离真中提琴组：小提琴原样 4.7 dB、降三个半音 3.6 dB、大提琴 5.1 dB（校之前）"""
    from yue.pack import load
    P = Pack('viola', credit='借小提琴、大提琴两包的录音，音色按 VSCO 2 CE 的中提琴组校', instr=dict(viola=dict(main='sus', many='viola_section', arts=BOW, standin='没有独奏中提琴的录音，用独奏小提琴（E3 以下用大提琴）的录音移低，再照中提琴组真录音的音色校过，不是真的中提琴')))
    A, two = load('viola_section'), (.36, .8); down = dict(c=lambda m: m - 3)
    P.art('sus', lend(P, 'cello', 'sus', {1: 0, 3: 1}, lo=0, hi=52) + lend(P, 'violin', 'sus', {0: 0, 1: 1}, lo=53, hi=127, **down), 'held', two, rel=.45, vb=.5, body=2.5); P.field('sus', (A, 'sus'))
    P.art('trem', lend(P, 'violin', 'trem', {0: 0, 1: 1}, lo=0, hi=127, **down), 'held', two, rel=.28, vb=.5); P.field('trem', (A, 'trem'))
    P.art('spic', lend(P, 'cello', 'stac', {1: 0, 3: 1}, lo=0, hi=50) + lend(P, 'violin', 'spic', {0: 0, 1: 1}, lo=51, hi=127, **down), 'short', two, rel=.38, ring=.25, vb=.5); P.field('spic', (A, 'spic'))
    P.art('pizz', lend(P, 'cello', 'pizz', {0: 0}, lo=0, hi=50) + lend(P, 'violin', 'pizz', {0: 0, 1: 1}, lo=51, hi=127, **down), 'ring', two, rel=.55, ring=.28, vb=.5); P.field('pizz', (A, 'pizz')); P.write()


def strings():
    """弦乐群：每个音高由真乐队里该奏它的那一组来奏。B1 以下是低音提琴，C2–D3 大提琴组，Eb3–A3 中提琴组，再上是小提琴组"""
    over = dict(vibrato=1); P = Pack('strings', credit=VSCO, instr=dict(string_ensemble=dict(main='sus', arts=BOW, over=over), slow_strings=dict(main='sus', arts=BOW, over=over, params=dict(attack=.35, release=.9)), tremolo_strings=dict(main='trem', arts=dict(pizz='pizz', snap_pizz='pizz'), over=over), pizzicato_strings=dict(main='pizz', arts={}))); two = {0: 0, 1: 1}
    for a, k, kw in (('sus', 'held', dict(rel=.65)), ('trem', 'held', dict(rel=.4)), ('spic', 'short', dict(rel=.45, ring=.28)), ('pizz', 'ring', dict(rel=.6, ring=.3))):
        ids = lend(P, 'contrabass', a, {0: 0, 2: 1} if a == 'pizz' else two, lo=0, hi=35) + lend(P, 'cello_section', a, two, lo=36, hi=50) + lend(P, 'viola_section', a, two, lo=51, hi=57) + lend(P, 'violin_section', a, two, lo=58, hi=127); P.art(a, ids, k, (.36, .8), vb=.5, width=.8, **kw); P.field(a)
    P.write()


PACKS = dict(violin=violin, violin_section=violins, viola_section=violas, cello_section=cellos, cello=cello, contrabass=contrabass, erhu=erhu, viola=viola, strings=strings)
