"""曲子：曲式、调、和弦、速度、轨道 → 每轨的谱面音 SNote。写错一律当场报错；写得可疑的记进 flags，由规则去判。"""
import bisect, difflib, re, zlib
from dataclasses import dataclass, replace
from fractions import Fraction as F
import numpy as np
from .ir import SNote, TempoMap
from .grid import P, Tok, YueError, pat, parse, _emit, parse_marks, note_num, dur_bars
from .meter import Meter, bpm
from . import theory
from .idioms import IDIOM, ROLES
from .lyrics import split as syllables

LEVELS = dict(pppp=.10, ppp=.16, pp=.26, p=.38, mp=.50, mf=.62, f=.75, ff=.87, fff=.96)
SPAN = dict(power=25, spread=33, open=28, drop2=26, drop3=30, drop24=31, shell=24, rootless=24, quartal=29, upper=29, satb=36, so_what=31, block=24)   # 各排列默认占多宽
OWN_SHAPE = {'swell', 'cresc', 'dim', 'fp', 'reverse'}      # 音里自己写了起伏的，就不再跟段落的渐变
LET = 'CDEFGAB'; NATURAL = (0, 2, 4, 5, 7, 9, 11)
STOPS = {'32': [32.], '16': [16.], '8': [8.], '4': [4.], '2': [2.], '1': [1.], '5.33': [16 / 3], '2.67': [8 / 3], '1.6': [1.6], '1.33': [4 / 3], '混合': [2., 4 / 3, 1.]}      # 音栓尺数：8 尺 = 键上的音高，尺数减半高八度；2.67 高十二度，1.6 高十七度


def near(name, options, what):
    opts = [str(o) for o in options]
    c = difflib.get_close_matches(str(name), opts, 3, .4)
    raise YueError(f"没有叫“{name}”的{what}" + (f"，最接近的是 {'、'.join(c)}" if c else f"；可用：{'、'.join(opts[:30])}"))


def _dyncells(s):
    """力度字 → 每小节的 [(力度或 -, 占几格)]"""
    out = []
    for t in s.split('|'):
        ws = re.sub(r"-(?=[^\s@])", '- ', re.sub(r"(?<=[^\s])-", ' -', re.sub(r"\s*([<>])\s*", r"\1", t))).split()
        if not ws: raise YueError(f"力度“{s}”里有一小节是空的；照抄前一段的力度写 -")
        out.append([(m[1], F(m[2] or 1)) for m in (re.fullmatch(r"([^@]+)(?:@(\d+(?:\.\d+)?))?", w) for w in ws) if m])
        if len(out[-1]) != len(ws) or any(w <= 0 for _, w in out[-1]): raise YueError(f"力度“{t.strip()}”认不出，写成 p、mf、\"p<f>mp\"、\"mp - - ff\"、\"p@3 f\"")
    return out


def _pieces(x, y, cuts):
    """折线（同一处两个点 = 忽然变）按 cuts 切开 → [(起, 止, 起值, 止值)]，每一段里是直的"""
    xs = sorted({round(float(q), 9) for q in [*x, *cuts] if cuts[0] - 1e-9 <= q <= cuts[-1] + 1e-9}); f = lambda q: float(np.interp(q, x, y))
    return [(a, b, round(f(a + 1e-7), 6), round(f(b - 1e-7), 6)) for a, b in zip(xs, xs[1:]) if b - a > 1e-6]


def put(letter, midi):
    """字母（0=C…6=B）+ 实际音高 → 自然音级序号（C0=0）"""
    return int(letter + 7 * (round((midi - NATURAL[letter]) / 12) - 1))


@dataclass
class Sec:
    label: str
    start: int          # 起始小节（0 起）
    bars: int
    occ: int            # 同名第几次


class Auto:
    """随曲子位置变化的参数：at("A=200 A.end=4000 B:3=800")。位置写法见 Song.pos"""
    def __init__(self, text):
        self.text = text
        for w in text.split():
            if '=' not in w: raise YueError(f"自动化要写成 位置=数值，如 A:3=800；收到“{w}”")
            try: float(w.rsplit('=', 1)[1])
            except ValueError: raise YueError(f"自动化的值要是数字，收到“{w}”") from None

    @property
    def values(self): return [float(w.rsplit('=', 1)[1]) for w in self.text.split()]

    def resolve(self, song):
        return np.array(sorted(((song.tm(b), float(v)) for w in self.text.split() for a, v in [w.rsplit('=', 1)] for b in song.pos(a)), key=lambda p: p[0]))   # 同一时刻两点按书写次序：先到前值再跳后值


at = Auto
LOC = re.compile(r"(\*|[^\s:#.*]+)(?:#(\d+))?(?::(\d+)(?:-(\d+))?(?:\.(\d+(?:\.\d+)?))?)?(\.end)?")


