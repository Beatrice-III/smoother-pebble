"""写谱本身的规则：写了没用上、被切断、与输入不符。编译时发现的可疑写法记在 Song.flags / Track.flags，在这里定性。"""
import collections, re
from .core import rule, audio_rule, Hit
from ..brief import FAMILY
from ..grid import YueError
from ..say import halts

SRC = "docs/language.md"
FLAG = {
    'dead_statement': ('写了却没有一小节用到', '必须', 'play、chords、key、level 等的某一句没有落到任何一小节：全被更具体或更晚写的语句盖住了', '删掉，或改成更具体的位置', dict(s="1 2 3 4", _dead=True), dict(s="1 2 3 4")),
    'phrase_truncated': ('句子被切掉半截', '必须', '几小节的句子或和弦，循环进一段放不满整数遍的小节里，末尾断在半句', '改段长，或给末尾几小节另写收尾', dict(s="1 2 3 4 | 5 4 3 2 | 1 - - -", form="A:4"), dict(s="1 2 3 4 | 5 4 3 2", form="A:4")),
    'slur_into_silence': ('连音或滑音后面没有音', '应当', '带 ~ 或 / 的音，紧接着的位置没有起音', '去掉记号；要往下掉写 {fall}；要接住就把休止换成延续', dict(s="1 2~ . 3"), dict(s="1 2~ 3 .")),
    'alternation_never': ('< > 或 every 永远轮不到', '应当', '句子里写了轮换，但这一段只够走一遍，同名段也只出现一次', '让句子循环起来，或直接写出每一遍', dict(s="<1 5> 2 3 4"), dict(s="<1 5> 2 3 4", form="A:2")),
}


def _mk(id, name, level, doc, fix, bad, good):
    @rule(id, name, "*", level, doc, fix=fix, source=SRC, bad=bad, good=good)
    def _(w):
        for f, beat, msg in getattr(w, 'flags', []):
            if f == id: yield Hit(beat, (), msg)


for _k, _v in FLAG.items(): _mk(_k, *_v)


@rule("dyn_far_from_level", "句子的力度和这一段的力度差太远", "*", "应当", "play 的 dyn 平均档与该段 level 相差 ≥3 档（dyn 是绝对值，会盖掉 level）", fix="改 dyn，或改这一段的 level", source=SRC,
      bad=dict(s=("1 2 3 4", dict(play=dict(dyn="pp"))), level="ff"), good=[dict(s=("1 2 3 4", dict(play=dict(dyn="p"))), level="mp"), dict(form="A:2 A':2", level="mf", levels={"A'": "f"}, s=("1 2 3 4", dict(play=dict(dyn="p"))), **{"s@A'": ("1 2 3 4", dict(play=dict(dyn="mf")))})])
def _(w):
    if w.song is None: return
    from ..song import LEVELS
    import numpy as np
    ks = list(LEVELS.values()); step = lambda v: int(np.argmin([abs(v - k) for k in ks])); B = w.song.barb
    for t in w.song.tracks.values():
        said = set(); line = [(x, y, (u + v) / 2) for x, y, u, v in t.written()] if t.plays else []
        for pl, _, bars in t.owned():                      # 只比它真正管到的小节：被后写的盖掉的那几小节，奏的不是它
            if not pl['dyn'] or id(pl) in said: continue
            q = [(y - x, v) for x, y, v in line if w.song._bar(x + 1e-6) in bars]; d = np.average([v for _, v in q], weights=[z for z, _ in q])
            lv = float(np.mean(w.song.lv[bars]))
            if abs(step(d) - step(lv)) >= 3: said.add(id(pl)); yield Hit(B[bars[0]], (t.name,), f"{t.name} 写 {pl['dyn']}，这一段是 {min(LEVELS, key=lambda k: abs(LEVELS[k]-lv))}")


@rule("home_key_la_based", "把简谱小调（6 当主音）照抄进了小调", "*", "应当", "小调类里，旋律多数乐句停在 6、全曲没有一句停在 1，且 6 的总时值大于 1",
      fix="简谱 1=C 的小调旋律：key 写 C 照抄；或 key 写 A minor，把 6 7 1 2 3 换成 1 2 3 4 5", source=SRC,
      bad=dict(key="A minor", s="6, 1 2 3 | 6 - - . | 3 2 1 7, | 6, - - ."), good=dict(key="A minor", s="1 3 4 5 | 1' - - . | 5 4 3 2 | 1 - - ."))
