"""把谱里的事说成人话，check 与验收单共用：主张、位置、速度、拍号、编制。
主张一种一句，由实参填出。参数说明是写给作曲的人看的填法，一个字也不能进这些句子；新加主张要在 SAY 里补一句，selftest 会逐条核对。"""
import re
from .grid import YueError, note_num

CAD = dict(PAC='完满收住', IAC='收住但留点余地', HC='停在属和弦上，悬着', PHC='低音半音下行停在属和弦上，悬着', DC='眼看要收又拐开', EC='收的一刻落空', PC='由下属和弦轻轻收住', MC='停一口气，转去新的一段', open='不收', none='不作停顿')
LONG = {.125: '三十二分音符', .25: '十六分音符', .5: '八分音符', .75: '附点八分音符', 1: '四分音符', 1.5: '附点四分音符', 2: '二分音符', 3: '附点二分音符', 4: '全音符'}
g_ = lambda x: f"{float(x):.4g}"


def long(q):
    """几个四分音符 → 音符名；没有现成名字的说几个四分音符"""
    return LONG.get(round(float(q), 4)) or f"{g_(q)} 个四分音符"


def names(song):
    """{轨名: 谱上印的名字}。同一位演奏者的几条线，名字后面带轨名"""
    if getattr(song, '_names', None) is None or set(song._names) != set(song.tracks):
        try:
            from .engrave import song_tracks
            got = {x['id']: x['name'] for x in song_tracks(song)[0]}
        except Exception: got = {}                                   # 谱子写不出来时另有一关会报，这里只要名字
        def plain(t):
            from .patterns import DRUMS
            ds = [DRUMS[d].zh for d in dict.fromkeys(n.p.get('drum') for n in t.snotes()) if d in DRUMS] if t.drums else []
            return t.instr.zh if t.instr is not None else '、'.join(ds) if 0 < len(ds) < 4 else '鼓组' if ds else t.name
        song._names = {k: got.get(k) or plain(t) for k, t in song.tracks.items()}
    return song._names


def _runs(ns):
    """小节号 → “3–4、9”；隔几小节一次的长串写成 2、4…16"""
    ns = sorted(set(ns)); out = []; i = 0
    while i < len(ns):
        j = i; d = ns[i + 1] - ns[i] if i + 1 < len(ns) else 0
        while j + 1 < len(ns) and ns[j + 1] - ns[j] == d: j += 1
        if d > 1 and j - i < 4: j = i                                # 三四处就一一写出来
        out.append(f"{ns[i]}" if i == j else f"{ns[i]}–{ns[j]}" if d == 1 else f"{ns[i]}、{ns[i + 1]}…{ns[j]}"); i = j + 1
    return '、'.join(out)


def spots(song, where, clock=True):
    """位置词 → “A 段第 3–4 小节（0:12）”；只有一处时带上时间"""
    if where.strip() == '*': return '全曲'
    by = {}
    for w in where.split():
        m = song._loc(w)[0]; lab = m[1].replace("'", '′') + (f" 第 {m[2]} 次" if m[2] else ''); v = by.setdefault(lab, [])
        if m[3]: v += range(int(m[3]), int(m[4] or m[3]) + 1)
    s = '，'.join(f"{k} 段" + (f"第 {_runs(v)} 小节" if v else '') for k, v in by.items())
    if ' ' in where.strip() or not clock: return s
    t = song.tm(song.barb[song._bars_where(where)[0][0]]) if song._bars_where(where) else 0
    return f"{s}（{int(max(t, 0) // 60)}:{int(max(t, 0) % 60):02d}）"


class _C:
    """一条主张的上下文：在哪首、哪一段"""
    def __init__(s, song, where):
        song.build(); s.song, s.where = song, where; bs = [(x[0], x[1]) for w in where.split() for x in song._bars_where(w)]
        s.all = bs if where.strip() != '*' else [(0, song.nbars)]; s.i, s.j = s.all[0] if s.all else (0, song.nbars); s.met = song.met[s.i]; s.key = song.keys[s.i]

    @property
    def w(s):
        """整理成的 Work：有几句话要照实际响的音来说"""
        from .rules.core import ear, from_song
        if getattr(s.song, '_said', None) is None: s.song._said = ear(from_song(s.song), '停住')
        return s.song._said

    def who(s, x):
        """轨名（空格、逗号、加号隔开，后面可带 :形式；轨.鼓件）→ 谱上的名字"""
        nm = names(s.song); o = []
        for t in re.split(r"[\s,+]+", str(x or '').strip()):
            if not t: continue
            t = t.split(':')[0]; a, _, lane = t.partition('.')
            if lane:
                from .patterns import DRUMS
                o.append(DRUMS[lane].zh if lane in DRUMS else f"{nm.get(a, a)}的 {lane}")
            else: o.append(nm.get(t, t))
        return '、'.join(dict.fromkeys(o))

    def only(s, x): return f"，只看{s.who(x)}" if str(x or '').strip() not in ('', '*') else ''

    def sub(s, x, rest): return s.who(x) or rest

    def token(s, t):
        """withhold、bars 里的一个音：D6、Db、#4"""
        m = re.fullmatch(r"([#b]*)([1-9])", t)
        if not m: return t
        from .view import nm
        try: n = re.sub(r"-?\d+([+-]\d+)?$", '', nm(*s.key.note(int(m[2]), m[1].count('#') - m[1].count('b'))))
        except YueError: n = ''
        return f"本调第 {t} 级" + (f" {n}" if n else '')

    def beats(s, x):
        """几个四分音符 → 几拍（拍是四分音符时）"""
        return f"{g_(x)} 拍" if s.met.unit == 1 else f"{g_(x)} 个四分音符"

    def tune(s, t):
        t = ' '.join(str(t).split()); tip = [z for c, z in ((',', '逗号低八度'), ("'", '撇号高八度'), ('[', '方括号里平分一拍'), ('-', '横线延长'), ('.', '点是休止')) if c in t]
        return f"{t}（数字是调内的级数{'，' + '，'.join(tip) if tip else ''}）"


