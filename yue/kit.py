"""取用层：鼓组、鼓型、伴奏织体、和弦进行，以及从各注册表生成的目录、查找和词表。"""
import difflib, json, re
from pathlib import Path
import numpy as np
from .grid import P, YueError, pat
from .ir import Note
from . import patterns as pt

SYNTH_KITS = {   # 合成鼓组：只列与通用不同的鼓件，其余按 COMMON，再没有就用采样鼓
    '808': dict(kick='kick_808', snare='snare_808', clap='clap', rim='rim', cowbell='cowbell'),
    '909': dict(kick='kick_909', snare='snare_909', clap='clap'),
    'techno': dict(kick='kick_techno', snare='snare_909', clap='clap'),
    'acoustic_synth': dict(kick='kick_acoustic_ish', snare='snare_acoustic')}
COMMON = dict(hat='hat_closed', pedalhat='hat_closed', openhat='hat_open', ride='ride', crash='crash', rim='rim', shaker='shaker', clap='clap',
              tom1='tom', tom2='tom', tom3='tom', floor='tom')
TOM = dict(tom1=50, tom2=47, tom3=45, floor=41)
SF_KITS = dict(std='std_kit', room='room_kit', power='power_kit', electronic='electronic_kit', jazz='jazz_kit', brush='brush_kit', orchestra='orchestra_kit', dance='dance_kit')
KEYS = {   # 键位与通用排法不同的采样鼓组。管弦鼓组 41–53 键是定音鼓，39 是响板；没列的那几件改取标准鼓组
    'orchestra': dict(kick=35, kick2=35, snare=38, snare2=40, rim=37, hat=27, pedalhat=28, openhat=29, ride=30, ride2=30, crash=57, crash2=59, splash=55, castanets=39, tambourine=54, cowbell=56, vibraslap=58),
    'brush': dict(brush_sweep=40, brush_tap=38), 'electronic': dict(china=None)}
LEVEL = dict(hat=-11, pedalhat=-13, openhat=-10, ride=-11, crash=-7, clap=-4, rim=-5, shaker=-14, snare=-1, tom1=-3, tom2=-3, tom3=-3, floor=-2)


def _bad(k, legal, what):
    m = difflib.get_close_matches(str(k), [str(x) for x in legal], 4, .4)
    return YueError(f"没有这个{what}：{k}" + (f"；最接近：{'、'.join(m)}" if m else f"；可用：{' '.join(map(str, legal))}"))


class _Hit:
    """把鼓件固定到一个键位/音高，并按 dB 调平。room：和真录音的鼓站在同一间屋里（drums.room 的名字）"""
    def __init__(self, src, key, db, room=None): self.src, self.key, self.db, self.room = src, key, db, room

    def render(self, n, sr, rng):
        c = np.array([[0.0, float(self.key)]]) if len(n.pitch) == 1 else np.column_stack([n.pitch[:, 0], n.pitch[:, 1] - n.pitch[0, 1] + self.key])
        p = {k: v for k, v in n.p.items() if k not in ('drum', 'choke', 'lyric', 'pickup', 'motif')}
        y = self.src.render(Note(n.t, n.dur, c, n.vel, n.gain, n.bright, n.tie, p), sr, rng) * 10 ** (self.db / 20)
        if self.room is None or not len(y): return y
        from .drums import air
        e = np.sqrt((y.astype(float) ** 2).sum(0)) + 1e-12; z = air(self.room, float(np.arctan2(e[1], e[0]) * 4 / np.pi - 1), y.sum(1) * np.float32(.7071)); z[:len(y)] += y; return z