def _(w):
    m = w.melody
    if m is None or w.song is None or not m.notes or not m.notes[0].key.scale.minorish: return
    ends = [n for n in m.notes if n.next is None or n.next.beat - n.end >= .9]; d = [n.degree for n in ends]
    six = sum(n.dur for n in m.notes if n.degree == (6, 0)); one = sum(n.dur for n in m.notes if n.degree == (1, 0))
    if len(ends) >= 2 and d.count((6, 0)) * 2 > len(d) and (1, 0) not in d and six > one: yield Hit(None, (m,), f"{len(d)} 句里 {d.count((6, 0))} 句停在 6，一句也没停在 1")


# —— 与输入（brief）相符 ——
def T(grid, name, **k):
    """例子用的乐器：不出声，只带登记信息"""
    from ..instruments import instr
    from ..render import Fn
    f = Fn(lambda hz, t, n, r: hz * 0); f.instr = instr(name); f.family = f.instr.family
    return grid, dict(source=f, at='C5' if name in ('flute', 'violin') else 'C3', **k)


FULL = re.compile(r"一直(有声|响)|从头响到尾|没有(停顿|留白)|不(留空|停下)"); ROUND = re.compile(r"和弦.*(循环|来回|反复|到底)")
SUDDEN = ('突然变响', '突然的大声', '突然响', '突强', '一惊一乍', '吓人')
B = dict(use="听", length=9.6, feel="安静", avoid=[], derived=dict(idiom=["classical", "例"], tempo=[100, "例"], meter=["4/4", "例"], key=["C", "例"], form=["A:4", "例"], forces=[["长笛"], "例"]))


@rule("brief_length", "时长与要求不符", "*", "必须", "谱子的长度（到最后一条小节线）：循环曲与 brief.length 差超过 2%；普通曲长出 5% 以上，或短了 5% 且短过 6 秒（短曲 15%）的余音余量", fix="改小节数、速度，或用 s.fit(\"end\", 秒) 卡住", source="docs/brief.md",
      bad=dict(s="1 2 3 4", form="A:4", brief={**B, 'length': 30}), good=dict(s="1 2 3 4", form="A:4", brief=B))
def _(w):
    if not w.brief or w.song is None: return
    from ..brief import seconds, is_loop
    want, got = seconds(w.brief), w.song.tm(w.end); room = 0 if is_loop(w.brief) else max(.05 * want, min(6, .15 * want))
    if got > want * (1.02 if is_loop(w.brief) else 1.05) or got < want * (.98 if is_loop(w.brief) else 1) - room:
        yield Hit(None, (), f"要 {want:g} 秒，谱子现在是 {got:.1f} 秒" + ("" if is_loop(w.brief) else f"（余音另算，可以短到 {want - room:.0f} 秒）"))


@rule("brief_sync", "画面落点没对上", "*", "必须", "brief.sync 的每个时刻，要有一个段落头或小节头落在 1/24 秒之内", fix="s.fit(位置, 秒)", source="docs/brief.md",
      bad=dict(s="1 2 3 4", form="A:4", brief={**B, 'sync': [[3.0, "门开"]]}), good=dict(s="1 2 3 4", form="A:4", brief={**B, 'sync': [[4.8, "门开"]]}))
def _(w):
    if not w.brief or w.song is None: return
    for sec, what in w.brief.get('sync', []):
        d = min(abs(w.song.tm(b) - sec) for b in w.bars)
        if d > 1 / 24: yield Hit(None, (), f"{sec} 秒“{what}”最近的小节头差 {d:.2f} 秒")


@rule("brief_loop", "要无缝循环却写成了有头有尾", "*", "必须", "brief 要循环而 loop=False，或末小节渐慢、延长", fix="loop=True；末小节停在能回到开头的和弦上", source="docs/brief.md",
      bad=dict(s="1 2 3 4", form="A:4", brief={**B, 'use': '游戏循环', 'length': 'loop:9.6'}), good=dict(s="1 2 3 4", form="A:4", brief=B))