def _withhold(p, c):
    if str(p['what']).strip() in ('PAC', 'IAC', 'HC'): return f"主调上的{dict(PAC='完满终止', IAC='不完满终止', HC='半终止')[p['what'].strip()]}留到这里才第一次给（看每一句的句末）" + c.only(p['lines']) + (f"，短于{long(p['least'])}的不算" if p['least'] != .25 else '')
    ts = str(p['what']).split(); one = len(ts) == 1
    s = f"{c.token(ts[0])}{'' if re.search(r'[0-9]$', ts[0]) and re.match('[A-G]', ts[0]) or not re.match('[A-G]', ts[0]) else ' 这个音'}到这里才第一次出现" if one else f"{' 接 '.join(c.token(t) for t in ts)} 这一步到这里才第一次出现"
    return s + c.only(p['lines']) + (f"，短于{long(p['least'])}的不算" if p['least'] != .25 else '')


def _canon(p, c):
    f = str(p['follower']).split(); L = c.who(p['leader']); lag = float(p['lag']); inv = p['form'] in ('inv', 'revinv')
    how = dict(same='', inv='上下翻转', rev='倒着走', revinv='上下翻转又倒着走', aug='放慢一倍', dim='加快一倍')[p['form']]
    up = p['up']; iv = '' if up is None or inv else f"高 {up + 1} 度" if up > 0 else f"低 {1 - up} 度" if up < 0 else '同度'
    when = '同时开始' if not lag else f"{'依次各' if len(f) > 1 else ''}晚 {g_(lag)} 小节{'进来' if lag else ''}"
    if inv and up is not None: raise YueError("倒影的卡农不按 up 核对，把 up 删掉")
    if not lag and how: return f"{'比例' if p['form'] in ('aug', 'dim') else '镜像'}卡农：{c.who(p['follower'])}和{L}同时开始，逐音{how}" + ('，连半音也对得上' if p['exact'] else '') + (f"，末尾 {p['free']} 小节自由收束" if p['free'] else '')
    return f"卡农：{c.who(p['follower'])}{when}，" + '、'.join(x for x in (iv, how) if x) + ('地' if how else '，' if iv else '') + f"跟着{L}逐音走" + ('，连半音也一样' if p['exact'] else '') + (f"，末尾 {p['free']} 小节自由收束" if p['free'] else '')


FORMS = dict(same='', inv='倒影', aug='放慢一倍', dim='加快一倍', auginv='倒影并放慢一倍', diminv='倒影并加快一倍')


def _stretto(p, c):
    v = []
    for x in str(p['voices']).split(): a, _, f = x.partition(':'); v.append(c.who(a) + (f"（{FORMS.get(f, f)}）" if FORMS.get(f, f) else ''))
    g = str(p['gap'] if p['gap'] is not None else '').split(); s = '' if not g else '，同时进来' if g == ['0'] else f"，相邻两次隔 {'、'.join(map(g_, g))} {'拍' if c.met.unit == 1 else '个四分音符'}"
    sub = ''
    if p['subject']: a, _, w = str(p['subject']).partition('@'); sub = f"；主题取自{c.who(a)}在 {spots(c.song, w) if w else '开头'}唱的那一句"
    return f"主题{'紧接着叠进来' if p['overlap'] else '进来'}：{' → '.join(v)}{s}" + (f"，核对前 {p['notes']} 个音" if p['notes'] else '') + ('' if p['overlap'] else '，不要求叠上') + sub


def _gap(p, c):
    n = p['of']; k = p['step']; M = c.met
    if not n: what = f"第 {k} 拍"
    else:
        q = M.bar / n; b = (M.bar / len(M.beats)) if M.compound else M.unit; at = (k - 1) * q / b; hit = abs(at - round(at)) < 1e-6
        what = (f"最后一个{long(q)}" if k == n else f"第 {k} 个{long(q)}") + (f"（第 {round(at) + 1} 拍）" if hit else '') if round(q, 4) in LONG else f"均分成 {n} 格的第 {k} 格"
    who = '谁也不' if p['tracks'] == '*' else f"{c.who(p['tracks'])}都不" if ',' in str(p['tracks']) else f"{c.who(p['tracks'])}不"
    each = '这一小节的' if c.j - c.i == 1 and ' ' not in c.where.strip() else '每小节'
    return f"{each}{what}空出来，{who}在这里起音" + (f"（{c.who(p['but'])}除外）" if p['but'] else '')


def _entries(p, c):
    s = f"动机“{p['name']}”一次次进来"; g = str(p['gaps']).split()
    if g: s += f"，相邻两次隔 {'、'.join(map(g_, g))} {'拍' if c.met.unit == 1 else '个四分音符'}"
    return s + (f"，形态依次是{'、'.join(str(p['forms']).split())}" if p['forms'] else '')


def _forms(p, c):
    """没写 form 的，把实际走的是哪几种形式认出来"""
    from . import sets as S
    from .rules.modern import attacks, pc, statements, units
    try:
        X = S.series(p['row']); lo, hi = c.song.barb[c.i], c.song.barb[c.j]; F = [list(S.row_forms(X).items())]; at = lambda g: [{pc(n) for n in ns} for _, ns in g]
        return list(dict.fromkeys(st[0].upper() for _, ls in units(c.w, p['lines']) if (g := attacks(ls, lo, hi)) for st in statements(at(g), F, p['split'], p['repeat']) if st[5] is None or st[4] >= len(X) / 2))          # 刚起了个头的，认不准是哪一种
    except YueError: return []


