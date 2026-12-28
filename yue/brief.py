"""输入：brief（JSON）。先核对再开工；没给的由 agent 推导并写明理由，两样都进验收单。字段与例子见 docs/brief.md。"""
import json, re
from pathlib import Path
from .grid import YueError
from .song import near

USES = {   # 用途: 写的时候要记得什么（响度目标在 idioms.USE）
    '听': '', '睡前': '没有突强；高频和起音都软', '学习工作': '少旋律，不抢注意力', '短片': '给对白留位', '片尾': '跟在对白后面起，不突然变响', '广告': '前两秒就要认得出', '游戏循环': '首尾相接，末尾悬着接回开头',
    '舞池': '段长为 8 小节的倍数', '演出': '真人奏得出来', '教学': '所示范的东西要清楚', '发布': ''}
FRAMED = ('短片', '片尾', '广告')      # 跟着画面走的用途：成品文件定到整长
RELEASE = {'spotify': -14, 'youtube': -14, 'apple music': -16, '广播': -23, '电视': -23}      # 各家公布的归一目标 LUFS；其余平台没有公布，按用途走
PLAYER = ('业余', '学生', '职业')
DRUMMER = ('鼓', '鼓组', '架子鼓', '爵士鼓', '打击乐', '打击', '锣鼓', '大鼓', '手鼓', 'drums', 'drum kit', 'percussion')      # players 里写哪个都算有人管打击


def beats(x):
    """名单上的这一位是不是管打击的：笼统的叫法，或任何一件鼓的名字（里克、铃鼓、康加、tabla_na…）"""
    from .patterns import DRUMS, drum
    if str(x).lower() in DRUMMER or len(str(x)) > 1 and any(d.zh.startswith(str(x)) for d in DRUMS.values()): return True
    try: return bool(drum(str(x)))
    except YueError: return False


LANG = ('zh', 'yue', 'en', 'de', 'fr', 'it', 'es', 'pt', 'la', 'ja', 'ko', 'ru')
TAKE = ('节奏', '音色', '曲式', '和声', '旋律写法', '情绪')
KEYS = dict(title=str, use=str, length=(int, float, str), feel=str, avoid=list, ref=dict, sync=list, players=list, level=str, lyrics=str, lang=str, voice=str, keep=dict, derived=dict, loudness=(int, float), release=str, note=str)
NEED = ('idiom', 'tempo', 'meter', 'key', 'form', 'forces')


def num(x): return x if not re.fullmatch(r"\d+(\.\d+)?", x) else float(x) if '.' in x else int(x)


def split(v):
    """derived 的 tempo、meter → (起始值, {位置: 值})。"54 B=106 T=60>46"：先写起始值，换了的段落用 位置=值 另写"""
    if not isinstance(v, str): return v, {}
    a, *rest = v.split(); out = {}
    for x in rest:
        w, _, y = x.partition('=')
        if not y: raise YueError(f"“{v}”里的“{x}”认不出；先写起始值，再写 段落=值，如 \"54 B=106\"")
        out[w] = num(y)
    return num(a), out


def plan(d):
    """derived 的曲式、拍号、速度 → 只有时间线的空 Song，段落位置的写法与谱里相同"""
    from .song import Song
    (t, ts), (m, ms) = split(d['tempo'][0]), split(d['meter'][0])
    s = Song('brief', idiom=d['idiom'][0], key=d['key'][0], tempo=t, meter=m, form=d['form'][0], human=0)
    for w, v in ts.items(): s._loc(w); s.tempo(w, v)
    for w, v in ms.items(): s.meter(w, v)
    s.build(); return s


def load(b, written=False):
    """文件路径或 dict → 核对过的 dict。written=True：谱已经写好，时长按谱子量，不再估"""
    if isinstance(b, (str, Path)):
        try: b = json.loads(Path(b).read_text(encoding='utf-8'))
        except json.JSONDecodeError as e: raise YueError(f"brief 不是合法的 JSON：{e}") from None
    return check(dict(b), written=written)


def loudness(b, idiom):
    """输入里点名的响度：loudness 直接用；release 是有公布目标的平台时，只往下调不往上推"""
    if b.get('loudness') is not None: return float(b['loudness'])
    x = RELEASE.get(str(b.get('release', '')).lower())
    if x is None: return None
    from .idioms import target
    return float(min(x, target(idiom, b['use'])[0]))


def seconds(b): return float(str(b['length']).split(':')[-1])
def is_loop(b): return str(b['length']).startswith('loop')


