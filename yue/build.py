"""验收关：核对输入 → 编译 → 规则 → 主张 → 乐谱 → 渲染 → 音频规则 → 验收单。任何一关不过就没有成品；全部过了才一次换进 outputs/。"""
import re, runpy, shutil, tempfile, threading, traceback
from pathlib import Path
from .grid import YueError
from .song import Song
from .env import EnvFault, Slot, fault
from .ledger import audit, tell
from .say import facts, landed, spots, claim, names, owed, substitutes

BLOCK = ('必须', '应当')
WORDS = dict(idiom='语汇（按哪种音乐的规矩）', tempo='速度', meter='拍号', key='调', form='段落与小节数', forces='用哪些声音')


def _line(e, p):
    """报错发生在谱文件的第几行"""
    f = [x for x in traceback.extract_tb(e.__traceback__) if Path(x.filename) == Path(p)]
    return f"{Path(p).name} 第 {f[-1].lineno} 行（{(f[-1].line or '').strip()[:70]}）：" if f else ''


def load(path):
    """谱文件 → Song；brief 写成文件名时按谱所在目录去找"""
    p = Path(path)
    if not p.exists(): raise YueError(f"没有这个文件：{p}")
    try: g = runpy.run_path(str(p))
    except YueError as e: raise YueError(_line(e, p) + str(e)) from None
    except SyntaxError as e: raise YueError(f"{p.name} 第 {e.lineno} 行不是合法的 Python：{e.msg}（{(e.text or '').strip()[:70]}）") from None
    except Exception as e:
        if why := fault(e): raise EnvFault(why) from e
        raise YueError(f"{_line(e, p) or p.name + '：'}{type(e).__name__} {e}") from None
    songs = list({id(v): v for v in g.values() if isinstance(v, Song)}.values())
    if not songs: raise YueError(f"{p.name} 里没有 Song(...)")
    if len(songs) > 1: raise YueError(f"{p.name} 里有 {len(songs)} 个 Song（{'、'.join(s.title for s in songs)}），一个文件只写一首")
    s = songs[0]
    if isinstance(s.brief, str): s.brief = str(p.parent / s.brief)
    if s.brief is not None:
        from .brief import load as lb, loudness
        s.brief = lb(s.brief, written=True)
        if 'lufs' not in s.master_opts and (x := loudness(s.brief, s.idiom)) is not None: s.master_opts['lufs'] = x
    return s


def covered(song, rule, beat):
    """这处命中有没有写破格；有则返回那条声明的序号"""
    for i, (r, where, why) in enumerate(song.allows):
        if r != rule: continue
        for w in where.split():
            if beat is None or w == '*': return i
            for a, b, k, _ in song._bars_where(w):
                if k >= 1 and song.barb[a] - 1e-6 <= beat < song.barb[b] - 1e-6: return i
    return None


def sift(song, found, w, used):
    """[(规则, [命中])] → 按级别分好、去掉已声明的"""
    out = {l: [] for l in ('必须', '应当', '建议')}; waived = {}
    for r, hits in found:
        rest = []
        for h in hits:
            i = covered(song, r.id, h.beat)
            if i is None: rest.append(h)
            else: used.add(i); waived.setdefault(i, []).append((r, h))
        if rest: out[r.level].append((r, rest))
    return out, waived


def place(w, beat):
    """位置连同时间：A 第 3 小节第 2 拍（0:12）"""
    if beat is None or w.song is None: return w.where(beat)
    t = max(0, w.song.tm(beat)); return f"{w.where(beat)}（{int(t // 60)}:{int(t % 60):02d}）"


def show(items, w, per=3):
    per = per or 10 ** 9
    ls = []
    for r, hits in items:
        ls.append(f"[{r.level}] {r.name}（{r.id}）{len(hits)} 处" + (f" → {r.fix}" if r.fix else ''))
        for h in hits[:per]: ls.append(f"      {place(w, h.beat)}　{h.msg}")
        if len(hits) > per: ls.append(f"      …还有 {len(hits) - per} 处（加 --all 全部列出）")
    return ls