def _row(p, c):
    r = str(p['row']).split(); n = len(r); kind = dict(P='原形', I='倒影', R='逆行', RI='逆行倒影')
    fs = '、'.join(f"{kind[re.match('[A-Z]+', f)[0]]} {f}" for f in str(p['form']).split() or _forms(p, c) if re.match('RI|[PIR]', f))
    s = f"{c.sub(p['lines'], '各声部')}按{'十二音列' if n == 12 else f' {n} 音的音列'} {' '.join(r)} 的次序走" + (f"，用的是{fs}" if fs else '')
    s += '，几条线合起来看' if '+' in str(p['lines']) else ''
    s += f"，每 {p['split']} 音一段，几段同时走" if p['split'] else ''
    s += '，一次陈述里可以回头反复' if p['repeat'] else ''
    s += '，末尾有意断在半路' if p['cut'] else ''
    s += f"，各线同位的每 {p['combo']} 音合起来凑满十二音" if p['combo'] else ''
    return s + (f"，音列本身由 {p['derived']} 音的同一个音型派生" if p['derived'] else '')


HOW = dict(process=dict(additive='每遍比上一遍多几个音', subtractive='每遍比上一遍少几个音', arch='先一遍遍加音，再一遍遍减', buildup='循环长短不变，一遍遍往空处填音，直到填满', reduction='循环长短不变，一遍遍抽掉音', augment='同一串音，每遍按同样的步子变长或变短'),
           contour=dict(arch='先升后降，像一座拱', valley='先降后升，像一道谷', rise='一路往上', fall='一路往下', wave='起伏如波浪', axis='绕着一个音走', terrace='一层一层抬高'),
           planing=dict(exact='和弦整块平移，每个声部移动同样的半音', diatonic='和弦沿音阶整块平移', mixed='和弦大致整块平移，各声部移动的距离相差不过两个半音'),
           cluster=dict(any='音簇：相邻的音一个挨一个，中间没有缝', chromatic='音簇：全由半音紧挨着叠成', diatonic='音簇：由自然音阶里相邻的音叠成', pentatonic='音簇：由五声音阶里相邻的音叠成', quarter='音簇：由四分之一音紧挨着叠成'),
           mirror=dict(real='以一个音为轴，上下完全对称', pc='以一个音为轴，上下对称（不论八度）', tonal='以一个音为轴，沿音阶上下对称'),
           blues={'12': '十二小节布鲁斯，基本型', 'jazz': '十二小节布鲁斯，爵士型', 'minor': '十二小节布鲁斯，小调型', 'bird': '十二小节布鲁斯，波普型', '8': '八小节布鲁斯', '16': '十六小节布鲁斯'},
           modulation=dict(pivot='靠两个调共有的和弦过去', direct='直接换过去', chromatic='由半音进行带过去', enharmonic='把同一个和弦改当另一个用', common='靠一个共同音过去', any=''),
           rel={'=': '正好是', 'sub': '都含在', 'super': '都包含着'}, of=dict(all='这里全部的音合起来', chord='每个和弦', line='每条旋律', mix='和弦与旋律'),
           groove=dict(backbeat='二四拍反拍', four_floor='四拍都踩底鼓', one_drop='雷鬼 one drop', skank='雷鬼 skank', ska='斯卡', dembow='雷鬼顿 dembow', habanera='哈巴涅拉', tresillo='三连击 tresillo', samba='桑巴', baiao='巴雍', half_time='半速', dnb='鼓打贝斯', two_step='two-step', bo_diddley='Bo Diddley', two_feel='二拍感', waltz='圆舞曲', polonaise='波洛奈兹', siciliana='西西里舞曲', rock_68='6/8 摇滚', linear='线性（一次只响一件）', shuffle='摇摆三连音'))


def _shape(p, c):
    from .rules.form import TYPES, FUNCS, ALIAS
    t, *rest = str(p['text']).split(); o = ['不套现成的曲式' if t == 'free' else '通作：一段接一段往前写' if t == 'through' else f"曲式是{TYPES.get(t, t)}"]; lab = lambda v: spots(c.song, v.replace(',', ' '), False).replace(' 段，', '、') if '=' in x else v
    for x in rest:
        f, _, v = x.partition('=')
        if f == 'top': o.append(f"旋律最高处在 {spots(c.song, v)}")
        elif f == 'end': o.append({'loop': '末尾接回开头', 'fade': '渐弱消失', 'cold': '戛然而止', 'open': '结尾不收束'}.get(v, f"结尾{CAD[v.upper()]}" if v.upper() in CAD else f"末音落在{'主音' if v == '1' else f'第 {v} 级'}" if v.isdigit() else f"停在 {v[1:]} 调"))
        elif f.rstrip("'0123456789") in FUNCS or f.rstrip("'0123456789") in ALIAS:
            k = f.rstrip("'0123456789"); k = ALIAS.get(k, k)
            if len(k) > 1 or k not in 'ABD': o.append(f"{lab(v)}是{FUNCS[k]}" + ('（再现）' if f.endswith("'") else ''))
            elif v != f: o.append(f"{lab(v)}是 {f.replace(chr(39), '′')} 部分")
        elif v != f: o.append(f"{lab(v)}是 {f.replace(chr(39), '′')} 部分")
    return '，'.join(o) + (f"（旋律看{c.who(p['line'])}）" if p['line'] else '')


def _cadence(p, c):
    from .rules.harmony import ALIAS
    return f"停在这里：{CAD[ALIAS.get(p['type'], p['type'])]}" + (f"，按 {p['key']} 算" if p['key'] else '') + (f"，看{c.who(p['line'])}的落音" if p['line'] else '')