def _(w):
    if not w.brief or w.song is None: return
    from ..brief import is_loop
    if is_loop(w.brief):
        if not w.song.loop: yield Hit(None, (), "输入写明要循环，Song(loop=True) 没有写")
        if w.song.tm.bpm(w.end - .01) < .97 * w.song.tm.bpm(w.end - w.meters[-1].bar): yield Hit(w.bars[-1], (), "末小节在渐慢，接回开头会断气")
    elif w.song.loop: yield Hit(None, (), "输入没有要循环，成品却做成了循环")


@rule("brief_avoid", "用了明说不要的东西", "*", "必须", "brief.avoid 的每一项对应到乐器、乐器族或手法，成品里不得出现", fix="删掉这一轨，或换音色", source="docs/brief.md",
      bad=dict(s=("1 2 3 4", dict(role='lead')), d=(dict(kick="x..."), {}), form="A:4", brief={**B, 'avoid': ['鼓']}), good=[dict(s="1 2 3 4", form="A:4", brief={**B, 'avoid': ['鼓']}), dict(s=T("1 2 3 4", "piano"), form="A:4", brief={**B, 'avoid': ['像流行钢琴曲']})])
def _(w):
    if not w.brief or w.song is None: return
    from ..brief import ban
    w.avoid_unchecked, w.avoid_said = [], {}
    for a in w.brief['avoid']:
        if any(k in a for k in SUDDEN): continue                       # 渲染之后量，见 brief_sudden
        if '震音' in a:
            for l in w.lines:
                n = next((n for n in l.notes if any(m and m[0] == 'tremolo' for m in n.marks)), None)
                if n: yield Hit(n.beat, (l.name,), f"说好不要“{a}”，{l.of or l.name} 在这里写了震音")
            continue
        if a.strip() in ('和弦进行', '和声进行', '和弦'):
            if w.chords: yield Hit(w.chords[0][0], (), f"说好不要“{a}”，谱里却写了和弦")
            continue
        if FULL.search(a):
            h = halts(w); w.avoid_said[a] = f"做到了：全体一起停下 {len(h)} 次，合计约 {sum(y - x for x, y in h):.0f} 秒，最长一次 {max((y - x for x, y in h), default=0):.1f} 秒"
            if not h: yield Hit(None, (), f"说好不要“{a}”，全曲却没有一处全体停下来")
            continue
        if '倒字' in a:
            from .core import CLAIMS, ear
            c = CLAIMS['tones']; r = list(c.fn(ear(w), 0.0, w.end, c.bind((), {}))); w.avoid_said[a] = f"按字调核对过：相邻两字走反的不超过 {c.params['max'][0]:.0%}"
            for h in r: yield Hit(h.beat, h.lines, f"说好不要“{a}”：{h.msg}")
            continue
        if ROUND.search(a):
            r = [c.root_pc for _, _, c in w.chords if c.root_pc is not None]; r = [x for i, x in enumerate(r) if not i or x != r[i - 1]]; k = next((k for k in (2, 3, 4) if len(r) >= 2 * k and all(x == y for x, y in zip(r, r[k:]))), None); w.avoid_said[a] = f"查过和弦：全曲用到 {len(set(r))} 个根音，不是同样几个和弦从头转到尾"
            if k or not r: yield Hit(None, (), f"说好不要“{a}”，" + (f"全曲却是同样 {k} 个和弦转到底" if k else '可是没写和弦，核对不了'))
            continue
        b = ban(a)
        if b is None: w.avoid_unchecked.append(a); continue
        fam, ins, gen, pad = b
        for t in w.song.tracks.values():
            f = 'drums' if t.drums else t.family; i = t.instr
            if pad and t.role not in ('pad', 'chords'): continue
            if f in fam or 'drums' in fam and t.role in ('drums', 'perc') or i is not None and (i.name == ins or gen and i.zh.endswith(gen)): yield Hit(None, (t.name,), f"说好不要“{a}”，{t.name} 这一轨却是{t.instr.zh if t.instr is not None else '鼓组' if t.drums else '打击声部' if 'drums' in fam else '合成音色'}")