def score_gate(song):
    """谱面关 → dict(ok, lines, …)"""
    from .render import precheck
    from .rules import from_song, load_all, run, run_claims, RULES
    precheck(song); load_all(); w = from_song(song); used = set()
    res, waived = sift(song, run(w), w, used)
    claims = run_claims(w); false = [(c, p, h) for c, p, h in claims if h]
    here = {l.idiom for l in w.lines} | {w.idiom}
    n = sum(1 for r in RULES.values() if here & set(r.idioms))
    return dict(w=w, res=res, waived=waived, claims=claims, false=false, used=used, n=n, ok=not (res['必须'] or res['应当'] or false))


def summary(song, g, full=False):
    """check 打印的报告；full=True 列出每一处"""
    per = None if full else 3
    from .rules import AUDIO_RULES
    w = g['w']; nn = sum(len(l.notes) for l in w.lines)
    ls = [f"《{song.title}》 {song.idiom}　{song.nbars} 小节　{song.tm(song.barb[-1]):.1f} 秒　{len(song.tracks)} 轨　{nn} 音", '  ' + ' '.join(f"{s.label}:{s.bars}" for s in song.secs)]
    ls.append(f"  速度：{facts(song)['tempo']}")
    seen = {}
    for b, t, note in song.chnotes: seen.setdefault((t, note), b)
    for (t, note), b in seen.items(): ls.append(f"  和弦{song.where(b)} {t}：{note}")
    ls += show(g['res']['必须'] + g['res']['应当'], w, per)
    for c, p, h in g['false']: ls += [f"[主张不属实] {p}：{c}"] + [f"      {place(w, x.beat)}　{x.msg}" for x in h[:per]] + ([f"      …还有 {len(h) - per} 处（加 --all 全部列出）"] if per and len(h) > per else [])
    if adv := g['res']['建议']:
        ls += show(adv if full else adv[:8], w, per and 1)
        if not full and len(adv) > 8: ls.append(f"（另有 {len(adv) - 8} 条建议，加 --all 看）")
    for i, (r, where, why) in enumerate(song.allows):
        if i not in g['used'] and r not in AUDIO_RULES: ls.append(f"[多余的破格] {r} 在 {where} 并没有违反，删掉这条 s.allow")
    n = sum(len(h) for r, h in g['res']['必须'] + g['res']['应当'])
    ls.append(f"谱面：查了 {g['n']} 条规则，还有 {n} 处要处理；主张 {len(song.claims)} 条，不属实 {len({(c, p) for c, p, _ in g['false']})}；破格 {len(song.allows)} 条。{'通过' if g['ok'] else '没有通过'}")
    return '\n'.join(ls)


HOW = "逐条改掉；确是有意为之，就写 s.allow(\"规则名\", \"位置\", \"为了什么音乐效果\")。规则全文：python -m yue find 规则名"


def idle(song, used, audio):
    """写了却没有用上的破格。声音规则要渲染之后才知道"""
    from .rules import AUDIO_RULES
    return [a for i, a in enumerate(song.allows) if i not in used and (audio or a[0] not in AUDIO_RULES)]


class Turn(Slot):
    """轮到自己才渲染；要等就说在等，免得看起来像卡住"""
    def __enter__(s):
        def say(n=0):
            if not n: print('排队中：别的曲子正在渲染，轮到了会自动开始…', flush=True)
            else: print(f"还在排队，已等 {n // 60} 分钟", flush=True)
            s.t = threading.Timer(60, say, [n + 60]); s.t.daemon = True; s.t.start()
        s.t = threading.Timer(2, say); s.t.daemon = True; s.t.start()
        try: return super().__enter__()
        finally: s.t.cancel(); print('开始渲染…', flush=True)


def paper(song, base, parts=None):
    """导出 MIDI 与乐谱。出错时说明是导出这一步，声音没有问题"""
    from .export import export_song
    try: return export_song(song, base, parts)
    except YueError as e: raise YueError(f"乐谱导出没有成功：{e}") from None
    except Exception as e:
        if why := fault(e): raise EnvFault(why) from e
        raise YueError(f"乐谱导出没有成功（这是导出程序的毛病，不是谱子写错）：{type(e).__name__} {e}") from e


