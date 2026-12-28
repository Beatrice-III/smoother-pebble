"""拿大师作品考规则：python tests/corpus.py [规则或领域…] [语料名…]
music21 自带的乐谱 → Work，跑全部规则，报告每条规则在各语料里命中多少（开发用，需 pip install music21）。
“必须”级规则在与它语汇相符的语料里，命中作品比例应当很低；高了就是规则写错或例外没写全。
线：必须 3%，应当 20%（四舍五入）。超了就逐处看：规则错就改规则；录谱、分析的错，或大师有名的破例，记进 KNOWN，写明哪一首哪一小节、为什么。超线时退出码不是 0。"""
import collections, pickle, re, sys, warnings
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1])); sys.stdout.reconfigure(encoding='utf-8'); warnings.simplefilter('ignore')
from yue.rules.core import Line, N, Work, load_all, run, separate, RULES
from yue.instruments import instr
from yue.theory import Chord, Key, note_name
CHOIR = ('choir_soprano', 'choir_alto', 'choir_tenor', 'choir_bass')
VOICES = ('soprano', 'alto', 'tenor', 'baritone', 'bass')
CACHE = Path(__file__).resolve().parents[2] / 'work' / 'corpus'
SETS = {   # 名: (语汇, 取样)
    'bach': ('classical', 120), 'analysed': ('classical', 20),       # analysed：二十首带专家罗马数字分析的众赞歌，写了和弦才查的规则靠它校准
    'palestrina': ('counterpoint', 60), 'quartets': ('classical', 24), 'folk': ('modal', 200), 'han': ('chinese', 150), 'fiddle': ('modal', 80), 'lied': ('romantic', 8)}


NOKEY = {('quartets', 'scale_tone_respelled'), ('lied', 'scale_tone_respelled')}      # 这两组整首只估得出一个调，转调以后的拼写无从判断


# 逐处看过、不算规则冤枉人的命中：(语料, 曲名, 规则, 小节) → 为什么。只免这一处，同一首别处照查
KNOWN = {
    ('analysed', 'riemenschneider007 bwv17.7', 'bass_symbol_mismatch', 24): '分析写漏了转位：声部是 E–G–C#–G，C# 减三和弦第一转位，记成了原位 iio',
    ('analysed', 'riemenschneider007 bwv17.7', 'leading_tone_resolution', 22): '导音在圣咏旋律里，旋律是现成的，巴赫只配和声',
    ('analysed', 'riemenschneider008 bwv40.8', 'nct_unclassified', 17): '圣咏旋律 Ab–Eb–Ab 是现成的；这一拍的低音紧接着就走到 Eb，分析只记了一个 IV',
    ('analysed', 'riemenschneider014 bwv184.5', 'final_chord', 17): '录谱错：D 大调末和弦的低音录成 A3，前一小节是 A 大和弦，应落到 D',
    ('analysed', 'riemenschneider019 bwv351', 'bass_symbol_mismatch', 10): '分析记在前半拍：低音先 Bb 后 B，I6 从后半拍的 B 才算起',
    ('analysed', 'riemenschneider019 bwv351', 'nct_unclassified', 10): '同上，前半拍其实是小三和弦的六和弦',
    ('palestrina', 'Benedictus_24_a', 'dissonance_weak', 5): '多半是录谱错：C#5、A4、Bb3 三个音同时响，两两相撞，十六世纪没有这种和音（手头没有原谱对照）',
    ('palestrina', 'Benedictus_24_a', 'dissonance_strong', 5): '同上，那个 Bb3 的下一音 C4 仍和 D 相撞',
    ('palestrina', 'Gloria_09', 'dissonance_weak', 4): '多半是录谱错：二分音符 A3 同时对低音 E3 成四度、对 G4 成七度，前后都不预备也不解决（手头没有原谱对照）',
    ('quartets', 'movement2', 'final_chord', 37): '录谱错：E 小调末和弦里中提琴录成 E#（F3），应是 E3',
    ('quartets', 'movement4', 'final_chord', 24): '录谱错：同一处毛病，中提琴的 E 录成 F',
    ('quartets', 'movement3', 'string_stop', 20): '装饰音录成了正常时值：主音 Ab3 还按着，回音 Ab–Bb 叠在它上面',
    ('quartets', 'movement4', 'instrument_low', 273): '录谱错：大提琴的 B1 低过空弦 C2，琴上没有这个音',
    **{('quartets', 'opus133', 'instrument_high', b): '旧记谱法：大提琴写高音谱号时实际低八度，录谱的人照字面录了' for b in range(200, 232)},
    ('quartets', 'opus18no4', 'parallel_perfect', 510): '贝多芬自己写的平行五度：里斯记过，他为 C 小调作品 18 里的平行五度辩护说“我准许”（是不是就指这一处，没有核对）',
    ('quartets', 'opus18no4', 'parallel_perfect', 466): '全体齐敲的 V–I：旋律和低音一起走 5–1，段落收束的惯用写法',
    ('quartets', 'opus18no4', 'parallel_perfect', 652): '同上，乐章的最后收束'}