def _echo(c, ps, i, j):
    """同字母的两句，开头到底像到什么程度：照谱上的音说。几处都用这条句表时，说对每一处都成立的那句"""
    from .rules.form import T, lead, only
    w = c.w; n = min(2, ps[i].n, ps[j].n); at = lambda k, a: a + sum(q.n + q.ext - q.el for q in ps[:k]); rank = 0
    for a, _ in c.all:
        with only(w, getattr(ps[i], 'line', '')):
            X = []
            for k in (i, j):
                s = at(k, a); l = lead(w, s, min(s + n, len(w.bars))); t0, t1 = T(w, s), T(w, s + n); X.append([(round(m.beat - t0, 3), round(min(m.end, t1) - m.beat, 3), m.midi, m.dia) for m in (l.notes if l else ()) if t0 - 1e-6 <= m.beat < t1 - 1e-6])
        y, x = X; beat = [q[:2] for q in x] == [q[:2] for q in y] and x; up = {round(v[2] - u[2], 1) for u, v in zip(x, y)}; deg = {v[3] - u[3] if None not in (u[3], v[3]) else None for u, v in zip(x, y)}
        rank = max(rank, 0 if beat and up == {0} else 1 if beat and (len(up) == 1 or len(deg) == 1 and None not in deg) else 2 if beat else 3)
    return (f"开头和第 {j + 1} 句相同", f"开头是第 {j + 1} 句整个移高或移低", f"开头用第 {j + 1} 句的节奏，音不同", f"开头和第 {j + 1} 句相近")[rank]


def _plan(p, c):
    from .rules.form import parse_plan
    ps, _ = parse_plan(str(p['text'])); say = lambda q: '' if not q.cad else landed(c.song, c.where, q, ps) if q.cad.isdigit() else CAD.get(q.cad, '')
    same = lambda i, q: next((f"，{_echo(c, ps, i, j)}" for j, r in enumerate(ps[:i]) if r.let == q.let), '')
    return f"{len(ps)} 句：" + '；'.join(f"第 {i + 1} 句 {q.n + q.ext} 小节{same(i, q)}" + (f"，{say(q)}" if say(q) else '') + (f"（{key_of(c, q.to)}）" if q.to else '') for i, q in enumerate(ps)) + (f"；旋律看{c.who(p['line'])}" if p['line'] else '')


def key_of(c, to): return f"在 {to} 级的调上" if re.fullmatch(r"[#b]*[IViv]+", str(to)) else f"{to} 调"


def landed(song, where, p, ps):
    """“落在第几级”连音名一起说；中国调名另给简谱（1=宫）的唱名"""
    from .modes import gong_of
    from .view import nm
    song.build()
    try: a = next(x[0] for x in song._bars_where(where.split()[0])); key = song.keys[min(a + sum(q.n + q.ext for q in ps[:ps.index(p) + 1]), song.nbars) - 1]; m = key.note(int(p.cad), 0)[0]
    except Exception: return f"落在第 {p.cad} 级"
    s = re.sub(r"-?\d+$", '', nm(*key.note(int(p.cad), 0))); g = gong_of(key)[0]
    if g is None: return f"落在 {s}（第 {p.cad} 级）"
    d = {0: '1', 2: '2', 4: '3', 5: '4', 7: '5', 9: '6', 10: 'b7', 11: '7'}.get(round(m - g) % 12, '')
    return f"落在 {s}" + (f"（1={re.sub(r'-?[0-9]+$', '', nm(g + 60))} 的 {d}）" if d else '')


def _tune(p, c):
    from .rules.melody import quoted
    from .rules.core import thread
    lo, hi = c.song.barb[c.i], c.song.barb[c.j]; how = '原样'
    try:
        k, up = quoted(c.w, p['text'], [thread(c.w, p['line'], lo, hi)] if p['line'] else None, lo, hi); K = {2: '每个音放长一倍', 3: '每个音放长到三倍', 4: '每个音放长到四倍', 1.5: '每个音放长一半', .5: '每个音缩短一半', .25: '每个音缩短到四分之一'}
        how = '，'.join(x for x in ('移调' if round(up) % 12 else '', '' if abs(k - 1) < .03 else next((v for q, v in K.items() if abs(k / q - 1) < .03), '整体放慢' if k > 1 else '整体加快')) if x) or '原样'; how += '地' if how not in ('原样', '移调') else ''
    except (YueError, TypeError): pass
    return f"{c.who(p['line']) or '有一个声部'}{how}唱出这段旋律：{c.tune(p['text'])}"


def _peak(p, c):
    from .rules.melody import _span
    from .view import nm
    try: l, ns = _span(c.w, p['line'], c.song.barb[c.i], c.song.barb[c.j]); n = max(ns, key=lambda n: n.midi); top = f"最高音 {nm(n.midi, n.dia)}"
    except Exception: top = '最高的音'
    return f"{c.who(p['line']) or '旋律'}的{top} 只出现一次" + (f"，在这一段的第 {p['bar']} 小节" if p['bar'] else '')


def _bars(p, c):
    o = []
    if p['meters']: o.append(f"拍号依次是 {'、'.join(str(p['meters']).split())}")
    if p['heads']: o.append(f"{c.who(p['line']) or '主旋律'}每小节头上的音依次是 {'、'.join(c.token(t) for t in str(p['heads']).split())}")
    elif p['line']: o.append(f"看{c.who(p['line'])}")
    return '，'.join(o)


