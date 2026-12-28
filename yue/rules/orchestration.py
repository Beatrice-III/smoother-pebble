"""配器：音域、可演奏性、呼吸运弓、演奏法与乐器相符、低音区音程限、加倍与平衡、人声与合唱。

凡“一个人做不做得到”的判断交给 yue/playable.py 求解；这里只管问哪件乐器、什么时候问、怎么说清楚。
语汇 electronic hiphop 不查可演奏性：那里乐器音色本来就是采样素材。音域照查：录音拉到乐器没有的音上，就不是那件乐器的声音了。
"""
import bisect, re
from collections import namedtuple
from . import core
from .core import rule, claim, REQ, Hit, NAMES, IDIOMS, quarter_name
from .melody import hooks, match, told
from .. import playable as pl
from ..instruments import instr as _instr, pedalboard
from ..modes import PENTA, gong_of

LIVE = ' '.join(i for i in IDIOMS if i not in ('electronic', 'hiphop', 'ambient'))       # 要真人能奏的语汇
REAL = LIVE + ' ambient'
ORCH = 'classical counterpoint romantic film'
Q = namedtuple('Q', 'beat t dur notes')              # 同一时刻起音的一组：拍、秒、秒长、音（由低到高）


def nn(m): return quarter_name(m) or f"{NAMES[round(m) % 12]}{round(m) // 12 - 1}"
def many(ns): return ' '.join(nn(getattr(n, 'midi', n)) for n in ns)


# ───────────── 一个人（或一个声部）奏的全部音 ─────────────
class Part:
    """同一轨的线合并回一份谱。ins 是 instruments.Instr；合成音色与没有登记的音源为 None"""
    def __init__(s, w, lines):
        l = lines[0]; s.w, s.lines, s.name, s.role, s.idiom = w, lines, l.of or l.name, l.role, l.idiom
        i = l.inst; s.ins = i if hasattr(i, 'best_lo') else getattr(i, 'instr', None)
        s.tr = w.song.tracks.get(l.of) if w.song is not None and l.of else None
        s.key = s.ins.name if s.ins else ''; s.fam = s.ins.family if s.ins else ''
        p = getattr(s.tr, 'players', 1); s.n = int(p[0] if isinstance(p, (tuple, list)) else p)
        s.section = s.n > 1 or bool(s.ins and s.ins.section); s.tracks = [s.name]
        s.notes = sorted((n for x in lines for n in x.notes), key=lambda n: (n.beat, n.midi))
        s.b = [n.beat for n in s.notes]; g = {}
        for n in s.notes: g.setdefault(round(n.beat, 4), []).append(n)
        s.groups = [Q(b, sec(w, b), sec(w, max(n.end for n in ns)) - sec(w, b), ns) for b, ns in g.items()]

    def has(s, *ks): return any(k in s.key for k in ks)
    def title(s):
        if len(s.tracks) > 1: return f"{s.name}（一个人奏 {'、'.join(s.tracks)}）"
        return s.name if not s.ins or s.ins.zh in s.name else f"{s.name}（{s.ins.zh or s.key}）"
    def dur(s, n): return sec(s.w, n.end) - sec(s.w, n.beat)

    def runs(s, link, least=2):
        """把相邻两组满足 link(a, b) 的连成串，返回长度 ≥ least 的串"""
        out, cur = [], s.groups[:1]
        for a, b in zip(s.groups, s.groups[1:]):
            if link(a, b): cur.append(b)
            else:
                if len(cur) >= least: out.append(cur)
                cur = [b]
        return out + ([cur] if len(cur) >= least else [])


def sec(w, beat): return w.song.tm(beat) if w.song is not None else beat * 60 / w.tempo


def parts(w, *fams, keys=()):
    """当前规则语汇内、有登记乐器的各份谱；可限族（见 instruments.FAMILY）或名字片段"""
    c = w.__dict__.get('_orch_parts')
    if c is None:
        g = {}
        for l in w.lines:
            if not l.drums and l.notes: g.setdefault(l.of or id(l), []).append(l)
        c = w._orch_parts = [Part(w, ls) for ls in g.values()]
    return [p for p in c if p.ins and (w.scope is None or p.idiom in w.scope) and (not fams and not keys or p.fam in fams or any(k in p.key for k in keys))]


def persons(w, *fams, keys=()):
    """同 parts，但一个人用同一件乐器奏的几轨并成一份：track(player="…") 声明的，或 Song.people() 认出来的独奏键盘、chikari。
    管风琴的脚键盘另算（那是脚的事）"""
    who = w.__dict__.get('_orch_who')
    if who is None: who = w._orch_who = {t.name: k for k, ts in (w.song.people() if w.song is not None and hasattr(w.song, 'people') else {}).items() for t in ts}
    out, g = [], {}
    for p in parts(w, *fams, keys=keys):
        k = who.get(p.name)
        if k is None or _pedalboard(p): out.append(p); continue
        g.setdefault((k, p.key), []).append(p)
    c = w.__dict__.setdefault('_orch_merged', {})
    for (k, key), ps in g.items():
        if len(ps) == 1: out.append(ps[0]); continue
        i = (k, key, tuple(p.name for p in ps))
        if i not in c: m = c[i] = Part(w, [l for p in ps for l in p.lines]); m.name = k; m.tracks = [p.name for p in ps]
        out.append(c[i])
    return out


def marks(n):
    """音上的演奏法 {规范名: 参数 dict}"""
    from .. import perform as pf
    out = {}
    for m, a in n.marks:
        try: k, v = pf.bind(m, a)
        except Exception: k, v = m, {}
        out[k] = v
    return out


def bars(w, hits):
    """同一轨同一小节只报一次"""
    seen = set()
    for h in hits:
        k = (w.bar_of(h.beat) if h.beat is not None else None, h.lines)
        if k not in seen: seen.add(k); yield h


BROKEN = {'arp', 'strum', 'rake', 'hua'}
REPEAT = {'roll', 'tremolo', 'finger_tremolo', 'bisbigliando', 'lunzhi', 'yaozhi', 'buzz', 'ratchet', 'stutter', 'hua', 'trill'}
def harp(p): return p.key == 'harp'
def zither(p): return p.has('guzheng', 'koto') and not p.has('taisho')
def yangqin(p): return p.has('dulcimer', 'yangqin')
def huqin(p): return p.fam == 'bowed' and len(p.ins.strings) == 2
def fretted(p): return p.fam in ('plucked', 'bass') and 3 <= len(p.ins.strings) <= 6
def bowed(p): return p.fam == 'bowed' and not p.section and len(p.ins.strings) >= 3
def blown(p): return p.fam in ('winds', 'brass') and not p.section


# —— 例子用的乐器：不出声，只带登记信息 ——
def T(grid, name, **k):
    from ..render import Fn
    f = Fn(lambda hz, t, n, r: hz * 0); f.instr = _instr(name); f.family = f.instr.family
    return grid, dict(source=f, **k)


# ═════════════ 音域 ═════════════
def _reach(n):
    """这个音连同弯音、滑入的最低点与最高点"""
    lo = hi = n.midi
    if n.marks:
        for k, v in marks(n).items():
            d = ((v['pts'][1::2] or v['pts']) if v.get('pts') else [v.get('semi') or 0]) if k in ('bend', 'slide_in', 'scoop', 'meend', 'prebend', 'zhu', 'hammer', 'pull') else [0]
            if k == 'scoop': d = [-abs(d[0])]
            lo, hi = min(lo, *(n.midi + x for x in d)), max(hi, *(n.midi + x for x in d))
        if 'harmonic' in marks(n): hi = n.midi
    return lo, hi


@rule("instrument_low", "低于乐器最低音", "*", "必须", "实音（含滑入、弯音的最低点）低于这件乐器最低的空弦或全孔闭合音，真实的乐器发不出来",
      fix="升八度，或把越界的几个音交给更低的同族乐器；改了定弦、加了低音键就写 allow", source="orchestralibrary.com 音域表；香港中乐团音域表",
      exceptions="改定弦（drop D、五弦贝斯、C 延长低提、B 尾长笛）用 allow 说明；长号踏板音 Bb1–E1 与 F 键的低音；把录音当素材移调的，轨道写 family=\"synth\"",
      bad=[dict(a=T("G3 A3 B3 C4", "erhu")), dict(a=T("F3 G3 A3 B3", "violin")), dict(idiom="hiphop", key="F", a=T("F1 - C1 -", "fingered_bass", role="bass"))], good=[dict(a=T("D4 E4 F#4 A4", "erhu")), dict(a=T("A2 D3 E3 A3", "pipa")), dict(a=T("E3 F3 Bb3 D4", "trumpet"))])
def _(w): return bars(w, (h for h in _range(w, True) if '低于' in h.msg))


def _range(w, must):
    """must：真的发不出来；否则只列“要看是哪一种型号、哪一位奏者”的边缘"""
    for p in parts(w):
        if p.fam in ('synth', 'choir', 'drums') or p.lines[0].family == 'synth': continue
        i, slack = p.ins, 5 if p.ins.approx else 0                              # 型号、管长、定弦会变的乐器，差五个半音以内不算死错
        lo = 34 if p.key == 'trombone' else i.lo                                # 长号有踏板音和 F 键
        for n in p.notes:
            a, b = _reach(n) if n.marks else (n.midi, n.midi)
            if a >= lo - .5 and b <= i.hi + .5: continue
            m = marks(n) if n.marks else {}; hi = i.hi + (12 if 'harmonic' in m or 'falsetto' in m else 0)
            under, over = lo - a, b - hi; tip = "" if not zither(p) or p.tr is None or not any(str(x['tag'] or '').startswith('guzheng') for x in p.tr.plays if x['used']) else "。古筝的现成织体从 at 往上铺三个八度：轨道写 at=\"D2\"，不要另设 voicing，和弦至少三个音，就不会越界"
            if p.fam in ('winds', 'brass', 'voice'): under -= min(i.bend, n.midi - a)         # 压唇能把最低音再压低一点
            if under > .5:
                if must == (under > slack + .5 and p.fam != 'voice'): yield Hit(n.beat, (p.name,), f"{p.title()} 的 {nn(a)} 低于它最低的音 {nn(lo)}，差 {under:.0f} 个半音" + ("（看是哪一种型号、定弦）" if slack else "") + tip)
            elif over > .5:
                if must == (over > slack + 2.5 and p.fam != 'voice'): yield Hit(n.beat, (p.name,), f"{p.title()} 的 {nn(b)} 高过它的上限 {nn(hi)}，差 {over:.0f} 个半音" + ("（少数高手能到，不能指望）" if not must else "") + tip)


@rule("instrument_high", "高过这件乐器能到的音", "*", "必须", "实音比职业演奏者的上限还高两个半音以上",
      fix="降八度，或换更高的同族乐器（长笛→短笛，中提琴→小提琴，圆号→小号）", source="orchestralibrary.com 音域表", exceptions="弦乐泛音按上限再加八度算；独奏协奏曲级写法用 allow 说明",
      bad=dict(a=T("G5 A5 B5 A5", "french_horn")), good=[dict(a=T("G4 A4 C5 F5", "french_horn")), dict(a=T("G5 A5 C6 G5", "cello"))])
def _(w): return bars(w, (h for h in _range(w, True) if '高过' in h.msg))


@rule("instrument_edge", "贴着乐器的极限音", REAL, "应当", "实音超出职业上限一两个半音；人声超出声种音域；或管长、定弦因型号而异的乐器越出常见型号的音域", fix="降（升）八度、移调，或换乐器；确有把握就写 allow 说明是哪一种型号、哪一位奏者", source="orchestralibrary.com 音域表；香港中乐团音域表",
      bad=[dict(a=T("F5 G5 F5 E5", "french_horn")), dict(a=T("C4 E4 G4 E6", "mezzo_voice"))], good=[dict(a=T("E5 F5 E5 D5", "french_horn")), dict(a=T("C4 E4 G4 E5", "mezzo_voice"))])
def _(w): return bars(w, _range(w, False))


@rule("tessitura", "一直待在吃力的音区", LIVE, "应当", "一轨超过三分之一的时值高于最佳音区上沿 2 个半音以上，或三分之二低于下沿 2 个半音以上（≥12 个音）",
      fix="整句移八度，或换一件中音区正好在这里的乐器", source="Adler《The Study of Orchestration》", exceptions="终曲高潮的几小节；有意的极限音色（《春之祭》开头的大管）用 allow 说明；键盘、打击、弹拨不查",
      bad=dict(a=T("C5 D5 E5 D5 | C5 B4 C5 D5 | E5 D5 C5 B4 | C5 - - -", "bassoon")), good=dict(a=T("C3 D3 E3 D3 | C3 B2 C3 D3 | E3 D3 C3 B2 | C3 - - -", "bassoon")))
def _(w):
    for p in parts(w, 'bowed', 'winds', 'brass', 'voice'):
        if len(p.notes) < 12 or p.section: continue
        tot = sum(n.dur for n in p.notes); hi = sum(n.dur for n in p.notes if n.midi > p.ins.best_hi + 2); lo = sum(n.dur for n in p.notes if n.midi < p.ins.best_lo - 2)
        if hi > .34 * tot: yield Hit(next(n.beat for n in p.notes if n.midi > p.ins.best_hi + 2), (p.name,), f"{p.title()} 有 {hi / tot:.0%} 的时值在 {nn(p.ins.best_hi)} 以上，吹（拉）不久也不好听；它的好音区是 {nn(p.ins.best_lo)}–{nn(p.ins.best_hi)}")
        elif lo > .67 * tot: yield Hit(next(n.beat for n in p.notes if n.midi < p.ins.best_lo - 2), (p.name,), f"{p.title()} 有 {lo / tot:.0%} 的时值低于 {nn(p.ins.best_lo)}，这一段音量小、发音迟钝")


# ═════════════ 音区与力度 ═════════════
@rule("register_buried", "弱音区压不过伴奏", LIVE, "应当", "这件乐器在这个音区再用力也只有中等响（长笛 G4 以下、短笛 G5 以下、箫、埙、古琴全音域），旋律却要在铜管、唢呐或三份以上的伴奏里响出来",
      fix="升八度，或把伴奏减成弱奏的弦乐、拨弦，或改给单簧管、中提琴一类中音区结实的乐器", source="Adler；USC 配器考试样题", exceptions="伴奏稀薄或很弱（《牧神午后》的开头）；独奏",
      bad=[dict(fl=T("C4 D4 E4 D4", "flute", vel=.8), tp=T("(E4 G4 C5) - - -", "trumpet", vel=.8, players=3, role="chords"), tb=T("C3 - G2 -", "trombone", vel=.8, role="counter")),
           dict(key="D gong", idiom="chinese", xiao=T("D4 E4 F#4 A4", "xiao"), sn=T("A4 - - -", "suona", role="counter"))],
      good=[dict(fl=T("C5 D5 E5 D5", "flute", vel=.8), tb=T("C3 - G2 -", "trombone", vel=.8, role="counter")), dict(fl=T("C4 D4 E4 D4", "flute", vel=.65), vc=T("C3 - G2 -", "cello", vel=.35, role="bass")),
            dict(key="D gong", idiom="chinese", xiao=T("D4 E4 F#4 A4", "xiao"), qin=T("D2 - - -", "guqin", role="chords"))])
def _(w):
    for p in parts(w):
        if not p.ins.max_vel or p.lines[0].role not in ('lead', 'voice', 'counter'): continue
        bad = []
        for n in p.notes:
            top = p.ins.loud_limit(n.midi)
            if top > .7: continue
            o = [(q, m) for q in parts(w) if q is not p for l in q.lines if (m := l.at(n.beat)) and m.vel >= min(top, n.vel) - .1]
            if any(q.fam == 'brass' or q.has('suona') for q, _ in o) or len({id(q) for q, _ in o}) >= 3: bad.append((n, o))
        if bad and sum(n.dur for n, _ in bad) >= 2: n, o = bad[0]; yield Hit(n.beat, (p.name,), f"{p.title()} 在 {nn(n.midi)} 这一带再用力也只有中等响，会被 {'、'.join(dict.fromkeys(q.name for q, _ in o))} 盖住（共 {len(bad)} 个音）")


@rule("register_too_soft", "这个音区弱不下来", "classical counterpoint romantic film jazz chinese", "应当", "双簧管 C#4 以下、大管 E2 以下、铜管最高的几个音、唢呐，天生压不到弱奏；谱上却要很弱（pp 一带）",
      fix="换单簧管、长笛低音区或弱奏弦乐，或移开音区；铜管可加弱音器", source="Adler；USC 配器考试样题", exceptions="带弱音器；从下方级进到达的铜管高音；有意要粗重或逼仄的音色用 allow",
      bad=[dict(a=T("B3 C4 B3 -", "oboe", vel=.25)), dict(a=T("B5 - - - | B5 - - -", "trumpet", vel=.25))], good=[dict(a=T("B3 C4 D4 -", "clarinet", vel=.25)), dict(a=T("B4 - - - | B4 - - -", "trumpet", vel=.25)), dict(a=T("G5{v .38} A5{v .38} Bb5{v .38} -", "trumpet"))])