class Track:
    def __init__(self, song, name, source, role, at='C4', voicing='auto', hi=None, lo=None, gain=0.0, pan=None, width=1.0, fx=(),
                 send=None, feel=None, human=None, family=None, art=None, vel=None, pedal=None, late=0, players=1, out=None, idiom=None, dry=False, player=None, stops=None, label=None, hand=None):
        if role not in ROLES: near(role, ROLES, '角色')
        if pedal not in (None, 'chord', 'bar'): near(pedal, ['chord', 'bar'], '踏板方式')
        for k, v, a, b in (('pan', pan, -1, 1), ('width', width, 0, 2)):
            for x in (v.values if isinstance(v, Auto) else [v] if v is not None else []):
                if not a <= x <= b: raise YueError(f"{name} 的 {k}={x} 越界，范围 {a}..{b}")
        self.song, self.name, self.source, self.role = song, name, source, role
        self.at = note_num(at) if isinstance(at, str) else at
        self.lo = note_num(lo) if isinstance(lo, str) else (lo if lo is not None else self.at)
        self.hi = note_num(hi) if isinstance(hi, str) else (hi if hi is not None else self.lo + SPAN.get(voicing, 19))
        self._voiced = voicing != 'auto'
        self.voicing = ('root' if role == 'bass' else 'close') if voicing == 'auto' else voicing
        self.gain, self.pan, self.width, self.fx, self.send = gain, pan, width, list(fx), None if send is None else dict(send)      # send={} = 哪儿都不送
        self.feel, self.human, self.art, self.vel, self.dry = feel, human, art, vel, dry
        self.pedal, self.late, self.out, self.idiom = pedal, late, out, idiom
        self.drums = isinstance(source, dict)
        self.instr = getattr(source, 'instr', None)
        self.family = family or getattr(self.instr, 'family', None) or getattr(source, 'family', None) or ('drums' if self.drums else 'synth')
        if isinstance(players, str): raise YueError(f"{name}：players 是几个人齐奏（数字）；这一轨由谁奏写 player=\"{players}\"")
        self.players = (players, 10, 20) if np.isscalar(players) else tuple(players)   # 人数、音准散度（音分）、起音散度（毫秒）
        if player is not None and (not isinstance(player, str) or not player.strip()): raise YueError(f"{name}：player 是奏这一轨的人，写名字，如 player=\"钢琴\"；几个人齐奏写 players=数字")
        if player and self.players[0] > 1: raise YueError(f"{name}：写了 player=\"{player}\"（一个人）又写 players={self.players[0]}（几个人），只能留一个")
        if label is not None and (not isinstance(label, str) or not label.strip()): raise YueError(f"{name}：label 是印在谱上的分部名，写字，如 label=\"里克\"")
        self.player = player; self.stops = self._stops(stops) if stops is not None else None; self.label = label; self.hand = self._hand(hand)
        self.plays, self.flags, self.ties = [], [], []
        song._feels = song._pins = None

    def _stops(self, s):
        """管风琴音栓 "16 8 4" → 尺数元组。谱上写的是按下的键（8 尺音高），16 尺低八度响、4 尺高八度响"""
        if getattr(self.instr, 'name', '') != 'church_organ': raise YueError(f"{self.name}：音栓（stops）只给管风琴 sf(\"church_organ\")；拉杆风琴的音栓录死在采样里，要自己配就用 synth 的 additive 层")
        out = []
        for w in str(s).replace("'", ' ').replace(',', ' ').split():
            if w not in STOPS: near(w, STOPS, '音栓')
            out += STOPS[w]
        if not out: raise YueError(f"{self.name}：stops 是空的，写成 \"8\"、\"16 8\"、\"8 4 2\"")
        return tuple(sorted(set(out), reverse=True))

    def _hand(self, h):
        """两行谱的乐器（钢琴、管风琴、竖琴、筝）谱上写给哪只手：1 右手、上面一行，2 左手、下面一行"""
        if h is None: return None
        w = {'右': 1, '右手': 1, 'r': 1, 'rh': 1, 'right': 1, '左': 2, '左手': 2, 'l': 2, 'lh': 2, 'left': 2}.get(str(h).strip().lower())
        if w is None: raise YueError(f"{self.name}：hand 写 \"左\" 或 \"右\"（谱上放在哪一行），收到 {h!r}")
        return w

    @property
    def unpitched(self):
        """打击角色而音源不跟音高（每层都是固定频率或噪声）：谱上按无音高打击乐写"""
        ls = getattr(self.source, 'patch', None); ls = ls.get('layers') if isinstance(ls, dict) else None
        return bool(ls) and self.role in ('perc', 'drums') and all(l.get('hz', 0) > 0 or l.get('osc') in ('noise', 'cymbal') for l in ls)

    def play(self, where, what, *, art=None, dyn=None, lyrics=None, pickup=None, loop=True, vel=None, cycle=None, stops=None, hand=None, **p):
        """where: "A"、"A B"、"A:3-4"、"A#2"（第二次出现）、"*"。后写的盖掉先写的同一小节；what=None 表示这里不奏。
        cycle=秒：整条每这么多秒走一遍，不跟小节和速度（坦布拉、海浪）；stops="16 8"：管风琴这一处用的音栓；hand="左"："右"：两行谱的乐器，这几小节谱上写给哪只手"""
        if dyn is not None and vel is not None: raise YueError(f"{self.name}.play：dyn 和 vel 只能给一个")
        if cycle is not None:
            if isinstance(cycle, bool) or not isinstance(cycle, (int, float)) or not .2 <= cycle <= 300: raise YueError(f"{self.name}.play：cycle 是整条走一遍的秒数（0.2–300），收到 {cycle!r}")
            if dyn or lyrics or pickup or what is None: raise YueError(f"{self.name}.play：按秒循环的轨不跟小节走，不能再写 {'、'.join(k for k, v in (('dyn', dyn), ('lyrics', lyrics), ('pickup', pickup), ('None（停）', what is None)) if v)}；强弱用 vel 或 s.level")
        if stops is not None: stops = self._stops(stops)
        hand = self._hand(hand) or self.hand
        if p: self._check_params(p)
        if art: self._arts(art)
        body = None
        if isinstance(what, dict):
            if not self.drums: raise YueError(f"{self.name} 不是鼓组，不能用 {{鼓件: 谱}} 的写法")
            body = {}
            for k, v in what.items():
                c = self._lane(k)
                if c in body: raise YueError(f"{self.name}.play：{k} 与前面某一行是同一件鼓（{c}），合并成一行")
                body[c] = pat(v)
        elif what is not None:
            if self.drums: raise YueError(f"{self.name} 是鼓组，要写成 {{\"kick\": \"x...\", …}} 或 groove(…)")
            body = {'': pat(what)}
        if dyn is not None: self._dyn(dyn, self.song._longest(where))
        ly = syllables(lyrics) if lyrics is not None else None
        if getattr(what, 'voicing', None) and not self._voiced: self.voicing, self._voiced = what.voicing, True      # 织体自带排列，轨道没指定就用它
        ncall = len(self.plays)
        for w in where.split():
            hit = self.song._bars_where(w)
            m = LOC.fullmatch(w)
            self.plays.append(dict(label=m[1], occ=int(m[2]) if m[2] else None, a=int(m[3]) - 1 if m[3] else 0, b=int(m[4]) if m[4] else (int(m[3]) if m[3] else None),
                                   body=body, art=art, dyn=dyn, lyrics=ly, pickup=pat(pickup) if pickup else None, loop=loop, vel=vel, p=p, src=w, used=0,
                                   meter=getattr(what, 'meter', None), feel=getattr(what, 'feel', None), tag=getattr(what, 'name', None), bpm=getattr(what, 'bpm', None), obj=what,
                                   cycle=cycle, stops=stops or self.stops, hand=hand, call=(self.name, ncall)))
            del hit
        self.song._feels = self.song._pins = None
        return self

    def _lane(self, k):
        from .patterns import drum
        if k in self.source.over: return k
        try: return drum(k)
        except Exception as e: raise YueError(f"{self.name}：{e}") from None

    def _check_params(self, p):
        """play(..., cutoff=900)：逐次覆盖的音源参数当场核对"""
        s = self.source; chk = getattr(s, 'check_params', None)
        if chk is None and hasattr(s, '_patch'): chk = s._patch
        if chk is None and hasattr(s, 'prog'):
            from .sampler import _check as chk
        if chk is None: raise YueError(f"{self.name}.play 没有参数 {'、'.join(p)}（可用 art dyn lyrics pickup loop vel cycle stops hand，其余要是这个音源的参数）")
        try: chk(dict(p))
        except YueError: raise
        except Exception as e: raise YueError(f"{self.name}.play：{e}") from None

    @staticmethod
    def _arts(a):
        from .perform import parse_art
        try: return parse_art(a)
        except YueError: raise
        except Exception as e: raise YueError(str(e)) from None

    def _owner(self, sec, bar):
        best, rank = None, -1; base = sec.label.rstrip("'")
        for pl in self.plays:
            r = 3 if pl['label'] == sec.label and pl['occ'] else 2 if pl['label'] == sec.label else 1 if pl['label'] == base else 0 if pl['label'] == '*' else -1
            if r < 0 or (pl['occ'] and pl['occ'] != sec.occ) or not (pl['a'] <= bar < (pl['b'] or sec.bars)): continue
            if r >= rank: best, rank = pl, r
        return best

    def owned(self):
        """每一句 play 真正管到的小节 [(play, 段, [全曲小节序号])]，一段一条；被更具体、更晚写的盖掉的不算"""
        for sec in self.song.secs:
            own = {}
            for b in range(sec.bars):
                if (o := self._owner(sec, b)) and o['body']: own.setdefault(id(o), (o, sec, []))[2].append(sec.start + b)
            yield from own.values()

    def snotes(self):
        """展开成谱面音"""
        S, out, ph0 = self.song, [], 0; S.build(); self.flags, self.ties = [], []
        for pl in self.plays: pl['used'] = 0
        bars = []
        for sec in S.secs:
            own = [self._owner(sec, b) for b in range(sec.bars)]; bars += own
            for o in own:
                if o: o['used'] += 1
            for i in dict.fromkeys(id(o) for o in own if o and o['body'] and not o['cycle']):
                pl = next(o for o in own if o and id(o) == i)
                for lane, pt in pl['body'].items(): ph0 = self._place(sec, own, pl, lane, pt, out, ph0)
        a = 0
        while a < len(bars):                                 # 按秒循环的：同一句连着占的小节一口气走完，不在段落处重来
            b = a + 1
            while b < len(bars) and bars[b] is bars[a]: b += 1
            if bars[a] and bars[a]['cycle']:
                for lane, pt in bars[a]['body'].items(): ph0 = self._cycle(bars[a], a, b, lane, pt, out, ph0)
            a = b
        self._tie(out)
        self._half_covered(bars)
        for pl in self.plays:
            if not pl['used']: self.flags.append(('dead_statement', None, f"{self.name}.play(\"{pl['src']}\") 没有一小节用到（被更具体或更晚的语句全盖住了）"))
        out.sort(key=lambda n: (n.beat, n.stack))
        self._groups(out)
        self._tidy(out)
        self._lines(out)
        return out

    def written(self, steps=False):
        """这一轨写下的力度线（dyn、vel、level 谁管就用谁）→ [(起拍, 止拍, 起值, 止值)]，没谱的小节不列。声音、对账、谱面都以它为准。
        steps=True：管风琴、羽管键琴照实际能做到的，一小节一级"""
        S = self.song; S.build(); out = []; own_vel = set(); steps = steps and self._steps
        for sec in S.secs:
            own, a = [self._owner(sec, b) for b in range(sec.bars)], 0
            while a < sec.bars:
                pl, z = own[a], a + 1
                while z < sec.bars and own[z] is pl: z += 1
                if pl and pl['body']:
                    vel = pl['vel'] if pl['vel'] is not None else None if pl['dyn'] else self.vel; B = S.barb[sec.start + a:sec.start + z + 1]
                    if pl['dyn']: d = self._dyn(pl['dyn'], min(pl['b'] or sec.bars, sec.bars) - pl['a']); out += _pieces([float(S.beat_of(F(sec.start + pl['a']) + F(float(x)).limit_denominator(960))) for x in d[:, 0]], d[:, 1], B)
                    elif vel is not None: out.append((B[0], B[-1], vel, vel)); own_vel.add(vel)
                    else: xs = [B[0], *[q[0] for q in S.lvs if B[0] + 1e-9 < q[0] < B[-1] - 1e-9], B[-1]]; out += [(x, y, S.level_at(x), round(S.level_at(y - 1e-7), 6)) for x, y in zip(xs, xs[1:])]
                a = z
        if steps:                                            # 一小节里只认小节头、和忽然变的那一处的值；自己写了 vel 的不归到力度字上
            now = []
            for i, (x, y, u, _) in enumerate(out): now.append((x, y, *[u if S.barb[S._bar(x)] >= x - 1e-6 or not i or abs(out[i - 1][3] - u) > 1e-6 else now[-1][2]] * 2))
            out = now
            out = [(x, y, *[u if u in own_vel else min(LEVELS.values(), key=lambda q: abs(q - u))] * 2) for x, y, u, _ in out]
        return out

    @property
    def _steps(self):
        """手指压不出渐强的琴（古典、对位里）：按小节换级，等于加音栓、换键盘"""
        return self.family in ('organ', 'harpsichord') and (self.idiom or self.song.idiom) in ('classical', 'counterpoint')

    def _lines(self, out):
        """能持续的乐器：写了 < > 的地方，按住的音自己跟着线走（p['line'] = ((拍, 力度), …)）。只认滑动，不认忽然变：跨过去的长音不会半路一跳"""
        from .instruments import generic
        ins = self.instr if self.instr is not None and self.instr.family == self.family else generic(self.family)
        from .perform import RESTRIKE, art_name
        held = not self.drums and ins.shape                  # 一敲就衰减的，只有滚奏、震音、轮指这类反复起音的长音跟着走
        ramps = [q for q in self.written() if abs(q[3] - q[2]) > 1e-3]
        if not ramps: return
        for n in out:
            b, e = n.beat, n.beat + n.beats; line, v = [(b, n.vel)], n.vel
            if {m[0] for m in n.marks} & OWN_SHAPE or not held and not {art_name(m[0]) for m in n.marks} & RESTRIKE: continue
            for x, y, u, w in ramps[max(bisect.bisect_right(ramps, (b,)) - 1, 0):]:
                if x >= e - 1e-6: break
                p, q = max(x, b), min(y, e)
                if q - p < 1e-6: continue
                f = lambda t: u + (w - u) * (t - x) / (y - x)
                if p > line[-1][0] + 1e-6: line.append((p, v))
                v = float(np.clip(v * f(q) / f(p), .02, 1)); line.append((q, v))
            if max(abs(40 * np.log10(q[1] / n.vel)) for q in line) >= 1: n.p['line'] = tuple(line if line[-1][0] > e - 1e-6 else [*line, (e, v)])      # 不到 1 dB 的听不出，由一个个音接起来就行

    def _tie(self, out):
        """以“-”开头的谱：接到同一轨前一小节正好响到这里的音上（跨段延音就这样写）；接不上就报错"""
        for b0, b1, e, lane, many, src, late in sorted(self.ties, key=lambda x: x[0]):
            hit = [n for n in out if n.p.get('drum', '') == lane and 'free' not in n.p and n.beat < b0 - 1e-6 and abs(n.beat + n.beats - b0) < 1e-5]
            if many and len({n.voice for n in hit}) > 1: hit = [n for n in hit if n.voice == e.voice]
            if not hit and not lane and late: raise YueError(f"{self.name}.play(\"{src}\")：{self.song.where(b0).strip()}开头是“-”，它要延续的那个音写在前一小节，而前一小节被另一句 play 盖掉了，盖上去的在小节末又没有音响着，延音就断了。让盖上去的那句响到小节末，或把这一小节也另写一遍")
            if not hit and not lane: raise YueError(f"{self.name}.play(\"{src}\")：谱以“-”开头（或 .cut 从按着的音中间切开），要延续前一个音，但{self.song.where(max(b0, 0))} 之前这一轨是休止（或前一个音没响到这里）。要休止写“.”（如 [. 6]）；循环的型只有第一遍接不上时，第一小节单独写")
            for n in hit: n.beats = max(n.beats, b1 - n.beat); n.slur |= e.slur; n.glide |= e.glide

    def _half_covered(self, bars):
        """play("A A'", …) 之后又写 play("A:8", …)：A':8 仍归前一句，后写的在那里不生效，提醒一声"""
        S = self.song
        for k, pl in enumerate(self.plays):
            if pl['occ'] or pl['label'] == '*' or not pl['b']: continue
            for sec in S.secs:
                if sec.label.rstrip("'") != pl['label'] or sec.label == pl['label'] or pl['a'] >= sec.bars: continue
                o = bars[sec.start + pl['a']]
                if o and o['label'] == sec.label and any(o is q for q in self.plays[:k]) and any(q['call'] == o['call'] and q['label'] == pl['label'] for q in self.plays[:k]):
                    self.flags.append(('dead_statement', S.barb[sec.start + pl['a']], f"{self.name}.play(\"{pl['src']}\") 只改到 {pl['label']}，没改到 {sec.label}：前面那句点名写了 {sec.label}，优先级更高。两处都要改就写 \"{pl['src']} {sec.label}:{pl['src'].split(':')[-1]}\"")); break

    def _cycle(self, pl, ga, gb, lane, pt, out, ph0):
        """按秒循环：第 ga 到 gb 小节之间，整条每 cycle 秒走一遍。beat 是归到最近十六分格的近似拍位，真正的秒数在 p['free']"""
        grid = lambda sec: round(self.song.beat_at(sec) * 4) / 4
        S = self.song; t0, t1 = S.tm(S.barb[ga]), S.tm(S.barb[gb]); c = float(pl['cycle']); L = S.met[ga].bar
        n = float(pt.bars if not isinstance(pt.bars, str) else dur_bars(pt.bars, L)); k, last = 0, []
        rng = np.random.default_rng(zlib.crc32(f"{S.seed}/{self.name}/{lane}/{ga}".encode())); art = self._arts(pl['art'] or self.art) if (pl['art'] or self.art) else []
        while t0 + k * c < t1 - .02 and (k == 0 or pl['loop']):
            for e in pt.query(k, L):
                t = t0 + (k + float(e.t) / n) * c; end = min(t + float(e.d) / n * c, t1)
                if e.tok.kind == 'tie':
                    if not last or abs(last[0].p['free'][0] + last[0].p['free'][1] - t) > 1e-6: raise YueError(f"{self.name}.play(\"{pl['src']}\")：谱以“-”开头，前面没有音可延续")
                    for x in last: a = x.p['free'][0]; x.p['free'] = (a, end - a); x.beats = max(grid(end) - x.beat, .25)
                    continue
                if t >= t1 - .02 or e.prob < 1 and rng.random() > e.prob: continue
                b = grid(t); new = self._notes(pl, e, lane, b, max(grid(end), b + .25), S.level_at(b) if (v := self.vel if pl['vel'] is None else pl['vel']) is None else v, art, ph0 + k)
                for x in new: x.p['free'] = (t, end - t)
                out += new; last = new if not last or abs(last[0].p['free'][0] - t) > 1e-6 else last + new
            k += 1
        return ph0 + k

    def _tidy(self, out):
        """单音乐器弱起盖住前一音时让位；踏板；连到休止的记号"""
        S = self.song; mono = getattr(self.instr, 'mono', False) or self.role == 'voice'
        if mono:
            for a, b in zip(out, out[1:]):
                if b.beat > a.beat + 1e-9 and a.beat + a.beats > b.beat + 1e-6 and b.p.get('pickup'): a.beats = b.beat - a.beat
        if not self.drums and not self.pedal:
            starts = {round(n.beat, 5) for n in out}
            for n in out:
                if 'free' not in n.p and (n.slur or n.glide) and round(n.beat + n.beats, 5) not in starts:
                    self.flags.append(('slur_into_silence', n.beat, f"{self.name}{S.where(n.beat)} 的 {'~' if n.slur else '/'} 后面没有音可接")); n.slur = n.glide = False
        if self.pedal:
            again = {}
            for n in reversed(out):   # 响到换和弦（或小节末）；同一个音再弹时前一个止住
                if 'free' in n.p: continue
                i = int(np.searchsorted(S.chb, n.beat + 1e-6, side='right')) if len(S.chb) else 0
                e = S.chb[i] if self.pedal == 'chord' and i < len(S.chb) else S.barb[S._bar(n.beat) + 1]
                n.p['wrote'] = n.beats; n.beats = min(max(n.beats, e - n.beat), again.get(n.midi, 1e9) - n.beat); again[n.midi] = n.beat      # 写下的时值另记：踏板留的不是延音线

    def _place(self, sec, own, pl, lane, pt, out, ph0):
        S = self.song; end = min(pl['b'] or sec.bars, sec.bars); span = end - pl['a']; g0 = sec.start + pl['a']
        inherited = pl['label'] != sec.label
        for j in range(span):                              # 每个实际落到的小节，按那一小节的拍号核对
            if own[pl['a'] + j] is not pl: continue
            M = S.met[g0 + j]
            if pl['meter']:
                gm = pl['meter'] if isinstance(pl['meter'], Meter) else Meter.parse(pl['meter'])
                if (gm.bar, gm.beats, gm.heads) != (M.bar, M.beats, M.heads) and not (gm.bar == M.bar and not gm.additive and not M.additive and gm.compound == M.compound and gm.heads == M.heads):
                    raise YueError(f"{self.name}.play(\"{pl['src']}\")：{pl['tag'] or '这个型'} 是 {gm.text} 的，这里是 {M.text}")
            if pl['dyn'] and j < len(cells := _dyncells(pl['dyn'])) and not M.cells(c := sum(w for _, w in cells[j])): raise YueError(f"{self.name}.play(\"{pl['src']}\") 的 dyn 第 {j + 1} 小节有 {c} 格，{M.text} 里分不匀。写成 {M.hint()}，或用 @ 指明各占几格。原文：{pl['dyn']}")
            if pt.counts and (j < len(pt.counts) or pl['loop']):
                c = pt.counts[j % len(pt.counts)]
                if c is not None and not M.cells(c): raise YueError(f"{self.name}.play(\"{pl['src']}\") 第 {j % len(pt.counts) + 1} 小节有 {c} 格，{M.text} 里分不匀。"
                                                  f"写成 {M.hint()}（拍内细分用 [ ]），连音写成 [1 2 3]@占几格。原文：{pt.src[:80]}")
        L = S.met[g0].bar; bars = pt.bars if not isinstance(pt.bars, str) else dur_bars(pt.bars, L)
        if pt.needs and S.keys[g0].scale.name != pt.needs: raise YueError(f"{self.name}.play(\"{pl['src']}\")：这条谱要 key=\"… {pt.needs}\"，这里是 {S.keys[g0].name}")
        if bars > span and pl['loop']:
            if not inherited and pl['label'] != '*': raise YueError(f"{self.name}.play(\"{pl['src']}\") 给了 {bars} 小节，但 {sec.label} 这里只有 {span} 小节")
            if own[end - 1] is pl: self.flags.append(('phrase_truncated', S.barb[g0], f"{self.name} 在 {sec.label}：{bars} 小节的句子只放得下 {span} 小节，后半截被切掉"))
        elif pl['loop'] and bars == int(bars) and span % bars and own[end - 1] is pl:          # 末尾几小节另写了，就不算切断
            self.flags.append(('phrase_truncated', S.barb[g0 + span - 1], f"{self.name} 在 {sec.label}：{bars} 小节的句子循环进 {span} 小节，末尾切掉半句"))
        rng = np.random.default_rng(zlib.crc32(f"{S.seed}/{self.name}/{lane}/{sec.label}/{pl['a']}".encode()))
        reps = int(-(-span // bars)) if pl['loop'] else 1
        if pt.alts and reps == 1 and sum(s.label.rstrip("'") == sec.label.rstrip("'") for s in S.secs) == 1:
            self.flags.append(('alternation_never', S.barb[g0], f"{self.name} 在 {sec.label} 写了 < > 或 every，但这里只走一遍，永远轮不到后面的"))
        evs = [(e, it * bars, it) for it in range(reps) for e in pt.query(it, L)]
        if hasattr(pt, 'follow'): evs = pt.follow(S, evs, g0)          # 织体的长音跨过换和弦时，在换和弦处重新取音
        phr = max((e.phrase for e, _, _ in evs), default=0) + 1
        rows = [(e, -pl['pickup'].bars, -1) for e in pl['pickup'].query(0, L)] if pl['pickup'] else []
        dyn = self._dyn(pl['dyn'], span) if pl['dyn'] else None
        if dyn is not None and '|' in pl['dyn'] and dyn[-1, 0] > span and not inherited and pl['label'] != '*': self.flags.append(('dead_statement', S.barb[g0], f"{self.name}.play(\"{pl['src']}\") 的 dyn 写了 {int(dyn[-1, 0])} 小节，这里只有 {span} 小节，多出来的没用上"))
        lyr = pl['lyrics']; li = 0; prev_slur = False
        steps = self._steps
        track_art = self._arts(pl['art'] or self.art) if (pl['art'] or self.art) else []
        pulls = sorted(((e.t + off, self._stops(' '.join(f'{x:g}' if isinstance(x, float) else x for x in a))) for e, off, _ in rows + evs for m, a in e.marks if m == 'stops'), key=lambda x: x[0])
        for e, off, it in rows + evs:
            tb = e.t + off; bar = int(tb // 1) + pl['a']
            if tb >= span: continue
            late = tb >= 0 and own[bar] is not pl
            if late:                                         # 起音的小节被别的 play 盖掉了，后面几小节还归这一句：剩下的半截等于以“-”开头
                bar = next((k for k in range(bar + 1, min(sec.bars, end, int(-(-(tb + e.d) // 1)) + pl['a'])) if own[k] is pl), None)
                if bar is None: continue
                e = replace(e, d=tb + e.d - (bar - pl['a']), tok=Tok('tie'), prob=1.0); tb = F(bar - pl['a'])
            if e.prob < 1 and rng.random() > e.prob: continue
            stop, k = tb + e.d, bar + 1
            while tb >= 0 and k < min(sec.bars, stop + pl['a']):   # 只响到自己拥有的小节为止
                if own[k] is not pl: stop = F(k - pl['a']); break
                k += 1
            b0 = S.beat_of(g0 + tb); b1 = S.beat_of(g0 + stop)
            if e.tok.kind == 'tie': self.ties.append((b0, b1, e, lane, len({x.voice for x, _, _ in evs}) > 1, pl['src'], late)); continue
            if b0 < -1e-9: raise YueError(f"{self.name} 的弱起落在全曲开头之前，前面要留至少一小节的段落")
            if lane and e.tok.kind != 'x': raise YueError(f"{self.name} 的 {lane} 行只能写 x X o，收到音高记号")
            ab = S._bar(b0)
            v = self.vel if pl['vel'] is None else pl['vel']
            if v is None: v = S.level_at(b0)
            step = lambda head, x, js: max([head] + [j for j in js if head < j <= x + 1e-9])            # 换级的地方：小节头，或忽然变的那一处
            if dyn is not None: v = float(np.interp(float(tb) if not steps else step(float(tb // 1), float(tb), [p for (p, u), (q, w) in zip(dyn, dyn[1:]) if p == q and u != w]), dyn[:, 0], dyn[:, 1]))
            elif steps and (pl['vel'] if pl['vel'] is not None else self.vel) is None: v = S.level_at(step(S.barb[ab], b0, [q[0] for p, q in zip(S.lvs, S.lvs[1:]) if abs(p[3] - q[2]) > 1e-6]))
            if steps: v = min(LEVELS.values(), key=lambda x: abs(x - v)) if (pl['vel'] if pl['vel'] is not None else self.vel) is None else v
            new = self._notes(pl, e, lane, b0, b1, v, track_art, ph0 + max(it, 0) * phr + e.phrase)
            if on := [x for t, x in pulls if t <= tb]:       # {stops 16 8}：从写着的那个音起换，管到这一句完
                for n in new: n.p['stops'] = on[-1]
            if it < 0:
                for n in new: n.p['pickup'] = True
            if lyr is not None and not prev_slur and e.stack == 0:
                if li < len(lyr) and lyr[li] and new: new[0].p['lyric'] = lyr[li]
                li += 1
            prev_slur = e.slur; out += new
        if lyr is not None and li != len(lyr): raise YueError(f"{self.name} 在 {pl['src']}：歌词 {len(lyr)} 个字，要唱的音 {li} 个，对不上（一字多音用 ~ 连起来）")
        return ph0 + reps * phr

    def _notes(self, pl, e, lane, b0, b1, v, track_art, phrase):
        """一个事件 → 谱面音（和弦是几个）。拍位是谱上写的；late 记在 p 里，演奏时才加"""
        S = self.song; ab = S._bar(b0); M = S.met[ab]
        own = e.tok.vel in ('X', 'o'); v = {'X': min(1, v * 1.22 + .05), 'o': v * .42}.get(e.tok.vel, v); cents = 0.0; late = self.late; out = []
        for n, a in e.marks:
            if n == 'cents': cents += a[0]
            elif n == 'v': v = float(a[0]); own = True
            elif n == 'late': late += float(a[0])
        if not 0 < v <= 1: raise YueError(f"{self.name}{S.where(b0)}：力度 {v} 要在 0–1")
        marks = self._merge([m for m in e.marks if m[0] not in ('cents', 'v', 'late', 'stops')], track_art)
        for j, (m, dia) in enumerate(self.pitch(e.tok, b0, lane)):
            m2 = S.tune(m, dia, b0, e.tok) if not lane else m
            tempered = S._tune is not None and not getattr(S._tune, 'snaps', False) and abs(m2 - m) > 1e-9
            n = SNote(b0, b1 - b0, m2 + cents / 100, v, marks, e.slur, e.glide, max(j, e.stack), b0 - S.barb[ab], M.bar, (phrase, 0.0), S.key_at(b0), dict(pl['p']))
            n.dia, n.meter, n.inst, n.voice = dia, M, self.instr, e.voice
            if lane: n.p['drum'] = lane
            if tempered: n.p['plain'] = m + cents / 100      # 律制挪了音准，谱面上仍是这个音：规则比音程用它
            if e.motif: n.p['motif'] = e.motif
            if e.loose: n.p['loose'] = True
            if cents: n.p['cents'] = cents
            if own: n.p['own'] = True                        # 这个音自己定了轻重，不等于段落的力度
            if late: n.p['late'] = late
            if pl['stops']: n.p['stops'] = pl['stops']
            if pl['hand']: n.p['hand'] = pl['hand']
            out.append(n)
        return out

    @staticmethod
    def _merge(marks, art):
        """逐音记号 + 整轨演奏法：同一格以逐音的为准，其余都保留；参数当场核对"""
        if not marks and not art: return []
        from .perform import merge_art
        return merge_art(marks, art)

    # —— 音高 ——
    def _tonic(self, key):
        """本轨级数 1 的音高：起始调取 at 处或其上方最近的主音，换调后取离它最近的主音"""
        h = self.song.keys[0]; b = h.pitch(1); base = b + 12 * np.ceil((self.at - b) / 12 - 1e-6)
        if key is h or key.tonic_pc == h.tonic_pc: return base
        t = key.pitch(1); return t + 12 * np.floor((base - t) / 12 + .5)

    def _degree(self, tok, key):
        """级数记号 → (MIDI, 自然音级序号)。读法、缺级、升降撞音都由 Key.note 判"""
        per = key.scale.ndeg; up8 = self._tonic(key) - key.pitch(1); o8 = int(round(up8 / 12)) if key.scale.period == 12 else 0
        if tok.n >= 10 and per <= 8: raise YueError(f"{self.name}：“{int(tok.n)}”是两个级数连在一起了吗？中间加空格；高八度写 {(int(tok.n) - 1) % per + 1}'")

        def note(D, acc):
            try: m, d = key.note((D - 1) % per + 1, acc, (D - 1) // per)
            except YueError as e: raise YueError(f"{self.name}：{e}") from None
            return m + up8, None if d is None else d + 7 * o8

        def run(D, acc, ops):
            st = None                                       # 变成具体音高之后（移音程、答句、精确倒影）就不能再沿音阶动
            axis = lambda ax: run(int(ax.n) + per * ax.oct, 0, ax.ops)[2] if isinstance(ax, Tok) else ax
            if not ops or tok.acc: note(D, acc)              # 先按原样核对一次写法
            for op in ops:
                if op[0] == 'up' or (op[0] == 'inv' and not op[2]):
                    if st: raise YueError(f"{self.name}：先沿音阶变形（.up .inv），再移音程（.by .answer），次序反了就没有音阶可沿")
                    if op[0] == 'up': D = key.shift(D, op[1])
                    else: D, acc = key.mirror(D, axis(op[1])), -acc
                    continue
                m, d = st or note(D, acc)
                if op[0] == 'by': st = (m + op[2], None if d is None or op[1] is None else d + op[1])
                elif op[0] == 'ans':
                    x = (5, 3) if op[1] and (D - 1) % per == 4 and not acc else (7, 4)
                    st = (m + x[0], None if d is None else d + x[1])
                else: st = self._flip(m, d, op[1], key)
            m, d = st or note(D, acc)
            return m, d, D
        return run(int(tok.n) + per * tok.oct, tok.acc, tok.ops)[:2]

    def _flip(self, m, d, ax, key):
        """以轴（级数、音名或当轴的那个音）为镜面，按半音对称"""
        per = key.scale.ndeg
        if not isinstance(ax, Tok): ax = Tok('deg', (ax - 1) % per + 1, oct=(ax - 1) // per)
        am, ad = self._named(ax, key) if ax.kind == 'abs' else self._degree(ax, key)
        return 2 * am - m, None if d is None or ad is None else 2 * ad - d

    def _named(self, tok, key):
        """绝对音名 → (MIDI, 自然音级序号)"""
        m, d = tok.n + 12 * tok.oct, put(LET.index(tok.text[0]), tok.n) + 7 * tok.oct
        for op in tok.ops:
            if op[0] == 'by': m, d = m + op[2], None if d is None or op[1] is None else d + op[1]
            else: m, d = self._flip(m, d, op[1], key)
        return m, d

    def pitch(self, tok, beat, lane=''):
        """→ [(MIDI, 自然音级序号或 None)]"""
        S = self.song
        if self.drums:
            from .patterns import drum_gm
            try: return [(float(drum_gm(lane)), None)]
            except Exception: return [(38.0, None)]
        if tok.kind == 'x' and getattr(self.source, 'trigger', False): return [(float(self.source.root), None)]   # 音频片段只是触发
        if tok.kind == 'x' and self.role == 'perc': m = float(self.at); return [(m, S.key_at(beat).dia_of(m))]     # 打击角色：x = 打一下，音高在 at；要和弦就把角色写成 chords
        if tok.kind == 'deg': return [self._degree(tok, S.key_at(beat))]
        by = lambda m, d: (m + sum(o[2] for o in tok.ops if o[0] == 'by'), None if d is None or any(o[1] is None for o in tok.ops) else d + sum(o[1] for o in tok.ops))
        if tok.kind == 'abs': return [self._named(tok, S.key_at(beat))]
        ch, i = S.chord_at(beat, tok.nxt)
        if ch is None or ch.root_pc is None:
            raise YueError(f"{self.name}{S.where(beat)}用了 {'x' if tok.kind == 'x' else tok.kind}，但这里没有和弦；先写 s.chords(...)")
        spell = ch.dia_of
        if tok.kind == 'h':
            k = int(tok.n); low = lambda pc: pc + 12 * np.ceil((self.at - pc) / 12 - 1e-6)
            if k == 0: m = low(ch.bass()); d = spell(m); return [by(m + 12 * tok.oct + tok.acc, None if d is None or tok.acc else d + 7 * tok.oct)]
            root = low(ch.root_pc); iv = ch.member(k)
            if iv is None: raise YueError(f"{self.name}{S.where(beat)}：{ch.symbol or ch.roman} 没有 {k} 音，h{k} 无从取起")
            m = root + iv; d = spell(m) if abs(tok.acc) < 2 else S.key_at(beat).dia_of(m + tok.acc, ch)      # bbbh8 = 根上大六度，字母按结果重新定
            return [by(m + tok.acc + 12 * tok.oct, None if d is None else d + 7 * tok.oct)]
        vo = S.voicing(self, i)
        if tok.kind == 'x': return [by(v + 12 * tok.oct, None if (d := spell(v)) is None else d + 7 * tok.oct) for v in vo]
        k = int(tok.n) - 1; o, r = divmod(k, len(vo)); width = 12 * int(np.ceil((vo[-1] - vo[0] + .01) / 12)); m = vo[r] + width * o; d = spell(m)
        return [by(m + 12 * tok.oct + tok.acc, None if d is None else d + 7 * tok.oct)]

    def _dyn(self, s, span):
        """"p<f>mp"：等距铺开；有 | 时每段占一小节（不足按最后保持）。→ [(位置, 力度值)]，忽然变是同一位置上两个点。
        一小节里还能像网格那样分格："mp - - ff" 第 4 拍忽然 ff，"p p<f - - | ff" 第 2 拍起渐强；- 延续上一格（可跨小节），@n 占 n 格。
        一格里单写一个力度，整格就是它；只有写了 < > 才滑，不然“ff | f>mf”会在头一格就悄悄变弱"""
        pts = []
        def one(txt, a, b):
            a, b = float(a), float(b)
            ws = re.findall(r"[<>]|[a-z]+", txt)
            if ''.join(ws) != re.sub(r"\s", '', txt): raise YueError(f"力度“{txt}”认不出，写成 p、mf、\"p<f>mp\"")
            lv = [w for w in ws if w not in '<>']
            if not lv: raise YueError(f"力度“{txt}”里没有力度字")
            if any(w in '<>' for w in ws[::2]) or any(w not in '<>' for w in ws[1::2]) or not len(ws) % 2: raise YueError(f"力度“{txt.strip()}”没写全：渐强写 p<f，渐弱写 f>p，两头都要有")
            for w in lv:
                if w not in LEVELS: near(w, LEVELS, '力度')
            for x, op, y in zip(ws, ws[1:], ws[2:]):
                if op in '<>' and x in LEVELS and y in LEVELS and (LEVELS[y] > LEVELS[x]) != (op == '<') and x != y: raise YueError(f"“{x}{op}{y}”自相矛盾：渐强写 {min(x, y, key=LEVELS.get)}<{max(x, y, key=LEVELS.get)}")
            if len(lv) == 1: lv *= 2
            for i, w in enumerate(lv): pts.append((a + (b - a) * i / (len(lv) - 1), LEVELS[w]))
        if not isinstance(s, str): raise YueError(f"dyn 要写成 \"p<f\" 这样的字；固定力度用 vel=0–1")
        bars = _dyncells(s); segs = []
        if '|' not in s and len(bars[0]) > 1 and span != 1: raise YueError(f"力度“{s}”分到了拍，这里却有 {span:g} 小节：每小节写一段，用 | 隔开，如 \"mp - - ff | ff\"；照抄前一段的力度写 -")
        for i, cells in enumerate(bars):
            tot = sum(w for _, w in cells); at = F(i)
            for t, w in cells:
                if t != '-': segs.append([t, at, at + w / tot])
                elif segs: segs[-1][2] = at + w / tot
                else: raise YueError(f"力度“{s}”以“-”开头，前面没有力度可延续")
                at += w / tot
        for t, a, b in segs: one(t, a, b if '|' in s else F(span) * b if len(segs) == 1 else b)
        return np.array(pts)

    @staticmethod
    def _groups(out):
        """乐句位置：按句号分组，另在休止 ≥1 拍处断开"""
        g, idx, prev, endb = [], 0, None, None

        def close(g):
            if not g: return
            a, b = g[0].beat, max(n.beat + n.beats for n in g)
            for n in g: n.phrase = (idx, (n.beat - a) / max(b - a, 1e-6))
        for n in out:
            if g and (n.phrase[0] != prev or n.beat - endb >= 1): close(g); g = []; idx += 1; endb = None
            prev = n.phrase[0]; g.append(n); endb = max(endb or 0, n.beat + n.beats)
        close(g)


ROMAN = {'I': 1, 'II': 2, 'III': 3, 'IV': 4, 'V': 5, 'VI': 6, 'VII': 7}


class Song:
    def __init__(self, title, idiom=None, key='C', tempo=100, meter='4/4', form=None, feel=None, human=None, level='mf', tuning=None, seed=1, loop=False, a4=440.0, brief=None):
        from .rules.core import IDIOMS
        if idiom is None: raise YueError(f"先定语汇：Song(标题, idiom=…)，它决定用哪套规矩。可选 {' '.join(IDIOMS)}")
        if idiom not in IDIOMS: near(idiom, IDIOMS, '语汇')
        self.title, self.idiom, self.seed, self.loop, self.brief = title, idiom, seed, loop, brief
        self.human = human if human is not None else IDIOM[idiom]['human']
        if not 380 <= a4 <= 480: raise YueError(f"a4={a4} 不像标准音高，一般在 392–466")
        self.a4 = float(a4)
        self.claims, self.allows, self.flags = [], [], []
        self._tune = theory.tuning(tuning) if tuning else None; self.tuning = tuning
        self._key, self._tempo, self._meter, self._level, self._feel = [('', key)], [('', tempo)], [('', meter)], [('', level)], [('', self._feelcheck(feel))]
        self._fits, self._chords, self._texts, self._holds, self.tracks, self.buses, self.secs = [], [], [], [], {}, {}, []
        self.key0 = theory.Key.parse(key); self._vcache = {}; self._ready = False; self.master_opts = {}
        self._levelcheck(level); Meter.parse(meter); self._tempocheck(tempo)
        if form: self.form(form)

    # —— 结构 ——
    def form(self, text):
        """"intro:4 A:8 B:8 A':8 coda:4"；带 ' 的段落继承同名段落的全部内容，只写不同的地方"""
        self.secs, bar, cnt = [], 0, {}
        for w in text.replace('|', ' ').replace('’', "'").replace('′', "'").split():
            m = re.fullmatch(r"([^\s:#.*]+):(\d+)", w)
            if not m or int(m[2]) < 1: raise YueError(f"曲式要写成 名字:小节数，收到“{w}”")
            if m[1] in ('start', 'end'): raise YueError(f"“{m[1]}”是表示全曲首尾的位置词，段落换个名字，如 {'intro' if m[1] == 'start' else 'coda'}")
            cnt[m[1]] = cnt.get(m[1], 0) + 1
            self.secs.append(Sec(m[1], bar, int(m[2]), cnt[m[1]])); bar += int(m[2])
        self.nbars = bar; self._ready = False
        return self

    def _set(self, store, where, val):
        where = where.replace('’', "'")
        for w in where.split(): self._bars_where(w)          # 立刻核对位置
        store.append((where, val)); self._ready = False
        return self

    def key(self, where, key):
        """绝对调名，或相对主调的 "V" "vi" "bIII"（大写=大调）"""
        self._keyparse(key); return self._set(self._key, where, key)

    def _keyparse(self, k):
        m = re.fullmatch(r"([b#]*)([IViv]+)", str(k))
        if not m or m[2].upper() not in ROMAN: return theory.Key.parse(k)
        d = ROMAN[m[2].upper()]; h = self.key0; pc = h.tonic_pc + NATURAL[d - 1] + m[1].count('#') - m[1].count('b')
        if h.scale.minorish and not m[1] and d in (3, 6, 7): pc -= 1
        l = (LET.index(h.tonic[0]) + d - 1) % 7; a = int((pc - NATURAL[l] + 6) % 12 - 6)
        return theory.Key.parse(LET[l] + ('#' * a if a > 0 else 'b' * -a) + (' major' if m[2].isupper() else ' minor'))

    def meter(self, where, m): Meter.parse(m); return self._set(self._meter, where, m)

    @staticmethod
    def _levelcheck(lv, span=1): Track._dyn(None, lv, span)

    def _longest(self, where): return max((b - a for w in where.replace('’', "'").split() for a, b, *_ in self._bars_where(w)), default=1)

    def level(self, where, lv): self._levelcheck(lv, self._longest(where)); return self._set(self._level, where, lv)

    @staticmethod
    def _tempocheck(v):
        if isinstance(v, str) and '<' in v: raise YueError(f"速度渐变一律写 起>止，如 \"60>88\"，收到“{v}”")
        pre = ''; out = []
        for x in (str(v).split('>') if isinstance(v, str) else [v]):
            if isinstance(x, str) and '=' in x: pre = x.split('=')[0] + '='
            q = bpm(x if not isinstance(x, str) or '=' in x or not pre else pre + x); out.append(q)
            if not 10 <= q <= 400: raise YueError(f"速度 {x} 太离谱（四分音符每分钟 {q:g}）")
        return out

    def tempo(self, where, v):
        """92（四分音符/分）、"q.=60"（附点四分）、"92>60"（这一段里渐变）"""
        self._tempocheck(v); return self._set(self._tempo, where, v)

    @staticmethod
    def _feelcheck(f):
        from .perform import get_feel
        get_feel(f); return f

    def feel(self, where, f):
        """这几小节全体换一种律动：s.feel("D:4", "straight")；写到的地方盖过 Song(feel=) 和鼓型、织体自带的，别处不变。自己写了 feel 的轨不跟着换"""
        return self._set(self._feel, where, self._feelcheck(f))

    def text(self, where, words, track=None):
        """在谱上加一句文字：表情（dolce）、风格与 clave 方向（Son 2-3）、前八分音符 = 后四分音符……写在 track 那一轨的分部上方；不写 track 就写给全体，印在总谱最上面和每份分谱里。只印，不改声音"""
        if not isinstance(words, str) or not words.strip(): raise YueError(f"s.text(\"{where}\", …)：第二项是要印的字，收到 {words!r}")
        if track is not None and track not in self.tracks: near(track, list(self.tracks), '轨')
        self.pos(where); self._texts.append((where, words.strip(), track)); return self

    def hold(self, where, sec): self.pos(where); self._holds.append((where, sec)); self._ready = False; return self

    def chords(self, where, text):
        """"i9 | IV13 | bVII7 V7"：一小节内均分，@ 指明各占几格；- 延续；短于段落则循环"""
        bars, counts = parse(text, chord=True); where = where.replace('’', "'")
        for w in where.split(): self._bars_where(w); self._chords.append([w, bars, counts, text, 0])
        self._ready = False
        return self

    def track(self, name, source, role='lead', **k):
        if name in self.tracks: raise YueError(f"轨道名“{name}”重复")
        import inspect
        ok = list(inspect.signature(Track.__init__).parameters)[5:]
        for x in k:
            if x not in ok: near(x, ok, 'track 参数')
        t = self.tracks[name] = Track(self, name, source, role, **k)
        return t

    def people(self):
        """{奏者: [轨…]}：一个人包办两轨以上的。以 player= 为准；没写时只在两种情形下自动认：
        全曲有音高的轨都是同一种键盘乐器（独奏被拆成几轨）；raga 里和主奏同一件拨弦乐器、只反复主音的轨（chikari）"""
        g = {}
        for t in self.tracks.values():
            if t.player and t.plays: g.setdefault(t.player, []).append(t)
        live = [t for t in self.tracks.values() if t.plays and not t.drums and not t.player and t.players[0] == 1]
        many = isinstance(self.brief, dict) and (len([p for p in self.brief.get('players') or [] if '琴' in str(p) or 'piano' in str(p).lower()]) > 1 or re.search('联弹|双钢琴|两架|four.?hand|two pianos', str(self.brief), re.I))
        pitched = [t for t in self.tracks.values() if t.plays and not t.drums]
        if len(live) > 1 and len(live) == len(pitched) and not many and self.idiom not in ('electronic', 'hiphop', 'ambient') and len({getattr(t.instr, 'name', id(t)) for t in live}) == 1 and live[0].family in ('keys', 'harpsichord', 'organ'):
            g[live[0].instr.zh] = live
        elif self.idiom == 'raga':
            for m in live:
                if m.role != 'lead' or m.family != 'plucked' or m.instr is None: continue
                own = [t for t in live if t is not m and t.instr is not None and t.instr.name == m.instr.name and all(round(n.midi - self.key_at(n.beat).tonic_pc) % 12 == 0 for n in t.snotes())]
                if own: g.setdefault(m.instr.zh, [m, *own])
        return {k: v for k, v in g.items() if len(v) > 1}

    def tune(self, m, dia, beat, tok=None):
        """律制：Song(tuning=…) 优先，其次是调自带的（D rast、C 19edo），和弦与旋律同一张表。
        只有几个音的表（rast、slendro、cents: 七个数）是给和弦音吸附用的：绝对音名、本调的级数写什么是什么；临时升降、.by 加在吸附之后"""
        k = self.key_at(beat); f = self._tune or k.own_tuning()
        if not f: return m
        x = 0
        if tok is not None and getattr(f, 'snaps', False):
            if tok.kind == 'abs' or tok.kind == 'deg' and not self._tune: return m
            if all(o[0] in ('by', 'up') for o in tok.ops): x = tok.acc + sum(o[2] for o in tok.ops if o[0] == 'by')
        b = f(m - x, dia, k, self.chord_at(beat)[0])
        return b + x - (np.sign(tok.acc) / 2 if x and tok.acc and abs(b % 1 - .5) < .01 else 0)      # 中立音上的 b #：到相邻的半音，与级数一样

    def fit(self, where, sec):
        """卡点：等比调整此前的速度，使 where 恰好落在第 sec 秒"""
        self.build(); b = self.pos(where)[0]; a = max([x for x, _ in self._fits] + [0.0])
        if b <= a or sec <= self.tm(a): raise YueError(f"卡点 {where} 要晚于上一个卡点")
        self._fits.append((b, sec)); self._ready = False; return self

    def bus(self, name, *fx, gain=0.0):
        """总线：轨道用 send={名: dB} 分一份过来（混响），或用 out=名 整个走这里（编组）；gain 是 dB，也能写 at("A=-3 A.end=0")"""
        self.buses[name] = (list(fx), gain); return self

    def master(self, **k):
        """chain、lufs、tp 覆盖语汇的默认；fx=[...] 是母带之前加在整个混音上的处理"""
        for x in k:
            if x not in ('chain', 'lufs', 'tp', 'fx'): near(x, ['chain', 'lufs', 'tp', 'fx'], '母带参数')
        self.master_opts.update(k); return self

    # —— 说到做到 ——
    def claim(self, kind, where, *a, **k):
        """主张：声明这里是什么，验收时逐条核对是否属实。
        例 s.claim("cadence", "A:4", "HC")；s.claim("canon", "*", leader="a", follower="b", lag=1)。种类见 docs/claims.md"""
        from .rules.core import CLAIMS, load_all
        load_all()
        if kind not in CLAIMS: near(kind, CLAIMS, '主张')
        CLAIMS[kind].bind(a, k)
        for w in where.split(): self._bars_where(w)
        self.claims.append((kind, where, a, k)); return self

    def allow(self, rule, where, why):
        """破格：在 where 有意违反某条规则，必须写出音乐上的理由；会原样写进验收单"""
        from .rules.core import RULES, AUDIO_RULES, load_all
        load_all()
        if rule not in RULES and rule not in AUDIO_RULES: near(rule, [*RULES, *AUDIO_RULES], '规则')
        if len(str(why).strip()) < 6: raise YueError(f"allow(\"{rule}\")：理由要写清是为了什么音乐效果")
        for w in where.split(): self._bars_where(w)
        self.allows.append((rule, where, why)); return self

    # —— 位置 ——
    def _loc(self, w):
        w = w.replace('’', "'"); m = LOC.fullmatch(w)
        if not m: raise YueError(f"位置“{w}”认不出，写成 A、A:3、A:3-4、A#2、A:3.2、A.end 或 *")
        if m[1] == '*': return m, list(self.secs)
        hit = [s for s in self.secs if s.label == m[1]]
        if not hit: near(m[1], dict.fromkeys(s.label for s in self.secs), '段落')
        if m[2]:
            if not any(s.occ == int(m[2]) for s in hit): raise YueError(f"位置“{w}”：{m[1]} 只出现 {len(hit)} 次")
            hit = [s for s in hit if s.occ == int(m[2])]
        a, b = int(m[3]) if m[3] else 1, int(m[4]) if m[4] else int(m[3]) if m[3] else 1
        if a < 1 or b < a: raise YueError(f"位置“{w}”：小节从 1 数起，后一个不能小于前一个")
        if b > max(s.bars for s in hit): raise YueError(f"位置“{w}”：{m[1]} 只有 {max(s.bars for s in hit)} 小节")
        return m, hit

    def _bars_where(self, w):
        """位置词 → [(起小节, 止小节, 优先级, 段)]；A 也管到 A'（优先级低一档）"""
        m, _ = self._loc(w); out = []
        if m[5] or m[6]: raise YueError(f"“{w}”是一个点，这里要写一段，如 A、A:3-4")
        for s in self.secs:
            r = 3 if (s.label == m[1] and m[2]) else 2 if s.label == m[1] else 1 if s.label.rstrip("'") == m[1] else 0 if m[1] == '*' else -1
            if r < 0 or (m[2] and int(m[2]) != s.occ): continue
            a = int(m[3]) - 1 if m[3] else 0; b = int(m[4]) if m[4] else (a + 1 if m[3] else s.bars)
            if a < s.bars: out.append((s.start + a, min(s.start + b, s.start + s.bars), r, s))
        return out

    def pos(self, w):
        """"A"、"A:3"、"A:3.2"（第 3 小节第 2 拍）、"A:3.2.5"（第 2 拍的正中；6/8 里 .33 .67 是附点拍里的第二、三个八分）、"A.end"（段末）、"A:3.end"（第 3 小节末）、"A#2:1"、"start"、"end" → 拍位列表"""
        self.build()
        if w in ('', 'start'): return [0.0]
        if w == 'end': return [self.barb[-1]]
        m, hit = self._loc(w); out = []
        if m[6] and m[5]: raise YueError(f"“{w}”又写了第几拍又写了 .end：小节末写 {w.split(':')[0]}:{m[4] or m[3]}.end")
        if m[4] and not m[6]: raise YueError(f"“{w}”是一段，这里要写一个点，如 A:3 或 A:3.2，这一段的末尾写 {w}.end")
        for s in hit:
            if m[6]: out += [self.barb[s.start + n] - 1e-6 for n in [int(m[4] or m[3] or s.bars)] if n <= s.bars]; continue
            i = s.start + int(m[3] or 1) - 1
            if i >= s.start + s.bars: continue
            b = self.barb[i]
            if m[5]:
                M = self.met[i]; x = float(m[5]); n, u = M.count
                if not 1 <= x < n + 1:
                    k, r = divmod(int(x) - 1, 3); raise YueError(f"位置“{w}”：{M.text} 只有 {n} 拍" + (f"（按附点拍数）；要第 {int(x)} 个{'八' if M.den == 8 else '十六'}分，写 {w.split('.')[0]}.{k + 1}{['', '.33', '.67'][r]}" if M.compound and 1 <= x <= M.num and M.den < 32 else ''))
                f = x % 1; s = round(f * 6) / 6                  # 小数是一拍的几成：.33 .67 .17 .83 就是三分之一、六分之一，不差那一点
                b += (int(x) - 1 + (s if s < 1 and abs(f - s) < .007 else f)) * u
            out.append(b)
        return out

    def where(self, beat):
        """拍位 → “ A 第 3 小节第 2 拍”"""
        i = self._bar(beat); s = next(x for x in self.secs if x.start <= i < x.start + x.bars); k = (beat - self.barb[i]) / self.met[i].count[1] + 1
        return f" {s.label}{'#' + str(s.occ) if s.occ > 1 else ''} 第 {i - s.start + 1} 小节第 {k:.3g} 拍"

    # —— 时间线 ——
    def build(self):
        if self._ready: return
        if not self.secs: raise YueError("先写 form，如 form=\"A:8 B:8\"")
        self._ready = True; N = self.nbars; self._vcache = {}; self.flags = []; self._feels = self._pins = None

        def fill(store, conv, what):
            arr, rk, who = [None] * N, [-1] * N, [None] * N
            for k, (w, v) in enumerate(store):
                for a, b, r, s in ([(0, N, -1, None)] if not w else [x for ww in w.split() for x in self._bars_where(ww)]):
                    for i in range(a, b):
                        if r >= rk[i]: arr[i], rk[i], who[i] = conv(v), r, k
            for k, (w, v) in enumerate(store):
                if w and k not in who: self.flags.append(('dead_statement', None, f"{what}(\"{w}\", {v!r}) 没有一小节用到（被更具体或更晚的语句盖住了）"))
            return arr, who
        self.met, _ = fill(self._meter, Meter.parse, 'meter')
        self.barb = [0.0]
        for m in self.met: self.barb.append(self.barb[-1] + m.bar)
        self.keys, _ = fill(self._key, self._keyparse, 'key')
        self._felt, _ = fill(self._feel, lambda f: f, 'feel')
        lv, who = fill(self._level, str, 'level'); self.lv, self.lvs = np.zeros((N, 2)), []; i = 0
        while i < N:                                         # 每条 level 语句在自己连续占的小节里展开，互不渗透
            j = i
            while j < N and who[j] == who[i] and lv[j] == lv[i]: j += 1
            pts = Track._dyn(None, lv[i], j - i if '|' not in lv[i] and len(_dyncells(lv[i])[0]) > 1 else 1); B = self.barb[i:j + 1]
            for k, c in enumerate(_dyncells(lv[i])[:j - i]):
                if not self.met[i + k].cells(sum(w for _, w in c)): raise YueError(f"level 的“{lv[i]}”第 {k + 1} 小节有 {sum(w for _, w in c)} 格，{self.met[i + k].text} 里分不匀")
            x = np.interp(pts[:, 0], np.arange(j - i + 1), B) if '|' in lv[i] else B[0] + (B[-1] - B[0]) * pts[:, 0]      # 有 | 时一格一小节，否则整段铺开
            self.lvs += _pieces(x, pts[:, 1], B)
            i = j
        self._lvx = [q[0] for q in self.lvs]
        for a, b, u, v in self.lvs: k = self._bar(a); self.lv[k] = [u if a <= self.barb[k] + 1e-9 else self.lv[k][0], v]      # 每小节头尾的值
        tp, _ = fill(self._tempo, lambda v: v, 'tempo'); pts, i = [], 0
        while i < N:
            j = i
            while j < N and tp[j] == tp[i]: j += 1
            qs = self._tempocheck(tp[i])
            for k, q in enumerate(qs if len(qs) > 1 else [qs[0], qs[0]]):
                n = max(len(qs) - 1, 1); pts.append((self.barb[i] + (self.barb[j] - self.barb[i]) * k / n - (1e-7 if k == n else 0), q))
            i = j
        hs = None; self.tm = TempoMap(pts); hs = [(b, s) for w, s in self._holds for b in self.pos(w)]
        self.tm = TempoMap(pts, hs); a = 0.0
        for b, sec in sorted(self._fits):
            k = (self.tm(b) - self.tm(a)) / (sec - self.tm(a))
            if not .6 < k < 1.67: raise YueError(f"卡点 {sec} 秒要把速度乘 {k:.2f}，太离谱；改小节数或基本速度")
            qa, qb, qm = self.tm.bpm(a + 1e-9), self.tm.bpm(b), self.tm.bpm(b - 1e-6)
            pts = sorted([(x, q * k if a <= x < b else q) for x, q in pts] + [(a, qa * k), (b - 1e-7, qm * k), (b, qb)]); a = b
            self.tm = TempoMap(pts, hs)
        self._chordline(N)

    def _chordline(self, N):
        own, rk, cut = [None] * N, [-1] * N, []
        for st in self._chords:
            st[4] = 0
            for a, b, r, s in self._bars_where(st[0]):
                if len(st[1]) > b - a:
                    if r == 2 or r == 3: raise YueError(f"chords(\"{st[0]}\") 给了 {len(st[1])} 小节，但 {s.label} 这里只有 {b-a} 小节")
                    cut.append((st, a, b, self.barb[a], f"和弦 {st[0]} 的 {len(st[1])} 小节在 {s.label} 里只放得下 {b-a} 小节"))
                elif (b - a) % len(st[1]): cut.append((st, a, b, self.barb[b - 1], f"和弦 {st[0]} 的 {len(st[1])} 小节循环进 {s.label} 的 {b-a} 小节，末尾切断"))
                for i in range(a, b):
                    if r >= rk[i]: own[i], rk[i] = (st, i - a), r
        for st, a, b, t, msg in cut:                         # 段末那一小节真的还归它，才算切断；A' 整段重写了和弦就不算
            if own[b - 1] and own[b - 1][0] is st: self.flags.append(('phrase_truncated', t, msg))
        self.ch = []; self.chnotes = []
        for i in range(N):
            if own[i] is None: continue
            (w, bars, counts, text, _), k = own[i]; own[i][0][4] += 1; st, _ = bars[k % len(bars)]; c = counts[k % len(bars)]; M = self.met[i]
            if not M.cells(c): raise YueError(f"chords(\"{w}\") 第 {k % len(bars) + 1} 小节有 {c} 格，{M.text} 里分不匀，用 @ 指明各占几拍，如 I@{max(M.num - 1, 1)} V；没写 @ 的只算一格，不会自动补满。原文：{text[:80]}")
            evs = []
            try: _emit(st, F(0), F(1), k // len(bars), 0, evs, None)
            except YueError as x: raise YueError(f"chords(\"{w}\")：{x}。原文：{text[:80]}") from None
            for e in evs:
                if e.tok.kind == 'tie':
                    if not self.ch or abs(self.ch[-1][1] - self.barb[i]) > 1e-6: raise YueError(f"chords(\"{w}\") 第 {k % len(bars) + 1} 小节开头的“-”没有可延续的和弦")
                    self.ch[-1][1] = self.barb[i] + float(e.d) * M.bar; continue
                tx = e.tok.text; a = self.barb[i] + float(e.t) * M.bar
                chd = None if tx.upper() in ('N.C.', 'NC') else theory.parse_chord(tx, self.key_at(a))
                if chd is not None and chd.root_pc is None: chd = None
                if chd is not None and chd.note: self.chnotes.append((a, tx, chd.note))
                self.ch.append([a, a + float(e.d) * M.bar, chd, tx])
        for st in self._chords:
            if not st[4]: self.flags.append(('dead_statement', None, f"chords(\"{st[0]}\", …) 没有一小节用到"))
        self.chb = np.array([c[0] for c in self.ch])

    def beat_of(self, bar):
        i = int(bar // 1)
        if i < 0: return self.barb[0] + float(bar) * self.met[0].bar
        if i >= self.nbars: return self.barb[-1] + float(bar - self.nbars) * self.met[-1].bar
        return self.barb[i] + float(bar - i) * self.met[i].bar

    def beat_at(self, sec):
        """秒 → 拍位（延长号里的时间都算在那一拍上）"""
        self.build(); a, b = 0.0, float(self.barb[-1])
        if sec <= 0: return 0.0
        if sec >= self.tm(b): return b
        for _ in range(48):
            m = (a + b) / 2
            if self.tm(m) <= sec: a = m
            else: b = m
        return a

    def barlen(self, i): return self.met[min(i, self.nbars - 1)].bar
    def _bar(self, beat): return min(max(int(np.searchsorted(self.barb, beat + 1e-6, side='right')) - 1, 0), self.nbars - 1)
    def meter_at(self, bar): self.build(); return self.met[bar]
    def key_at(self, beat): return self.keys[self._bar(beat)]
    def feel_at(self, i):
        """第 i 小节全体的律动（自己写了 feel 的轨除外）：s.feel 写到的 > Song(feel=) > 鼓型自带的 > 织体自带的；都没有 → None。
        几个型各带各的时只跟一个：先看鼓，再看织体；同是鼓或同是织体，带摇的盖过平的"""
        self.build()
        if self._feels is None:
            self._feels = list(self._felt)
            for i_, (s, b) in enumerate((s, b) for s in self.secs for b in range(s.bars)):
                if self._feels[i_] is not None: continue
                own = [(t.drums, o['feel']) for t in self.tracks.values() if (o := t._owner(s, b)) and o['body'] and o['feel']]
                self._feels[i_] = max(own, key=lambda x: (x[0], x[1] != 'straight'), default=(0, None))[1]
        return self._feels[i]

    def pins(self, tr):
        """摇摆里，这一轨的后半拍被写明的细分钉住的格子对 {(这一对的起拍, 格): 落在几成处}。平还是摇，同一刻全体一个走法：
        节奏组（主旋律、人声、副旋律以外的轨）有谁在这一拍里写了十六分，全体都平；写了三连音，全体的八分都跟第三个三连音走。
        只有一条旋律在跑、另有人守着拍子：跑的人自己平，别人照摇，爵士独奏就是这样；几条旋律一起跑，旋律都平；没有别人守着拍子，全体都平。
        自己写了 feel 的轨只管自己；全体不摇、几条轨自己写了同一种摇摆的，也算一起"""
        if self._pins is None:
            from .perform import get_feel, pinned, swings
            self.build(); self._pins = {}; T = [t for t in self.tracks.values() if t.plays]; F = {}; hit, band = {}, {}
            feel = lambda f: F.setdefault(repr(f), get_feel(f)[0])
            club = lambda t, i: '' if not t.feel else t.name if swings(feel(self.feel_at(i))) else repr(feel(t.feel))
            if any(swings(feel(t.feel or self.feel_at(i))) for t in T for i in range(self.nbars)):
                who = {t.name: k for k, ts in self.people().items() for t in ts}; per = lambda t: who.get(t.name, t.name); tune = lambda t: t.role in ('lead', 'voice', 'counter')
                for t in T:
                    for n in t.snotes():
                        if 'free' in n.p: continue
                        i = self._bar(n.beat); f = feel(t.feel or self.feel_at(i)); c = club(t, i); w = 2 * f.grid; k = int(n.bar_beat / w + 1e-7)
                        if t.role in ('drums', 'perc', 'bass', 'chords', 'arp'): band.setdefault((c, i), set()).add(per(t))
                        if swings(f) and (y := pinned(n.bar_beat / w % 1, f.grid)): hit.setdefault((y, c, i, round(self.barb[i] + k * w, 3), f.grid), set()).add(t)
                for (y, c, i, b, g), ts in sorted(hit.items(), key=lambda x: x[0][:4]):                  # 钉在正中的先定，三连音让它
                    alone = all(map(tune, ts)) and band.get((c, i), set()) - {per(t) for t in ts}      # 旋律跑它的，别人守着拍子
                    for t in T:
                        if club(t, i) == c and (not alone or t in ts or len(ts) > 1 and tune(t)): self._pins.setdefault(t.name, {}).setdefault((b, g), y)
        return self._pins.get(tr.name, {})

    def pulse(self, tr):
        """这一轨逐段的律动 [(起拍, 止拍, {'feel': …})]，给 perform 的 sections"""
        out = []
        for i in range(self.nbars):
            f = tr.feel or self.feel_at(i)
            if out and out[-1][2]['feel'] == f: out[-1][1] = self.barb[i + 1]
            else: out.append([self.barb[i], self.barb[i + 1], {'feel': f}])
        return out

    def level_at(self, beat):
        a, b, u, v = self.lvs[max(bisect.bisect_right(self._lvx, beat + 1e-9) - 1, 0)]; return float(u + (v - u) * np.clip((beat - a) / (b - a), 0, 1))

    def chord_at(self, beat, nxt=False):
        if not len(self.chb): return None, -1
        i = int(np.searchsorted(self.chb, beat + 1e-6, side='right')) - 1
        if nxt: i = i + 1 if i + 1 < len(self.ch) else (0 if self.loop else len(self.ch) - 1)
        elif i < 0 or self.ch[i][1] <= beat + 1e-6: return None, -1
        return self.ch[i][2], i

    def voicing(self, tr, i):
        """这一轨在第 i 个和弦上的排列（从低到高），按最小移动连接"""
        vs = self._vcache.get(tr.name)
        if vs is None:
            vs, prev, four = {}, None, None
            if tr.voicing == 'satb':
                cs = [c[2] if c[2] is not None else 'N.C.' for c in self.ch]; ks = [self.key_at(c[0]) for c in self.ch]
                four = theory.satb(cs, ks)
            for j, (a, b, c, tx) in enumerate(self.ch):
                if c is None: vs[j] = None; continue
                if four: v = sorted(four[j])
                elif tr.voicing in (None, 'root'):
                    r = c.bass(); b0 = r + 12 * np.ceil((tr.at - r) / 12 - 1e-6)
                    v = [b0] + sorted({x for x in ((c.root_pc + iv - b0) % 12 + b0 for iv in c.intervals) if x > b0 + .01})
                else: v = prev = list(theory.voice(c, tr.voicing, tr.lo, tr.hi, prev=prev))
                vs[j] = v
            self._vcache[tr.name] = vs
        return vs[i]