class Kit(dict):
    """鼓件 → 声音，用到才载入。.how[鼓件] 记着是采样、合成还是换入"""
    def __init__(self, name, mix, over, font=None):
        super().__init__(); self.name, self.over, self.font, self.how = name, over, font, {}; self.mix = {}
        for k, v in mix.items():
            if k not in over:
                try: k = pt.drum(k)
                except YueError as e: raise YueError(f"kit(mix=…)：{e}") from None
            self.mix[k] = float(v)
        for k in over: self[k]                       # 立刻核对名字

    def __contains__(self, k):
        try: pt.drum(k); return True
        except YueError: return k in self.over

    def __missing__(self, k):
        from .sampler import sf
        from .synth import synth, PRESETS
        from .perc import PERC
        from . import drums as rec
        try: canon = pt.drum(k); d = pt.DRUMS[canon]
        except YueError:
            if k not in self.over: raise
            canon, d = k, None
        db = self.mix.get(k, self.mix.get(canon, 0.0)); key = TOM.get(canon, d.gm if d else 60); base = LEVEL.get(canon, 0 if canon.startswith('kick') else -4)
        if k in self.over:
            s = self.over[k]; h, how = _Hit(synth(s) if isinstance(s, str) else s, key, db + (base if isinstance(s, str) else 0)), '换入'
        else:
            sk = SYNTH_KITS.get(self.name); own = KEYS.get(self.name, {}); pre = (sk.get(canon) or COMMON.get(canon)) if sk is not None else None; mine = pre is not None      # 合成鼓组自己的那几件
            if pre is None and canon not in own and (not d.exact or sk is not None):
                if d.synth in PERC: pre = PERC[d.synth]
                elif d.synth in PRESETS: pre = d.synth
                elif d.sub in PRESETS and d.sub_ok: pre = d.sub; key = d.tune or key
            std = own.get(canon, d.gm if self.name != 'orchestra' else None) is None; real = self.name in rec.KITS or self.name in rec.FAR; room = self.name if real and self.font is None and rec.ready() and not canon.endswith(('808', '909')) else None
            if self.font is None and rec.has(self.name, canon) and not mine and (real or pre is not None or sk is not None or std): h, how = rec.Lane(self.name, canon, db), '录音'
            elif pre is not None: h, how = _Hit(synth(pre), key, db + base, room), '合成'
            else:
                std = sk is not None or own.get(canon, d.gm if self.name != 'orchestra' else None) is None      # 本组没有这件，取标准鼓组的
                h, how = _Hit(sf(SF_KITS['std' if std else self.name], drum=True), d.gm if std else own.get(canon, d.gm), db, room), '采样'
        self[k] = h; self.how[canon] = how
        return h


def kit(name='std', mix=None, font=None, **over):
    """鼓组。name：std room power jazz brush（真录音，见 drums.py）、orchestra electronic dance（采样）或 808 909 techno acoustic_synth（合成）。
    mix={"hat":-4} 调某件的相对音量；snare="snare_909" 或 snare=synth(...) 换掉某件；font="gu" 全用旧音色库"""
    if font not in (None, 'gu'): raise YueError(f"kit(font=…) 只有 \"gu\"（旧音色库），收到 {font!r}")
    if name not in SYNTH_KITS and name not in SF_KITS: raise _bad(name, [*SF_KITS, *SYNTH_KITS], '鼓组')
    return Kit(name, mix or {}, over, font)


def groove(name, part='main', drop=(), **add):
    """鼓型 → {鼓件: 网格谱}，带 .meter .feel .bpm .clave .cycle。part：main、fill、fill2、build、half；drop="hat" 或 ("hat", "ride") 去掉；shaker="x.x.x.x." 加一件或换掉一行"""
    g = pt.get_groove(name, part); rows = {k: P(v) for k, v in g.items()}
    for d in ((drop,) if isinstance(drop, str) else drop):
        if (c := pt.drum(d)) not in rows: raise YueError(f"groove(\"{name}\", drop=…)：这个型里本来就没有 {d}；有的是 {' '.join(rows)}")
        del rows[c]
    for k, v in add.items():
        try: k = pt.drum(k)
        except YueError as e: raise YueError(f"groove(\"{name}\", {k}=…)：{e}") from None
        rows[k] = pat(v)
    return g.new(rows)


def comp(name):
    """伴奏织体 → 一条 P（h0 低音、h 几度音、v 排列音、x 整个和弦，自动跟和弦走），带 .meter .feel .bpm .clave"""
    return pt.get_comp(name).oct(0)                  # 给一份副本，改它不动库


def prog(name):
    """和弦进行 → 字符串，直接放进 song.chords"""
    from . import theory
    return theory.progression(name).roman