def _(w):
    def go():
        for p in parts(w):
            if not p.ins.min_vel: continue
            for n in p.notes:
                if n.vel > .42 or n.vel >= p.ins.soft_limit(n.midi) - .15 or 'mute' in marks(n): continue
                q = n.prev
                if p.fam == 'brass' and q and n.beat - q.end < .25 and 0 < n.midi - q.midi <= 2: continue
                yield Hit(n.beat, (p.name,), f"{p.title()} 的 {nn(n.midi)} 要很弱，这个音区压不下去，会突出来" + ("、起音容易破" if p.fam == 'brass' else ""))
    return bars(w, go())


# ═════════════ 呼吸与运弓 ═════════════
@rule("breath_length", "一口气撑不到换气处", LIVE, "必须", "一个人吹（唱）的一条连线（或一个长音）从头到尾超过这件乐器一口气的上限（强奏更短、弱奏更长，已留一半余量）",
      fix="在句尾断开连线或写休止，或拆给两件乐器接力", source="Adler", exceptions="循环换气（迪吉里杜管、唢呐炫技）用 allow；players≥2 可错开换气；笙、口琴、手风琴、风笛、管风琴不靠呼吸，不查",
      bad=dict(tempo=60, a=T("1~ 2~ 3~ 4~ | 5~ 4~ 3~ 2~ | 1~ 2~ 3~ 4~ | 5~ 4~ 3~ 2", "flute", at="C5", vel=.75)), good=[dict(tempo=60, a=T("1~ 2~ 3~ 4~ | 5~ 4~ 3 . | 1~ 2~ 3~ 4~ | 5~ 4~ 3 .", "flute", at="C5")), dict(tempo=60, a=T("1~ 2~ 3~ 4~ | 5~ 4~ 3~ 2~ | 1~ 2~ 3~ 4~ | 5~ 4~ 3~ 2", "flute", at="C5", players=2))])
def _(w):
    for p in parts(w, 'winds', 'brass', 'voice'):
        if p.section or not p.ins.breath: continue
        a, vs = p.groups[0], []
        for g, h in zip(p.groups, p.groups[1:] + [None]):
            e = g.t + g.dur; vs.append((g.notes[0].vel, g.notes[0].midi))
            n = g.notes[0]; cut = h is None or h.t - e >= .12 or not n.slur and g.dur >= .3          # 不连的音只要不太短，就能剪掉一点偷口气（巴赫无伴奏长笛整页没有休止）
            if not cut: continue
            lim = p.ins.limit(sum(v for v, _ in vs) / len(vs), sum(m for _, m in vs) / len(vs)) * 1.5
            if e - a.t > lim: yield Hit(a.beat, (p.name,), f"{p.title()} 从 {nn(a.notes[0].midi)} 起一气连了 {e - a.t:.0f} 秒没有换气处，这个力度一口气最多约 {lim:.0f} 秒")
            a, vs = h, []


@rule("breath_gap", "换气处没留时间", LIVE, "应当", "单人管乐连吹 4 秒以上后的分句处（|| 或 {breath}），句末音不到 0.3 秒、后面又紧接着下一句：来不及吸气", fix="句末写成长一点的音，或加一个八分休止", source="Adler", exceptions="players≥2；手风琴、笙、口琴类",
      bad=dict(tempo=130, a=T("1 2 3 4 | 5 6 5 4 | 3 2 3 [1 2] || 1 2 3 4 | 5 6 5 4 | 3 2 1 -", "oboe", at="C5")), good=dict(tempo=130, a=T("1 2 3 4 | 5 6 5 4 | 3 2 1 . || 1 2 3 4 | 5 6 5 4 | 3 2 1 -", "oboe", at="C5")))
def _(w):
    for p in parts(w, 'winds', 'brass'):
        if not blown(p): continue
        a = p.groups[0]
        for g, h in zip(p.groups, p.groups[1:]):
            n, m = g.notes[0], h.notes[0]; gap = h.t - g.t - g.dur
            if n.phrase and m.phrase and n.phrase[0] != m.phrase[0] and gap < .12 and g.dur < .3 and g.t - a.t > 4: yield Hit(g.beat, (p.name,), f"{p.title()} 吹了 {g.t - a.t:.0f} 秒后分句，但 {nn(n.midi)} 只有 {g.dur:.2f} 秒又紧接下一句，没有吸气的空当")
            if gap >= .12 or n.phrase and m.phrase and n.phrase[0] != m.phrase[0]: a = h


@rule("breath_in_pickup", "换气切断了弱起", "classical counterpoint romantic modal film jazz pop", "应当", "管乐、人声的分句（|| 或 {breath}）落在弱起与它要去的强拍长音之间，中间又没有休止：吸一口气，弱起就和落点断开了",
      fix="把 || 移到弱起之前；弱起不从小节线开始时，在它前面那个音上写 {breath}，如 5 - 5{breath} [1 2] | 3；或弱起用 pickup= 写，它自然算下一句", source="乐句与弱起的常识；Adler", exceptions="阴性句尾（同一和弦里从强拍级进下来的短音）；|| 后面有休止；这个“弱起加长音”的节奏在别处没有出现过",
      bad=dict(a=T("C5 - - [G4 G4] || C5 - - [A4 A4] | D5 - - [G4 G4] | E5 - - -", "oboe")), good=dict(a=T("C5 - - [G4 G4] | C5 - - [A4 A4] | D5 - . . || E5 - - -", "oboe")))
def _(w):
    for p in parts(w, 'winds', 'brass', 'voice'):
        if p.role not in ('lead', 'voice') or any(len(g.notes) > 1 for g in p.groups): continue
        ns = [g.notes[0] for g in p.groups]; tight = lambda a, b: b.beat - a.end < .02; cut, whole = [], {}
        for i in range(1, len(ns)):
            b = ns[i]
            if b.dur < 1 or not tight(ns[i - 1], b): continue
            j = i - 1
            while j > 0 and tight(ns[j - 1], ns[j]) and b.beat - ns[j - 1].beat <= 1 + 1e-6: j -= 1
            k = b.beat - ns[j].beat; q = ns[j - 1] if j else None
            if not 0 < k <= 1 + 1e-6 or q is not None and max(q.dur, ns[j].beat - q.end) < 2 * k - 1e-6: continue
            sig = tuple(round(n.dur, 2) for n in ns[j:i]); whole[sig] = whole.get(sig, 0) + 1      # 同一个节奏落在别的拍上也算见过
            if w.strength(b.beat) <= 1 and b.phrase and ns[i - 1].phrase and b.phrase[0] != ns[i - 1].phrase[0] and q is not None and not (w.chord_at(q.beat) is not None and w.chord_at(q.beat) is w.chord_at(ns[j].beat) and tight(q, ns[j]) and 0 < abs(q.midi - ns[j].midi) <= 2): cut.append((ns[j], b, sig))
        for a, b, sig in cut:
            if whole[sig] >= 3: yield Hit(b.beat, (p.name,), f"{p.title()} 的弱起从 {nn(a.midi)} 起，要落到 {nn(b.midi)}，|| 却写在两者中间；同样的节奏全曲有 {whole[sig]} 次")


@rule("no_articulation", "旋律没有写连断", "classical romantic film", "建议", "管乐、弓弦的主奏轨（12 个音以上）里至少有三处连着三个以上不同的音，而整轨没有一处连线、断奏或奏法：照谱奏就是个个吐音、个个换弓",
      fix="按乐句写 ~ 或 [ … ]~，该断的写 {stacc}{ten}；整轨分奏就写 art=\"detache\"", source="Adler；记谱惯例", exceptions="同音反复为主的线；铜管号角；对位、巴洛克",
      bad=dict(a=T("C5 D5 E5 F5 | G5 F5 E5 D5 | C5 D5 E5 C5 | D5 - - -", "oboe")), good=dict(a=T("C5~ D5~ E5~ F5 | G5~ F5~ E5~ D5 | C5 D5 E5 C5 | D5 - - -", "oboe")))
def _(w):
    if w.song is None: return                                  # 外来乐谱读进来时没带连线，查不了
    for p in parts(w, 'winds', 'bowed'):
        if p.role != 'lead' or len(p.notes) < 12 or getattr(p.tr, 'art', None) or any(n.slur or n.glide or n.marks for n in p.notes): continue
        if len(p.runs(lambda a, b: b.beat - a.notes[-1].end < .02 and a.notes[-1].midi != b.notes[-1].midi, 3)) >= 3 or len(p.runs(lambda a, b: b.beat - a.notes[-1].end < .02 and a.notes[-1].midi != b.notes[-1].midi, 12)): yield Hit(p.notes[0].beat, (p.name,), f"{p.title()} 有 {len(p.notes)} 个音，没有一条连线，也没有任何奏法")


@rule("wind_no_rest", "管乐从头吹到尾不歇", "classical counterpoint romantic film jazz chinese", "应当", "单人管乐任意 90 秒里发声超过 92%，或小号圆号 45 秒里七成以上时间在高音区：嘴唇撑不住",
      fix="每 16–24 小节留 2–4 小节休止，让别的声部接过去", source="Adler", exceptions="无伴奏独奏曲；players≥2 可轮换",
      bad=dict(tempo=60, a=T("C5 D5 E5 D5 | " * 23 + "C5 - - -", "trumpet")), good=dict(tempo=60, a=T(("C5 D5 E5 D5 | C5 - - . | . . . . | . . . . | " * 6).rstrip(' |'), "trumpet")))
def _(w):
    for p in parts(w, 'winds', 'brass'):
        if not blown(p): continue
        for win, frac, test in ((90, .92, lambda n: True), (45, .7, lambda n: p.fam == 'brass' and n.midi > (p.ins.best_lo + 3 * p.ins.best_hi) / 4)):
            sp = [(g.t, g.t + g.dur) for g in p.groups if test(g.notes[-1])]; j = 0; tot = 0.0
            for i, (a, b) in enumerate(sp):
                tot += b - a
                while sp[j][0] < b - win: tot -= sp[j][1] - sp[j][0]; j += 1
                if tot > frac * win:
                    g = next(g for g in p.groups if g.t >= sp[j][0] - 1e-6)
                    yield Hit(g.beat, (p.name,), f"{p.title()} 在 {win} 秒里有 {min(tot / win, 1):.0%} 的时间在吹" + ("高音" if win == 45 else "") + "，中间没有让嘴唇休息的地方"); break
            else: continue
            break


@rule("bow_too_long", "一弓拉不完这条连线", LIVE, "应当", "单人弓弦乐的一条连线长过一弓：很弱约 12 秒、中等 7 秒、很强 4 秒；低音提琴打七五折、胡琴打八折", fix="在弱拍或重复音处断开连线", source="Adler", exceptions="两人以上的声部可错开换弓；单个长音可以悄悄换弓，不算",
      bad=dict(tempo=60, a=T("1~ 2~ 3~ 4~ | 5~ 4~ 3~ 2~ | 1 - - -", "contrabass", at="C2", vel=.87)), good=dict(tempo=60, a=T("1~ 2 3~ 4 | 5~ 4 3~ 2 | 1 - . .", "contrabass", at="C2", vel=.87)))
def _(w):
    for p in parts(w, 'bowed'):
        if p.section: continue
        for r in p.runs(lambda a, b: a.notes[-1].slur):
            v = sum(g.notes[-1].vel for g in r) / len(r); lim = p.ins.limit(v); d = r[-1].t + r[-1].dur - r[0].t
            if lim and d > lim * 1.15: yield Hit(r[0].beat, (p.name,), f"{p.title()} 从 {nn(r[0].notes[-1].midi)} 起一条连线 {d:.1f} 秒，这个力度一弓约 {lim:.0f} 秒")


# ═════════════ 弓弦乐的双音与和弦 ═════════════
def _held(p, g, slack=.1):
    """这一刻真正同时在响的音：新起的，加上之前还按着的"""
    i = bisect.bisect_left(p.b, g.beat - 1e-6); old = [n for n in p.notes[max(0, i - 8):i] if n.end > g.beat + slack]
    return old + g.notes


@rule("bowed_chord_size", "弓弦乐同时的音多过弦数", LIVE, "必须", "一把提琴只有四根弦，单人同时起音超过四个（二胡超过两个）", fix="留两到四个音，其余分给别的弦乐；真要分奏就写 players=人数", source="乐器构造", exceptions="分奏（players≥2）",
      bad=dict(a=T("(G3 D4 A4 E5 B5) - - -", "violin")), good=dict(a=T("(G3 D4 B4 G5){arp} - - -", "violin")))
def _(w):
    return bars(w, (Hit(g.beat, (p.name,), f"{p.title()} 只有 {len(p.ins.strings)} 根弦，这里同时要 {len({round(n.midi, 1) for n in g.notes})} 个音：{many(g.notes)}")
                    for p in persons(w, 'bowed') if not p.section and p.ins.strings for g in p.groups if len({round(n.midi, 1) for n in g.notes}) > len(p.ins.strings)))


@rule("string_stop", "双音、和弦按不出来", LIVE, "必须", "单人弓弦乐的同时音：每个音要各占一根弦、所占的弦要相邻、手指张得到（按弦长换算成毫米求解）；没有解就奏不出来",
      fix="换成含空弦的音程，或用三度、六度、八度；做不到就分奏", source="Adler；按定弦与弦长求解", exceptions="分奏（players≥2）；泛音；先后滚奏且只延长上两音",
      bad=[dict(key="G", a=T("(G3 A3) - (G3 B3) -", "violin")), dict(a=T("(C2 E2) - - -", "cello"))], good=[dict(key="G", a=T("(G3 E4) - (B3 G4) - | (G3 D4 B4 G5){arp} - (D4 F#4) -", "violin")), dict(a=T("(C2 G2 E3 C4){arp} - (A2 F3) -", "cello"))])
def _(w):
    def go():
        for p in persons(w):
            if not bowed(p): continue
            st = tuple(p.ins.strings); L, _, far = pl.scale_of(p.key, st)
            for g in p.groups:
                ps = tuple(sorted({round(n.midi) for n in _held(p, g)}))
                if not 2 <= len(ps) <= len(st) or ps[0] < st[0] or any(n.marks and 'harmonic' in marks(n) for n in g.notes): continue
                if pl.stops(ps, st, L, far, True): continue
                d = pl.stretch(ps, st, L, True)
                yield Hit(g.beat, (p.name,), f"{p.title()} 按不出 {many(ps)}：" + (f"手指要张开 {d / 10:.0f} 厘米，最多约 {far / 10:.0f} 厘米" if d else "这几个音找不到相邻的弦来各放一个（低的音都挤在同一根弦上）"))
    return bars(w, go())


@rule("string_stop_hard", "双音张得太开", "classical counterpoint romantic film modal jazz", "应当", "单人弓弦乐的双音做得到，但手指张开超过舒适跨度（低把位的九度、十度、按弦同度）：独奏家才有把握", fix="换成六度、八度，或含一根空弦的音程", source="Adler；按弦长求解",
      bad=dict(a=T("(A3 C5) - - -", "violin")), good=dict(a=T("(A3 F#4) - (A3 A4) -", "violin")))
def _(w):
    def go():
        for p in persons(w):
            if not bowed(p): continue
            st = tuple(p.ins.strings); L, near, far = pl.scale_of(p.key, st)
            for g in p.groups:
                ps = tuple(sorted({round(n.midi) for n in g.notes}))
                if len(ps) < 2 or len(ps) > len(st) or ps[0] < st[0] or any(n.marks and {'harmonic', 'arp'} & set(marks(n)) for n in g.notes): continue
                r = pl.stops(ps, st, L, far, True)
                if r and r[0] > near: yield Hit(g.beat, (p.name,), f"{p.title()} 的 {many(ps)} 手指要张开 {r[0] / 10:.0f} 厘米，一般人舒服的是 {near / 10:.0f} 厘米以内")
    return bars(w, go())


@rule("string_chord_sustain", "三四个音的和弦整块延长", "classical counterpoint romantic film modal", "应当", "单人弓弦乐三个以上的音同时起、同时延续超过 2 秒而没写滚奏：弓一次只能压住相邻两根弦，长的和弦只能先带过下面的音、再留住上面两个",
      fix="加 {arp}，并把下面的音写短：只让上两音延长", source="Adler", exceptions="短促的强奏和弦；分奏",
      bad=dict(tempo=60, a=T("(G3 D4 B4 G5) - - -", "violin")), good=dict(tempo=60, a=T("(G3 D4 B4 G5) . . (D4 B4) | (B4 G5) - - -", "violin")))
def _(w): return bars(w, (Hit(g.beat, (p.name,), f"{p.title()} 的 {many(g.notes)} 整块延长 {min(p.dur(n) for n in g.notes):.1f} 秒，弓压不住三根弦这么久") for p in persons(w) if bowed(p) for g in p.groups
                                       if len({round(n.midi) for n in g.notes}) >= 3 and min(p.dur(n) for n in g.notes) > 2 and not any(BROKEN & set(marks(n)) | {'pizz'} & set(marks(n)) for n in g.notes)))


@rule("bass_double_stop", "低音提琴写了难按的双音", ORCH, "应当", "低音提琴单人双音里没有空弦，也不是一指横按的纯四度：弦长、把位宽，又难又浑", fix="分给两部低音提琴，或让大提琴拿上面的音", source="Adler", exceptions="爵士独奏；泛音双音",
      bad=dict(key="F", b=T("(F1 C2) - (G1 D2) -", "contrabass")), good=dict(key="F", b=T("(A1 E2) - A1 -", "contrabass")))