def readable(song, gaps=None):
    """乐谱写不写得出来：出错在 check 就说，不等渲染之后。不排版 PDF，所以很快。gaps 是列表时，顺手把谱面和源码、声音对账，结果放进去"""
    from .engrave import song_tracks, score_parts
    from .export import to_musicxml
    try:
        with tempfile.TemporaryDirectory() as d:
            tr, meta, _ = song_tracks(song); to_musicxml(*score_parts(tr, meta), x := Path(d) / 'x.musicxml')
            if gaps is not None: gaps += audit(song, x)
    except Exception as e:
        if why := fault(e): raise EnvFault(why) from e
        return f"乐谱写不出来：{'' if isinstance(e, YueError) else type(e).__name__ + ' '}{e}"
    return ''


SQUARE = 3           # 退出码：曲子过了关，成品也在，但工具自己有对不上账的地方


def settle(song, gaps, full=False):
    """对账结果 → 退出码的意思：True 对上了；False 曲子要改；SQUARE 工具的毛病，改谱没有用"""
    if not gaps: return True
    print('\n'.join(tell(song, gaps, 10 ** 9 if full else 3)))
    if any(g.who == '曲子' for g in gaps): return False
    print("上面几处是工具自己的毛病，不是谱子写错：不用改谱，把曲名和这几行报给维护者。"); return SQUARE


def _frames(song, info):
    """各段在量数里从第几帧到第几帧 → [(段名, 起, 止)]"""
    from .ir import SR
    from .measure import HOP
    return [(s.label + (f"#{s.occ}" if s.occ > 1 else ''), *(max(0, int((song.tm(song.barb[i]) - info['_']['t0']) * SR / HOP)) for i in (s.start, s.start + s.bars))) for s in song.secs]


def heard(song, info, w=None):
    """听的人最先在意的两样实数 → [一句话…]：主旋律（lead、voice 轨合起来）逐段清不清楚；声明过的 hook 实际唱了几遍。没有主旋律轨、没声明 hook 就不说"""
    import numpy as np
    from . import measure as M
    from .rules import from_song
    from .rules.melody import hooks, refrain
    song.build(); st = {k: v for k, v in info.items() if k != '_' and v.get('bands') is not None}; out = []
    if r := M.over_rest({k: v['bands'] for k, v in st.items()}, [k for k, v in st.items() if v['role'] in ('lead', 'voice')]):
        s, act = r; on = [(k, s[a:b][act[a:b]]) for k, a, b in _frames(song, info)]
        got = [(f"{k} 独自一条" if np.median(q) > 30 else f"{k} {np.median(q):+.0f}") + (f"（{z:.0%} 的时间听不清）" if (z := (q < M.LOST).mean()) >= .05 else '') for k, q in on if len(q) > 5]      # 不到半秒的不算
        if got: out.append(f"主旋律在自己最突出的频段里，比其余各轨加起来高几 dB（逐段中位数；比其余低 {-M.LOST:g} dB 以上算听不清）：" + '，'.join(got))
    if any(c[0] == 'hook' for c in song.claims):
        w = w or from_song(song)
        for wd, a, b, t in hooks(w):
            n, _, first, z = refrain(w, t, a, b)
            out.append(f"反复的那个短句，{spots(song, wd, False)}实际唱了 {n} 遍" + (f"，占 {z:.0%} 的时间，第一遍 {first:.1f} 秒唱完" if n else ''))
    return out


def meters(song, info):
    """draft 之后的量数：每轨在每段里的响度（dB）与亮度（能量重心，Hz）"""
    import numpy as np
    from . import measure as M
    f = np.array([(a * b) ** .5 for a, b in zip(M.THIRD, M.THIRD[1:])]); rows = []; fr = _frames(song, info)
    for k, v in info.items():
        if 'bands' not in v: continue
        c = []
        for _, a, b in fr:
            P = v['bands'][a:b].astype(np.float64); e = P.sum(0); c.append('' if len(P) < 2 or e.sum() / len(P) < 1e-6 else f"{10 * np.log10(e.sum() / len(P)):.0f} {(e * f[:len(e)]).sum() / e.sum():.0f}")
        rows.append((k, c))
    use = [i for i in range(len(fr)) if any(c[i] for _, c in rows)]
    if not use: return '渲出来的这一段没有声音：要的轨在这里不演奏'
    return '\n'.join(['每轨每段：响度 dB　亮度 Hz（能量重心）', '轨          ' + ''.join(f"{fr[i][0][:8]:>12}" for i in use)] + [f"{k:<12}" + ''.join(f"{c[i] or '·':>12}" for i in use) for k, c in rows])