# ───────────────────────── 目录、查找、词表：全部从注册表生成 ─────────────────────────
def _doc(o):
    """各注册表条目的说明"""
    if isinstance(o, str): return o
    f = ('zh', 'cn', 'aliases', 'doc', 'mood', 'use', 'style')
    if isinstance(o, dict): return ' '.join(str(o[k]) for k in f if o.get(k))
    s = lambda v: ' '.join(map(str, v)) if isinstance(v, (tuple, list)) else str(v)
    return ' '.join(s(getattr(o, k)) for k in f if getattr(o, k, None))


def _args(ps):
    """参数表：[有 .name .default 的对象] 或 {名: 有 .default 的对象}"""
    it = ps.items() if isinstance(ps, dict) else [(p.name, p) for p in ps]
    def one(n, p):
        d = f"{p.default:g}" if isinstance(p.default, (int, float)) and not isinstance(p.default, bool) else p.default
        r = f"〔{'|'.join(map(str, p.choices))}〕" if getattr(p, 'choices', ()) else f"[{p.lo:g}–{p.hi:g}{getattr(p, 'unit', '')}]" if isinstance(getattr(p, 'lo', None), (int, float)) and isinstance(getattr(p, 'hi', None), (int, float)) else ''
        return f"{n}={d}{r}"
    return '，'.join(one(n, p) for n, p in it)


def knowledge():
    """[(领域, 条目)]"""
    return [(f.stem, e) for f in sorted((Path(__file__).parent.parent / 'knowledge').glob('*.json')) for e in json.loads(f.read_text(encoding='utf-8'))]


def _domains():
    out = {}
    for f, e in knowledge(): out.setdefault(f, []).append(e)
    return out


def _short(x):
    """鼓型、织体的一行短注：中文名 拍号 速度 律动"""
    return x.zh + ('' if x.meter.text == '4/4' else ' ' + x.meter.text) + (f" {x.bpm[0]}–{x.bpm[1]}" if x.bpm else '') + (' ≈' if x.approx else '') + (' ?' if x.status == '未核实' else '')


_FAMZH = dict(keys='键盘', harpsichord='羽管键琴', organ='管风琴类', bellows='簧风琴类', bowed='拉弦', winds='吹管', brass='铜管', plucked='拨弦', bass='低音拨弦', mallet='音板与音棒', timpani='定音鼓',
              drums='打击', synth='合成', voice='独唱', choir='合唱')


def _instr(x):
    from .instruments import pname
    from .pack import dressed
    x = dressed(x)
    return f"{x.zh} {' '.join(x.aliases)}　实音 {pname(x.lo)}–{pname(x.hi)}，最佳 {pname(x.best_lo)}–{pname(x.best_hi)}" + ('' if x.real else '　' + x.standin if x.recorded else '　替身音色') + ('　真录音，另有专门录的 ' + ' '.join(x.arts) if x.recorded and x.arts else '') + (f"　{x.note}" if x.note else '') + (f"　{x.weak}" if x.weak else '')


def _claim(c):
    from .rules import REQ
    return c.doc + '；参数 ' + ('，'.join(n + ('（必填）' if p[0] is REQ else f"={p[0]}") + (f"〔{'|'.join(map(str, p[1]))}〕" if isinstance(p[1], (tuple, list)) else '') for n, p in c.params.items()) or '无')