def _(w): return bars(w, (Hit(g.beat, (p.name,), f"{p.title()} 的双音 {many(g.notes)} 里没有空弦 {many(p.ins.strings)}") for p in persons(w, keys=('contrabass', 'double_bass')) if not p.section for g in p.groups
                                   if len(g.notes) == 2 and round(g.notes[1].midi - g.notes[0].midi) != 5 and not any(round(n.midi) in p.ins.strings for n in g.notes) and not any('harmonic' in marks(n) for n in g.notes)))


@rule("huqin_double_stop", "胡琴写和弦", LIVE, "必须", "二胡、高胡、中胡、板胡两根弦几乎贴在一起，手指一按就同时按住两根：能同时出声的只有纯五度（含两根空弦）", fix="只留旋律音，另一个音给中胡或第二把二胡", source="en.wikipedia.org/wiki/Erhu；《民族管弦乐法》",
      bad=dict(key="D minor", a=T("(D4 F4) - (E4 G4) -", "erhu")), good=dict(key="D minor", a=T("D4 - (D4 A4) -", "erhu")))
def _(w): return bars(w, (Hit(g.beat, (p.name,), f"{p.title()} 同时要 {many(g.notes)}：两根弦按在同一处，只能差纯五度") for p in persons(w) if huqin(p) and not p.section for g in p.groups
                                   if len(g.notes) > 1 and (len(g.notes) > 2 or abs(g.notes[1].midi - g.notes[0].midi - 7) > .6)))


@rule("named_string", "指定的弦上没有这个音", LIVE, "必须", "写了 {string n}（指定在哪根弦上奏），而这件乐器没有那么多弦，或者音比那根弦的空弦还低，或者高出空弦两个八度以上",
      fix="换一根弦，或删掉这个记号让演奏者自己定", source="Adler：弦乐把位；各乐器定弦", exceptions="改了定弦的用 allow；1 是最高的那根弦",
      bad=[dict(a=T("C4{string 1} - D4 -", "violin")), dict(key="D gong", idiom="chinese", a=T("F#4{外弦} - - -", "erhu")), dict(a=T("A5{string 5} - - -", "violin"))], good=[dict(a=T("C4{string 4} - A4{string 4} -", "violin")), dict(key="D gong", idiom="chinese", a=T("A4{内弦} - A4{外弦} -", "erhu"))])
def _(w):
    for p in parts(w, 'bowed', 'plucked', 'bass'):
        st = sorted(p.ins.strings or (), reverse=True)
        if not st: continue
        for n in p.notes:
            k = next((m[1]['n'] if isinstance(m[1], dict) else (m[1] or [1])[0] for m in n.marks or () if m and m[0] == 'string'), None)
            if k is None: continue
            k = int(k)
            if k > len(st): yield Hit(n.beat, (p.name,), f"{p.title()} 只有 {len(st)} 根弦（{many(st)}），没有第 {k} 弦"); continue
            o = st[k - 1]
            if n.midi < o - .3: yield Hit(n.beat, (p.name,), f"{p.title()} 的 {nn(n.midi)} 比第 {k} 弦的空弦 {nn(o)} 还低" + (f"，在第 {k + 1} 弦上才有" if k < len(st) and n.midi >= st[k] - .3 else ''))
            elif n.midi > o + 24.3: yield Hit(n.beat, (p.name,), f"{p.title()} 的 {nn(n.midi)} 在第 {k} 弦上要按到空弦 {nn(o)} 以上 {n.midi - o:.0f} 个半音，够不着")


@rule("huqin_contact_point", "胡琴写了近指板、近琴码", "classical counterpoint romantic modal chinese jazz blues pop raga maqam gamelan african latin japanese", "应当", "二胡、高胡、中胡、板胡、京胡的弓夹在两弦之间、贴着琴筒走，没有指板，拉不出 sul tasto、sul ponticello 的位置变化",
      fix="要虚一点就写弱奏（dyn=\"pp\" 或逐音 {v .3}）；要亮、要噪写强奏", source="二胡构造；《民族管弦乐法》", exceptions="现代作品写明弓离开琴筒的用 allow；马头琴、艾捷克的弓不夹在弦间，不查",
      bad=dict(key="D gong", idiom="chinese", a=T("D4{sul_tasto} - A4 -", "erhu")), good=dict(key="D gong", idiom="chinese", a=T("D4 - A4 -", "erhu")))
def _(w):
    for p in parts(w, 'bowed'):
        if not huqin(p) or p.has('morin', 'matou', 'ghijak'): continue
        n = next((n for n in p.notes if n.marks and {'sul_tasto', 'sul_pont'} & set(marks(n))), None)
        if n: yield Hit(n.beat, (p.name,), f"{p.title()} 写了 {'、'.join({'sul_tasto', 'sul_pont'} & set(marks(n)))}，弓贴着琴筒走，换不了位置")


# ═════════════ 弹拨 ═════════════
@rule("fretted_chord", "品弦乐器按不出这个和弦", LIVE, "必须", "吉他、贝斯、琵琶、阮等的同时音：每音一根弦、手指不超过四根（同品可横按）、跨度张得到；按定弦求解，无解即报。琶音不受此限",
      fix="吉他和弦改用 voicing=\"drop2\" 或 \"spread\"，或删掉重复音、五音；两把琴叠录写 players=2", source="按标准定弦与 650 毫米弦长求解", exceptions="改定弦、变调夹用 allow；点弦；叠录",
      bad=dict(a=T("(E2 F2 G2 A2 B2 C3) - - -", "nylon_guitar", role="chords")), good=dict(key="E minor", a=T("(E2 B2 E3 G3 B3 E4) - - - | (F2 C3 F3 A3 C4 F4) - - - | (C3 E3 G3 C4 E4) - - - | (B2 F#3 B3 D#4 F#4) - - -", "nylon_guitar", role="chords")))
def _(w):
    def go():
        for p in persons(w):
            if not fretted(p) or p.n > 1: continue
            st = _tuned(w, p); L, _, far = pl.scale_of(p.key, st)
            for g in p.groups:
                ps = tuple(sorted({round(n.midi) for n in g.notes}))
                if p.key == 'sitar': ps = tuple(x for x in ps if x - st[0] not in (24, 36))      # 高音主音可以拨 chikari 空弦，不占左手
                if len(ps) < 2 or ps[0] < min(st) or any(n.marks and {'tap', 'harmonic', 'arp'} & set(marks(n)) for n in g.notes): continue
                if len(ps) > len(st): yield Hit(g.beat, (p.name,), f"{p.title()} 只有 {len(st)} 根弦，这里要 {len(ps)} 个音：{many(ps)}"); continue
                if pl.stops(ps, st, L, far): continue
                d = pl.stretch(ps, st, L, fingers=9)
                yield Hit(g.beat, (p.name,), f"{p.title()} 按不出 {many(ps)}：" + (f"左手要张开 {d / 10:.0f} 厘米，最多约 {far / 10:.0f} 厘米" if d and d > far else "四根手指不够用" if d else "有几个音只能在同一根弦上"))
    return bars(w, go())


@rule("bend_range", "推弦、按弦幅度过大", LIVE, "必须", "弯音幅度比这件乐器常用的极限还大一个半音以上（常用：电吉他 4、木吉他与贝斯 2、古典吉他 1、古筝按音 3、琵琶推拉 5、西塔尔 7，单簧管 2、铜管 1 个半音）", fix="减小幅度，或改成滑音 slide_in", source="吉他、琵琶、古筝教材", exceptions="摇把、滑棒用 allow 说明",
      bad=dict(key="E minor", a=T("E4{bend 7} - - -", "nylon_guitar")), good=dict(key="E minor", a=T("D4{bend 2} - - -", "clean_guitar")))
def _(w):
    for p in parts(w):
        lim = p.ins.bend + 1                                   # 表里是常用幅度，再让一个半音才算做不到
        if p.fam == 'synth' or not 0 < p.ins.bend < 12: continue
        for n in p.notes:
            for k, v in marks(n).items() if n.marks else ():
                d = _bend(v) if k == 'bend' else abs(v.get('semi') or 0) if k in ('prebend', 'release_bend') else 0
                if d > lim + .05: yield Hit(n.beat, (p.name,), f"{p.title()} 在 {nn(n.midi)} 上要弯 {d:g} 个半音，手上（嘴上）一般只到 {p.ins.bend:g}")


def _bend(v):
    p = v.get('pts') or [0]
    return max(abs(x) for x in (p[1::2] if len(p) > 1 else p))


@rule("zither_hands", "筝、扬琴同时的音过多", LIVE, "必须", "扬琴两支竹一次最多两个音（双音竹四个）；古筝、日本筝每手最多四指、跨度约十度，同时最多八个音", fix="改成 {arp}，或拆给琵琶、阮", source="《民族管弦乐法》", exceptions="琶音、刮奏；双音琴竹",
      bad=[dict(a=T("(G3 B3 D4 G4 B4) - - -", "yangqin", role="chords")), dict(a=T("(D2 A2 D3 E3 F#3 A3 B3 D4 A5) - - -", "guzheng", role="chords"))], good=[dict(a=T("[(G3 D4) (B3 G4)] - - -", "yangqin", role="chords")), dict(a=T("(D3 A3 D4 F#4) - - -", "guzheng", role="chords"))])
def _(w):
    for p in persons(w, 'plucked', 'mallet', 'keys'):
        z, y = zither(p), yangqin(p)
        if not (z or y) or p.n > 1: continue
        for g in p.groups:
            if len(g.notes) < 3 or any(BROKEN & set(marks(n)) for n in g.notes): continue
            if y and len(g.notes) > 4: yield Hit(g.beat, (p.name,), f"{p.title()} 只有两支竹，同时要 {len(g.notes)} 个音：{many(g.notes)}")
            elif z and not pl.hands([n.midi for n in g.notes], 17, 4): yield Hit(g.beat, (p.name,), f"{p.title()} 两只手各四指够不着这一组：{many(g.notes)}")


@rule("zither_offscale", "筝快弹弦上没有的音", "chinese film pop japanese", "应当", "古筝、日本筝按五声定弦，弦上没有的音要靠左手按弦才有：这类音连续三个以上又快于每秒四个，或两个同时出现，来不及按",
      fix="改用五声内的音；要用别的音阶就在段落间留十秒移码，并写 allow 说明定弦", source="香港中乐团《编制及音域》；en.wikipedia.org/wiki/Guzheng", exceptions="人工定弦、转调筝；换调前歇够十秒的，前后各按各的定弦",
      bad=[dict(key="D gong", a=T("[D4 F4 G#4 C5] [D#5 C5 G#4 F4] D4 .", "guzheng")), dict(key="D 清乐羽", a=T("(E4 B4) - - - | D4 F4 G4 A4", "guzheng"))],
      good=[dict(key="D gong", a=T("[D4 E4 F#4 A4] [B4 A4 F#4 E4] F#4 -", "guzheng")), dict(key="D 清乐羽", form="A:2 R:6 B:3", keys={"B": "E 清乐羽"}, **{"a@A": T("(F3 D4 F4){arp} - - - | D4 F4 G4 A4", "guzheng"), "a@B": T("(E4 B4) - - - | (E4 B4) - - - | (E4 G4) - - -", "guzheng")})])
def _(w):
    for p in parts(w):
        if not zither(p): continue
        cnt = [(-1e9, {})]                                 # 歇够十秒就来得及移码：每一截各算各的定弦
        for a, g in zip([None, *p.groups], p.groups):
            if a is None or g.t - a.t - a.dur >= 10: cnt.append((g.beat, {}))
            for n in g.notes: cnt[-1][1][round(n.midi) % 12] = cnt[-1][1].get(round(n.midi) % 12, 0) + n.dur
        def tuned(beat):                                   # 五声定弦：当时的调若是五声就用它，清乐、雅乐、燕乐按它的五正声，别的取这一截里最常用的五个音
            k = w.key_at(beat); s = k.scale.steps if hasattr(k.scale, 'steps') else (); r = gong_of(k)[0]
            if len(s) == 5: return {round(k.tonic_pc + x) % 12 for x in s}
            c = next(c for b, c in reversed(cnt) if b <= beat + 1e-6)
            if r is None: r = -max((sum(c.get((r + x) % 12, 0) for x in PENTA), -r) for r in range(12))[1]
            return {round(r + x) % 12 for x in PENTA}
        off = lambda g: any(round(n.midi) % 12 not in tuned(g.beat) for n in g.notes)
        for r in p.runs(lambda a, b: off(a) and off(b) and b.t - a.t < .25, 3): yield Hit(r[0].beat, (p.name,), f"{p.title()} 连续快弹 {many(g.notes[0] for g in r)}，都不在五声定弦里，左手来不及一个个按")
        for g in p.groups:
            o = [n for n in g.notes if round(n.midi) % 12 not in tuned(g.beat)]
            if len(o) > 1: yield Hit(g.beat, (p.name,), f"{p.title()} 同时要两个弦上没有的音 {many(o)}，左手按不过来")


# ═════════════ 键盘 ═════════════
def _keys(p): return p.fam in ('keys', 'harpsichord', 'organ') or p.key == 'celesta'
def _pedalboard(p): return pedalboard(p.name, p.fam, p.role)


@rule("keyboard_hands", "键盘两只手够不着", LIVE, "必须", "同时按下的一组音分给两只手：每手最多五个（拇指可压两个相邻白键）、跨度不超过大十度；怎么分都不行就奏不出来（管风琴另算一双脚）",
      fix="加 {arp}，或把低音写成先弹的装饰音再踩住踏板，或删掉重复的八度；其实是两架琴就给各轨写不同的 player", source="钢琴写作惯例；Adler", exceptions="琶音；四手联弹写 players=2；掌簇、臂簇用 allow；一架琴拆成几轨时按 player= 合起来算，独奏键盘自动合",
      bad=[dict(k=T("(C2 E3 G4 C6) - - -", "piano", role="chords")), dict(rh=T("(E4 A4 C6) - - -", "piano", role="chords", player="钢琴"), lh=T("(C2 E3) - - -", "piano", role="bass", player="钢琴"), vn=T("C5 - - -", "violin"))], good=dict(k=T("(C2 G2 E4 G4 C5) - - - | (C2 E3 G4 C5 E5){arp} - - -", "piano", role="chords")))
def _(w):
    def go():
        for p in persons(w):
            if not _keys(p) or _pedalboard(p): continue
            c = 2 * max(1, p.n)
            for g in p.groups:
                ps = sorted({round(n.midi) for n in (_held(p, g) if p.fam == 'organ' else g.notes)})      # 管风琴松键就没声，按着的都得算；钢琴按着的可能是踏板接住的
                if len(ps) < 3 and not (len(ps) == 2 and c < 2) or any(n.marks and BROKEN & set(marks(n)) for n in g.notes) or pl.hands(ps, 16, 5, c): continue
                if p.fam == 'organ' and not any(_pedalboard(q) and any(l.at(g.beat) for l in q.lines) for q in parts(w, 'organ')) and any(ps[i] <= 67 and pl.hands(ps[i:], 16, 5, c) for i in (1, 2) if i < len(ps)): continue
                yield Hit(g.beat, (p.name,), f"{p.title()} 的 {many(ps)} 两只手分不过来（每手最多五个音、跨度大十度）")
    return bars(w, go())


def _tenth(p, ns):
    """这几个音怎么分手都有一只手要张开十度（十度够得着，九度不够）"""
    ps = [n.midi for n in ns]; return len(set(ps)) > 2 and pl.hands(ps, 16) is not None and pl.hands(ps, 14) is None


def _tenth_beats(w, p, g):
    """从这一刻起，非得张开十度的局面要维持几拍"""
    ts = sorted({t for n in p.notes if n.end > g.beat and n.beat < g.beat + 8 for t in (n.beat, n.end) if t > g.beat + 1e-6}); b = g.beat
    for t in ts:
        if not _tenth(p, [n for n in p.notes if n.beat <= b + 1e-6 and n.end > b + .02]): break
        b = t
    return b - g.beat


@rule("keyboard_tenths", "键盘要靠十度才够得着", "classical counterpoint pop film modal", "建议", "这一组音只有让一只手张开小十度、大十度才按得到，很多人的手做不到。钢琴只看同时敲下的；管风琴、羽管键琴松键就没声，之前按着的也算，这里只提不到半拍的，按得更久见 keyboard_tenth_held",
      fix="加 {arp}，或把其中一音移八度", source="钢琴写作惯例",
      bad=[dict(k=T("(C3 E4 G4 B5) - - -", "piano", role="chords")), dict(k=T("(G2 Bb3 D5)@.25 (G3 Bb3 D5)@3.75", "church_organ", role="chords"))], good=dict(k=T("(C3 G3 E4 C5) - - -", "piano", role="chords")))
def _(w):
    def go():
        for p in persons(w):
            if not _keys(p) or p.n > 1 or _pedalboard(p): continue
            stop = p.fam != 'keys'
            for g in p.groups:
                ns = _held(p, g) if stop else g.notes
                if any(n.marks and BROKEN & set(marks(n)) for n in g.notes) or not _tenth(p, ns) or stop and _tenth_beats(w, p, g) >= .5 - 1e-6: continue
                yield Hit(g.beat, (p.name,), f"{p.title()} 的 {many(sorted(ns, key=lambda n: n.midi))} 要一只手张开十度")
    return bars(w, go())