def _mm(p, c):
    z = {'w': '全音符', 'h': '二分音符', 'q': '四分音符', 'e': '八分音符', 's': '十六分音符', 't': '三十二分音符'}
    def f(x): x = str(x); m = re.fullmatch(r"([whqest])(\.|\d)?", x); return x if not m else ('附点' if m[2] == '.' else f"{'三五六七'[[3, 5, 6, 7].index(int(m[2]))]}连音的" if m[2] and int(m[2]) in (3, 5, 6, 7) else '') + z[m[1]]
    return f"换速度的地方，旧速度的{f(p['old'])}和新速度的{f(p['new'])}一样长"


def _mirror(p, c):
    if p['lag']: return f"{c.sub(p['lines'], '两条线')}：后一条晚 {c.beats(p['lag'])}，逐音上下翻转" + (f"，以 {p['axis']} 为轴" if p['axis'] else '') + dict(real='', pc='，不论八度', tonal='，沿音阶翻')[p['how']]
    s = HOW['mirror'][p['how']]; return (s.replace('一个音', f" {p['axis']} ") if p['axis'] else s) + c.only(p['lines'])


def _spectrum(p, c):
    s = dict(harmonic=f"每个音都落在 {p['f0']} 的泛音列上", sub=f"每个音都落在 {p['f0']} 往下的泛音列上", fm=f"每个音都落在 {p['f0']} 的调频边频上")[p['how']]
    return s + (f"，调制频率 {p['m']}" if p['m'] else '') + (f"，泛音列拉伸 {g_(p['stretch'])}" if p['stretch'] != 1 else '') + (f"，最高到第 {p['top']} 分音" if p['top'] != 40 else '') + (f"，容许差 {g_(p['tol'])} 音分" if p['tol'] else '') + c.only(p['lines'])


def _double(p, c):
    n = abs(p['semis']); up = '高' if p['semis'] > 0 else '低'
    return c.who(p['by']) + ('同度' if not n else f"{up} {n // 12} 个八度" if n % 12 == 0 else f"{up} {n} 个半音") + f"加倍{c.who(p['of'])}"