def check(path, full=False):
    song = load(path); g = score_gate(song); print(summary(song, g, full)); ok = g['ok'] and not idle(song, g['used'], False)
    gaps = []
    if ok and (bad := readable(song, gaps)): print(bad); ok = False
    if ok: ok = settle(song, gaps, full)
    if not g['ok']: print(HOW)
    elif ok and song.brief is None: print("还没有输入：Song(..., brief=\"x.brief.json\")。写了才能 build，格式见 docs/brief.md")
    return ok


def conform(song, mix, G):
    """画面用途：成品定到整长。短了补静音；长了在谱子结束之后把余音淡出"""
    import numpy as np
    from .brief import seconds, FRAMED
    from .ir import SR
    if song.brief['use'] not in FRAMED or song.loop: return mix
    n = int(round(seconds(song.brief) * SR))
    if len(mix) <= n: return np.pad(mix, ((0, n - len(mix)), (0, 0)))
    y = mix[:n].copy(); a = min(max(int((song.tm(song.barb[-1]) - G['t0']) * SR), 0), n - SR // 2); y[a:] *= (np.cos(np.linspace(0, np.pi / 2, n - a, dtype=np.float32)) ** 2)[:, None]
    G['faded'] = round((n - a) / SR, 1); return y


def build(path, out=None, full=False):
    """→ True 通过并写出成品；False 没过关"""
    from . import render as R
    from .rules import AUDIO_RULES
    song = load(path)
    if song.brief is None: raise YueError("还没有输入：Song(..., brief=\"x.brief.json\")。格式见 docs/brief.md")
    g = score_gate(song); print(summary(song, g, full)); used = g['used']
    if not g['ok']: print(HOW); print("没有过谱面关，不渲染。"); return False
    if idle(song, used, False): return False
    name = re.sub(r'[\\/:*?"<>|]', '_', song.title); base = Path(out) if out else Path('outputs') / name / name; stage = Path('work') / 'build' / name; draft = stage.with_suffix('.wav')
    shutil.rmtree(stage, ignore_errors=True); files = paper(song, stage / base.name)                  # 先出乐谱：这一步出错不必等渲染
    gaps = audit(song, (stage / base.name).with_name(base.name + '.musicxml')); square = settle(song, gaps, full)
    if square is False: print("源码、声音、乐谱对不上，要改谱，不渲染。"); return False
    with Turn(): mix, info = R.render(song, out=draft, stems='memory')
    mix = conform(song, mix, info['_']); au = R.audio_view(song, mix, info, g['w'])
    found = [(r, h) for r in AUDIO_RULES.values() if {song.idiom} & set(r.idioms) and (h := list(r.fn(au) or ()))]
    res, waived = sift(song, found, g['w'], used); g['waived'].update(waived)
    bad = res['必须'] + res['应当']; print('\n'.join(show(bad, g['w'], None if full else 3)) or '声音：全部通过')
    extra = idle(song, used, True)
    for r, where, why in extra: print(f"[多余的破格] {r} 在 {where} 并没有违反，删掉这条 s.allow")
    if bad or extra: print(f"没有过声音关，没有出成品。试听稿在 {draft}"); return False
    got, mix = R.deliver(song, mix, stage / base.name); info['_'].update(deliver=got, heard=ends(mix))
    from .picture import picture
    pic = picture(song, au, (stage / base.name).with_suffix('.png'))
    stage.joinpath('验收单.md').write_text(report(song, g, res, info, [*got['files'], *str(files).splitlines(), pic], len(mix), gaps), encoding='utf-8', newline='\n')
    from .engrave import _sweep
    fresh = [base.parent / p.relative_to(stage) for p in stage.rglob('*.musicxml')]
    for p in [q for q in stage.rglob('*') if q.is_file()]:             # 全部做完才换进去，不会新旧混在一起
        to = base.parent / p.relative_to(stage); to.parent.mkdir(parents=True, exist_ok=True); shutil.move(str(p), str(to))
    _sweep(base.parent / f"{base.name}_分谱", fresh)                    # 上次出的、这次没有的旧分谱清掉
    shutil.rmtree(stage, ignore_errors=True); draft.unlink(missing_ok=True); print(f"通过。成品在 {base.parent}，先看 验收单.md" if square is True else f"曲子过了关，成品在 {base.parent}；但工具有 {len(gaps)} 处对不上账，已写进验收单。"); return square


# ───────── 验收单 ─────────
WHAT = {'.wav': '母版，无损', '.mp3': '试听、发送用', '.ogg': '压缩版，首尾也能无缝相接', '.mid': '标准 MIDI，音符和力度，可以换成别的音源', '.musicxml': '乐谱，可以改。这种文件在 MuseScore 4 里试过，能打开；别的制谱软件应该能读，没有试过', '.pdf': '乐谱，直接看或打印', '.png': '总览图：每一轨的音、响度起伏、频谱'}
def _note(f):
    """导出随文件附的说明：演奏法的英文名换成中文叫法"""
    from .perform import ARTS
    zh = lambda m: next((x for x in ARTS[m[0]].alias if re.search('[\u4e00-\u9fff]', x)), m[0]) if m[0] in ARTS else m[0]
    return re.sub(r"[a-z_]{3,}", zh, str(f).strip('（）')) if '记号' in str(f) else str(f).strip('（）')


def ends(mix, floor=-60):
    """最后一次高于 floor dBFS 是第几秒：余音到这里为止，后面是补足长度的静音"""
    import numpy as np
    from .ir import SR
    i = np.flatnonzero(np.abs(mix).max(-1) > 10 ** (floor / 20)); return (i[-1] + 1) / SR if len(i) else 0.0


def _why(song, m):
    """响度目标由什么定，说成人话"""
    from .idioms import IDIOM
    w = m.get('why', '')
    if song.brief.get('loudness') is not None or song.brief.get('release'): return '你给的响度或发布平台'
    if w.startswith('用途'): u, _, r = w[2:].strip().partition('：'); return f"用在“{u}”" + (f"（{r}）" if r else '')
    return f"本工具给{IDIOM[song.idiom]['zh']}类的默认值。要交混录、播出或上某个平台，按对方的规格重调" if w.startswith('语汇') or not w else w


CODE = re.compile(r"[{}|=_\\]|\bs\.|\bP\(|--|\w+\.\w+\(|\b(dyn|level|gain|art|play|vel|send|voicing|plan|shape|claim|allow|brief)\b")


def _advice(song, w, r, hits):
    """一条建议 → 给收货的人看的一行：说的是什么、在哪；细节里带着写法、轨名的，那是给写谱的看的，不印"""
    m = hits[0].msg
    for k, v in sorted(names(song).items(), key=lambda x: -len(x[0])): m = re.sub(rf"(?<![A-Za-z0-9_']){re.escape(k)}(?![A-Za-z0-9_'])", v, m)
    m = re.sub(r"(?<=[\u4e00-\u9fff]) (?=[\u4e00-\u9fff])", '', m)
    return f"- {r.name}：{place(w, hits[0].beat)}" + ('' if CODE.search(m) else f" {m}") + (f"（共 {len(hits)} 处）" if len(hits) > 1 else '')


def report(song, g, audio, info, files, n, gaps=None):
    """验收单：给收货的人看"""
    from .rules import RULES, AUDIO_RULES, Hit
    from .brief import seconds, is_loop, stray
    from .idioms import IDIOM
    from .ir import SR
    from .rules.writing import SUDDEN
    from .patterns import DRUMS
    adv = g['res']['建议'] + audio['建议']
    b, w, G = song.brief, g['w'], info['_']; song._said = w; m = G.get('master', {}); sec, end = n / SR, song.tm(song.barb[-1]) - G.get('t0', 0); mmss = lambda t: f"{round(t) // 60}:{round(t) % 60:02d}"
    told = ' '.join([b.get('note', ''), b['feel'], *map(str, b.get('players', [])), *map(str, b['derived']['forces'][0])])
    star = [t for t in song.tracks.values() if t.role in ('lead', 'voice') and t.instr is not None and not t.instr.real and t.instr.zh in told]
    o = [f"# 《{song.title}》验收单", '', *([f"先说一件事：{'、'.join(dict.fromkeys(t.instr.zh for t in star))}是主角，这份音频里用的却是近似的替身音色（见“替身音色”）。请当小样听。", ''] if star else []), f"{sec:.0f} 秒（{mmss(sec)}），{song.nbars} 小节，{IDIOM[song.idiom]['zh']}。", '', '## 你要的，和交到手里的', '',
         f"- 用在：{b['use']}", f"- 感觉：{b['feel']}（像不像，要你来听）"]
    if is_loop(b): o.append(f"- 时长：要一圈 {seconds(b):g} 秒，做到 {sec:.1f} 秒，首尾无缝相接")
    else: hush = min(G.get('heard', sec), sec); o.append(f"- 时长：要 {seconds(b):g} 秒，成品 {sec:.1f} 秒" + (f"：谱子到 {end:.1f} 秒，余音响到 {hush:.1f} 秒" if hush - end > 1 else '') + (f"，{hush:.1f} 秒以后没有声音" if sec - hush > .5 else '') + ("。已按画面长度淡到整秒" if G.get('faded') else ''))
    for t, what in b.get('sync', []):
        x = min(w.bars, key=lambda q: abs(song.tm(q) - t)); s = next(q for q in song.secs if q.start <= w.bar_of(x + .01) < q.start + q.bars); k = w.bar_of(x + .01) - s.start
        o.append(f"- 第 {t:g} 秒“{what}”：{s.label} 段{'开头' if not k else f'第 {k + 1} 小节'}落在成品的 {song.tm(x) - G.get('t0', 0):.2f} 秒")
    un, said = getattr(w, 'avoid_unchecked', []), getattr(w, 'avoid_said', {})
    for a in b['avoid']: o.append(f"- 不要“{a}”：" + ('成品量过，没有一处突然响起来' if any(k in a for k in SUDDEN) else said.get(a) or ('程序核对不了，请你听的时候留意' if a in un else '查过，没有用')))
    if not b['avoid']: o.append('- 不要什么：你说没有')
    if b.get('players'): o.append(f"- 演奏的人：{'、'.join(map(str, b['players']))}" + (f"（{b['level']}）" if b.get('level') else ''))
    if b.get('ref'): o.append(f"- 参考：{b['ref'].get('曲名', '')}，取它的{b['ref']['取']}")
    if b.get('voice'): o.append(f"- 演唱：{b['voice']}")
    if b.get('keep'): o.append('- 不能动的那段旋律：查过，原样都在')
    if b.get('note'): o.append(f"- 你还说：{b['note']}")
    val = lambda k, v: fact[k] if k in fact else '、'.join(map(str, v)) if isinstance(v, list) else IDIOM[v]['zh'] if k == 'idiom' else v
    fact = facts(song); extra = stray(song)[0]
    if extra: fact['forces'] = '、'.join(map(str, b['derived']['forces'][0])) + f"；实际还用到{'、'.join(extra)}"
    o += ['', '## 你没说、我替你定的', ''] + [f"- {WORDS.get(k, k)}：{val(k, v[0])}。因为：{v[1].rstrip('。')}" for k, v in b['derived'].items()]
    if song.idiom == 'raga' and not song.tuning and not song.keys[0].own_tuning() and any(t.role == 'pad' for t in song.tracks.values()): o.append('- 律制：十二平均律。要让长音贴住坦布拉的泛音，可以写 tuning="just"')
    o += ['', '## 程序核对过的', '', f"- 适合这类音乐的谱面规则 {g['n']} 条、声音规则 {len([r for r in AUDIO_RULES.values() if song.idiom in r.idioms])} 条，逐条查过。“必须”“应当”两级" + ('除下面写明的有意破格，没有违反' if song.allows else '没有违反') + (f'；“建议”级提了 {len(adv)} 条，列在后面。' if adv else '，“建议”级也没有要说的。')]
    if gaps is not None and not gaps: o.append('- 源码、声音、MIDI、乐谱逐音对过账：该起的音一个不多一个不少，先后、力度（单个音自己加重、减弱的不算）和逐小节的速度都对得上')
    if song.claims: o += ['- 作曲时说好要做到的，都做到了：'] + [f"  - {spots(song, wh)}：{claim(song, k, wh, a, kw)}" for k, wh, a, kw in song.claims]
    o += [f"- {x}".replace("'", '′') for x in heard(song, info, w)]
    if song.allows: o += ['', '## 有意破格', ''] + [f"- {spots(song, where)}，规则“{({**RULES, **AUDIO_RULES})[r].name}”：{why}" for r, where, why in song.allows]
    nm = names(song); who = lambda f: {k: '、'.join(dict.fromkeys(nm[t.name] for t in song.tracks.values() if t.instr is not None and f(t.instr) == k)) for k in dict.fromkeys(f(t.instr) for t in song.tracks.values() if t.instr is not None) if k}
    sub = substitutes(song); weak = [f"{v}：{k}" for k, v in who(lambda i: re.sub(r"^[^：]*采样：", '', (i.weak if i.real else '').split('替代：')[0]).rstrip('。；')).items()]
    from .drums import flaw
    weak += [f"{nm[t.name]}：{x}" for t in song.tracks.values() if t.drums for x in [flaw(t.source, {n.p.get('drum') for n in t.snotes()})] if x]
    syn = list(dict.fromkeys(nm[t.name] for t in song.tracks.values() if t.instr is None and not t.drums and type(t.source).__name__ == 'Synth'))
    if sub: o += ['', '## 替身音色', '', '谱面按真乐器的音域和奏法写，这份录音里有几处是近似的代替。换成真人或更好的音源时，用 MIDI 或乐谱：', ''] + [f"- {x}" for x in sub]
    if by := owed(song): o += ['', '## 公开发布时要署名', '', '这首用到的录音里，有的许可要求写明出处。发布时请带上：', ''] + [f"- {x}" for x in by]
    if weak: o += ['', '## 录音素材的短处', '', '这几件是真乐器的录音，但素材本身有局限：', ''] + [f"- {x}" for x in weak]
    if syn: o += ['', '## 合成的声音', '', f"- 谱上叫“{'、'.join(syn)}”的几条，是电脑算出来的声音，不是录音。"]
    if adv: o += ['', '## 还可以更好（不影响通过）', ''] + [_advice(song, w, r, h) for r, h in adv]
    if gaps: o += ['', '## 对不上账的地方（工具的毛病，不是曲子的错）', '', '下面几处，声音是对的，照印出来的谱或 MIDI 奏会不一样，用谱之前请留意：' if all(x.kind.startswith(('谱', 'MIDI')) for x in gaps) else '下面几处声音和写下的谱不一致：', ''] + [f"- {x.strip().replace('[对账·程序] ', '')}" if x[0] == '[' else f"  - {x.strip()}" for x in tell(song, gaps, 5)]
    o += ['', '## 程序核对不了的', '', '好不好听、动不动人、像不像你要的感觉。写它的 agent 也没有耳朵，请你来听。']
    if m:
        d = G.get('deliver', {})
        o += ['', '## 响度', '', f"- 整首平均 {m.get('lufs', '?')} LUFS，最高峰 {m.get('tp', '?')} dBTP（不到 0 就不会爆音）。目标的依据：{_why(song, m)}。"]
        if m.get('note') and m['note'] != '响度达标': o.append(f"- {m['note']}")
        if d.get('trim_db'): o.append(f"- 压缩格式解码后峰值会冒头，整体降了 {d['trim_db']} dB。")
    real = [f for f in files if Path(f).suffix.lower() in WHAT and Path(f).exists()]
    o += ['', '## 文件', ''] + [f"- {Path(f).name}：{'分谱' if '分谱' in Path(f).parent.name else WHAT[Path(f).suffix.lower()]}" for f in real] + [f"- {_note(f)}" for f in files if f not in real]
    return '\n'.join(o) + '\n'