@rule("keyboard_tenth_held", "管风琴、羽管键琴要一只手按住十度", LIVE, "应当", "这两种琴松开键就没声，踏板也留不住：连同之前按着的音，怎么分手都有一只手要张开十度，而且得按住半拍以上",
      fix="把其中一音移八度，或让一个声部先放开；管风琴可以把最低的那条交给脚键盘（另写一条踏板轨）", source="管风琴写作惯例：手键盘每手以八度为常、九度为限", exceptions="琶音；四手 players=2；最低音写在踏板轨里的不算手的",
      bad=[dict(k=T("(G2 Bb3 D5) - - -", "church_organ", role="chords")), dict(s=T("D5 - - -", "church_organ", player="琴"), a=T(". Bb3 - -", "church_organ", role="counter", player="琴"), t=T("G2 - - -", "church_organ", role="counter", player="琴"))],
      good=[dict(k=T("(G3 Bb3 D5) - - -", "church_organ", role="chords")), dict(k=T("(G2 Bb3 D5) - - -", "piano", role="chords")), dict(s=T("D5 - - -", "church_organ", player="琴"), a=T("Bb3 - - -", "church_organ", role="counter", player="琴"), pedal=T("G2 - - -", "church_organ", role="counter", player="琴"))])
def _(w):
    def go():
        for p in persons(w, 'organ', 'harpsichord'):
            if p.n > 1 or _pedalboard(p): continue
            end = -1
            for g in p.groups:
                ns = _held(p, g)
                if g.beat < end - 1e-6 or any(n.marks and BROKEN & set(marks(n)) for n in g.notes) or not _tenth(p, ns): continue
                d = _tenth_beats(w, p, g)
                if d >= .5 - 1e-6: end = g.beat + d; yield Hit(g.beat, (p.name,), f"{p.title()} 要同时按着 {many(sorted(ns, key=lambda n: n.midi))}，有一只手得张开十度，按住 {d:.3g} 拍")
    return bars(w, go())


@rule("keyboard_leap", "键盘大跳来不及", "classical counterpoint romantic jazz pop film", "应当", "两只手都在忙时，一只手要在 0.2 秒里移动两个半八度以上（怎么分手都一样；不超过大九度的一组可以一只手全拿）", fix="低音移高八度，或留出时间，或交给另一只手", source="钢琴写作惯例", exceptions="李斯特式炫技用 allow；拉格泰姆、大跨步的左手常跳两个八度，不算",
      bad=dict(tempo=180, k=T("[(C1 G4 C5 E5) (C4 G4 C5 E5)] [(C1 G4 C5 E5) (C4 G4 C5 E5)] . .", "piano", role="chords")), good=[dict(tempo=180, k=T("[(C2 G2 C5 E5) (C3 G3 C5 E5)] [(C2 G2 C5 E5) (C3 G3 C5 E5)] . .", "piano", role="chords")), dict(tempo=104, meter="2/4", k=T("[(A1 A2) (C6 F6 A6 C7) (F3 A3 C4) .] .", "piano", role="chords"))])
def _(w):
    for p in persons(w):
        if not _keys(p) or p.fam == 'organ' or p.n > 1: continue
        live = [((0, -9.0), (0, -9.0))]                                            # 两只手各自上一次按在哪、第几秒：来得及的走法全留着，一种都不剩才算
        for g in p.groups:
            ps = [n.midi for n in g.notes]; way = [] if any(n.marks and BROKEN & set(marks(n)) for n in g.notes) else [s for s in pl.splits(ps) if all(s) or ps[-1] - ps[0] <= 14]
            if not way: live = [((0, -9.0), (0, -9.0))]; continue                  # 琶开的不算；两手怎么都按不下的归 keyboard_hands 说
            far = {}
            for was in live:
                for s in way:
                    now, d = [], (0, 0)
                    for h, (x, t) in zip(s, was):
                        y = (h[0] + h[-1]) / 2 if h else x; now.append((y, g.t) if h else (x, t) if g.t - t < .2 else (0, -9.0))
                        if h and g.t - t < .2: d = max(d, (abs(y - x), g.t - t))
                    far[tuple(now)] = min(far.get(tuple(now), (99, 0)), d)
            live = [x for x, (d, _) in far.items() if d <= 31]
            if not live: d, dt = min(far.values()); live = list(far); yield Hit(g.beat, (p.name,), f"{p.title()} 有一只手要在 {dt:.2f} 秒里移动 {d:.0f} 个半音，另一只手也占着")


@rule("key_repeat", "同一个键重复太快", LIVE, "必须", "钢琴单键连续重复快过每秒 13 次，或三个音以上的和弦快过每秒 8 次（连续四次以上）：琴键弹不回来", fix="改成八度交替的震音 {tremolo}，或减慢", source="钢琴机械与写作惯例", exceptions="自动钢琴、电子处理",
      bad=dict(tempo=160, k=T("[(C4 E4 G4)*4] [(C4 E4 G4)*4] (C4 E4 G4) .", "piano", role="chords")), good=dict(tempo=120, k=T("[(C4 E4 G4)*2] [(C4 E4 G4)*2] (C4 E4 G4) .", "piano", role="chords")))
def _(w):
    for p in persons(w, 'keys', 'harpsichord'):
        same = lambda a, b: [n.midi for n in a.notes] == [n.midi for n in b.notes] and b.t - a.t < (1 / 8 if len(a.notes) > 2 else 1 / 13) - 1e-3
        for r in p.runs(same, 4): yield Hit(r[0].beat, (p.name,), f"{p.title()} 重复 {many(r[0].notes)} 每秒 {1 / (r[1].t - r[0].t):.0f} 次，超过琴键弹得回来的速度")


@rule("pedal_blur", "踏板踩过了换和弦", "classical counterpoint romantic jazz pop film", "应当", "延音踏板让 C4 以下的音一直响进下一个和弦，和新低音成小二、大二或大七度，重叠超过半秒", fix='写 pedal="chord"：换和弦时换踏板', source="钢琴踏板惯例", exceptions="持续低音；印象派与氛围音乐有意混响用 allow",
      bad=dict(tempo=60, chords="I V/3", k=T("C2 - B1 -", "piano", role="chords", pedal="bar")), good=dict(tempo=60, chords="I V/3", k=T("C2 - B1 -", "piano", role="chords", pedal="chord")))
def _(w):
    for p in parts(w, 'keys'):
        if not getattr(p.tr, 'pedal', None): continue
        full = sorted(p.tr.snotes(), key=lambda n: n.beat)
        for i, a in enumerate(full):
            if a.midi >= 60: continue
            for b in full[i + 1:]:
                if b.beat >= a.beat + a.beats: break
                if b.midi < 60 and round(abs(a.midi - b.midi)) in (1, 2, 11) and w.chord_at(a.beat) is not w.chord_at(b.beat) and sec(w, a.beat + a.beats) - sec(w, b.beat) > .5:
                    yield Hit(b.beat, (p.name,), f"{p.title()} 的 {nn(a.midi)} 被踏板拖进下一个和弦，和 {nn(b.midi)} 搅在一起"); break


@rule("organ_pedalboard", "管风琴踏板越界", "classical counterpoint romantic film", "必须", "踏板键盘（按 8 尺音高）只有 C2–G4，一双脚同时最多两个音", fix="高的音改到手键盘", source="orchestralibrary.com 音域表（踏板 C2–G4）", exceptions="双踏板两个音是可以的（巴赫《Aus tiefer Not》）",
      bad=dict(踏板=T("C2 E2 G2 C4 | A4 - - -", "church_organ", role="bass")), good=dict(踏板=T("C2 E2 G2 C3 | F2 - - -", "church_organ", role="bass")))
def _(w):
    for p in parts(w, 'organ'):
        if not _pedalboard(p): continue
        for g in p.groups:
            o = [n for n in g.notes if not 35.5 <= n.midi <= 67.5]
            if o or len(g.notes) > 2: yield Hit(g.beat, (p.name,), f"{p.title()} 的 {many(o or g.notes)} " + ("超出踏板 C2–G4" + ("；想要低八度的 16 尺音栓，谱上照写按下的键，轨道加 stops=\"16 8\"" if min(n.midi for n in o) < 36 else "") if o else "要三只脚"))


@rule("keyboard_split", "拆成几轨的一架琴，一个人弹不了", LIVE, "应当", "几条轨都是同一种键盘乐器，没写是谁弹；合起来两只手够不着：要么不是一个人，要么弹不出来",
      fix="一个人弹就写 player=\"钢琴\"，再改到两手够得着（加 {arp}、移八度、删重复音）；两架琴就各写各的 player=\"钢琴一\" player=\"钢琴二\"", source="钢琴写作惯例", exceptions="写了 player 的归 keyboard_hands 查；流行、电子里的叠录写两个 player",
      bad=dict(rh=T("(E4 A4 C6) - - -", "piano", role="chords"), lh=T("(C2 E3) - - -", "piano", role="bass"), vn=T("C5 - - -", "violin")), good=dict(rh=T("(E4 G4 C5) - - -", "piano", role="chords"), lh=T("(C2 C3) - - -", "piano", role="bass"), vn=T("C5 - - -", "violin")))
def _(w):
    for ps, bad in _loose(w):
        if bad: yield Hit(bad[0][0].beat, tuple(p.name for p in ps), f"{'、'.join(p.name for p in ps)} 都是{ps[0].ins.zh}，合起来有 {len(bad)} 处两手分不过来，第一处是 {many(bad[0][1])}")


@rule("player_unstated", "同一种键盘拆了几轨，没写谁弹", ORCH + " modal jazz chinese latin", "建议", "两条以上的轨用同一种键盘乐器而没写 player：程序不知道是一个人还是几个人，两手够不够得着、同一个键撞不撞就查不全，乐谱也合不成大谱表",
      fix="一个人弹：各轨都写 player=\"钢琴\"；几个人弹：各写不同的 player", source="钢琴写作惯例", exceptions="全曲只有键盘时自动按一个人算，不必写",
      bad=dict(rh=T("(E4 G4 C5) - - -", "piano", role="chords"), lh=T("(C2 C3) - - -", "piano", role="bass"), vn=T("C5 - - -", "violin")), good=dict(rh=T("(E4 G4 C5) - - -", "piano", role="chords", player="钢琴"), lh=T("(C2 C3) - - -", "piano", role="bass", player="钢琴"), vn=T("C5 - - -", "violin")))
def _(w):
    for ps, bad in _loose(w):
        if not bad: yield Hit(None, tuple(p.name for p in ps), f"{'、'.join(p.name for p in ps)} 都是{ps[0].ins.zh}")


def _loose(w):
    """没写 player、又没被自动归拢的同种键盘轨 → [(各份谱, [(组, 音)…两手分不过来的])]"""
    if w.song is None or not hasattr(w.song, 'people'): return
    by = {}
    for p in persons(w):
        if len(p.tracks) == 1 and _keys(p) and not _pedalboard(p) and p.n < 2 and not getattr(p.tr, 'player', None): by.setdefault(p.key, []).append(p)
    for ps in by.values():
        if len(ps) < 2: continue
        m = Part(w, [l for p in ps for l in p.lines])
        yield ps, [(g, x) for g in m.groups if len(x := sorted({round(n.midi) for n in g.notes})) > 2 and not any(n.marks and BROKEN & set(marks(n)) for n in g.notes) and not pl.hands(x)]


@rule("same_key_twice", "同一个键被两轨抢着弹", LIVE, "建议", "一个人的一架琴拆成几轨：一轨还按着某个键，另一轨又弹同一个键。琴上只有这一组弦，先前那声会被切断（发声时已照此处理）",
      fix="两轨在这里只留一个音，或把先按的写短到再弹之前", source="键盘构造", exceptions="两轨同刻起的同音（谱上写双符干）", bad=dict(a=T("C4 - - -", "piano", player="钢琴"), b=T(". . C4 -", "piano", player="钢琴")), good=dict(a=T("C4 - . .", "piano", player="钢琴"), b=T("C4 - C4 -", "piano", player="钢琴")))
def _(w):
    def go():
        for p in persons(w):
            if len(p.tracks) < 2 or not _keys(p): continue
            on = {}
            for n in p.notes:
                m = on.get(round(n.midi))
                if m and m.line.of != n.line.of and n.beat > m.beat + .05 and m.off > n.beat + .1: yield Hit(n.beat, (p.name,), f"{n.line.of} 弹 {nn(n.midi)} 时，{m.line.of} 还按着同一个键（还剩 {m.off - n.beat:.2g} 拍）")          # 看手指写下的时值；踏板留着的，手早已放开
                if not m or n.off >= m.off: on[round(n.midi)] = n
    return bars(w, go())


@rule("player_busy", "一个人同时奏两件乐器", LIVE, "必须", "同一个 player 名下的不同乐器同时在响：两件都要手（或都要嘴），一个人做不到；键盘与键盘、脚键盘与手键盘另按手数算",
      fix="错开，或换成两个人（player 写不同的名字）", source="常识", exceptions="一边唱一边弹；弹拨、键盘、打击放手后的余音不算占手",
      bad=dict(fl=T("C5 - - -", "flute", player="甲"), pno=T("C3 - - -", "piano", player="甲")), good=[dict(vo=T("C5 - - -", "soprano_voice", player="甲"), pno=T("C3 - - -", "piano", player="甲")), dict(fl=T("C5 - . .", "flute", player="甲"), picc=T(". . . C6", "piccolo", player="甲"))])
def _(w):
    g = {}
    for l in w.lines:
        t = w.song.tracks.get(l.of) if w.song is not None else None
        if t is not None and getattr(t, 'player', None) and l.notes: g.setdefault(t.player, {}).setdefault('drums' if l.drums else (t.instr.name if t.instr else t.name), []).append((l, t))
    def go():
        for who, kinds in g.items():
            if len(kinds) < 2: continue
            ev = []
            for k, ls in kinds.items():
                fam = 'drums' if ls[0][0].drums else ls[0][1].family; ins = ls[0][1].instr; need = {'mouth'} if fam in ('voice', 'choir') else {'mouth', 'hands'} if fam in ('winds', 'brass') else {'hands'}
                ring = fam == 'drums' or ins is not None and not ins.sustain
                ev += [(n.beat, min(n.end, n.beat + .25) if ring else n.end, k, need, fam, n) for l, _ in ls for n in l.notes if not pedalboard(l.of, fam, l.role)]
            ev.sort(key=lambda e: e[0]); live = []
            for e in ev:
                live = [x for x in live if x[1] > e[0] + .05]
                for x in live:
                    if x[2] == e[2] or not x[3] & e[3]: continue
                    if {x[4], e[4]} <= {'keys', 'harpsichord', 'organ', 'drums'}:
                        if 'drums' in (x[4], e[4]): continue
                        a, b = ([round(q[5].midi) for q in live + [e] if q[2] == k] for k in (x[2], e[2]))
                        if min(next(c for c in (1, 2, 9) if c == 9 or pl.hands(a, 16, 5, c)) + next(c for c in (1, 2, 9) if c == 9 or pl.hands(b, 16, 5, c)), 9) <= 2: continue
                    yield Hit(e[0], (who,), f"{who} 一个人同时奏 {x[5].line.of} 和 {e[5].line.of}"); break
                live.append(e)
    return bars(w, go())


# ═════════════ 单音线：换把与换弦 ═════════════
PLECTRUM = ('sitar', 'mandolin', 'liuqin', 'oud', 'shamisen', 'bouzouki')      # 一只拨子，一次一下


def _tuned(w, p):
    """空弦音高；西塔尔按本曲主音移（表里以 C 为主音）"""
    st = tuple(p.ins.strings)
    if p.key == 'sitar': k = (round(w.key_at(0.0).tonic_pc) + 6) % 12 - 6; st = tuple(x + k for x in st)
    return st


def _strides(w, p, fast=.16, least=5):
    """快速单音串（相邻起音都不到 fast 秒）→ [(各组, playable.travel 的结果)]"""
    c = w.__dict__.setdefault('_orch_strides', {})
    if (who := (p.name, p.key)) not in c:
        L, near, _ = pl.scale_of(p.key, p.ins.strings); st = _tuned(w, p); open_ = {k for k in p.tracks if p.key == 'sitar' and all(n.midi - st[0] in (24, 36) for n in p.notes if n.line.of == k)}
        if open_ and len(open_) < len(p.tracks): p = Part(w, [l for l in p.lines if l.of not in open_])          # 主音弦（chikari）是空弦，左手不按
        ok = lambda g: len(g.notes) == 1 and g.notes[0].midi >= min(st) - .6 and not (g.notes[0].marks and {'harmonic', 'tap', 'arp', 'hammer', 'pull', 'trill'} & set(marks(g.notes[0])))
        c[who] = [(r, pl.travel([(g.t, g.notes[0].midi) for g in r], st, L, near)) for r in p.runs(lambda a, b: ok(a) and ok(b) and b.t - a.t < fast and not a.notes[0].glide, least)]
    return c[who]