@rule("brief_forces", "编制和谱子对不上", "*", "应当", "brief.derived.forces 要写全成品里真出声的乐器和鼓件，也不能写了却没有。验收单照它告诉收货的人用了哪些声音；合成音色各人叫法不同，不核对",
      fix="把漏写的补进 forces，或删掉那一轨", source="docs/brief.md", exceptions="笼统写弦乐、鼓组、打击乐、吉他、贝斯的，整族都算说到了",
      bad=[dict(s=T("1 2 3 4", "flute"), c=T("1 - 5, -", "cello"), form="A:4", brief=B), dict(s=T("1 2 3 4", "piano"), form="A:4", brief=B)], good=dict(s=T("1 2 3 4", "flute"), form="A:4", brief=B))
def _(w):
    if not w.brief or w.song is None or 'derived' not in w.brief: return
    if not any(t.instr is not None for t in w.song.tracks.values()): return
    from ..brief import stray
    extra, miss = stray(w.song)
    if extra: yield Hit(None, (), f"谱里还有 {'、'.join(extra)}，编制没有写")
    if miss: yield Hit(None, (), f"编制写了 {'、'.join(miss)}，谱里没有")


@rule("brief_players", "用了名单之外的人", "*", "必须", "brief.players 写了谁来演奏：谱里每件乐器都要在名单上，同一时刻要用的弓弦、管乐、歌手也不能多过名单上的人数。合成音色和环境声不算人，但用途是演出时一样要拦",
      fix="改派给名单上的乐器；一人兼两件（长笛换短笛）或确实能加人，就把它写进 players", source="docs/brief.md", exceptions="players 写了打击乐或鼓组，任何鼓件都算；写了 voice 的，歌手不必再列；笼统写吉他、贝斯、萨克斯，哪一种都算",
      bad=[dict(s=T("1 2 3 4", "flute"), c=T("1 - 5, -", "cello"), form="A:4", brief={**B, 'players': ['长笛', '钢琴']}), dict(s=T("1 2 3 4", "violin"), c=T("3 4 5 6", "violin"), form="A:4", brief={**B, 'players': ['小提琴']})],
      good=dict(s=T("1 2 3 4", "flute"), c=T("(1 3 5) - - -", "piano", role="chords"), form="A:4", brief={**B, 'players': ['长笛', 'piano']}))
def _(w):
    if not w.brief or w.song is None or not w.brief.get('players'): return
    from ..brief import beats
    from ..instruments import instr
    say = [str(x) for x in w.brief['players']]; drummer = any(map(beats, say)); have = [(x, instr(x)) for x in say if not beats(x)]
    match = lambda i: [x for x, h in have if h.name == i.name or x in i.zh]; listed = '、'.join(say); use = collections.defaultdict(list)
    for t in w.song.tracks.values():
        if not t.plays: continue
        if t.drums:
            if not drummer: yield Hit(None, (t.name,), f"{t.name} 是鼓和打击，名单（{listed}）里没有人打")
        elif t.instr is None:
            if w.brief['use'] == '演出': yield Hit(None, (t.name,), f"{t.name} 是合成音色，现场没有人奏它（名单：{listed}）")
        elif match(t.instr): use[t.instr.name].append(t)
        elif not (w.brief.get('voice') and t.family in ('voice', 'choir')): yield Hit(None, (t.name,), f"{t.name} 用的是{t.instr.zh}，名单上只有 {listed}")
    for k, ts in use.items():
        c = len(match(ts[0].instr)); ls = [l for l in w.lines if l.of in {t.name for t in ts} and l.notes]
        if len(ts) <= c or ts[0].family not in ('bowed', 'winds', 'brass', 'voice'): continue           # 键盘、弹拨可以把左右手分成两轨写
        x = next((n.beat for l in ls for n in l.notes if len({m.of for m in ls if m.at(n.beat)}) > c), None)
        if x is not None: yield Hit(x, tuple(t.name for t in ts), f"这里同时要 {len({m.of for m in ls if m.at(x)})} 位{ts[0].instr.zh}，名单上只有 {c} 位")


def _at(song, i):
    """第 i 小节上生效的那条 tempo 原文（不含 fit 的伸缩）"""
    v, rk = None, -2
    for w, x in song._tempo:
        for a, b, r, _ in ([(0, song.nbars, -1, None)] if not w else [y for z in w.split() for y in song._bars_where(z)]):
            if a <= i < b and r >= rk: v, rk = x, r
    return v