_irama = dict(lancar=1, tanggung=2, dados=4, wilet=8, rangkep=16)
_who = dict(child='小孩子也唱得了', crowd='普通人都能跟着唱', trained='受过训练的人唱得了')
_ln = lambda p, c, d='主旋律': c.who(p['line']) or d
SAY = {
    # 对位
    'canon': _canon, 'stretto': _stretto,
    'invertible': lambda p, c: f"{c.who(p['voices'])}上下换位以后仍然成立（{ {8: '八度', 10: '十度', 12: '十二度', 15: '两个八度'}[p['at']]}对位）",
    'imitation': lambda p, c: f"{c.who(p['voices'])}先后用同一个开头进来，至少前 {p['notes']} 个音节奏和走向相同，相邻两次不超过 {g_(p['within'])} 小节",
    'fugue': lambda p, c: f"赋格：{' → '.join(c.who(x) for x in str(p['voices']).split())}依次唱出 {g_(p['subject'])} 小节长的主题与答句" + dict(auto='', real='，答句原样移五度', tonal='，答句按调性改动个别音', subdominant='，答句进到下属方向')[p['answer']] + ('，末尾三分之一里主题回到主调' if p['final'] else '，不要求末尾回主调'),
    'ground': lambda p, c: f"{c.who(p['track'])}每 {p['bars']} 小节原样重来一遍" + ('' if p['by'] == 'notes' else '（只核对和弦循环，低音可以变）') + '，上面的声部变奏',
    # 旋律
    'contour': lambda p, c: f"{_ln(p, c)}的走向{HOW['contour'][p['shape']]}",
    'peak': _peak,
    'tune': _tune,
    'hook': lambda p, c: f"这个短句" + (f"在 {p['by']:g} 秒内就完整唱过一遍，" if p['by'] is not None else '') + f"至少出现 {p['times']} 次" + (f"，加起来占这一段的 {p['share']:.0%} 以上" if p['share'] is not None else '') + f"，移调也算：{c.tune(p['text'])}",
    'singable': lambda p, c: f"{_ln(p, c)}{_who[p['who']]}：音域、跳进和一口气的长度都在范围内",
    'tones': lambda p, c: f"{_ln(p, c)}和字调相合，相邻两字走反的不超过 {float(p['max']):.0%}",
    'rhyme': lambda p, c: f"{(c.who(p['line']) + '的') if p['line'] else ''}各句末字按 {p['scheme']} 押韵",
    # 二十世纪以来
    'row': _row,
    'setclass': lambda p, c: f"{HOW['of'][p['of']]}{HOW['rel'][p['rel']]}音级集合 {p['set']}{'里' if p['rel'] == 'sub' else ''}" + (f"，至少 {float(p['min']):.0%} 符合" if p['min'] else '') + c.only(p['lines']),
    'mlt': lambda p, c: "用的音都在" + (f"有限移位调式第 {p['mode']} 式" if str(p['mode']).isdigit() else f" {p['mode']} 音阶") + '里' + (f"，从 {p['on']} 起" if p['on'] else '') + c.only(p['lines']),
    'nonretrograde': lambda p, c: f"{c.sub(p['lines'], '每条线')}的节奏正着读、倒着读一样",
    'serial': lambda p, c: f"{'同一个音级' if p['by'] == 'pc' else '同一个音高'}每次出现，{'、'.join(dict(dur='时值', vel='力度', art='奏法').get(x, x) for x in str(p['of']).split())}都一样" + c.only(p['lines']),
    'cycle': lambda p, c: f"{'和弦的根音' if p['of'] == 'root' else c.sub(p['lines'], '每条线')}一直按{ {1: '半音', 2: '全音', 3: '小三度', 4: '大三度', 5: '四度或五度', 6: '三全音'}[p['n']]}接着走" + (c.only(p['lines']) if p['of'] == 'root' else ''),
    'acentric': lambda p, c: "没有哪个音特别占上风，听不出主音" + c.only(p['lines']),
    'planing': lambda p, c: HOW['planing'][p['how']] + c.only(p['lines']),
    'cluster': lambda p, c: HOW['cluster'][p['how']] + f"，至少 {p['n']} 个音" + dict(fingers='，用手指按', palm='，用手掌按', forearm='，用前臂按').get(p['by'], '') + c.only(p['lines']),
    'quartal': lambda p, c: f"和弦按{'四' if p['how'] == 'quartal' else '五'}度叠起来" + c.only(p['lines']),
    'polytonal': lambda p, c: "几个声部同时各在各的调里：" + '，'.join(f"{c.who(x.partition('=')[0].strip())}在 {x.partition('=')[2].strip()}" for x in str(p['keys']).split(';') if x.strip()),
    'mirror': _mirror,
    'pandiatonic': lambda p, c: "只用一个自然音阶的音自由叠置，没有属到主的收束" + c.only(p['lines']),
    'phase': lambda p, c: f"{c.who(p['follower'])}奏的是{c.who(p['leader'])}的同一个循环，每次错开{'同样的一小步' if not p['step'] else long(p['step'])}" + (f"，循环长 {c.beats(p['cell'])}" if p['cell'] else ''),
    'process': lambda p, c: f"{c.who(p['lines']) + '：' if p['lines'] else ''}{HOW['process'][p['how']]}" + (f"，每遍 {p['by']} 个" if p['by'] else '') + (f"，一个循环 {c.beats(p['cycle'])}" if p['cycle'] else ''),
    'micropoly': lambda p, c: "许多声部挤在一起各走各的，听不出单条线" + c.only(p['lines']),
    'spectrum': _spectrum,
    'beating': lambda p, c: f"{c.who(p['a'])}和{c.who(p['b'])}同名的音有意差一点点，每秒拍动 {g_(p['hz'])} 次" + (f"（上下容 {g_(p['tol'])}）" if p['tol'] != .6 else ''),
    # 安排
    'withhold': _withhold, 'entries': _entries, 'bars': _bars,
    'meet': lambda p, c: f"{c.who(p['lines'])}从不同的音走到同一个音上" + ('，隔着八度也算' if p['how'] == 'octave' else ''),
    'partners': lambda p, c: f"{c.who(p['lines'])}同时各唱各的旋律，同时起音的不超过{float(p['most']):.0%}",
    # 曲式、和声
    'plan': _plan, 'shape': _shape,
    'cadence': _cadence,
    'modulation': lambda p, c: f"转到 {p['to']}，并在新调上站稳" + (f"，{HOW['modulation'][p['by']]}" if p['by'] != 'any' else ''),
    'blues': lambda p, c: HOW['blues'][p['type']],
    'reharm': lambda p, c: f"旋律不变，换了一套和弦；原来是 {' '.join(str(p['original']).split())}" + ('' if p['end'] == 'same' else '，最后落到不同的和弦上'),
    # 配器、节奏
    'double': _double,
    'layers': lambda p, c: "同时在响的声部始终" + (f"是 {p['lo']} 个" if p['lo'] == p['hi'] else f"在 {p['lo']} 到 {p['hi']} 个之间"),
    'open_strings': lambda p, c: f"{c.who(p['by'])}只拉（拨）空弦" + ('，空弦上的泛音也算' if p['harmonics'] else ''),
    'handoff': lambda p, c: f"旋律从{c.who(p['frm'])}交到{c.who(p['to'])}，中间没有断",
    'polyrhythm': lambda p, c: f"{c.who(p['a'])}和{c.who(p['b'])}在每" + ('小节' if p['beats'] is None else f" {c.beats(p['beats'])}") + f"里各自均分，{str(p['ratio']).replace(':', ' 比 ')}",
    'metric_modulation': _mm,
    'clave': lambda p, c: f"节奏组都合着 {p['dir']} 的{dict(son=' son', rumba=' rumba', bossa=' bossa')[p['type']]} clave" + ('，一侧占半小节' if p['note'] == '16' else ''),
    'gap': _gap,
    'meter_feel': lambda p, c: {'half': '听起来是半速：反拍在小节正中', 'double': '听起来是倍速：反拍在每拍的后半'}.get(p['feel'], f"谱上写 {c.met.text}，听起来是 {p['feel']}"),
    'groove': lambda p, c: f"律动是{HOW['groove'][p['name']]}",
    # 中国与世界
    'pure_scale': lambda p, c: f"{c.who(p['line']) or '所有声部与和弦'}只用本调音阶里的音",
    'banshi': lambda p, c: f"板式是{p['name']}",
    'luogu': lambda p, c: f"打的是这段锣鼓经：{' '.join(str(p['text']).split())}",
    'yuyaowei': lambda p, c: "鱼咬尾：每句从上一句的末音开始",
    'zhisheng': lambda p, c: f"支声：{c.who(p['lines'])}是同一骨干的繁简几种唱法，强拍上合，中间分开",
    'kuyin': lambda p, c: f"用的是秦腔的{p['which']}" + (f"，{p['gong']} 为宫" if p['gong'] else ''),
    'xuangong': lambda p, c: f"旋宫，用的是{p['how']}",
    'tala': lambda p, c: f"节奏圈是 {p['name']}，每圈的头一拍（sam）都有击点" + (f"；一拍记作{long(p['matra'])}" if p['matra'] != 1 else ''),
    'tihai': lambda p, c: f"{c.who(p['line'])}用 tihai 收尾：同一句一连三遍，最后一击落在" + ('下一圈的头一拍上' if p['cycle'] else '小节头上') + (f"（一圈 {c.beats(p['cycle'])}）" if p['cycle'] else ''),
    'pakad': lambda p, c: "出现了这个 raga 的特征句" + (f" {p['phrase']}" if p['phrase'] else ''),
    'iqa': lambda p, c: f"节奏圈是 {p['name']}，重击（dum）的位置每圈一致",
    'jins': lambda p, c: f"{c.who(p['line']) or '旋律'}在 {p['on']} 上的 jins {p['name']} 里，并停在它的主要音上",
    'colotomy': lambda p, c: f"锣点按 {p['form']} 的结构打" + ('' if p['map'] == 'G=gong' else '：' + '、'.join(f"{x.partition('=')[0]} 由{c.who(x.partition('=')[2])}" for x in str(p['map']).split())) + (f"，一个骨干拍记作{long(p['beat'])}" if p['beat'] != 1 else ''),
    'pathet': lambda p, c: f"调式是 {p['name']}，大锣上不落该回避的音",
    'irama': lambda p, c: f"{c.who(p['line'])}在{c.who(p['bone'])}的每个骨干音上走 {_irama[p['level']]} 下（{p['level']}）",
    'kotekan': lambda p, c: f"{c.who(p['polos'])}与{c.who(p['sangsih'])}交织：合起来每一格都有音，单独哪一条都有空" + (f"，一格是{long(p['unit'])}" if p['unit'] != .25 else ''),
}


