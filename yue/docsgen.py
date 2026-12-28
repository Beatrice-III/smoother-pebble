"""从程序生成 docs/claims.md、rules.md、synth.md 和 yue/assets/声音来源.md（python -m yue words 时一并写出），文档因此不会和程序对不上；find 与 rules 两个命令的内容也在这里。"""
from .rules import RULES, AUDIO_RULES, CLAIMS, REQ, IDIOMS, load_all
from .idioms import IDIOM

AREA = dict(writing='写谱与输入', written='写了就要做到', design='安排：留白、紧接、小节头', counterpoint='对位', harmony='和声', form='曲式', melody='旋律与词曲', rhythm='节奏', jazzpop='爵士与流行', orchestration='配器与人声', voices='配器与人声', world='中国与世界各传统', modern='二十世纪以来', sound='声音与混音')
NOTE = '（程序生成：python -m yue words，不要手改）'


def tidy():
    """载入全部规则，按领域排好次序：先被谁导入过，不该影响文档的次序"""
    load_all(); k = list(AREA)
    for d in (RULES, AUDIO_RULES, CLAIMS):
        xs = sorted(d.items(), key=lambda x: k.index(x[1].area) if x[1].area in k else 99); d.clear(); d.update(xs)


def words():
    from .kit import words as w
    tidy(); return w()


def _areas(xs):
    """按领域分组，次序照 AREA"""
    by = {}
    for x in xs: by.setdefault(AREA.get(x.area, x.area), []).append(x)
    return [(a, by[a]) for a in dict.fromkeys([*AREA.values(), *by]) if a in by]


def _who(ids): return '全部语汇' if set(IDIOMS) <= set(ids) else '、'.join(IDIOM[i]['zh'] for i in ids)
def _yes(d): return {True: '是（True）', False: '否（False）'}.get(d, d) if isinstance(d, bool) else d
def _cell(s): return ' '.join(str(s).split()).replace('|', '\\|')


def _call(c):
    """好例里第一条这种主张 → 可照抄的写法"""
    for ex in (c.good if isinstance(c.good, list) else [c.good]):
        for cl in (ex or {}).get('claims') or []:
            if cl[0] == c.kind:
                kw = next((x for x in cl[2:] if isinstance(x, dict)), {}); a = [repr(x).replace("'", '"') if "'" not in str(x) else f'"{x}"' for x in cl[2:] if not isinstance(x, dict)]
                return f's.claim("{c.kind}", ' + ', '.join([f'"{cl[1]}"', *a, *(f'{k}=' + (f'"{v}"' if isinstance(v, str) else str(v)) for k, v in kw.items())]) + ')'
    return ''


def claims():
    tidy(); o = [f"# 主张{NOTE}", '', '`s.claim(种类, 位置, …)`：声称这里是什么，`check` 与 `build` 就逐条核对是不是；不属实就过不了关。', '',
                     "- 位置写法与别处相同（`A`、`A:3-4`、`*`）。写在 `A` 上的主张也管 `A'`；`A'` 自己另写了同类主张，就以自己的为准。",
                     '- 音高按听到的核对：`{harmonic 2}` 按响出来的那个音，弯音按停住的地方（推上去停 0.12 秒以上就算到过），没有八尺的管风琴音栓、自带升降八度的合成音色按实际的高低。只有 `open_strings` 看写下的是哪根弦。', '- 参数按表里的次序写，或写成 `名字=值`。标“必填”的不能省。']
    for a, cs in _areas(CLAIMS.values()):
        o += ['', f"## {a}"]
        for c in cs:
            o += ['', f"### {c.kind}", '', c.doc + '。', '']
            if x := _call(c): o += [f"`{x}`", '']
            for n, (d, opts, doc) in c.params.items():
                o.append(f"- `{n}`（{'必填' if d is REQ else f'不写 = {_yes(d)}' if d not in (None, '') else '可不写'}）{doc}" + (f"。可选：{'、'.join(f'`{q}`' for q in opts)}" if isinstance(opts, (tuple, list)) and set(opts) != {True, False} and not all(str(q) in doc for q in opts) else ''))
            if not c.params: o.append('没有参数。')
    return '\n'.join(o) + '\n'


def rules():
    tidy(); allr = [*RULES.values(), *AUDIO_RULES.values()]; n = lambda l: sum(r.level == l for r in allr)
    o = [f"# 规则{NOTE}", '', f"共 {len(allr)} 条：必须 {n('必须')}、应当 {n('应当')}、建议 {n('建议')}。“必须”“应当”要改掉或写 `s.allow(\"规则名\", \"位置\", \"理由\")`；“建议”只提醒，不拦。",
         '每条的处理办法、例外与出处：`python -m yue find 规则名`。声音规则在渲染之后量成品，只在 `build` 时查。']
    for t, rs in (('谱面', RULES.values()), ('声音', AUDIO_RULES.values())):
        for a, xs in _areas(rs):
            o += ['', f"## {t}：{a}", '', '| 规则名 | 级别 | 说的是 | 什么时候算违反 | 适用 |', '|---|---|---|---|---|']
            o += [f"| `{r.id}` | {r.level} | {_cell(r.name)} | {_cell(r.doc)} | {_who(r.idioms)} |" for r in xs]
    return '\n'.join(o) + '\n'