def _cluster(bad, n=3, win=6):
    """第一处：连着 win 步里有 n 步以上做不到"""
    return next((i for i in range(len(bad)) if bad[i] and sum(bad[i:i + win]) >= n), None)


@rule("shift_too_fast", "快速大跳，左手换把来不及", LIVE, "应当", "弓弦、品弦乐器的快速单音（每秒六个以上）逐音求最省力的弦与把位：六步里有三步以上，手要在换把起步都不够的时间里跑出一个手位以外",
      fix="把高低两层分给两件乐器，让其中一层落在空弦上，或把低音移高八度、收进一个把位", source="按定弦、弦长求解；换把速度是经验值，取得偏宽", exceptions="含空弦的大跳；同弦滑过去的（写 /）；点弦、击勾弦；泛音",
      bad=[dict(tempo=150, idiom="raga", key="D major", a=T("[E5 Eb3 F#5 Eb3] [E5 Eb3 F#5 Eb3] - -", "sitar")), dict(tempo=150, a=T("[F#6 Bb3 G6 B3] [F#6 Bb3 G6 B3] - -", "violin"))], good=[dict(tempo=150, a=T("[G3 D5 G3 E5] [G3 F5 G3 G5] - -", "violin")), dict(tempo=150, a=T("[E3 G3 B3 E4] [G4 E4 B3 G3] - -", "nylon_guitar")), dict(tempo=150, a=T("[C4 D4 E4 F4] [G4 A4 B4 C5] [E5 C5 G4 E4] C4", "violin"))])
def _(w):
    for p in persons(w, 'bowed', 'plucked', 'bass'):
        if len(p.ins.strings) < 3 or harp(p) or zither(p) or p.has('dulcimer', 'yangqin', 'harp', 'zither'): continue
        for r, mv in _strides(w, p):
            i = _cluster([m[0] > 10 or m[2] > 25 and b.t - a.t < .12 or m[1] > 0 and p.has(*PLECTRUM) for m, a, b in zip(mv, r, r[1:])])
            if i is None: continue
            far = max(m[2] for m in mv[i:i + 6]); why = f"左手一把按不下，还要来回多跑 {far / 10:.0f} 厘米，每次只有 {r[i + 1].t - r[i].t:.2f} 秒" if far > 25 else "一支拨子每次都要跳过中间的弦"
            yield Hit(r[i].beat, (p.name,), f"{p.title()} 的 {many(g.notes[0] for g in r[i:i + 6])}：{why}")


@rule("bow_skips_string", "弓子隔着弦来回跳", LIVE, "应当", "快速单音（每秒七个以上）里，六步有四步以上两音不在相邻的弦上：弓子要一次次越过中间那根弦，分弓、连弓都会带响它",
      fix="改低音的八度或换音，让两音落在相邻两弦（隔弦的跨度在小提琴上通常是十度以上），或分给两个声部", source="Adler（运弓与换弦）；按定弦求解", exceptions="慢的、有时间提弓的；跳弓独奏炫技用 allow",
      bad=dict(tempo=140, a=T("[A3 B5 A3 C6] [A3 B5 A3 C6] - -", "violin")), good=dict(tempo=140, a=T("[D4 B4 D4 C5] [D4 B4 D4 C5] [G3 E4 B4 E4] -", "violin")))
def _(w):
    for p in persons(w, 'bowed'):
        if len(p.ins.strings) < 3: continue
        for r, mv in _strides(w, p):
            if (i := _cluster([m[1] > 0 and b.t - a.t < 1 / 7 for m, a, b in zip(mv, r, r[1:])], 4)) is not None: yield Hit(r[i].beat, (p.name,), f"{p.title()} 的 {many(g.notes[0] for g in r[i:i + 6])} 分在不相邻的弦上，每次只有 {r[i + 1].t - r[i].t:.2f} 秒")


@rule("one_plectrum", "一只手同时拨两轨", LIVE, "必须", "西塔尔的旋律弦与主音弦（chikari）、柳琴、曼陀林一类单拨子乐器拆成两轨时，密集段（合起来每秒七下以上）里两轨同刻起音：右手一下只能拨一处",
      fix="主音弦让开旋律起音的那一下，如 [x . x x]", source="西塔尔右手 mizrab 的构造", exceptions="落点上有空（前后 0.15 秒没有别的音）的重拍扫弦；写了 {arp}、{strum} 的；两个人奏（player 写不同的名字）",
      bad=dict(idiom="raga", key="C major", tempo=150, a=T("[C4 D4 E4 D4] [C4 D4 E4 D4] - -", "sitar"), ch=T("[. C5 C5 C5] [. C5 C5 C5] - -", "sitar", role="arp")), good=dict(idiom="raga", key="C major", tempo=150, a=T("C4 D4 E4 -", "sitar"), ch=T("[. C5 C5 C5] [. C5 C5 C5] . .", "sitar", role="arp")))
def _(w):
    def go():
        for p in persons(w, 'plucked'):
            if len(p.tracks) < 2 or not p.has(*PLECTRUM): continue
            for i, g in enumerate(p.groups):
                if len({n.line.of for n in g.notes}) < 2 or any(n.marks and (BROKEN | {'strum'}) & set(marks(n)) for n in g.notes): continue
                gap = [abs(h.t - g.t) for h in p.groups[max(0, i - 1):i + 2] if h is not g]
                if gap and min(gap) < .15: yield Hit(g.beat, (p.name,), f"{p.title()}：{' 与 '.join(f'{n.line.of} 的 {nn(n.midi)}' for n in g.notes)} 同一下起音，前后只隔 {min(gap):.2f} 秒")
    return bars(w, go())


# ═════════════ 竖琴 ═════════════
def _harps(w, get=parts): return [p for p in get(w, 'plucked') if harp(p)]


@rule("harp_hands", "竖琴一次的音太多", LIVE, "必须", "竖琴每手只用四指（小指不弹）、跨度约十一度，一次最多八个音", fix="删掉重复音，或 {arp} 分两把接上去", source="Adler", exceptions="两架竖琴写 players=2",
      bad=dict(h=T("(C3 E3 G3 C4 E4 G4 C5 E5 G5) - - -", "harp", role="chords")), good=dict(h=T("(C3 G3 C4 E4 G4 C5 E5) - - -", "harp", role="chords")))
def _(w):
    for p in _harps(w, persons):
        for g in p.groups:
            if len(g.notes) > 2 and not any(n.marks and BROKEN & set(marks(n)) for n in g.notes) and not pl.hands([n.midi for n in g.notes], 17, 4, 2 * max(1, p.n)): yield Hit(g.beat, (p.name,), f"{p.title()} 两手各四指拿不下 {many(g.notes)}")


@rule("harp_letter_clash", "竖琴一根弦要两种高度", LIVE, "必须", "竖琴七个踏板各管一个字母（全琴的 C 弦同升同降）：同时响的音分不到七根不同字母的弦上（已试过所有等音改写）就奏不出", fix="删去挤在一起的半音，或分给两架竖琴", source="en.wikipedia.org/wiki/Pedal_harp", exceptions="两架竖琴",
      bad=dict(h=T("(C4 C#4 D4 D#4 E4 F4 F#4 G4) - - -", "harp", role="chords")), good=dict(key="C minor", h=T("(C4 Eb4 F#4 A4 C5) - - -", "harp", role="chords")))
def _(w):
    for p in _harps(w, persons):
        for g in p.groups:
            if p.n < 2 and len(g.notes) > 2 and not pl.harp_sets(tuple(sorted({round(n.midi) % 12 for n in g.notes}))): yield Hit(g.beat, (p.name,), f"{p.title()} 的 {many(g.notes)} 里有一根弦要同时是两种高度（每个字母只有一种升降）")


@rule("harp_pedals", "竖琴换踏板来不及", LIVE, "必须", "逐音求最省的换踏方案（含等音改写）：左脚管 D C B、右脚管 E F G A，一脚一次动一个、一格约 0.2 秒；一小节里两次以上赶不上，或两秒内要换五次以上即报", fix="把半音线交给木管或弦乐；或换成同一套踏板里的音（自然音阶、减七、全音）", source="Adler；en.wikipedia.org/wiki/Pedal_harp", exceptions="两架竖琴分担",
      bad=dict(h=T("[C4 C#4 D4 D#4] [E4 F4 F#4 G4] [G#4 A4 A#4 B4] C5", "harp", role="arp")), good=[dict(h=T("[C4 E4 G4 B4] [C5 B4 G4 E4] [C4 E4 G4 B4] C5", "harp", role="arp")), dict(tempo=80, h=T("[C4 E4 G4 C5] - [C4 F4 Ab4 C5] - | [B3 D4 G4 B4] - [C4 Eb4 G4 C5] -", "harp", role="arp"))])
def _(w):
    for p in _harps(w, persons):
        if p.n > 1: continue
        late, moves, _ = pl.harp_pedals([(g.t, tuple(round(n.midi) % 12 for n in g.notes)) for g in p.groups]); by = {}
        t2b = {g.t: g.beat for g in p.groups}
        for t, s, m in late: by.setdefault(w.bar_of(t2b[t]), []).append((t2b[t], s, m))
        busy = next((b for (a, *_), (b, *_) in zip(moves, moves[4:]) if b - a <= 2), None)
        if busy is not None and not any(len(v) >= 2 for v in by.values()): yield Hit(t2b[busy], (p.name,), f"{p.title()} 两秒内要换五次以上踏板（{'、'.join(l + s for t, l, s in moves if busy - 2 <= t <= busy)}），脚忙不过来")
        for v in by.values():
            if len(v) >= 2: yield Hit(v[0][0], (p.name,), f"{p.title()} 这一小节有 {len(v)} 次换踏赶不上（{'、'.join(s for _, s, _ in v[:4])}）")


@rule("harp_gliss", "竖琴半音刮奏", LIVE, "必须", "竖琴的刮奏只能扫过七根弦定好的音，没有半音阶刮奏", fix="写 {hua mode=key}，或先用踏板定成减七、全音、五声再刮", source="Adler", exceptions="半音竖琴",
      bad=dict(h=T("C6{hua -24 800 mode=chrom} - - -", "harp")), good=dict(h=T("C6{hua -24 800 mode=key} - - -", "harp")))
def _(w):
    for p in _harps(w):
        for n in p.notes:
            if n.marks and marks(n).get('hua', {}).get('mode') == 'chrom': yield Hit(n.beat, (p.name,), f"{p.title()} 在 {nn(n.midi)} 上写了半音刮奏，竖琴没有这些弦")


@rule("harp_repeat", "竖琴同一根弦弹太快", LIVE, "应当", "同一个音重复快过每秒 5 次、连续四次以上，而且这个音没有等音弦（D、G、A）：手指碰到还在振的弦会哑、会有杂音", fix="改成八度交替，或选有等音弦的音（Db = C#）两根弦轮流", source="Adler", exceptions="有等音弦的音可以两根弦轮流弹（bisbigliando）",
      bad=dict(tempo=110, h=T("[D4*4] [D4*4] [D4*4] D4", "harp", role="arp")), good=dict(tempo=110, h=T("[D4 A4 D5 A4] [D4 A4 D5 A4] D4 .", "harp", role="arp")))
def _(w):
    for p in _harps(w, persons):
        for r in p.runs(lambda a, b: len(a.notes) == len(b.notes) == 1 and a.notes[0].midi == b.notes[0].midi and round(a.notes[0].midi) % 12 in (2, 7, 9) and b.t - a.t < .2, 4): yield Hit(r[0].beat, (p.name,), f"{p.title()} 连弹 {len(r)} 次 {nn(r[0].notes[0].midi)}，每秒 {1 / (r[1].t - r[0].t):.0f} 次，只有一根弦可用")


# ═════════════ 打击 ═════════════
def _bars_of_wood(p): return p.has('xylophone', 'marimba', 'vibraphone', 'glockenspiel', 'xylo', 'balafon')


@rule("mallet_count", "槌数不够", LIVE, "必须", "木琴、马林巴、颤音琴、钟琴一个人最多四支槌，同时起音超过四个", fix="减到四个音，或加 {arp}，或写 players=2", source="Adler", exceptions="六槌技法用 allow",
      bad=dict(chords="Imaj7", v=T("(C4 E4 G4 B4 D5) - - -", "vibraphone", role="chords")), good=dict(chords="Imaj7", v=T("(C4 G4 B4 E5) - - -", "vibraphone", role="chords")))
def _(w): return bars(w, (Hit(g.beat, (p.name,), f"{p.title()} 同时要 {len(g.notes)} 个音 {many(g.notes)}，四支槌不够") for p in persons(w, 'mallet') if _bars_of_wood(p) and p.n < 2 for g in p.groups
                                   if len(g.notes) > 4 and not any(n.marks and BROKEN & set(marks(n)) for n in g.notes)))


@rule("mallet_long_note", "木琴长音不滚奏", "classical romantic film latin", "应当", "木琴，或马林巴 C5 以上，写了一秒以上的长音而没有滚奏：余音不到半秒就没了，谱上的长音听起来是空的", fix="加 {roll}，或写成短音加休止", source="Adler", exceptions="颤音琴、钟琴、管钟余音长，不查；乐曲最后一击",
      bad=dict(tempo=80, x=T("C5 - - - | G5 - - -", "xylophone")), good=dict(tempo=80, x=T("C5{roll} - - - | G5 . . .", "xylophone")))
def _(w):
    return bars(w, (Hit(g.beat, (p.name,), f"{p.title()} 的 {nn(n.midi)} 写了 {p.dur(n):.1f} 秒，实际响不到半秒") for p in parts(w, 'mallet') if p.has('xylophone', 'marimba') for g in p.groups[:-1] for n in g.notes
                    if (p.has('xylophone') or n.midi >= 72) and p.dur(n) >= 1 and not REPEAT & set(marks(n))))


@rule("timpani_retune", "定音鼓鼓不够又来不及换音", "classical romantic film counterpoint", "必须", "五面踏板鼓（32″ D2–A2、29″ F2–C3、26″ Bb2–F3、23″ D3–A3、20″ F3–C4）每面一次一个音、换音约一秒：找不到分配办法即报", fix="只用主音、属音、下属音等两到五个音，或在换音前留两拍以上", source="en.wikipedia.org/wiki/Timpani；orchestralibrary.com", exceptions="两名以上鼓手写 players=2（《幻想交响曲》四人）；踏板滑奏",
      bad=dict(tempo=120, key="D minor", t=T("[D2 E2 F2 G2] [A2 B2 C3 D3] [E3 F3 G3 A3] D2", "timpani", role="perc")), good=[dict(tempo=120, key="D minor", t=T("D3 A2 D3 A2 | D3 . A2 .", "timpani", role="perc")), dict(tempo=100, t=T("[C3 C3] [G2 G2] [C3 G2] C3 | F2 - . . | D3 - G2 -", "timpani", role="perc"))])
def _(w):
    for p in persons(w):
        if not p.fam == 'timpani' or p.n > 1: continue
        bad = pl.timpani([(g.t, tuple(round(n.midi) for n in g.notes)) for g in p.groups if all(38 <= n.midi <= 60.5 for n in g.notes)]); t2b = {g.t: g.beat for g in p.groups}
        yield from bars(w, (Hit(t2b[t], (p.name,), f"{p.title()} 到 {nn(m)} 时五面鼓都占着，一秒内腾不出一面来换音") for t, m in bad))


@rule("tubular_bells_speed", "管钟写了快速音型", "classical romantic film", "应当", "管钟连续换音快过每秒 4 个：槌大、管子挂着晃，余音又叠成一团", fix="每拍至多一音；快的给钟琴", source="Adler", bad=dict(b=T("[C4 D4 E4 F4] [G4 A4 B4 C5] . .", "tubular_bells", role="perc")), good=dict(b=T("C5 - G4 - | C5 - - -", "tubular_bells", role="perc")))
def _(w):
    for p in parts(w, keys=('tubular', 'chime')):
        for r in p.runs(lambda a, b: b.t - a.t < .25 and a.notes[0].midi != b.notes[0].midi, 3): yield Hit(r[0].beat, (p.name,), f"{p.title()} 连续 {len(r)} 个音每秒 {1 / (r[1].t - r[0].t):.0f} 个")


GROUPS = {'tamtam': '锣', 'gong': '锣', 'daluo': '锣', 'crash': '对镲', 'clash': '对镲', 'orch_cymbal': '对镲', 'triangle': '三角铁', 'castanets': '响板', 'tambourine': '铃鼓', 'bassdrum': '大鼓', 'orch_bass': '大鼓'}
@rule("perc_change", "一名打击手换件太快", "classical romantic film", "应当", "管弦乐一条打击轨（一个人）不到半秒多就要从一件手持或独立支架的乐器换到另一件（锣、对镲、三角铁、铃鼓、响板、大鼓）", fix="分成两条轨（两名打击手），或在中间留时间", source="Adler", exceptions="套鼓、康加一类装在一起的乐器不查；players≥2",
      bad=dict(tempo=130, perc=({"tamtam": "x . . .", "triangle": ". x . .", "tambourine": ". . x ."}, dict(role="perc"))), good=dict(tempo=80, perc=({"tamtam": "x . . .", "triangle": ". . . x"}, dict(role="perc"))))