def catalog():
    """全部可用名字：[(类, 名, 说明)]"""
    from . import perform, theory, rules
    from .fx import FX, MASTER
    from .synth import PRESETS
    from .instruments import INSTR
    from .idioms import IDIOM
    rules.load_all()
    src = [('知识', ((e['id'], f"{e['名']}　{e['说明']}　{e.get('何时', '')}") for _, e in knowledge())),
           ('鼓型 groove', ((k, f"{pt.blurb(g)}　{pt._FAM[g.family][3]}") for k, g in pt.GROOVES.items())),
           ('织体 comp', ((k, f"{pt.blurb(c)}　{c.styles} {'/'.join(c.roles)}") for k, c in pt.COMPS.items())),
           ('进行 prog', ((k, f"{v.roman}　{_doc(v)}") for k, v in theory.PROGRESSIONS.items())), ('音阶 key', ((k, _doc(v)) for k, v in theory.SCALES.items())),
           ('乐器 sf', ((k, _instr(x)) for k, x in INSTR.items())), ('合成 synth', ((k, f"{v.get('cat', '')} {v.get('doc', '')}") for k, v in PRESETS.items())),
           ('鼓件', ((k, f"{d.zh} {' '.join(d.aliases)}") for k, d in pt.DRUMS.items())), ('演奏法 {}', ((k, _doc(v)) for k, v in perform.ARTS.items())), ('律动 feel', ((k, _doc(v)) for k, v in perform.FEELS.items())),
           ('效果 E.', ((k, f"{v.doc}；{_args(v.params)}") for k, v in FX.items())), ('母带 chain', ((k, _doc(v) or str(v)) for k, v in MASTER.items())), ('语汇 idiom', ((k, v['zh']) for k, v in IDIOM.items())),
           ('主张 claim', ((k, _claim(c)) for k, c in rules.CLAIMS.items())), ('规则', ((k, f"{r.name}　{r.level}　{r.doc}　{r.fix}") for k, r in [*rules.RULES.items(), *rules.AUDIO_RULES.items()]))]
    return [(a, k, d) for a, it in src for k, d in it]


_CAT = []                                          # 目录只生成一次