@rule("brief_derived", "和自己写下的决定对不上", "*", "必须", "Song 的语汇、起始调、起始拍号、起始速度、曲式与 brief.derived 不同；derived 按段写了速度、拍号的，逐段核对", fix="改谱，或改 derived 并更新理由", source="docs/brief.md",
      bad=[dict(s="1 2 3 4", key="G", form="A:4", brief=B), dict(s="1 2 3 4", form="A:2 B:2", tempos={"B": 80}, brief={**B, 'derived': {**B['derived'], 'form': ["A:2 B:2", "例"], 'tempo': ["100 B=120", "例"]}})],
      good=[dict(s="1 2 3 4", form="A:4", brief=B), dict(s="1 2 3 4", form="A:2 B:2", tempos={"B": 120}, brief={**B, 'length': 8.8, 'derived': {**B['derived'], 'form': ["A:2 B:2", "例"], 'tempo': ["100 B=120", "例"]}})])
def _(w):
    if not w.brief or w.song is None or 'derived' not in w.brief: return
    from ..theory import Key
    from ..meter import Meter, bpm
    from ..brief import split, plan
    d = w.brief['derived']; k = Key.parse(d['key'][0]); form = lambda x: ' '.join(str(x).replace('|', ' ').replace('’', "'").split()); one = lambda x: bpm(str(x).split('>')[0]) if isinstance(x, str) else bpm(x)
    (t0, ts), (m0, ms) = split(d['tempo'][0]), split(d['meter'][0]); same = True
    for what, a, b in (('语汇', d['idiom'][0], w.song.idiom), ('调', k.name, k.name if (k.tonic_pc, k.scale.name) == (w.song.keys[0].tonic_pc, w.song.keys[0].scale.name) else w.song.keys[0].name), ('拍号', Meter.parse(m0).text, w.song._meter[0][1].replace(' ', '')),
                       ('速度', f"{one(t0):g}", f"{one(w.song._tempo[0][1]):g}"), ('曲式', form(d['form'][0]), ' '.join(f'{s.label}:{s.bars}' for s in w.song.secs))):
        if a != b: same = False; yield Hit(None, (), f"{what}：输入里定的是 {a}，谱里是 {b}")
    if same and (ts or ms):                                          # 分段写了速度、拍号的，逐段对
        p = plan(d)
        for s in w.song.secs:
            i = s.start; q = lambda x: x._tempocheck(_at(x, i))[0]
            if p.met[i].text != w.song.met[i].text: yield Hit(w.song.barb[i], (), f"{s.label} 的拍号：输入里定的是 {p.met[i].text}，谱里是 {w.song.met[i].text}")
            if abs(q(p) / q(w.song) - 1) > .02: yield Hit(w.song.barb[i], (), f"{s.label} 的速度：输入里定的是 {q(p):g}，谱里是 {q(w.song):g}（每分钟四分音符数）")


@rule("brief_reason_tempo", "理由里说的速度，谱里没有", "*", "建议", "derived.tempo 的理由里写着快到、慢到某个数，谱里没有一处走到那个速度。理由原样进验收单，收货的人会拿它当真", fix="把理由里的数改成谱里实际的，或把谱改到那个速度", source="docs/brief.md", exceptions="“50 以下”这样的说法；说的是秒、小节、拍的数",
      bad=dict(s="1 2 3 4", form="A:2 B:2", tempos={"B": "100>120"}, brief={**B, 'length': 9, 'derived': {**B['derived'], 'form': ["A:2 B:2", "例"], 'tempo': [100, "末尾推到 140"]}}), good=dict(s="1 2 3 4", form="A:2 B:2", tempos={"B": "100>120"}, brief={**B, 'length': 9, 'derived': {**B['derived'], 'form': ["A:2 B:2", "例"], 'tempo': [100, "末尾推到 120"]}}))
def _(w):
    if not w.brief or w.song is None or 'derived' not in w.brief: return
    from ..say import pace
    have = [x for s in w.song.secs for _, v in pace(w.song, s) for x in v] + [x * u for s in w.song.secs for u, v in pace(w.song, s) for x in v]
    for m in re.finditer(r"到\s*(\d{2,3})(?!\d|\s*(?:秒|小节|拍|分|%|以|左右|多|度|年))", str(w.brief['derived']['tempo'][1])):
        if min(abs(int(m[1]) - x) for x in have) > 2: yield Hit(None, (), f"理由里说到 {m[1]}，谱里最慢 {min(have):.0f}、最快 {max(have):.0f}，没有走到这个数的地方")