def to_work(st, idiom, title):
    from music21 import stream, note, chord, tempo
    parts = list(st.parts) if st.hasPartLikeStreams() else [st]
    p0 = parts[0].makeMeasures() if not parts[0].getElementsByClass(stream.Measure) else parts[0]
    ms = list(p0.getElementsByClass(stream.Measure)); bars, met, ts = [], [], None
    for m in ms:
        t = m.timeSignature
        if t is not None: ts = t
        bars.append(float(m.offset)); met.append((ts.numerator, ts.denominator, ts.ratioString) if ts else (4, 4, '4/4'))
    pick = 0.0
    if len(ms) > 1 and ts is not None:                       # 弱起：把第一小节当作不完整的整小节
        full = met[0][0] * 4 / met[0][1]; real = bars[1] - bars[0]
        if real < full - 1e-3: pick = full - real
    sh = lambda x: float(x) + pick
    bars = [0.0] + [sh(b) for b in bars[1:]]
    try: k = st.analyze('key'); key = Key.parse(f"{k.tonic.name.replace('-', 'b')} {'major' if k.mode == 'major' else 'minor'}")
    except Exception: key = Key.parse('C')
    lines = []; ferm = []
    said = [(p.partName or '?').lower().split()[0] for p in parts]                  # 四个声部不一定是 SATB：弥撒里减声部的乐章（Benedictus、Crucifixus）多是 SATT、SSAT、ATTB，以谱上写的为准
    names = ['sop', 'alto', 'ten', 'bass'] if len(parts) == 4 and not (set(said) <= set(VOICES) and said != ['soprano', 'alto', 'tenor', 'bass']) else None
    for i, p in enumerate(parts):
        ns, poly = [], False
        for e in p.flatten().notes:
            if e.duration.quarterLength == 0: continue
            b = sh(e.offset); en = b + float(e.duration.quarterLength)
            for q in (e.pitches if isinstance(e, chord.Chord) else [e.pitch]):
                ly = e.lyric if not isinstance(e, chord.Chord) else None
                n = N(b, en, float(q.ps), q.diatonicNoteNum - 1, .6, ly)
                tie = e.tie.type if e.tie else None
                if tie in ('stop', 'continue') and ns and abs(ns[-1].midi - n.midi) < .01 and abs(ns[-1].end - b) < 1e-3: ns[-1].end = en
                else: ns.append(n)
            if any(type(x).__name__ == 'Fermata' for x in e.expressions): ferm.append(b)
            if isinstance(e, chord.Chord) and len(e.pitches) > 1: poly = True
        ov = any(b.beat < a.end - 1e-3 for a, b in zip(ns, ns[1:]))
        if ns: lines.append(Line(names[i] if names else (p.partName or f'v{i+1}'), ns, role='bass' if i == len(parts) - 1 and len(parts) > 1 else 'lead' if i == 0 else 'counter', idiom=idiom, poly=poly or ov))
    w = Work(lines, bars, met, [key] * len(bars), title=title, idiom=idiom)
    w.fermatas = sorted(set(ferm)); return w