def check(b, full=True, written=False):
    miss = [k for k in ('use', 'length', 'feel', 'avoid') if k not in b or b[k] in (None, '')]
    if miss: raise YueError(f"brief 缺必填项：{'、'.join({'use': 'use（用在哪、谁在听）', 'length': 'length（多长，秒）', 'feel': 'feel（什么感觉，从什么到什么）', 'avoid': 'avoid（不要什么，没有写 []）'}[k] for k in miss)}。只问对方缺的这几项")
    for k, v in b.items():
        if k not in KEYS: near(k, KEYS, 'brief 字段')
        if not isinstance(v, KEYS[k]): raise YueError(f"brief 的 {k} 类型不对：{v!r}")
    if b['use'] not in USES: near(b['use'], USES, '用途')
    if not re.fullmatch(r"(loop:)?\d+(\.\d+)?", str(b['length'])) or not 3 <= seconds(b) <= 3600: raise YueError(f"length 写秒数，或 \"loop:60\"；收到 {b['length']!r}")
    if b['use'] == '游戏循环' and not is_loop(b): raise YueError("用途是游戏循环，length 要写成 \"loop:秒数\"")
    if 'ref' in b and b['ref'].get('取') not in TAKE: raise YueError(f"参考曲要说明取它的哪一点：{'、'.join(TAKE)}")
    for x in b.get('sync', []):
        if len(x) != 2 or not 0 <= float(x[0]) <= seconds(b): raise YueError(f"sync 每项写 [秒, 事件]，且在曲长之内；收到 {x}")
    if 'level' in b and b['level'] not in PLAYER: near(b['level'], PLAYER, '演奏水平')
    if 'lang' in b and b['lang'] not in LANG: raise YueError(f"lang 写语种代号（{' '.join(LANG)}），yue = 粤语；收到 {b['lang']!r}")
    if 'loudness' in b and not -30 <= b['loudness'] <= -6: raise YueError(f"loudness 是 LUFS，-30 到 -6 之间，如 -14；收到 {b['loudness']}")
    if 'keep' in b:
        if not b['keep'].get('melody'): raise YueError('keep 写成 {"key": "C", "melody": "1 2 3 1 | …"}，拍号不是 4/4 时加 "meter"')
        from .grid import pat
        pat(b['keep']['melody'])
    for x in b.get('players', []):
        from .instruments import instr
        if not beats(x): instr(x)
    if b.get('lyrics') and not b.get('voice'): raise YueError("有歌词就要写 voice（声种，如 女高、流行男声）")
    if full:
        d = b.get('derived') or {}
        miss = [k for k in NEED if k not in d]
        if miss: raise YueError(f"brief.derived 还缺你的决定：{'、'.join(miss)}。每项写 [值, 由什么推出]")
        for k, v in d.items():
            if not (isinstance(v, list) and len(v) == 2 and str(v[1]).strip()): raise YueError(f"derived.{k} 要写成 [值, 由什么推出]，理由不能空")
        from .rules.core import IDIOMS
        if d['idiom'][0] not in IDIOMS: near(d['idiom'][0], IDIOMS, '语汇')
        try: s = plan(d)
        except YueError as e: raise YueError(f"brief.derived：{e}") from None
        sec = s.tm(s.barb[-1])
        if not written and abs(sec / seconds(b) - 1) > .15:
            raise YueError(f"曲式 {s.nbars} 小节、拍号 {d['meter'][0]}、速度 {d['tempo'][0]} 约 {sec:.0f} 秒，与要求的 {seconds(b):.0f} 秒差太多；改小节数或速度"
                           "。中途换速度、换拍号的曲子按段写明，如 tempo 写 \"54 B=106\"、meter 写 \"4/4 B=2/4\"")
        if not isinstance(d['forces'][0], list): raise YueError("derived.forces 的第一项是数组，如 [[\"钢琴\", \"弦乐\"], \"一前景一背景\"]")
        for a in b['avoid']:
            for f in d['forces'][0]:
                if banned(a, f): raise YueError(f"编制里有“{f}”，但对方说了不要“{a}”")
    return b


def ban(a):
    """“不要 a”里程序核对得了的部分 → (族名集合, 乐器名, 笼统叫法, 只管铺底)；说的是写法、感觉的 → None"""
    from .instruments import instr
    b = bare(a); pad = '铺底' in b or '垫底' in b; b = re.sub(r"的?(铺底|垫底|音色|伴奏)的?", '', b).strip() or b
    if b in FAMILY: return set(FAMILY[b].split()), None, None, pad
    if b in GENERIC: return set(), None, b, pad
    try: return set(), instr(b).name, None, pad
    except YueError: return None


FAMILY = {'鼓': 'drums', '打击': 'drums', '打击乐': 'drums', '弦乐': 'bowed', '铜管': 'brass', '木管': 'winds', '管乐': 'winds brass', '人声': 'voice choir', '合唱': 'choir', '电子': 'synth', '合成器': 'synth', '电子音色': 'synth'}
GENERIC = ('吉他', '贝斯', '萨克斯', '二胡', '胡琴', '提琴', '笛', '号', '锣', '钹')      # 笼统的叫法：木吉他、电吉他都算吉他