def _(w):
    g = {}
    for l in w.lines:
        if l.drums and (w.scope is None or l.idiom in w.scope): g.setdefault(getattr(w.song.tracks[l.of], 'player', None) or l.of if w.song and l.of else l.of, []).append(l)
    for of, ls in g.items():
        if of and w.song and of in w.song.tracks and (lambda p: p[0] if isinstance(p, (tuple, list)) else p)(getattr(w.song.tracks[of], 'players', 1)) > 1: continue
        ev = sorted((n.beat, GROUPS[k]) for l in ls for k in [l.name.rsplit('.', 1)[-1]] if k in GROUPS for n in l.notes)
        yield from bars(w, (Hit(b, (of,), f"{of} 要在 {sec(w, b) - sec(w, a):.2f} 秒里放下{x}、拿起{y}") for (a, x), (b, y) in zip(ev, ev[1:]) if x != y and sec(w, b) - sec(w, a) < .55))


# ═════════════ 管乐技巧 ═════════════
TONGUE = {'flute': 13, 'piccolo': 13, 'oboe': 9, 'english_horn': 8, 'clarinet': 9, 'bassoon': 9, 'sax': 10, 'trumpet': 13, 'french_horn': 12, 'trombone': 11, 'tuba': 8, 'dizi': 13, 'xiao': 9, 'suona': 11}
@rule("tongue_speed", "吐音快过舌头", LIVE, "必须", "没有连线的音连续八个以上，速度超过这件乐器的吐音上限两成（每秒：双簧、单簧、大管约 9，大号 8，长号 11，圆号 12，长笛、小号双吐 13）", fix="两个一连（写 ~），或放慢，或交给弦乐", source="Adler", exceptions="花舌；三四个音的一小串可以更快",
      bad=dict(tempo=170, a=T("[C5*4] [C5*4] [C5*4] [C5*4]", "oboe")), good=[dict(tempo=170, a=T("[C5~ D5 E5~ F5] [G5~ F5 E5~ D5] [C5~ D5 E5~ F5] G5", "oboe")), dict(tempo=130, a=T("[C5*4] [C5*4] [C5*4] C5", "oboe"))])
def _(w):
    for p in parts(w, 'winds', 'brass'):
        lim = next((v for k, v in TONGUE.items() if k in p.key), 10) * 1.2
        for r in p.runs(lambda a, b: not a.notes[0].slur and b.t - a.t < 1 / lim - 1e-3 and 'flutter' not in marks(a.notes[0]), 8): yield Hit(r[0].beat, (p.name,), f"{p.title()} 连续 {len(r)} 个分开吐的音，每秒 {(len(r) - 1) / (r[-1].t - r[0].t):.0f} 个，上限约 {lim / 1.2:.0f}")


def _glides(p): return [(a, b) for l in p.lines for a, b in l.steps(.05) if getattr(a, 'glide', False) or a.marks and 'glide' in marks(a)]


@rule("trombone_gliss", "长号滑奏拉不过去", LIVE, "必须", "长号的滑奏靠拉管，只能在同一个分音上走，最多一个三全音（7 个把位）；两端不在同一分音里就断开", fix="缩到同一分音内，如 F4→B3、Bb3→E3；更远的分两段滑", source="en.wikipedia.org/wiki/Trombone",
      bad=dict(key="Bb", a=T("Bb3/ D3 - -", "trombone")), good=dict(key="Bb", a=T("Bb3/ E3 - -", "trombone")))
def _(w):
    for p in parts(w, keys=('trombone',)):
        for a, b in _glides(p):
            if abs(a.midi - b.midi) > 2 and not pl.slide_gliss(a.midi, b.midi): yield Hit(a.beat, (p.name,), f"{p.title()} 从 {nn(a.midi)} 滑到 {nn(b.midi)}，没有一个分音能让拉管从头走到尾")


@rule("trombone_slide_jump", "长号来回拉大把位", "classical romantic jazz film", "应当", "按最省的把位算（古典、电影按带 F 键算），相邻两音仍要在 0.18 秒内移动五个把位以上，连续两次", fix="换音或放慢；快速琶音选同一分音列的音（Bb2 F3 Bb3 D4）", source="en.wikipedia.org/wiki/Trombone",
      bad=dict(idiom="jazz", tempo=120, a=T("[Bb2 E2 Bb2 E2] [Bb2 E2 Bb2 E2] . .", "trombone")), good=dict(idiom="jazz", tempo=120, a=T("[Bb2 F3 Bb2 F3] [Bb2 D3 F3 D3] . .", "trombone")))
def _(w):
    for p in parts(w, keys=('trombone',)):
        for l in p.lines:
            for i in range(0, len(l.notes), 400):
                ns = l.notes[i:i + 400]
                if len(ns) < 3: continue
                mv = pl.slide_moves([n.midi for n in ns], p.idiom != 'jazz')
                f = [m is not None and m >= 5 and sec(w, b.beat) - sec(w, a.beat) < .18 for m, a, b in zip(mv, ns, ns[1:])]
                yield from bars(w, (Hit(ns[k].beat, (p.name,), f"{p.title()} {nn(ns[k].midi)}→{nn(ns[k + 1].midi)}→{nn(ns[k + 2].midi)} 每次要拉 {mv[k]:.0f} 个把位") for k in range(len(f) - 1) if f[k] and f[k + 1]))


@rule("wind_portamento", "木管写了长滑音", "classical counterpoint", "应当", "长笛、双簧管、大管、单簧管靠按键换音，滑不出三个半音以上的滑音", fix="改成快速音阶，或去掉滑音", source="Adler", exceptions="单簧管的滑音（《蓝色狂想曲》）用 allow；笛、箫、尺八、唢呐、萨克斯不查",
      bad=dict(a=T("C5/ G5 - -", "oboe")), good=dict(a=T("[C5 D5 E5 F5] G5 - -", "oboe")))
def _(w):
    for p in parts(w, 'winds'):
        if p.has('flute', 'oboe', 'english_horn', 'bassoon', 'clarinet', 'piccolo') and not p.has('pan_flute', 'bansuri'):
            for a, b in _glides(p):
                if abs(a.midi - b.midi) > max(2.5, p.ins.slide): yield Hit(a.beat, (p.name,), f"{p.title()} 从 {nn(a.midi)} 滑到 {nn(b.midi)}：按键乐器中间是一级一级的")


@rule("brass_leap", "铜管快速大跳", "classical romantic film jazz", "应当", "小号、圆号、长号、大号连续两次以上在 0.2 秒内跳小七度以上：嘴唇找不准", fix="分给两件乐器，或在中间填分解和弦音", source="Adler", exceptions="独奏炫技用 allow",
      bad=dict(tempo=120, a=T("[C4 C5 D4 D5] [E4 E5 F4 F5] . .", "trumpet")), good=dict(tempo=100, a=T("C4 [G4 C5] E5 .", "trumpet")))
def _(w):
    for p in parts(w, 'brass'):
        for r in p.runs(lambda a, b: b.t - a.t < .2 and abs(a.notes[-1].midi - b.notes[-1].midi) >= 10, 3): yield Hit(r[0].beat, (p.name,), f"{p.title()} 连续 {len(r) - 1} 次七度、八度以上的大跳：{many(g.notes[-1] for g in r[:5])}")


@rule("low_brass_agility", "低音铜管写得太快", "classical counterpoint romantic film jazz", "应当", "大号、低音长号、低音大管，或圆号 E3 以下，连续八个以上不同的音快过每秒 7 个：管子长、反应慢，听起来是一串咕噜", fix="快速音型交给大管、大提琴，低音铜管只点骨干音", source="Adler", exceptions="大号协奏曲式独奏用 allow",
      bad=dict(tempo=140, tu=T("[C2 E2 G2 E2] [C2 E2 G2 E2] [C2 E2 G2 E2] [C2~ E2~ G2~ E2]", "tuba")), good=dict(tempo=140, tu=T("C2 G2 C2 G1", "tuba")))
def _(w):
    for p in parts(w, 'brass', 'winds'):
        if not p.has('tuba', 'bass_trombone', 'contrabassoon', 'french_horn'): continue
        top = 52 if p.has('french_horn') else 127
        for r in p.runs(lambda a, b: a.notes[0].midi != b.notes[0].midi and b.t - a.t < 1 / 7 - 1e-3 and max(a.notes[0].midi, b.notes[0].midi) < top, 8): yield Hit(r[0].beat, (p.name,), f"{p.title()} 连续 {len(r)} 个低音，每秒 {(len(r) - 1) / (r[-1].t - r[0].t):.0f} 个")


@rule("trill_brass", "拉管上写了颤音", "classical romantic film", "应当", "长号没有活塞，G4 以下的颤音做不出来（以上可用唇颤音）；大号低音区同样不灵", fix="改成长音 {swell}，或交给木管、小号", source="Adler", bad=dict(a=T("C3{trill} - - -", "trombone")), good=[dict(a=T("C5{trill} - - -", "trumpet")), dict(a=T("Bb4{trill} - - -", "trombone"))])
def _(w): return (Hit(n.beat, (p.name,), f"{p.title()} 在 {nn(n.midi)} 上的颤音拉管做不出来") for p in parts(w, 'brass') if p.has('trombone', 'tuba') for n in p.notes if n.marks and 'trill' in marks(n) and n.midi < (67 if p.has('trombone') else 46))


@rule("wind_poly", "一支管乐同时吹两个音", LIVE, "必须", "单音乐器、单人的一轨里同时响着两个以上的音", fix="拆成几轨，或写 players=音数（声部齐奏）", source="乐器构造", exceptions="笙、口琴、手风琴、风笛本来就能；复音技法用 allow",
      bad=dict(fl=T("(C5 E5 G5) - (D5 F5 A5) -", "flute")), good=[dict(fl1=T("G5 - A5 -", "flute"), fl2=T("E5 - F5 -", "flute")), dict(fl=T("(E5 G5) - (F5 A5) -", "flute", players=2))])
def _(w):
    def go():
        for p in persons(w, 'winds', 'brass', 'voice'):
            if not p.ins.mono or p.section and p.n < 2: continue
            for g in p.groups:
                h = {round(n.midi) for n in _held(p, g, .15)}
                if len(h) > max(1, p.n): yield Hit(g.beat, (p.name,), f"{p.title()} 是单音乐器，{'一个人' if p.n < 2 else f'{p.n} 个人'}同时要 {len(h)} 个音 {many(sorted(h))}")
    return bars(w, go())


# ═════════════ 演奏法与乐器 ═════════════
def _misfit(w, soft):
    """做不做得到由 perform.misfit 一处判定；soft：只是没效果或张冠李戴的，另列"""
    from ..perform import ARTS, misfit
    for p in parts(w):
        for n in p.notes:
            for k, why, how in misfit(n.marks, p.ins) if n.marks else ():
                if soft == (ARTS[k].need == 'touch' or p.fam in ARTS[k].fam and bool(ARTS[k].only)): yield Hit(n.beat, (p.name,), f"{p.name} 的 {nn(n.midi)}：{why}；{how}")


@rule("art_impossible", "这件乐器做不出这个演奏法", LIVE, "必须", "演奏法要的本事乐器没有：衰减的乐器（钢琴、弹拨、打击）在一个音里渐强，音高固定的乐器揉、弯、滑，或把弓弦、拨弦、管乐各自的动作写到别族乐器上",
      fix="照提示换成能做的：衰减乐器用滚奏、震音、轮指来渐强；固定音高用倚音、颤音", source="发声原理；perform.ARTS", exceptions="把乐器当采样素材用时整轨写 idiom=\"electronic\"",
      bad=[dict(k=T("C4{swell} - - -", "piano")), dict(k=T("C4{vib 5 50} D4{bend 2} E4 -", "piano")), dict(a=T("C5{pizz} D5{col_legno} E5 -", "flute")), dict(h=T("C5{vib} - - -", "harp"))],
      good=[dict(k=T("C4{tremolo; cresc} - - -", "piano")), dict(k=T("C4{trill} D4{grace} E4 -", "piano")), dict(a=T("C5{pizz} D5{pizz} E5{swell} -", "violin")), dict(g=T("E4{vib 5 20} D4{bend 1} E4 -", "nylon_guitar"))])
def _(w): return bars(w, _misfit(w, False))


@rule("art_borrowed", "演奏法没有效果或张冠李戴", LIVE, "应当", "羽管键琴、管风琴、风笛写了重音、突强（按多重都一样响）；或把琵琶的轮指、古筝的摇指、古琴的吟猱写给别的乐器", fix="无力度的键盘靠时值长短、装饰音、加声部做轻重；民乐换成这件乐器自己的技法", source="Adler；《民族管弦乐法》", exceptions="现代作品有意借用时用 allow",
      bad=[dict(a=T("C5{accent} D5 E5{sfz} F5 | G5 F5 E5 D5", "harpsichord")), dict(idiom="chinese", key="D gong", a=T("A4{yaozhi} - - -", "pipa"))], good=[dict(a=T("C5 D5 E5{stacc} F5 | G5{turn_up} F5 E5 D5", "harpsichord")), dict(idiom="chinese", key="D gong", a=T("A4{lunzhi} - - -", "pipa"))])
def _(w): return bars(w, _misfit(w, True))


@rule("roll_too_short", "轮指、摇指的音太短", "chinese", "应当", "写了轮指、摇指而音长不到 0.35 秒，凑不满一轮五指，听起来只是糊", fix="改单弹，或把音写到半秒以上", source="琵琶教材", exceptions="半轮（三指）",
      bad=dict(key="D gong", tempo=120, a=T("[A4{lunzhi} B4{lunzhi} A4{lunzhi} F#4{lunzhi}] E4 - -", "pipa")), good=dict(key="D gong", tempo=80, a=T("A4{lunzhi} - F#4{lunzhi} -", "pipa")))
def _(w): return bars(w, (Hit(n.beat, (p.name,), f"{p.title()} 的 {nn(n.midi)} 只有 {p.dur(n):.2f} 秒，一轮都凑不满") for p in parts(w, 'plucked') for n in p.notes if n.marks and p.dur(n) < .35 and {'lunzhi', 'yaozhi'} & set(marks(n))))


@rule("dizi_chromatic", "无键管乐连续快速半音", "chinese", "应当", "竹笛、箫、传统唢呐没有半音键：连续四个以上半音进行、每个不到 0.25 秒，半孔按不准", fix="改用调内的音，或换一支调合适的笛子，或交给加键乐器", source="香港中乐团《编制及音域》", exceptions="加键唢呐、新笛用 allow；滑音奏出来的半音",
      bad=dict(key="D gong", tempo=120, a=T("[D5 D#5 E5 F5] [F#5 G5 G#5 A5] . .", "dizi")), good=dict(key="D gong", tempo=120, a=T("[D5 E5 F#5 A5] [B5 A5 F#5 E5] D5 .", "dizi")))
def _(w):
    for p in parts(w, 'winds'):
        if p.has('dizi', 'xiao', 'suona', 'guanzi', 'bangdi', 'qudi'):
            for r in p.runs(lambda a, b: .5 < abs(a.notes[0].midi - b.notes[0].midi) < 1.5 and b.t - a.t < .25, 4): yield Hit(r[0].beat, (p.name,), f"{p.title()} 连续 {len(r)} 个快速半音：{many(g.notes[0] for g in r[:6])}")


@rule("mute_change", "弱音器来不及装", "classical romantic jazz film", "应当", "铜管、弓弦的 mute 音与不加弱音器的音之间不到 1.5 秒空隙", fix="在换音器前后留一两小节休止，或分成两轨（一半人加、一半人不加）", source="Adler", exceptions="圆号用手塞、plunger 一类用手开合的可以马上换",
      bad=dict(tempo=120, a=T("C5 D5{mute} E5 F5{mute}", "trumpet")), good=dict(tempo=120, a=T("C5 D5 E5 . | . . . . | C5{mute} D5{mute} E5{mute} .", "trumpet")))
def _(w):
    for p in parts(w, 'brass', 'bowed'):
        if p.has('french_horn') or not any(n.marks and 'mute' in marks(n) for n in p.notes): continue
        f = lambda g: 'mute' in marks(g.notes[0])
        yield from bars(w, (Hit(b.beat, (p.name,), f"{p.title()} {'装' if f(b) else '卸'}弱音器只有 {max(0, b.t - a.t - a.dur):.1f} 秒") for a, b in zip(p.groups, p.groups[1:]) if f(a) != f(b) and b.t - a.t - a.dur < 1.5))


@rule("pizz_arco", "拨奏弓奏换得太快", ORCH + " modal", "应当", "同一件弓弦乐 pizz 与弓奏相邻，中间没有 0.2 秒空当：手指要把弓握好或腾出来", fix="中间留一个八分休止，或一半人拨、一半人拉", source="Adler", exceptions="左手拨弦用 allow；弓奏的最后一个音很短时由它让出时间",
      bad=dict(tempo=120, a=T("[C5{pizz} D5] [E5{pizz} F5] G5 .", "violin")), good=dict(tempo=120, a=T("C5{pizz} D5{pizz} . . | E5 F5 G5 .", "violin")))