INST = {4: {'bach': CHOIR, 'analysed': CHOIR, 'quartets': ('violin', 'violin', 'viola', 'cello')}, 1: {'fiddle': ('violin',)}}
NAMED = dict(sop=CHOIR[0], soprano=CHOIR[0], alto=CHOIR[1], ten=CHOIR[2], tenor=CHOIR[2], baritone=CHOIR[3], bass=CHOIR[3], continuo='cello', oboe='oboe', violin='violin', horn='horn', trumpet='trumpet', recorders='recorder', timpani='timpani')


def dress(w, name):
    """给每条线配上乐器：配器、呼吸、可奏性的规则靠它才查得到"""
    ps = list(dict.fromkeys(l.of for l in w.lines)); kit = INST.get(len(ps), {}).get(name) or (INST[4]['quartets'] if name == 'quartets' else None)
    for l in w.lines:
        i = ps.index(l.of); k = kit[min(i, len(kit) - 1)] if kit else NAMED.get(l.name.lower().split()[0]) if name in ('bach', 'palestrina') else None
        if k: l.inst = instr(k); l.family = l.inst.family
    return w


def gong(w):
    """汉族民歌的调不能按大小调猜：试十二个宫音，取五正声占时值最多、又以末音为主音讲得通的那个 → “徵”“羽”等调；讲不通就留着原来的"""
    if w.melody is None: return w
    d = collections.Counter()
    for n in w.melody.notes: d[round(n.midi) % 12] += n.dur
    tot, last = sum(d.values()), round(w.melody.notes[-1].midi) % 12
    fit = lambda g: sum(d[(g + x) % 12] for x in (0, 2, 4, 7, 9)) + .3 * sum(d[(g + x) % 12] for x in (5, 11)) + .1 * d[(g + 10) % 12] + .05 * tot * ((last - g) % 12 != 4)
    g = max((g for g in range(12) if (last - g) % 12 in MODE), key=lambda g: (fit(g), g))
    k = Key.parse(f"{note_name(w.melody.notes[-1].midi, w.melody.notes[-1].dia).rstrip('-0123456789')} {MODE[(last - g) % 12]}"); w.keys = [k] * len(w.keys); return w


MODE = {0: '宫', 2: '商', 4: '角', 7: '徵', 9: '羽'}