def claim(song, kind, where, a, k):
    """一条主张 → 一句人话"""
    from .rules import CLAIMS
    if kind not in SAY: raise YueError(f"主张 {kind} 还没有人话：在 yue/say.py 的 SAY 里补一句")
    return spaced(SAY[kind](CLAIMS[kind].bind(a, k), _C(song, where)))


def spaced(t):
    """汉字与字母、数字之间空一格"""
    t = re.sub(r"([\u4e00-\u9fff])(?=[A-Za-z0-9])", r"\1 ", t); return re.sub(r"([A-Za-z0-9#%'′])(?=[\u4e00-\u9fff])", r"\1 ", t)


# ───────── 速度、拍号、编制 ─────────
_unit = lambda m: 1.5 if m.compound else 1.0


def pace(song, sec):
    """一段里的速度 → [(单位, [起, 每个转折, 止])]，单位按各小节自己的拍：6/8、15/8 数附点四分，其余数四分。最快最慢一定在里面"""
    out = []
    for i in range(sec.start, sec.start + sec.bars):
        a, b = song.barb[i], song.barb[i + 1]; u = _unit(song.met[i]); v = [song.tm.bpm(a + (b - a) * x) / u for x in (1e-5, .25, .5, .75, 1 - 1e-5)]
        if out and out[-1][0] == u: out[-1][1].extend(v)
        else: out.append((u, v))
    def turns(v):
        o = [v[0]]                                                   # 只留首、尾和掉头的地方；差不到 1 的抖动不算
        for k, x in enumerate(v[1:], 1):
            if len(o) > 1 and (x - o[-1]) * (o[-1] - o[-2]) >= 0: o[-1] = x
            elif abs(x - o[-1]) >= .75: o.append(x)
        return o
    return [(u, turns(v)) for u, v in out]


def _speed(v):
    r = [round(x) for x in v]; r = [x for i, x in enumerate(r) if not i or x != r[i - 1]]
    if len(r) > 5: r = [r[0], f"（最慢 {min(r)}，最快 {max(r)}）", r[-1]]
    return '→'.join(map(str, r)).replace('→（', '（').replace('）→', '）→')


def facts(song):
    """谱里实际的速度与拍号，说成人话 → dict(tempo, meter)"""
    song.build(); P = [(s.label, pace(song, s)) for s in song.secs]; us = {u for _, p in P for u, _ in p}; UN = {1.0: '四分音符', 1.5: '附点四分音符'}
    say = lambda p: '，接着'.join((f"{UN[u]} " if len(us) > 1 else '') + _speed(v) for u, v in p)
    def group(xs):
        o = []
        for lab, v in xs:
            if o and o[-1][1] == v: o[-1][0].append(lab)
            else: o.append(([lab], v))
        return o
    lab = lambda a: '、'.join(x.replace("'", '′') for x in dict.fromkeys(a)); T = group((l, say(p)) for l, p in P); M = group((s.label, ' '.join(dict.fromkeys(m.text for m in song.met[s.start:s.start + s.bars]))) for s in song.secs)
    one = UN[min(us)]; head = '每分钟的拍数' if len(us) > 1 else f"每分钟{one}数"
    return dict(tempo=f"每分钟 {T[0][1]} 个{one}" if len(T) == 1 and len(us) == 1 and '→' not in T[0][1] and '（' not in T[0][1] else f"{head}，" + ('；' if len(us) > 1 else '，').join(f"{lab(a)} {v}" for a, v in T), meter=M[0][1] if len(M) == 1 else '，'.join(f"{lab(a)} {v}" for a, v in M))


def forces(song):
    """成品里真正出声的乐器与鼓件，按总谱的叫法 → [名字]"""
    from .patterns import DRUMS
    nm = names(song); o = []
    for t in song.tracks.values():
        ns = t.snotes()
        if not ns: continue
        if t.drums: o += [DRUMS[d].zh if d in DRUMS else str(d) for d in dict.fromkeys(n.p.get('drum') for n in ns)]
        elif t.instr is None: o.append(nm[t.name])
        else: o.append(t.instr.zh)
    return list(dict.fromkeys(o))