def _(w):
    for p in parts(w, 'bowed'):
        if p.section or not any(n.marks and 'pizz' in marks(n) for n in p.notes): continue
        f = lambda g: bool({'pizz', 'snap_pizz'} & set(marks(g.notes[0])))
        yield from bars(w, (Hit(b.beat, (p.name,), f"{p.title()} 从{'弓奏' if f(b) else '拨奏'}换到{'拨奏' if f(b) else '弓奏'}没有空当") for a, b in zip(p.groups, p.groups[1:]) if f(a) != f(b) and b.t - a.t - (0 if f(a) else a.dur) < .2))


@rule("pizz_speed", "拨奏太快", ORCH + " modal", "应当", "连续八个以上的拨奏快过手指：小提琴、中提琴每秒 8 个，大提琴 6 个，低音提琴 5 个", fix="放慢，或两组轮流，或改 {spiccato}", source="Adler", exceptions="爵士低音提琴独奏不查",
      bad=dict(tempo=140, b=T("[E2{pizz} F2{pizz} G2{pizz} A2{pizz}] [B2{pizz} A2{pizz} G2{pizz} F2{pizz}] E2{pizz} .", "contrabass")), good=dict(tempo=120, b=T("E2{pizz} . B2{pizz} .", "contrabass")))
def _(w):
    for p in parts(w, 'bowed'):
        if not any(n.marks and 'pizz' in marks(n) for n in p.notes): continue
        lim = 5 if p.has('contrabass') else 6 if p.has('cello') else 8
        for r in p.runs(lambda a, b: 'pizz' in marks(a.notes[0]) and 'pizz' in marks(b.notes[0]) and b.t - a.t < 1 / lim - 1e-3, 8): yield Hit(r[0].beat, (p.name,), f"{p.title()} 连续 {len(r)} 个拨奏，每秒 {1 / (r[1].t - r[0].t):.0f} 个，上限约 {lim}")


@rule("baroque_trill_start", "巴洛克终止颤音从本音起", "counterpoint", "应当", "终止处属音上的长颤音（一拍以上）从本音起奏：巴洛克的颤音从上方音起，那个倚音才是它的重量", fix="写 {trill start=upper}，末尾接下邻音收", source="C. P. E. Bach《试论》；J. S. Bach《装饰音表》(1720)", exceptions="前一个音已经是上方邻音而且连着进来",
      bad=dict(a=T("D5{trill} - - [C5 D5] | C5 - - -", "harpsichord")), good=dict(a=T("D5{trill start=upper} - - [C5 D5] | C5 - - -", "harpsichord")))
def _(w):
    for p in parts(w):
        for n in p.notes:
            m = marks(n).get('trill') if n.marks else None
            if m and m.get('start', 'main') == 'main' and n.dur >= 1 and not (n.prev and 0 < n.prev.midi - n.midi <= 2 and n.prev.slur) and n.next and w.on_beat(n.beat): yield Hit(n.beat, (p.name,), f"{p.title()} 的 {nn(n.midi)} 长颤音从本音起；巴洛克从上方音起")


# ═════════════ 人声与合唱 ═════════════
SATB = {'女高音': (60, 81), '女低音': (53, 76), '男高音': (48, 69), '男低音': (38, 64)}      # 合唱团唱得到的宽限（巴赫众赞歌实际用到的范围）；舒服的范围见 instruments 的 choir_*
OWN = {'choir_soprano': '女高音', 'choir_alto': '女低音', 'choir_tenor': '男高音', 'choir_bass': '男低音'}
VOICE_NAME = {'女高音': r'女高|^sop|^s$|^s\d$|soprano', '女低音': r'女低|女中|^alto?|^a$|^a\d$|mezzo', '男高音': r'男高|^ten|^t$|^t\d$|tenor', '男低音': r'男低|男中|^bass?|^b$|^b\d$|bari'}


def _voices(w):
    """合唱线 → (线, 声部名)"""
    out = []
    for p in parts(w, 'voice', 'choir'):
        for l in p.lines:
            v = OWN.get(p.key) or next((k for k, r in VOICE_NAME.items() if re.search(r, l.name, re.I)), None)
            if v: out.append((l, v))
    return out


def _choir(w, a, b):
    vs = _voices(w)
    if len({v for _, v in vs}) < 2: return
    for l, v in vs:
        lo, hi = SATB[v]
        for n in l.notes:
            d = max(lo - n.midi, n.midi - hi)
            if a < d <= b: yield Hit(n.beat, (l.of or l.name,), f"{v} {nn(n.midi)} 出了合唱音域 {nn(lo)}–{nn(hi)}")


@rule("choir_range", "合唱声部超出音域", LIVE, "必须", "合唱按声部：女高音 C4–A5、女低音 F3–E5、男高音 C3–A4、男低音 D2–E4，超出两个半音以上", fix="移调，或把越界的音换给相邻声部", source="Kostka/Payne/Almén；Adler", exceptions="职业合唱团（女高到 C6、男低到 C2）用 allow；独唱用 soprano_voice 一类的声种音源，按独唱音域查",
      bad=dict(sop=T("C5 E5 A5 C6", "choir_aahs"), bass=T("C3 A2 F2 B1", "choir_aahs")), good=dict(sop=T("C5 E5 F5 E5", "choir_aahs"), bass=T("C3 A2 F2 C3", "choir_aahs")))
def _(w): return bars(w, _choir(w, 2, 99))


@rule("choir_range_edge", "合唱声部贴着音域边", LIVE, "应当", "合唱声部超出上述音域一到两个半音", fix="移低（高）一个调，或让这个音短一些", source="Kostka/Payne/Almén", exceptions="训练有素的合唱团；一带而过的短音",
      bad=dict(sop=T("C5 E5 Bb5 -", "choir_aahs"), bass=T("C3 A2 F2 C3", "choir_aahs")), good=dict(sop=T("C5 E5 F5 E5", "choir_aahs"), bass=T("C3 A2 F2 C3", "choir_aahs")))
def _(w): return bars(w, _choir(w, 0, 2))


@rule("choir_spacing", "合唱上三声部拉得太开", "classical", "应当", "女高音与女低音、女低音与男高音之间超过一个八度，持续超过一拍", fix="把内声部换到近一点的和弦音", source="Kostka/Payne/Almén；AP 乐理评分标准", exceptions="男高音与男低音之间不限；一拍以内的；复调里各声部独立进出时不查（帕莱斯特里那常拉到十二度）",
      bad=dict(s=T("G5 - - -", "choir_aahs"), a=T("E4 - - -", "choir_aahs"), t=T("C4 - - -", "choir_aahs"), b=T("C3 - - -", "choir_aahs")), good=dict(s=T("C5 - - -", "choir_aahs"), a=T("G4 - - -", "choir_aahs"), t=T("E4 - - -", "choir_aahs"), b=T("C3 - - -", "choir_aahs")))
def _(w):
    v = {}
    for l, k in _voices(w): v.setdefault(k, l)
    if len(v) < 4: return
    def go():
        for a, b in (('女高音', '女低音'), ('女低音', '男高音')):
            for t in sorted({n.beat for l in (v[a], v[b]) for n in l.notes}):
                x, y = v[a].at(t), v[b].at(t)
                if x and y and x.midi - y.midi > 12 and min(x.end, y.end) - t > 1.01: yield Hit(t, (v[a].name, v[b].name), f"{a} {nn(x.midi)} 与{b} {nn(y.midi)} 相距 {x.midi - y.midi:.0f} 个半音，超过八度")
    return bars(w, go())


# ═════════════ 演奏者的水平（brief.level） ═════════════
SKILL = {'业余': (.6, 0, 12), '学生': (.85, .5, 14)}                 # (手速占职业的几成, 高音能到最佳音区上沿与职业上限之间的几成, 键盘一只手张开几个半音)；经验值，没有权威出处
FAST = {'keys': 14, 'harpsichord': 14, 'organ': 12, 'bellows': 11, 'bowed': 13, 'winds': 13, 'brass': 10, 'plucked': 10, 'bass': 9, 'mallet': 11, 'voice': 8}      # 职业演奏者连续换音每秒几个（经验值）
_L = lambda x, **k: dict(use="演出", length=9.6, feel="安静", avoid=[], level=x, **k)


@rule("brief_level", "对这个水平的人太难", LIVE, "应当", "brief.level 写了业余或学生时：弓弦、管乐、人声的高音高出这个水平稳当的音区；连续八个以上换音太快；键盘一只手张得太开（业余八度、学生九度）；业余弓弦的双音里没有空弦",
      fix="移低八度、减慢或删音，和弦加 {arp} 或去掉重复音；对方确实能奏就把 level 改高", source="经验界限：按职业的手速与音域打折（业余六成、学生八成半），没有权威出处", exceptions="level 是职业或没写时不查，由各乐器的“必须”规则把关；短促的装饰音；一群人齐奏时双音可以分奏",
      bad=[dict(form="A:4", a=T("C5 E5 G6 A6", "violin"), brief=_L("业余")), dict(form="A:4", tempo=150, a=T("[C4 D4 E4 F4] [G4 A4 B4 C5] [B4 A4 G4 F4] C4", "piano"), brief=_L("业余")), dict(form="A:4", k=T("(C3 E4 G4 D6) - - -", "piano", role="chords"), brief=_L("学生"))],
      good=[dict(form="A:4", a=T("C5 E5 G5 A5", "violin"), brief=_L("业余")), dict(form="A:4", tempo=100, a=T("[C4 D4 E4 F4] [G4 A4 B4 C5] [B4 A4 G4 F4] C4", "piano"), brief=_L("学生")), dict(form="A:4", tempo=150, a=T("[C5 D5 E5 F5] [G5 A5 B5 C6] [B5 A5 G5 F5] C5", "violin"), brief=_L("职业"))])
def _(w):
    lv = (w.brief or {}).get('level')
    if lv not in SKILL: return
    k, up, span = SKILL[lv]

    def go():
        for p in persons(w):
            i = p.ins
            if p.fam in ('bowed', 'winds', 'brass', 'voice'):
                top = i.best_hi + (i.hi - i.best_hi) * up
                for n in p.notes:
                    if n.midi > top + .5 and p.dur(n) > .1 and not (n.marks and 'harmonic' in marks(n)): yield Hit(n.beat, (p.name,), f"{p.title()} 的 {nn(n.midi)} 对{lv}太高，稳当的上限约 {nn(top)}")
            lim = FAST.get(p.fam, 99) * k
            for r in p.runs(lambda a, b: a.notes[-1].midi != b.notes[-1].midi and b.t - a.t < 1 / lim - 1e-3, 8):
                yield Hit(r[0].beat, (p.name,), f"{p.title()} 连着 {len(r)} 个音，每秒 {(len(r) - 1) / (r[-1].t - r[0].t):.1f} 个；{lv}大约到 {lim:.0f} 个")
            for g in p.groups:
                ps = sorted({round(n.midi) for n in g.notes})
                if len(ps) < 2 or any(n.marks and BROKEN & set(marks(n)) for n in g.notes): continue
                if _keys(p) and p.fam != 'organ' and p.n < 2 and len(ps) > 2 and not pl.hands(ps, span): yield Hit(g.beat, (p.name,), f"{p.title()} 的 {many(ps)}：总有一只手要张开{'八' if span == 12 else '九'}度以上，对{lv}太宽")
                if lv == '业余' and bowed(p) and not set(ps) & set(i.strings): yield Hit(g.beat, (p.name,), f"{p.title()} 的双音 {many(ps)} 里没有空弦，业余很难按准")
    return bars(w, go())


# ═════════════ 音区分工与平衡 ═════════════
LIL = {1: 52, 2: 51, 3: 48, 4: 46, 5: 46, 6: 47, 7: 34, 8: 43, 9: 41, 10: 41, 11: 41}      # 音程半音数 → 下方音最低可到


def timeline(w):
    """全体有音高的声音逐段的纵剖面 [(起, 止, [(音, 线)…由低到高])]，只算一次"""
    c = w.__dict__.get('_orch_slices')
    if c is None:
        ev = [(n.beat, 1, i, n) for i, n in enumerate(n for l in w.lines if not l.drums for n in l.notes)]
        ev += [(n.end, 0, i, n) for _, _, i, n in ev]; ev.sort(key=lambda e: (round(e[0], 4), e[1], e[2])); on, c, last = {}, [], None
        for t, k, i, n in ev:
            if last is not None and t - last > 1e-3 and on: c.append((last, t, sorted(on.values(), key=lambda n: n.midi)))
            if k: on[i] = n
            else: on.pop(i, None)
            last = t
        w._orch_slices = c
    return c


def claimed(w, *kinds):
    """声明了这些主张的时段 [(起, 止)]"""
    return [(0.0, w.end) if x == '*' else (w.song.barb[a], w.song.barb[b]) for _, x, a, b, *_ in core.claimed(w, *kinds)]


@rule("low_interval", "低音区音程太窄", " ".join(i for i in IDIOMS if i not in ("raga", "maqam", "gamelan")), "应当", "把低音轨和各声部合起来看，最低两个音之间的音程低于通用下限（小二 E3、大二 Eb3、小三 C3、大三与纯四 Bb2、三全音 B2、小六 G2、大六与七度 F2、纯五 Bb1）再低两个半音以上（四度、五度放宽到四个；六度、七度放宽到八个，因为根音在低音时 C2–Bb2 这样的壳排列照样清楚），占全曲两成以上，或一次持续四拍以上：听成一团轰鸣",
      fix="把上面的音移高八度，或低音区只留根音、五度、八度", source="Pease & Pullig 低音程表；临界频带；Rimsky-Korsakov", exceptions="吉他一类拨弦的开放和弦（G2 B2）；印度、阿拉伯、甘美兰的旋律本来就贴着持续音走，不查；有意要浑厚的低音铜管、低弦（《莱茵的黄金》前奏）用 allow；两音同响不足半秒的（行走低音的经过音）；声明了 cluster、beating 的地方",
      bad=dict(tb=T("(E2 G2) - - - | (F2 A2) - - -", "piano", role="chords")), good=[dict(tb=T("(C3 G3) - - - | (F2 C3) - - -", "piano", role="chords")), dict(idiom="jazz", tb=T("(C2 Bb2) - - - | (C2 A2) - - -", "piano", role="chords")), dict(idiom="atonal", key="C chromatic", tb=T("(C3 C#3 D3) - - -", "piano", role="chords"), claims=[("cluster", "A")])], ear="起音")
def _(w):
    tot, muddy, cur = 0.0, [], None; free = claimed(w, "cluster", "beating")
    for a, b, ns in timeline(w):
        ns = [n for n in ns if n.line.role not in ('fx', 'texture')]; tot += b - a; hit = None
        if len(ns) > 1:
            iv = round(ns[1].midi - ns[0].midi)
            if iv in LIL and not (ns[0].line.family == ns[1].line.family == 'plucked' and ns[0].line.of == ns[1].line.of) and ns[0].midi < LIL[iv] - (1.5 if iv < 5 else 3.5 if iv < 8 else 7.5) and (w.scope is None or ns[0].line.idiom in w.scope) \
                    and sec(w, min(ns[0].end, ns[1].end)) - sec(w, max(ns[0].beat, ns[1].beat)) >= .5 and not any(x - 1e-3 <= a < y for x, y in free): hit = (ns[0], ns[1])
        if hit and cur and abs(cur[1] - a) < 1e-3: cur[1] = b
        elif hit: cur = [a, b, hit]; muddy.append(cur)
        else: cur = None
    m = sum(b - a for a, b, _ in muddy); other = {(k, w.bar_of(t)) for k, t in told(w, "comp_low_clash")}       # 和弦轨压进低音区的，由那一条说
    yield from bars(w, (Hit(a, tuple(dict.fromkeys((x.line.of or x.line.name, y.line.of or y.line.name))), f"{nn(x.midi)} 与 {nn(y.midi)} 只隔 {y.midi - x.midi:.0f} 个半音，在这么低的地方听不清两个音")
                        for a, b, (x, y) in muddy if (b - a >= 4 - 1e-3 or m > .2 * tot and b - a >= .5) and not {(x.line.of or x.line.name, w.bar_of(a)), (y.line.of or y.line.name, w.bar_of(a))} & other))


WEIGHT = {'trumpet': 1, 'trombone': 1, 'tuba': 1, 'french_horn': .5}
def _tunes(w):
    """各段是谁在唱旋律 → [(起, 止, 线)]：唱着声明过的 hook 的那条；没有就是主旋律线，除非别的旋律、对位线这时比它高、又不比它轻（主奏改唱对句，主题交给了别人）"""
    said = [t for *_, t in hooks(w)]; out = []
    for a, b in [(s[1], s[2]) for s in w.sections] or [(0.0, w.end)]:
        c = {l: ns for l in w.mono('lead', 'voice', 'counter') if len(ns := [n for n in l.notes if a - 1e-6 <= n.beat < b - 1e-6]) > 2 and sum(n.dur for n in ns) >= .25 * (b - a)}
        if w.melody and w.melody not in c and (ns := [n for n in w.melody.notes if a - 1e-6 <= n.beat < b - 1e-6]): c[w.melody] = ns
        mean = lambda l, f: sum(f(n) * n.dur for n in c[l]) / sum(n.dur for n in c[l])
        l = next((l for t in said for l in c if any(match(l, t, n.i, True) == len(t) for n in c[l])), None)
        if l is None and w.melody in c: l = max((x for x in c if x is w.melody or mean(x, lambda n: n.vel) >= mean(w.melody, lambda n: n.vel) - .02), key=lambda x: mean(x, lambda n: n.midi))
        if l is not None: out.append((a, b, l))
    return out