def analysed():
    """music21 自带的公开罗马数字分析（choraleAnalyses）配上对应的众赞歌 → [raw]，raw['chords'] = [(起, 止, 罗马数字, 调, 根音级, 字母, 低音级, [(几度, 半音)])]"""
    from music21 import corpus, converter, roman
    out = []
    for p in sorted(str(p) for p in corpus.getCorePaths()):
        if 'choraleAnalyses' not in p: continue
        m = re.search(r'BWV:\s*([\d.]+)', Path(p).read_text(encoding='utf-8', errors='ignore'))
        if not m or m[1] == '41.6': continue                                    # 41.6 的分析与谱子对不上
        try: sc = corpus.parse('bach/bwv' + m[1]); st = converter.parse(p, format='romanText')
        except Exception as e: print('跳过', Path(p).name, str(e)[:60]); continue
        w = to_work(sc, 'classical', f'{Path(p).stem} bwv{m[1]}'); num = {}; rows = []
        for i, x in enumerate(sc.parts[0].getElementsByClass('Measure')): num.setdefault((x.number, x.numberSuffix or ''), i)
        for r in st.recurse().getElementsByClass(roman.RomanNumeral):
            mm = r.getContextByClass('Measure'); i = num.get((mm.number, mm.numberSuffix or ''))
            if i is None: continue
            q = r.root(); t = [(d, (x.pitchClass - q.pitchClass) % 12) for d, x in ((1, q), (3, r.third), (5, r.fifth), (7, r.seventh), (9, r.getChordStep(9))) if x is not None]
            rows.append((w.bars[i] + (float(r.beat) - 1) * w.meters[i].unit, r.figure, r.key.tonic.name.replace('-', 'b') + (' minor' if r.key.mode == 'minor' else ' major'), q.pitchClass, q.diatonicNoteNum - 1, r.bass().pitchClass, t))
        rows.sort(key=lambda x: x[0]); rows = [r for a, r in enumerate(rows) if a + 1 == len(rows) or rows[a + 1][0] > r[0] + 1e-6]
        low = lambda t: min((n.midi for l in w.lines if (n := l.at(t))), default=None)      # 有几首的分析用了另一个调：按实际低音对齐
        sh = collections.Counter((round(low(r[0])) - r[5]) % 12 for r in rows if low(r[0]) is not None).most_common(1)[0][0]; ch = []
        for a, (b, fig, k, root, dia, bass, t) in enumerate(rows):
            if fig[:2] in ('It', 'Ge', 'Fr'): continue
            e = rows[a + 1][0] if a + 1 < len(rows) else w.end
            if sh:
                key = Key.parse(k).transpose(sh); k = key.name; root, bass = (root + sh) % 12, (bass + sh) % 12; dia = 'CDEFGAB'.index(key.spell(60 + root)[0])
            sounding = [round(n.midi) % 12 for l in w.lines if (n := l.at(b))]; pcs = {(root + x) % 12 for _, x in t}
            if low(b) is None or round(low(b)) % 12 != bass and sum(p not in pcs for p in sounding) >= 2: continue       # 分析与谱子在这里错位，不用
            ch.append((b, e, fig.replace('/o', 'ø'), k, root, dia % 7, bass, t))
        d = to_raw(w); d['chords'] = ch; out.append(d)
    return out


def chord_of(fig, k, root, dia, bass, t):
    d = (root - (0, 2, 4, 5, 7, 9, 11)[dia] + 6) % 12 - 6
    return Chord(float(root), [x for _, x in t], None if bass == root else float(bass), 'CDEFGAB'[dia] + ('#' * d if d > 0 else 'b' * -d), fig, '', t, Key.parse(k), '')