def halts(w):
    """谱上全体一起停下的地方 → [(起秒, 止秒)]，不到三分之一秒的不算"""
    ns = sorted((n.beat, n.off) for l in w.lines if l.role != 'fx' for n in l.notes); out, e = [], ns[0][0] if ns else 0
    for a, b in ns:
        if a > e + 1e-6: out.append((e, a))
        e = max(e, b)
    if e < w.end - 1e-6: out.append((e, w.end))
    tm = w.song.tm; return [(tm(a), tm(b)) for a, b in out if tm(b) - tm(a) >= 1 / 3]


def substitutes(song):
    """这份录音里不是真东西的地方，逐件说清 → [句子]"""
    from .instruments import swap_gm
    from .perform import art_name
    from .patterns import DRUMS
    from .render import ensemble
    nm = names(song); T = [t for t in song.tracks.values() if t.snotes()]; o = {}; same = {}
    put = lambda k, t: o.setdefault(k, []).append(nm[t.name])
    for t in T:
        i, s = t.instr, t.source
        if t.drums:
            used = {n.p.get('drum') for n in t.snotes()}; why = {}
            for k in used:
                if w := getattr(s[k], 'spec', {}).get('say'): why.setdefault(w, []).append(DRUMS[k].zh if k in DRUMS else k)
            for w, ks in why.items(): put(f"{'、'.join(ks)}{w}", t)
            if ds := [k for k, h in getattr(s, 'how', {}).items() if h == '合成']: put('、'.join(DRUMS[k].zh if k in DRUMS else k for k in ds) + ' 是合成的', t)
            continue
        if i is None: continue
        if (g := ensemble(t)) is not None: s = g; i = g.instr                    # 几个人一起奏的，用的是合奏录音
        if i.standin: put(i.standin, t)
        if (b := getattr(s, '_body', None)) and any(n.midi < b[1] for n in t.snotes()): put(f"{note_nm(b[0])} 以下主要是一层算出来的弦在发声，采样只出音头", t)
        if i.family in ('voice', 'choir'): put('只唱一个元音，没有歌词的咬字和尾辅音，词要靠真人唱', t)
        if i.family in ('bowed', 'brass') and any(art_name(m[0]) == 'mute' for n in t.snotes() for m in n.marks or () if m) and 'mute' not in i.arts and swap_gm(i, 'mute') is None and i.gm != 59: put('弱音器没有单独的录音，是把音色调暗、调轻模拟的', t)
        if getattr(s, 'prog', None) is not None: same.setdefault(('包', s.name) if i.recorded else (s.prog, getattr(s, 'name', '')), {}).setdefault(i.name, nm[t.name])
    return [f"{'、'.join(dict.fromkeys(v))}：{k}" for k, v in o.items()] + [f"{'、'.join(dict.fromkeys(v.values()))}：用的是同一份录音，音色分不开" for v in same.values() if len(set(v.values())) > 1]


def owed(song):
    """用到的录音里，许可要求署名的（CC BY）→ [署名的那句话]"""
    from .credits import owed as due
    s = [t.source for t in song.tracks.values() if t.snotes()]; return due([p for x in s for y in (x.values() if isinstance(x, dict) else [x]) if (p := getattr(y, '_pack', None))])


def note_nm(m):
    from .theory import note_name
    return note_name(m)


def check(kind):
    """一种主张的句子合不合格 → [毛病]。用它自己的好例坏例去说：不许漏出参数说明里的举例和填法，每个参数都要说得出来"""
    from .rules.core import CLAIMS, snippet
    c = CLAIMS[kind]; bad = []
    if kind not in SAY: return ["还没有人话：在 yue/say.py 的 SAY 里补一句"]
    eg = [x for _, _, d in c.params.values() for x in re.findall(r'"([^"]{2,})"', d)]; form = [x for _, _, d in c.params.values() for x in re.split(r"[，。；：（）、]", d) if len(x) >= 6]
    for ex in [*(c.good if isinstance(c.good, list) else [c.good]), *(c.bad if isinstance(c.bad, list) else [c.bad])]:
        s = snippet(ex).song; tr = list(s.tracks)
        for k, where, a, kw in s.claims:
            if k != kind: continue
            try: base = claim(s, k, where, a, kw)
            except Exception as e: bad.append(f"说不出来：{type(e).__name__} {str(e)[:120]}"); continue
            mine = ' '.join(map(str, [*a, *kw.values()]))
            bad += [f"漏出了参数说明里的举例“{x}”：{base}" for x in eg if x in base and x not in mine] + [f"漏出了参数说明“{x}”：{base}" for x in form if x in base]
            if m := re.search(r"None|True|False|轨名|网格谱|不写|缺省|\{|\}", base): bad.append(f"漏出了“{m[0]}”：{base}")
            full = {**dict(zip(c.params, a)), **kw}
            for p, (d, ch, _) in c.params.items():                     # 换一个值，句子就得跟着变
                now = c.bind(a, kw)[p]; tries = [x for x in ch if x != now] if isinstance(ch, (tuple, list)) else [now + 1, now * 2] if isinstance(now, (int, float)) and not isinstance(now, bool) else [x for x in (*tr, '+'.join(tr), ' '.join(tr[::-1]), 'D', 2, '2', '1 2 3', 'Imaj7', 'G major', 'D4', '3:2', 'q.', 'a4:HC', 'through') if x != now]
                got = set()
                for x in tries:
                    try: got.add(claim(s, k, where, (), {**full, p: x}))
                    except Exception: pass
                if got and base in got and len(got) == 1: bad.append(f"参数 {p} 换了值，句子没有变：{base}")
                if not got and p != 'up': bad.append(f"参数 {p} 没有试成别的值")
                if isinstance(ch, (tuple, list)) and len(got) < len(tries) and kind != 'cadence': bad.append(f"参数 {p} 有几个取值说成了同一句：{base}")
    return list(dict.fromkeys(bad))