@rule("brief_keep", "动了说好不能动的旋律", "*", "必须", "brief.keep 的旋律（级数与时值）要原样出现在某一条线里，允许移调", fix="还原，或先问对方", source="docs/brief.md",
      bad=dict(s="1 2 3 1 | 5 - - -", brief={**B, 'length': 4.8, 'keep': dict(key="C", melody="1 2 3 4 | 5 - - -")}), good=dict(s="1 2 3 4 | 5 - - -", brief={**B, 'length': 4.8, 'keep': dict(key="G", melody="1 2 3 4 | 5 - - -")}), ear="起音")
def _(w):
    k = (w.brief or {}).get('keep')
    if not k or w.song is None: return
    from ..song import Song
    from ..render import Fn
    from ..grid import P
    p = P(k['melody']); s = Song('keep', idiom=w.idiom, key=k.get('key', 'C'), meter=k.get('meter', w.meters[0].text), form=f"A:{p.bars}", human=0)
    want = [(n.beat, n.beats, n.midi) for n in s.track('k', Fn(lambda *a: 0), 'lead').play('A', p).snotes()]
    sig = lambda ns: [(round(b - ns[0][0], 3), round(d, 3), round(m - ns[0][2], 2)) for b, d, m in ns]
    t = sig(want)
    for l in w.lines:
        ns = [(n.beat, n.dur, n.midi) for n in l.notes]
        if any(sig(ns[i:i + len(t)]) == t for i in range(len(ns) - len(t) + 1)): return
    yield Hit(None, (), "哪一条线里都找不到原样的那段旋律")


def _quiet(jump):
    """两段音：后一段比前一段响 jump dB"""
    from .sound import _au, _tone, _at
    import numpy as np
    x = _tone(4.0); a = _au(np.concatenate([_at(x, -34), _at(x, -34 + jump)]), idiom='ambient'); a.song = type('S', (), dict(brief={**B, 'avoid': ['突然变响']}))(); a.beat = lambda sec: None
    return a


@audio_rule("brief_sudden", "说好不要突然变响", "*", "必须", "brief.avoid 里写了突然变响一类的话，成品却在一秒之内响起来 10 LU 以上，而且比前面 6 秒里最响的一刻还高 6 LU", fix="这一处的 level 或 dyn 提前几小节渐强，或让新进的轨从 p 起", source="docs/brief.md",
            bad=lambda: _quiet(16), good=lambda: _quiet(3))
def _(au):
    import numpy as np
    b = getattr(au.song, 'brief', None) or {}
    if not any(k in a for a in b.get('avoid', []) for k in SUDDEN): return
    m = np.maximum(au.L['M'], -60.0); last = -99
    for i in range(20, len(m)):
        if m[i] > -45 and m[i] - m[i - 10] > 10 and m[i] - m[max(0, i - 60):i - 9].max() > 6 and i - last > 30:
            last = i; yield Hit(au.beat(i / 10), (), f"文件第 {i / 10:.0f} 秒，一秒之内响了 {m[i] - m[i - 10]:.0f} LU")


@audio_rule("brief_file_length", "成品文件和要的时长差太多", "*", "必须", "非循环曲连同余音，与 brief.length 相差超过 5%（至少容 6 秒）；画面用途由程序定到整长，差 0.05 秒以上就算", fix="余音太长就缩短末段的混响或延长；不够长就加小节", source="docs/brief.md",
            bad=lambda: _len(20), good=lambda: _len(4))
def _(au):
    from ..brief import seconds, is_loop, FRAMED
    b = getattr(au.song, 'brief', None)
    if not b or au.G.get('part') or is_loop(b): return
    got, want = len(au.mix) / au.sr, seconds(b); tol = .05 if b['use'] in FRAMED else max(6, .05 * want)
    if abs(got - want) > tol: yield Hit(None, (), f"要 {want:g} 秒，文件连余音是 {got:.1f} 秒")


def _len(want):
    a = _quiet(3); a.song.brief = {**B, 'length': want}; return a