def load(name):
    CACHE.mkdir(parents=True, exist_ok=True); f = CACHE / f'{name}.pkl'
    idiom, cnt = SETS[name]
    if f.exists(): data = pickle.loads(f.read_bytes())
    elif name == 'analysed': data = analysed(); f.write_bytes(pickle.dumps(data))
    else:
        from music21 import corpus, converter
        P = [str(p) for p in corpus.getCorePaths()]; has = lambda s: [p for p in P if s in p.replace('\\', '/')]
        if name == 'bach': fs = [p for p in has('/bach/') if 'bwv' in p]
        elif name == 'palestrina': fs = has('/palestrina/')
        elif name == 'quartets': fs = [p for c in ('mozart', 'haydn', 'beethoven') for p in has(f'/{c}/') if p.endswith(('.mxl', '.xml', '.krn'))]
        elif name == 'folk': fs = [p for p in has('/essenFolksong/') if 'han' not in p.lower()][:6]
        elif name == 'han': fs = [p for p in has('/essenFolksong/') if 'han' in p.lower()][:2]
        elif name == 'fiddle': fs = has('/ryansMammoth/')
        else: fs = has('/schumann') + has('/schubert/')
        data = []; step = max(1, len(fs) // cnt) if name not in ('folk', 'han') else 1
        for p in fs[::step]:
            if len(data) >= cnt: break
            try:
                s = corpus.parse(p); subs = list(s.scores) if type(s).__name__ == 'Opus' else [s]
                for x in subs[::max(1, len(subs) // max(1, cnt // max(1, len(fs))))]:
                    if len(data) >= cnt: break
                    data.append((to_raw(to_work(x, idiom, Path(p).stem))))
            except Exception as e: print('跳过', Path(p).name, type(e).__name__, str(e)[:60])
        f.write_bytes(pickle.dumps(data))
    ws = [dress(from_raw(d, idiom), name) for d in data]
    return [gong(w) for w in ws] if name == 'han' else ws


def to_raw(w):
    return dict(title=w.title, bars=w.bars, met=[(m.num, m.den, m.text) for m in w.meters], key=w.keys[0].name, ferm=w.fermatas,
                lines=[(l.name, l.role, l.poly, [(n.beat, n.end, n.midi, n.dia, n.lyric) for n in l.notes]) for l in w.lines],
                chords=getattr(w, 'rows', []))


def _lines(name, ns, poly, **kw): return separate(name, ns, of=name, **kw) if poly else [Line(name, ns, of=name, **kw)]          # 双音怎么拆，和我们自己写的谱同一套


def from_raw(d, idiom):
    k = Key.parse(d['key'])
    w = Work([l for a, r, p, ns in d['lines'] for l in _lines(a, [N(b, e, m, g, .6, ly) for b, e, m, g, ly in ns], p, role=r, idiom=idiom)], d['bars'], d['met'], [k] * len(d['bars']),
             [(b, e, chord_of(*r)) for b, e, *r in d.get('chords', ())], title=d['title'], idiom=idiom)
    w.fermatas, w.rows = d['ferm'], d.get('chords', []); return w


def main(only):
    load_all(); sets = [n for n in SETS if n in only] or list(SETS); only = only - set(SETS); ids = {r.id for r in RULES.values() if not only or r.id in only or r.area in only}
    tab = collections.defaultdict(dict); ex = {}; seen = set(); size = {}
    for name in sets:
        ws = load(name)
        if not ws: continue
        c, h, err = collections.Counter(), collections.Counter(), {}
        for w in ws:
            for r in RULES.values():
                if r.id not in ids or w.idiom not in r.idioms or (name, r.id) in NOKEY: continue
                w.scope = set(r.idioms)
                try: hits = list(r.fn(w) or ())
                except Exception as e: err[r.id] = f'{type(e).__name__}: {str(e)[:120]}'; hits = []
                w.scope = None; free = [x for x in hits if x.beat is not None and (name, w.title, r.id, w.bar_of(x.beat) + 1) in KNOWN]; seen |= {(name, w.title, r.id, w.bar_of(x.beat) + 1) for x in free}; hits = [x for x in hits if x not in free]
                if hits: c[r.id] += 1; h[r.id] += len(hits); ex.setdefault(r.id, []).append(f"{w.title} {w.where(hits[0].beat)} {hits[0].msg}")
        for r in RULES.values():
            if r.id in ids and SETS[name][0] in r.idioms and (name, r.id) not in NOKEY: tab[r.id][name] = (c[r.id] / len(ws), h[r.id] / len(ws), err.get(r.id))
        print(f'{name}: {len(ws)} 部'); size[name] = len(ws)
    for i, d in sorted(tab.items(), key=lambda x: ({'必须': 0, '应当': 1, '建议': 2}[RULES[x[0]].level], -max(v[0] for v in x[1].values()))):
        print(f"[{RULES[i].level}] {i:<28}" + '  '.join(f"{n}:{a:.0%}/{b:.1f}" + (f' !{e}' if e else '') for n, (a, b, e) in d.items()) + ('   例 ' + ex[i][0][:90] if i in ex else ''))

    over = [f"{i} 在 {n}：{a:.0%}" for i, d in tab.items() for n, (a, _, _) in d.items() if RULES[i].level == '必须' and a > .035 or RULES[i].level == '应当' and a > .205]
    print('\n逐处看过、不算冤枉的：'); [print('  ', *k[1:], KNOWN[k]) for k in sorted(seen)]; gone = [k for k in KNOWN if k[0] in size and (not only or k[2] in ids) and k not in seen and k[1] != 'opus133']
    if gone: print('不再命中、可以删掉的注记：', *gone, sep='\n   ')
    print('超线（必须 3%，应当 20%）：' + ('没有' if not over else '\n   ' + '\n   '.join(over))); return over


if __name__ == '__main__': sys.exit(bool(main(set(sys.argv[1:]))))