def bare(a): return a if a in ('大鼓', '人声', '合成器', '打击乐器') else re.sub(r"^(不要|不用|任何|所有|大)|(的声音|声|(?<!合成)器)$", '', str(a).strip())


def stray(song):
    """编制与谱子对账 → (谱里真出声、编制却没提的, 编制写了、谱里却没有的)。合成音色各人叫法不同，不核对；吉他、贝斯、键盘按族对，管弦按件对"""
    from .instruments import instr
    from .patterns import DRUMS
    from .say import names
    said = [str(x) for x in song.brief['derived']['forces'][0]]; nm = names(song); have, mine, hits = [], [], set()

    def ins(x):
        try: return instr(re.split('[（(，,：:]', x)[0].strip())
        except YueError: return None
    known = [i for x in said if (i := ins(x)) is not None]; OWN = ('bowed', 'winds', 'brass', 'voice'); low = lambda i: i.family == 'bass' or i.name in ('contrabass', 'double_bass')
    near_ = lambda i, k: i.name == k.name or low(i) and low(k) or i.family == k.family and i.family not in OWN
    kit = any(re.search('鼓组|架子鼓|鼓刷|打击|节奏组|锣鼓', x) or x.lower() in DRUMMER for x in said)
    for t in song.tracks.values():
        if not t.plays or not t.snotes(): continue
        if t.drums: hits |= {DRUMS[d].zh for d in {n.p.get('drum') for n in t.snotes()} if d in DRUMS}; have += [] if kit or nm[t.name] in ('鼓机', '鼓组', '架子鼓') else [x for x in nm[t.name].split('、') if not any(x in s or s in x for s in said)]; continue
        i = t.instr
        if i is None: continue
        mine.append(i); fam = [k for k, v in FAMILY.items() if i.family in v.split()] + (['弦', '低弦'] if i.family == 'bowed' else [])
        if not (any(i.zh in s or s in i.zh or s.startswith(tuple(fam)) for s in said if s) or any(near_(i, k) for k in known)): have.append(i.zh)
    miss = [k.zh for k in known if k.family not in ('synth', 'drums') and k.zh not in hits and not any(near_(k, i) or k.zh in i.zh or i.zh in k.zh or i.family == k.family and getattr(i, 'section', False) for i in mine)]
    return list(dict.fromkeys(have)), list(dict.fromkeys(miss))


def banned(a, f):
    """“不要 a”是不是点名了编制里的 f。只认整个词就是乐器（族）的说法；“像流行钢琴曲”说的是写法，不等于不要钢琴"""
    from .instruments import instr
    a, f = bare(a), str(f)
    if a == bare(f) or a in FAMILY and f.startswith(a): return True
    if a in GENERIC: return f.endswith(a)
    try: return instr(a).name == instr(f).name
    except YueError: return False


def skeleton(b, name):
    """核对过的 brief → 谱的骨架文件内容"""
    d = {k: v[0] for k, v in b['derived'].items()}; labs = [w.split(':')[0] for w in d['form'].split()]; own = [x for x in dict.fromkeys(labs) if not x.endswith("'")]
    t = b.get('title') or name; q = '"""'; (tp, ts), (mt, ms) = split(d['tempo']), split(d['meter'])
    ls = [f"{q}{t}", '', '一句话（这首让听的人经历什么）：', '', '主题候选与取舍：', q, 'from yue import *', '',
          f"s = Song({t!r}, idiom={d['idiom']!r}, key={d['key']!r}, tempo={tp!r}, meter={mt!r}, form={d['form']!r},",
          f"         loop={is_loop(b)}, brief=\"{name}.brief.json\")", *[f's.meter("{w}", {v!r})' for w, v in ms.items()], *[f's.tempo("{w}", {v!r})' for w, v in ts.items()], '', '# 骨架：每段的能量 0–10、谁在场', *[f"# {x}：" for x in labs], '',
          '# 曲式与乐句（说到做到，写法见 docs/language.md 第 7 节）', '# s.claim("shape", "*", "…")', *[f'# s.claim("plan", "{x}", "…")' for x in own], '', '# 和声', *[f'# s.chords("{x}", "…")' for x in own], '', '# 主题与声部', f"# 编制：{'、'.join(map(str, d['forces']))}", '']
    if b.get('sync'): ls += ['# 画面落点：把“段落”换成该在这一刻开始的位置，如 B 或 B:3', *[f'# s.fit("段落", {x[0]})   # {x[1]}' for x in b['sync']], '']
    return '\n'.join(ls) + '\n'