def _weight(p): return 1.0 if p.section and p.fam == 'bowed' else p.n * (next((v for k, v in WEIGHT.items() if k in p.key), None) or .25)      # 弦乐一个声部算 1，不管写了几个人


@rule("melody_buried", "强奏时旋律压不过伴奏", "classical romantic film", "应当", "里姆斯基-科萨科夫的强奏比重（小号、长号、大号 1，圆号 ½，木管 ¼，弦乐一个声部 1，独奏弦乐 ¼）：同音区里伴奏总重超过旋律的两倍半，而旋律上方还有别的音盖着，或伴奏贴在旋律一个四度以内",
      fix="加倍旋律（同度或八度），或把伴奏降一档力度、移开音区，或把旋律交给更强的乐器", source="Rimsky-Korsakov《配器法原理》", exceptions="弱奏时各管乐大致等重，不查；旋律独自在最上方、与伴奏隔开四度以上；主奏改唱对句、主题交给了别人的段落，看的是正在唱主题的那条；连着四个音以上同度或八度跟着旋律走的，那几个音里是加厚，不算伴奏",
      bad=[dict(fl=T("E5 - D5 -", "flute", vel=.85), tp=T("(G4 C5) - (G4 B4) -", "trumpet", vel=.85, role="chords", players=2), tb=T("(C4 A4) - (B3 F4) -", "trombone", vel=.85, role="chords", players=2)),
           dict(vn=T("E5 D5 C5 D5 | E5 F5 E5 D5", "violin", vel=.85), v1=T("E5 B4 C5 B4 | G4 A4 E5 B4", "violin", vel=.85, role="counter", players=8), vc=T("C3 - G2 - | C3 - G2 -", "cello", vel=.85, role="bass"))],
      good=[dict(tp=T("E5 - D5 -", "trumpet", vel=.85), hn=T("(G4 C5) - (G4 B4) -", "french_horn", vel=.85, role="chords", players=2), tu=T("C2 - G1 -", "tuba", vel=.85, role="bass")),
            dict(vn=T("E5 D5 C5 D5 | E5 F5 G5 - | A5 G5 F5 E5 | D5 - C5 -", "violin", vel=.85), v1=T("E5 D5 C5 D5 | E5 F5 G5 - | . . . . | . . . .", "violin", vel=.85, role="counter", players=8), vc=T("C3 - G2 - | C3 - E3 - | F3 - A2 - | G2 - C3 -", "cello", vel=.85, role="bass")),
            dict(form="A:2 B:2", hn=T("C4 D4 E4 F4 | G4 - E4 - | E4 D4 E4 D4 | C4 - B3 -", "french_horn", vel=.8), v1=T(". . . . | . . . . | G4 A4 B4 C5 | D5 - G4 -", "violin", vel=.85, role="counter", players=8), va=T("C4 - - - | C4 - - - | (C4 E4) - - - | (D4 G4) - - -", "viola", vel=.8, role="chords", players=6), vc=T("C3 - G2 - | C3 - E3 - | C3 - A2 - | G2 - C3 -", "cello", vel=.8, role="bass"))])
def _(w):
    ps = parts(w); bad, tot = [], 0.0
    if len(ps) < 3: return
    for a, b, line in _tunes(w):
        mel = [n for n in line.notes if a - 1e-6 <= n.beat < b - 1e-6]; L = next((p for p in ps if line in p.lines), None)
        if L is None: continue
        def follows(l):                                                  # 跟着旋律走（同度或八度）的那几个音：这一段八成以上，或连着四个以上；和声里偶尔碰上的不算
            hit = [bool((m := l.at(n.beat)) and round(m.midi - n.midi) % 12 == 0 and abs(m.midi - n.midi) <= 24 and abs(m.beat - n.beat) < .05) for n in mel]
            if sum(hit) >= .8 * len(mel): return set(range(len(mel)))
            cut = [-1, *(i for i, h in enumerate(hit) if not h), len(mel)]; return {i for x, y in zip(cut, cut[1:]) if y - x > 4 for i in range(x + 1, y)}
        dbl = {id(p): set(range(len(mel))) if p is L else set().union(*map(follows, p.lines)) for p in ps}
        for i, n in enumerate(mel):
            tot += n.dur
            if n.vel < .7: continue
            W, A, above = 0.0, 0.0, False
            for p in ps:
                ns = [m for l in p.lines if (m := l.at(n.beat))]
                if not ns: continue
                if i in dbl[id(p)]: W += _weight(p)
                elif near := [m for m in ns if abs(m.midi - n.midi) <= 7 and m.vel >= n.vel - .12]: A += _weight(p) if p.n > 1 or p.section else _weight(p) * len(near); above |= any(m.midi > n.midi - 5.5 for m in near)
            if A > 2.5 * W and above: bad.append((n, W, A, L))
    if sum(n.dur for n, *_ in bad) > .3 * tot: n, W, A, L = bad[0]; yield Hit(n.beat, (L.name,), f"{L.title()} 的旋律分量约 {W:g}（一支小号算 1），同音区的伴奏有 {A:g}，强奏时会被盖住")


@rule("register_gap", "全奏中间空了一大段", "classical romantic film", "应当", "五个以上声部强奏，相邻两音之间空着 19 个半音以上，持续一小节以上，空洞在 G2 以上：上下两头像两支不相干的乐队", fix="把和声中音给中提琴、圆号、大管填进去", source="Rimsky-Korsakov《配器法原理》", exceptions="有意的空旷音响（短笛配大管）用 allow；弱奏",
      bad=dict(a=T("C7 - - -", "piccolo", vel=.85), b=T("E6 - - -", "flute", vel=.85), c=T("C6 - - -", "flute", vel=.85), d=T("G2 - - -", "cello", vel=.85), e=T("C2 - - -", "contrabass", vel=.85)),
      good=dict(a=T("C6 - - -", "violin", vel=.85), b=T("G5 - - -", "clarinet", vel=.85), c=T("(E4 C5) - - -", "viola", vel=.85), d=T("G3 - - -", "cello", vel=.85), e=T("C2 - - -", "contrabass", vel=.85)), ear="起音")
def _(w):
    cur = None
    for a, b, ns in timeline(w):
        gap = next(((x, y) for x, y in zip(ns, ns[1:]) if y.midi - x.midi > 19 and x.midi >= 43), None) if len({n.line.of or n.line.name for n in ns}) >= 5 and min(n.vel for n in ns) >= .7 else None
        if not gap: cur = None; continue
        if cur and abs(cur[1] - a) < 1e-3: cur[1] = b
        else: cur = [a, b, False]
        if not cur[2] and cur[1] - cur[0] >= w.meter_at(cur[0]).bar - 1e-3: cur[2] = True; yield Hit(cur[0], tuple(dict.fromkeys(n.line.of or n.line.name for n in gap)), f"{nn(gap[0].midi)} 到 {nn(gap[1].midi)} 之间没有人，空了 {gap[1].midi - gap[0].midi:.0f} 个半音")


@rule("tutti_fatigue", "一直是全奏", "classical romantic film chinese", "应当", "八件以上乐器、一分钟以上的曲子，八成以上的轨同时在响的时间超过一半：没有轻重厚薄，高潮也不会响", fix="先减层：旋律交给一件乐器，伴奏留弱奏弦乐；把全奏留给两三处", source="Rimsky-Korsakov《配器法原理》（配器的经济）", exceptions="进行曲、众赞歌等一分钟以内的短曲",
      bad=dict(tempo=60, **{k: T(("C%d - - - | D%d - - - | " % (o, o) * 9).rstrip(' |'), i) for k, i, o in (('vn', 'violin', 5), ('fl', 'flute', 5), ('ob', 'oboe', 5), ('cl', 'clarinet', 4), ('tp', 'trumpet', 4), ('hn', 'french_horn', 3), ('vc', 'cello', 3), ('cb', 'contrabass', 2))}),
      good=dict(tempo=60, **{k: T((("C%d - - - | D%d - - - | " % (o, o) * (9 if n < 3 else 2)) + (". . . . | " * (0 if n < 3 else 14))).rstrip(' |'), i) for n, (k, i, o) in enumerate((('vn', 'violin', 5), ('va', 'viola', 4), ('vc', 'cello', 3), ('fl', 'flute', 5), ('ob', 'oboe', 5), ('cl', 'clarinet', 4), ('tp', 'trumpet', 4), ('hn', 'french_horn', 3), ('cb', 'contrabass', 2)))}))
def _(w):
    names = {l.of or l.name for l in w.lines if l.notes and not l.drums}
    if len(names) < 8 or sec(w, w.end) < 60: return
    full = sum(b - a for a, b, ns in timeline(w) if len({n.line.of or n.line.name for n in ns}) >= .8 * len(names))
    if full > .5 * w.end: yield Hit(None, (), f"{len(names)} 件乐器有 {full / w.end:.0%} 的时间全在响")


@rule("section_of_two", "两把同样的弦乐齐奏", "classical romantic film", "建议", "弦乐两个人齐奏同一条旋律：音准差一点就打架，比一个人和三个人都难听", fix="改成一个人，或三个人以上，或让一人移高（低）八度", source="Adler",
      bad=dict(a=T("C5 D5 E5 D5 | C5 - - -", "violin", players=2)), good=dict(a=T("C5 D5 E5 D5 | C5 - - -", "violin", players=6)))
def _(w): return (Hit(p.notes[0].beat, (p.name,), f"{p.title()} 只有两个人齐奏") for p in parts(w, 'bowed') if p.n == 2 and sum(len(g.notes) == 1 for g in p.groups) > .7 * len(p.groups))


# ═════════════ 主张 ═════════════
def _seg(w, name, a, b):
    ls = [l for l in w.lines if name in (l.of, l.name) and not l.drums]
    if not ls:
        from ..grid import YueError
        raise YueError(f"主张里的轨“{name}”不存在；有 {'、'.join(dict.fromkeys(l.of or l.name for l in w.lines))}")
    return sorted((n for l in ls for n in l.notes if a - 1e-6 <= n.beat < b - 1e-6), key=lambda n: (n.beat, n.midi))


@claim("double", "一轨加倍另一轨：起音相同，音高始终差固定的半音数（0 同度、12 高八度、-12 低八度）",
       bad=dict(vn=("C5 D5 E5 F5", {}), fl=("C6 D6 F6 F6", {}), claims=[("double", "A", "vn", "fl", 12)]), good=dict(vn=("C5 D5 E5 F5", {}), fl=("C6 D6 E6 F6", {}), claims=[("double", "A", "vn", "fl", 12)]),
       of=(REQ, None, "被加倍的轨"), by=(REQ, None, "加倍它的轨"), semis=(0, None, "高几个半音"))
def _(w, a, b, p):
    x, y = _seg(w, p['of'], a, b), _seg(w, p['by'], a, b); have = {round(n.beat, 3): n for n in y}
    if not y: yield Hit(a, (p['by'],), f"{p['by']} 在这里没有音")
    for n in x:
        m = have.pop(round(n.beat, 3), None)
        if y and (m is None or abs(m.midi - n.midi - p['semis']) > .3): yield Hit(n.beat, (p['by'],), f"{p['of']} 是 {nn(n.midi)}，{p['by']} " + (f"是 {nn(m.midi)}，差 {m.midi - n.midi:+g}" if m else "没有同时起音"))
    for t, m in have.items(): yield Hit(m.beat, (p['by'],), f"{p['by']} 多出一个 {nn(m.midi)}")


@claim("layers", "这一段同时在响的轨数（含鼓）始终在 lo 到 hi 之间：用来保证先薄后厚",
       bad=dict(x=("C5 - - -", {}), y=("E4 - - -", {}), z=("C3 - - -", {}), claims=[("layers", "A", 1, 2)]), good=dict(x=("C5 - - -", {}), y=("E4 - - -", {}), claims=[("layers", "A", 1, 2)]),
       lo=(REQ, None, "最少几轨"), hi=(REQ, None, "最多几轨"))
def _(w, a, b, p):
    for i, t in enumerate(w.bars):
        if not a - 1e-6 <= t < b - 1e-6: continue
        e = t + w.meters[i].bar; k = {l.of or l.name for l in w.lines for n in l.notes if n.beat < e - 1e-6 and n.end > t + 1e-6}
        if not p['lo'] <= len(k) <= p['hi']: yield Hit(t, (), f"这一小节有 {len(k)} 轨在响（{'、'.join(sorted(k))}），主张是 {p['lo']}–{p['hi']}")


@claim("open_strings", "这里的每个音都是这件弓弦（弹拨）乐器某根空弦的本音，没有按、没有推；弓拉的，同时的几个音要落在相邻的弦上",
       bad=[dict(vn=T("(E4 A4) - - -", "violin"), claims=[("open_strings", "A", "vn")]), dict(vn=T("(G3 E5) - - -", "violin"), claims=[("open_strings", "A", "vn")]), dict(g=T("G3{harmonic 2} - - -", "nylon_guitar"), claims=[("open_strings", "A", "g")]),
            dict(g=T("G4 - - -", "nylon_guitar"), claims=[("open_strings", "A", "g", dict(harmonics=True))]), dict(g=T("(G3 E4{bend 1}) - - -", "nylon_guitar", role="chords"), claims=[("open_strings", "A", "g")])],
       good=[dict(vn=T("(A4 E5) - G3 -", "violin"), claims=[("open_strings", "A", "vn")]), dict(g=T("(G3 E4) - (E2 B3 E4) -", "nylon_guitar", role="chords"), claims=[("open_strings", "A", "g")]), dict(vn=T("(G3 E5){pizz} - - -", "violin"), claims=[("open_strings", "A", "vn")]),
             dict(g=T("G3{harmonic 2} - (E2 G3){harmonic 3} -", "nylon_guitar", role="chords"), claims=[("open_strings", "A", "g", dict(harmonics=True))])],
       by=(REQ, None, "哪一轨"), harmonics=(False, (True, False), "空弦上的自然泛音也算，写成 {harmonic 几}"), ear="")
def _(w, a, b, p):
    q = next((x for x in parts(w) if x.name == p['by']), None); ns = _seg(w, p['by'], a, b) + ([n for n in q.notes if n.beat < a - 1e-6 and n.off > a + .05] if q is not None else [])          # 前面延进来的音也在这里响着
    if q is None or not q.ins.strings: yield Hit(a, (p['by'],), f"{p['by']} 不是有定弦的乐器"); return
    st = _tuned(w, q); at = {}
    if not ns: yield Hit(a, (p['by'],), f"{p['by']} 在这里没有音")
    for n in ns:
        m = marks(n); s = next((i for i, x in enumerate(st) if abs(x - n.midi) < .3), None); why = "不是空弦"       # 写下的是哪根弦，记号说怎么奏
        if s is not None and 'harmonic' in m and not p['harmonics']: s, why = None, "写了泛音，响的不是空弦的本音；自然泛音也算的话加 harmonics=True"
        if s is not None and {'bend', 'prebend', 'release_bend', 'meend', 'slide_in', 'vib', 'trill'} & set(m): s, why = None, "写了要左手按着才做得出的奏法"
        if s is None: yield Hit(max(n.beat, a), (p['by'],), f"{nn(n.midi)} {why}{'（从前一小节延进来的）' if n.beat < a - 1e-6 else ''}；空弦是 {many(st)}")
        elif q.ins.family == 'bowed' and not {'pizz', 'snap_pizz'} & set(m): at.setdefault(round(n.beat, 3), set()).add(s)
    for t, s in at.items():
        if max(s) - min(s) >= len(s): yield Hit(t, (p['by'],), "同时的空弦不相邻，弓子压不到一起")


@claim("handoff", "旋律从一轨接到另一轨：后者进来时，前者的最后一个音还没断（重叠或首尾相接），接口音程不超过一个八度",
       bad=dict(ob=("C5 D5 . . | . . . .", {}), cl=(". . . . | E5 F5 G5 -", {}), claims=[("handoff", "A", "ob", "cl")]), good=dict(ob=("C5 D5 E5 F5 | G5 . . .", {}), cl=(". . . . | G5 F5 E5 -", {}), claims=[("handoff", "A", "ob", "cl")]),
       frm=(REQ, None, "先奏的轨"), to=(REQ, None, "接过去的轨"))
def _(w, a, b, p):
    x, y = _seg(w, p['frm'], a, b), _seg(w, p['to'], a, b)
    if not x or not y: yield Hit(a, (), f"{p['frm'] if not x else p['to']} 在这里没有音"); return
    f = y[0]; pre = [n for n in x if n.beat <= f.beat + 1e-6]
    if not pre: yield Hit(f.beat, (p['to'],), f"{p['to']} 比 {p['frm']} 先进来"); return
    l = pre[-1]
    if l.end < f.beat - .05: yield Hit(f.beat, (p['frm'], p['to']), f"{p['frm']} 停在第 {l.end:g} 拍，{p['to']} 第 {f.beat:g} 拍才进，中间断了 {f.beat - l.end:g} 拍")
    elif abs(l.midi - f.midi) > 12: yield Hit(f.beat, (p['to'],), f"接口从 {nn(l.midi)} 跳到 {nn(f.midi)}，超过八度，听不出是同一条旋律")