def synth():
    """从零造音色的字段表，与哪些参数能随时间变"""
    from importlib import import_module
    Y = import_module('yue.synth')                                   # yue.synth 这个名字在包里是函数
    from .fx import FX
    row = lambda k, p: f"- `{k}`" + ('' if isinstance(p.default, dict) or p.default in (None, '') else f" = {p.default}") + (f"（{p.lo:g}–{p.hi:g}{p.unit}）" if isinstance(p.lo, (int, float)) and p.lo is not None else f"（{p.unit}）" if p.unit else '') + f" {p.doc}"
    tab = lambda d: [row(k, p) for k, p in d.items()]
    o = [f"# 造音色{NOTE}", '', '预设加覆盖：`synth("acid", cutoff=500, res=.6)`。从零造：`synth([{层}, {层}…], gain=-6)`，每层是一个字典；`play(…, cutoff=900)` 只改这一次。', '',
         '```python', 'lead = synth([{"osc": "saw", "unison": 3, "detune": 9, "filter": {"type": "lp24", "cutoff": 900, "res": .3}, "env": {"a": .01, "d": .3, "s": .6, "r": .2},', '               "modenv": {"to": "cutoff", "depth": 2, "d": .25}, "lfo": {"to": "pitch", "rate": 5, "depth": .15, "delay": .4}},', '              {"osc": "sine", "semi": -12, "level": -6}], gain=-3)', '```', '',
         '信号走法：振荡器 → 环形调制 → 滤波器 → 推量 → 音量包络 → 声像，各层相加后再过整体参数。标“可走曲线”的可以写成 `[[秒, 值], …]`。', '覆盖的写法：`cutoff=` 改所有层的滤波器；`L1__level=-3`（或给层起了 `name` 就写层名）只改那一层，两个下划线代替点号。',
         '', '## 一层里可以写', '', *tab(Y.LAYER), '', '## 音量包络 `env`', '', *tab(Y.ENV), '', '## 滤波器 `filter`', '', *tab(Y.FILTER), '', '## 调制包络 `modenv`', '', '`to` 可选：' + '、'.join(f"`{k}` {v}" for k, v in Y.TARGETS.items()) + '；其余同音量包络，另有 `depth` 深度。', '', '## 低频振荡 `lfo`', '', *tab(Y.LFO), '', '## 环形调制 `ring`', '', *tab(Y.RING), '', '## 振荡器 `osc`', '']
    uni = {k: Y._UNI[k] for k in Y._UNI}; o += ['齐奏类（正弦、锯齿、方波、三角、脉冲、齐奏锯齿、加法、波表、人声）都收：' + '　'.join(f"`{k}` {p.doc}" for k, p in uni.items()), '']
    o += [f"- `{k}` {zh}" + (f"：{'；'.join(f'`{a}` {p.doc}' for a, p in ps.items() if a not in uni)}" if any(a not in uni for a in ps) else '') for k, (zh, ps) in Y.OSC.items()]
    o += ['', '`fm` 的每个算子：' + '；'.join(f"`{k}` {p.doc}" for k, p in Y.OP.items() if k not in Y.ENV) + '；另可写包络 a d s r。', '', '## 整体参数', '', *[row(k, p) for k, p in Y.PATCH.items() if k not in ('cal', 'layers', 'doc', 'cat', 'range')],
          '', '## 能随时间变的参数', '', '写成 `at("A=400 A.end=6000")`。轨道的 `gain` `pan` `width` `send` 和总线的 `gain` 都能；效果里能的是：', '']
    return '\n'.join(o + [f"- `E.{n}`：{'　'.join(c)}" for n, f in FX.items() if (c := [k for k, p in f.params.items() if p.curve and p.kind in ('num', 'time', 'rate')])] + ['', '其余参数只收单个值，写了 `at(…)` 会报错。']) + '\n'


SAME = {'短片': '影视', '电影': '影视', '配乐': '影视', '睡前': '助眠', '萨尔萨': 'salsa', '拉格': 'raga', '华尔兹': '圆舞曲', '八比特': '八位机', '8bit': '八位机', 'big band': '大乐队'}      # 提要求的人会用的词 → 库里的叫法


def lookup(word):
    """find 的一个词。E.filter、s.claim 这类写法去掉前缀"""
    import re
    from .kit import find
    from .grid import YueError
    q = re.sub(r"^(E|s|gen|sets|P)\.|\(.*\)$", '', str(word).strip()); q = SAME.get(q, q)
    try: return find(q)
    except YueError as e: return str(e)


def rules_for(idiom):
    """一种语汇适用的规则，按级别列"""
    from .grid import YueError
    load_all()
    if idiom not in IDIOMS:
        idiom = next((k for k, v in IDIOM.items() if v['zh'] == idiom), idiom)
        if idiom not in IDIOMS: raise YueError(f"没有语汇“{idiom}”；可用 {'、'.join(IDIOMS)}")
    rs = [r for r in [*RULES.values(), *AUDIO_RULES.values()] if idiom in r.idioms]
    return '\n'.join([f"{IDIOM[idiom]['zh']}（{idiom}）适用的规则 {len(rs)} 条；例外与改法用 find 规则名 看"] + [f"[{r.level}] {r.id}　{r.name}：{_cell(r.doc)}" for l in ('必须', '应当', '建议') for r in rs if r.level == l])


def write(folder='docs'):
    """words.md、claims.md、rules.md、synth.md 一起重写，还有录音的出处 assets/声音来源.md → [路径]"""
    from pathlib import Path
    from .credits import FILE, page
    out = []
    for p, f in ((Path(folder) / 'words.md', words), (Path(folder) / 'claims.md', claims), (Path(folder) / 'rules.md', rules), (Path(folder) / 'synth.md', synth), (FILE, page)):
        p.write_text(f(), encoding='utf-8', newline='\n'); out.append(str(p))
    return out