def _token(key, x):
    """离主音 x 个半音（可为负、可带四分之一音）→ 在这个调里照抄就响成它的那个记号"""
    from .theory import _PREF
    m = 60 + key.tonic_pc + x; o = int((x + .01) // 12); have = [(d, a) for d in range(1, key.scale.ndeg + 1) for a in (0, -1, 1)]
    for d, a in sorted(have, key=lambda q: (abs(q[1]), q[0] != _PREF[round(x) % 12])):
        for k in (o - 1, o, o + 1):
            try: hit = abs(key.note(d, a, k)[0] - m) < .01
            except YueError: continue
            if hit: return ('', '#', 'b')[a] + str(d) + ("'" * k if k > 0 else ',' * -k)
    d, k = min(((d, k) for d in range(1, key.scale.ndeg + 1) if not key.outside(d) for k in (o - 1, o, o + 1)), key=lambda q: abs(key.pitch(q[0], 0, q[1]) - m))      # 级数写不出的（换用的中立音）：最近的一级加音分
    return f"{d}{{{(m - key.pitch(d, 0, k)) * 100:+.0f}c}}".replace('{', ("'" * k if k > 0 else ',' * -k) + '{', 1)


def moves(key):
    """有走法可言的调（raga、木卡姆、日本、中国、甘美兰）→ [(说法, [一条网格记号…], [各条离主音的半音数…])]"""
    g = key.grammar; out = []
    if g is None: return out
    for f, zh in (('up', '上行用到的音'), ('down', '下行用到的音'), ('vadi', '最重的音'), ('samvadi', '次重的音'), ('rests', '句尾能停的音'), ('finals', '收在'), ('phrases', '特征句')):
        v = getattr(g, f)
        if v is None or v == (): continue
        rows = [(v,)] if not isinstance(v, tuple) else list(v) if f == 'phrases' else [v]
        out.append((zh, [' '.join(_token(key, x) for x in r) for r in rows], rows))
    return out


def _whole(w):
    """乐器、有走法的调式的全文：列表里每条只印得下一截"""
    from .instruments import INSTR
    from .theory import Key
    out = [f"乐器 {k}：{_instr(x)}" for k, x in INSTR.items() if w in (k, x.zh, *[a.lower() for a in x.aliases])]
    try: key = Key.parse(f"C {w}"); g = key.grammar
    except YueError: g = None
    if g is not None:
        out.append(f"{g.name}（{g.trad}）的走法：记号照抄进网格就响成它，1 = 主音；{{+50c}} 是高四分之一音。小节里几格自己按拍号凑\n" + '\n'.join(f"{zh}：{'　/　'.join(t)}" for zh, t, _ in moves(key))
                   + ''.join(f"\n{a}：{b}" for a, b in (('走向', g.sayr), ('时间', g.time), ('说明', g.doc), ('依据', f"{g.status}：{g.src}" if g.status else '')) if b))
    return out


def find(word, limit=40):
    """在全部名字和说明里查；几个词用空格隔开表示都要有，如 "拉丁 4/4 bpm=180"；逗号隔开是一次查几样，如 "marwa, chikari, 坦布拉"。名字正好对上时给出全文"""
    if len(many := [w for w in re.split('[,，;；]', str(word)) if w.strip()]) > 1: return '\n\n'.join(f"## {w.strip()}\n{find(w, max(6, limit // len(many)))}" for w in many)
    ws = str(word).lower().split(); full = []; bp = [float(q[4:]) for q in ws if q[:4] == 'bpm=' and q[4:].replace('.', '', 1).isdigit()]; ws = [q for q in ws if q[:4] != 'bpm=']
    if not ws and not bp: raise YueError("要查什么？给一个词，如 bossa、\"拉丁 4/4 bpm=180\"")
    w = ' '.join(ws)
    if w in (dom := _domains()):
        by = {}
        for e in dom[w]: by.setdefault(e.get('类', '其他'), []).append(f"{e['id']} {e['名']}")
        return f"知识库 {w}，{len(dom[w])} 条（find 短名 看全文）\n" + '\n'.join(f"{k}：{'　'.join(v)}" for k, v in by.items())
    try: full.append(pt.show(w))
    except YueError: pass
    full += ['\n'.join(f"{k}：{v}" for k, v in e.items() if v) for v in dom.values() for e in v if w in (e['id'].lower(), e['名'].lower())]
    full += _whole(w)
    c = _CAT[0] if _CAT else _CAT.append(catalog()) or _CAT[0]; hit = [x for x in c if all(q in x[1].lower() or q in x[2].lower() for q in ws)]
    if bp: near = {**pt.GROOVES, **pt.COMPS}; hit = [x for x in hit if x[0][:2] in ('鼓型', '织体') and x[1] in near and near[x[1]].bpm and near[x[1]].bpm[0] <= bp[0] <= near[x[1]].bpm[1]]
    hit.sort(key=lambda x: (x[1].lower() != w, w not in x[1].lower(), w not in x[2].lower()[:12]))
    if not hit:
        m = difflib.get_close_matches(w, [x[1].lower() for x in c], 8, .5); hit = [x for x in c if x[1].lower() in m]
        if not hit: return '\n\n'.join(full) or f"没有与“{word}”相关的名字；换个更短的词，或看 docs/words.md"
        full.append(f"没有直接对上“{word}”的，最接近的是：")
    rows = [f"{a:<12}{b:<22} {d[:140]}" for a, b, d in hit[:limit]]
    return '\n\n'.join([*full, '\n'.join(rows)]) + (f"\n…还有 {len(hit) - limit} 条，词写得再具体些" if len(hit) > limit else '')


def words():
    """docs/words.md 的内容：写谱时能用的全部名字"""
    from . import perform, theory, rules
    from .fx import FX, MASTER
    from .synth import PRESETS
    from .instruments import INSTR, pname
    from .idioms import IDIOM
    from .pack import dressed
    from .drums import KITS, has
    rules.load_all(); o = ["# 词表（程序生成：python -m yue words，不要手改）", "", "名字写错会报错并给出最接近的。要看某一项的全文：`python -m yue find 名字`。"]
    def sec(t, lines, note=''): o.extend(["", f"## {t}", ""] + ([note, ""] if note else []) + list(lines))
    sec('语汇 `Song(idiom="…")`', ['　'.join(f"`{k}` {v['zh']}" for k, v in IDIOM.items())], '必填。它决定适用的规则、母带链、响度、阈值和人性化。')
    sec('演奏法与装饰 `{名字 参数}`、`art="名字 参数"`', (f"- `{a}`{'（' + _args(v.params) + '）' if v.params else ''} {_doc(v)}" for a, v in perform.ARTS.items()), '参数按次序写，省略用默认；也认中文别名，如 {轮指}。')
    sec('律动 `feel="…"`', (f"- `{a}` {_doc(v)}" for a, v in perform.FEELS.items()), '写在 `Song(feel=)`；只换几小节写 `s.feel(位置, …)`；某一轨要和大家不一样才写在轨上。都没写的小节，全体跟鼓型自带的，没有鼓型就跟织体的。')
    fam = {}
    for k, x in INSTR.items(): fam.setdefault(_FAMZH.get(x.family, x.family), []).append(f"`{k}` {x.zh} {pname(x.lo)}–{pname(x.hi)}{(' 录' if d.real else ' 替录') if (d := dressed(x)).recorded else '' if x.real else ' 替'}")
    sec('乐器 `sf("名字")`', (f"- {f}：" + '　'.join(v) for f, v in fam.items()), '中文名和别名也认。音域为实音；“录”= 真录音；“替”= 音源里没有这件，用近似音色顶替；没标的是旧音色库里的采样。最佳音区、空弦、注意事项用 find 查。')
    sec('合成音色 `synth("名字")`', (f"- `{a}` {v.get('doc', '')}" for a, v in PRESETS.items()))
    sec('鼓组 `kit("名字")`', [f"真录音：{' '.join(k for k in SF_KITS if k in KITS)}　采样：{' '.join(k for k in SF_KITS if k not in KITS)}　合成：{' '.join(SYNTH_KITS)}"], '`brush` 是鼓刷原样，`jazz` 小而响、镲有鼓槌的点，`std` 干而紧，`room` 大屋子，`power` 更低更重。另可 `kit("std", mix={"hat": -3}, snare="snare_909")`，`kit("std", font="gu")` 用旧音色库。')
    sec('鼓件', ['　'.join(f"`{a}` {d.zh}{' 录' if has('std', a) else ''}" for a, d in pt.DRUMS.items())], '标“录”的是真录音：架子鼓的件只在上面几套真录音的鼓组里，手持打击、锣、大鼓在哪套鼓组里都是真的。`{mute}` 捂着打，`{roll}` 在 tambourine、triangle、crash、suscymbal 上换成真的滚奏录音，`suscymbal` 写多长就滚多长、音尾到顶。')
    lines, seen = [], []
    for g in pt.GROOVES.values():
        if g.family not in seen: seen.append(g.family)
    for f in seen: lines.append(f"- {pt._FAM[f][3]}：" + '　'.join(f"`{k}` {_short(g)}" for k, g in pt.GROOVES.items() if g.family == f))
    sec('鼓型 `groove("名字")`', lines, '没写拍号的是 4/4；数字是速度区间（四分音符）；≈ = 近似或归纳的写法；? = 有公认写法但还没找到能逐点对照的出处，别当标准谱引用（`find 名字` 看出处）。拍号放错会报错，古巴的型必须写明 3-2 或 2-3。变化：`groove("名字", "fill")`、`"fill2"`、`"build"`、`"half"`，用 `find 名字` 看有哪些。')
    zh = dict(bass='低音', comp='和弦伴奏', arp='分解', pad='铺底')
    sec('伴奏织体 `comp("名字")`', (f"- {zh[r]}：" + '　'.join(f"`{k}` {_short(c)}" for k, c in pt.COMPS.items() if c.roles[0] == r) for r in ('bass', 'comp', 'arp', 'pad')), '自动跟和弦走。写谱用 `find 名字` 看它的网格；用 h 的不受排列影响，用 v、x 的跟本轨 voicing。')
    sec('调与音阶 `key="D 名字"`', [' '.join(f"`{k}`" for k in theory.SCALES)], '中文名（宫商角徵羽、都节、拉斯特…）也认；另可写 `19edo` 这类等分律。')
    sec('和弦进行 `prog("名字")`', (f"- `{k}` {v.roman}　{_doc(v)}" for k, v in theory.PROGRESSIONS.items()))
    sec('效果 `E.名字(参数=…)`', (f"- `{a}` {v.doc}：{' '.join(v.params)}" for a, v in FX.items()), '参数的默认值与范围用 `find 名字` 查。')
    sec('母带 `s.master(chain="…")`', [' '.join(f"`{k}`" for k in MASTER)], '默认由语汇决定。')
    sec('主张 `s.claim("种类", 位置, …)`', (f"- `{k}` {_claim(c)}" for k, c in rules.CLAIMS.items()), '声称是什么，就核对是什么。')
    if know := _domains(): sec('知识库', (f"- `{f}` {len(v)} 条：{'、'.join(e['名'] for e in v[:6])}…" for f, v in know.items()), '`python -m yue find 领域名` 列出该领域全部条目，`find 短名或词` 看全文与可直接用的写法。')
    return '\n'.join(o) + '\n'
