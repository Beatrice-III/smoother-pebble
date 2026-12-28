"""写了就要做到：源码里写的力度、断奏、齐断、最高点，声音里要听得见，谱上印得出来的也要奏得出来。
程序自己走样归 yue/ledger.py 对账；这里管的是写法本身办不到，或写了却被别处抵消。"""
import numpy as np
from .core import rule, audio_rule, claimed, ear, Hit
from .orchestration import LIVE, T, marks, nn
from .sound import _au, _tone, DB
from ..ir import SR

E = 1e-4
SHORT = {'stacc', 'staccatissimo', 'spiccato', 'sautille'}


def _LV():
    from ..song import LEVELS
    return sorted(LEVELS.values())


def rank(v): return float(np.interp(v, _LV(), range(len(_LV()))))          # 力度值 → 第几档


def word(v):
    from ..song import LEVELS
    return min(LEVELS, key=lambda k: abs(LEVELS[k] - v))


def ramps(t):
    """这一轨自己在 dyn 里写的渐变 → [(起拍, 止拍, 起值, 止值)]；相连同向的并成一条。跟着 level 走的不算：那是说整段的"""
    S = t.song; out = []
    for x, y, u, v in t.written():
        i = S._bar(x + E); sec = next(s for s in S.secs if s.start <= i < s.start + s.bars); pl_ = t._owner(sec, i - sec.start)
        if not pl_ or not pl_['dyn'] or abs(v - u) < 1e-3: continue
        if out and abs(out[-1][1] - x) < E and abs(out[-1][3] - u) < 1e-3 and (v > u) == (out[-1][3] > out[-1][2]): out[-1] = (out[-1][0], y, out[-1][2], v)
        else: out.append((x, y, u, v))
    return out


@rule("ramp_no_effect", "写了渐强渐弱，这里却做不出来", LIVE, "应当", "钢琴、弹拨、打击这类一敲就衰减的乐器，渐强的范围里不足两次起音：按住的音不会变响，谱上的渐强线是空的。能持续的乐器，渐变只落在一个不到 0.3 秒的音上：来不及变",
      fix="渐强改成多敲几次、滚奏或 {tremolo}，或把渐强交给能持续的乐器；短音直接写一个力度", source="发声原理；记谱惯例：渐强线底下要有东西在变", exceptions="衰减乐器的渐弱（它本来就在变弱）；滚奏、震音、颤音；整段的 level",
      bad=[dict(k=T("C4 - - - | E4 - - -", "piano", play=dict(dyn="p<f | f"))), dict(tempo=120, a=T(". . . [. C5] | D5 - - -", "oboe", play=dict(dyn="p | mf<f")), form="A:2") | dict(a=T("[C5 .] . . . | D5 - - -", "oboe", play=dict(dyn="p<f | f")))],
      good=[dict(k=T("C4 D4 E4 F4 | G4 - - -", "piano", play=dict(dyn="p<f | f"))), dict(a=T("C5 - - - | D5 - - -", "oboe", play=dict(dyn="p<f | f"))), dict(k=T("C4 - - - | E4 - - -", "piano", play=dict(dyn="f>p | p"))), dict(k=T("C4{tremolo} - - - | E4 - - -", "piano", play=dict(dyn="p<f | f")))])
def _(w):
    if w.song is None: return
    tm = w.song.tm; folk = {t.name: {x.name for x in ts} for ts in w.song.people().values() for t in ts}      # 一架琴的几条线算在一起：右手在加密，左手的长音就不算空
    for t in w.song.tracks.values():
        ins = t.instr
        if not t.plays or ins is None and not t.drums or w.scope and (t.idiom or w.idiom) not in w.scope: continue
        fade = t.drums or not ins.sustain; ns = [n for l in w.lines if (l.of or l.name) in (folk.get(t.name) or {t.name}) for n in l.notes]
        if not fade and not ins.shape: continue                    # 管风琴、羽管键琴另有一条
        for x, y, u, v in ramps(t):
            if abs(rank(v) - rank(u)) < .9: continue
            on = sorted({round(n.beat, 3) for n in ns if x - E <= n.beat < y - E}); go = [n for n in ns if n.beat < y - E and n.end > x + .1]
            if not go or any({'roll', 'tremolo', 'trill', 'finger_tremolo', 'buzz', 'ratchet', 'bisbigliando', 'lunzhi', 'yaozhi', 'gliss'} & set(marks(n)) for n in go): continue
            what = f"{word(u)} 到 {word(v)} 的渐{'强' if v > u else '弱'}"
            if fade and v > u and len(on) < 2: yield Hit(x, (t.name,), f"{t.name} 在这里写了{what}，这几拍却{'只敲了一次' if on else '没有新的起音'}：按住的音不会变响")
            elif not fade and len(on) == 1 and len(go) == 1 and (d := tm(go[0].end) - tm(go[0].beat)) < .3: yield Hit(go[0].beat, (t.name,), f"{t.name} 的{what}只落在 {nn(go[0].midi)} 一个音上，它才 {d:.2f} 秒，来不及变")


@rule("staccato_on_long", "断奏点标在长音上", "*", "应当", "断奏点（{stacc}、{staccatissimo}、{spiccato}）标在长过一拍的音上，或标在跨拍用延音线连起来的音上：点说要短，时值说要长，演奏的人不知道听谁的，声音也只响一半",
      fix="真要短，就写短时值加休止（把后面的 - 换成 .）；真要长，去掉断奏记号；想要按住一点再断开，写 {portato} 或 {tenuto}", source="Gould《Behind Bars》：断奏点只管自己那个符头", exceptions="延音线之后的最后一个音单独标点；一拍以内的切分音",
      bad=[dict(a="1{stacc} - 3 -"), dict(a="[1 1{stacc}] [[- 3] -] 5 -")], good=[dict(a="1{stacc} 2{stacc} 3 -"), dict(a="[1 3{stacc}] [- 5] 6 -"), dict(a="[1 1{stacc}] [[. 3] -] 5 -")])
def _(w):
    for l in w.lines:
        if l.drums: continue
        for n in l.notes:
            if not n.marks or not SHORT & set(marks(n)): continue
            M = w.meter_at(n.beat); u = 1.5 if M.compound else max(M.unit, 1); at = w.pos(n.beat) % u; d = n.dur
            tie = at + d > u + E and at > E and abs(at - d / 2) > .02 and at + d < 2 * u - E                # 从弱处跨过拍子，又不是一拍以内的切分
            if d > u + E or tie: yield Hit(n.beat, (l,), f"{l.name} 的 {nn(n.midi)} 标了断奏点，却写了 {d:g} 拍{'，还要用延音线跨过拍子' if tie and d <= u + E else ''}")


@rule("organ_level_no_stops", "管风琴响度变了，音栓却没动", "classical counterpoint romantic film modal", "应当", "管风琴声明了音栓（stops），某一处力度跳了一级以上，那里的音栓却和前面一样：手指压得再重也不会更响，照谱奏不出这个变化",
      fix="在这一处的 play 里加音栓，如 stops=\"16 8 4 2\"；或把力度写平", source="管风琴的响度只由音栓、换键盘和强弱踏板决定", exceptions="一处音栓也没写的，力度字就当作请演奏者自己配音栓",
      bad=dict(form="A:2 B:2", **{"a@A": T("C4 D4 E4 F4 | G4 - - -", "church_organ", stops="8", play=dict(dyn="mp")), "a@B": ("C5 B4 A4 G4 | C5 - - -", dict(play=dict(dyn="ff")))}),
      good=dict(form="A:2 B:2", **{"a@A": T("C4 D4 E4 F4 | G4 - - -", "church_organ", stops="8", play=dict(dyn="mp")), "a@B": ("C5 B4 A4 G4 | C5 - - -", dict(play=dict(dyn="ff", stops="16 8 4 2")))}))
def _(w):
    if w.song is None: return
    S = w.song; at = {}
    for t in S.tracks.values():
        if getattr(t.instr, 'name', '') != 'church_organ': continue
        prev = None; line = t.written(); sn = t.snotes()
        if not any(n.p.get('stops') for n in sn): continue
        for x, y, u, v in line:
            st = next((n.p.get('stops') for n in sn if x - E <= n.beat < y - E), 0)
            if st == 0: continue
            if prev and st == prev[1] and abs(rank(u) - rank(prev[0])) >= .9: at.setdefault(round(x, 3), []).append((t.name, prev[0], u))
            prev = (v, st)
    for b, xs in sorted(at.items()):
        up = xs[0][2] > xs[0][1]; yield Hit(b, tuple(x[0] for x in xs), f"{'、'.join(x[0] for x in xs)} 从 {word(xs[0][1])} {'涨' if up else '落'}到 {word(xs[0][2])}，音栓一根也没{'加' if up else '减'}")


@rule("cut_off_uneven", "说好一起断，收的时候却长短不一", "*", "应当", "声明了 gap（全体让开）的那一格之前，几个声部同时起音、又都在空白之前收住，写下的时值却不一样：听起来是一串先后熄掉的尾巴，不是一刀切断",
      fix="把这一击在各轨里写成同样的时值，后面都用休止", source="配器惯例：齐断要写明同一个止点", exceptions="打击乐；弹拨、钢琴（松手前后差一点听不出）；越过空白继续响着的声部；两两相差不到 0.12 秒",
      bad=dict(tempo=80, a=T("5 5 1' .", "violin", at="C5"), b=T("3 3 [5 .] .", "viola", at="C4"), c=T("1 1 1 .", "cello", at="C3"), claims=[("gap", "A", 4)]), good=dict(tempo=80, a=T("5 5 [1' .] .", "violin", at="C5"), b=T("3 3 [5 .] .", "viola", at="C4"), c=T("1 1 [1 .] .", "cello", at="C3"), claims=[("gap", "A", 4)]))
def _(w):
    if w.song is None: return
    from .core import CLAIMS
    tm = w.song.tm; seen = set()
    for _, _, i, j, a, kw in claimed(w, 'gap'):
        p = CLAIMS['gap'].bind(a, kw)
        if p['tracks'] != '*': continue
        for q in range(i, j):
            M = w.meters[q]; n_ = p['of'] or (len(M.beats) if M.compound else M.num); x = w.bars[q] + (p['step'] - 1) * M.bar / n_
            ls = [l for l in w.lines if not l.drums and l.role not in ('perc', 'fx', 'texture') and l.family not in ('drums', 'mallet', 'timpani', 'keys', 'harpsichord', 'plucked', 'bass')]
            last = {l: [n for n in l.notes if n.beat < x - E][-1:] for l in ls}; last = [v[0] for v in last.values() if v]
            if not last: continue
            t = max(n.beat for n in last if n.end <= x + E) if any(n.end <= x + E for n in last) else None
            if t is None or x - t > M.bar or t in seen: continue
            g = [n for n in last if abs(n.beat - t) < E and n.end <= x + E]
            if len({n.line.of or n.line.name for n in g}) < 3 or sum(n.end > x + E for n in last) > 1: continue
            s, e = min(g, key=lambda n: n.end), max(g, key=lambda n: n.end)
            if tm(e.end) - tm(s.end) > .12: seen.add(t); yield Hit(t, tuple(n.line for n in g), f"这一击之后说好空下来，{s.line.name} 只写了 {s.dur:g} 拍，{e.line.name} 却写了 {e.dur:g} 拍，收的时候差 {tm(e.end) - tm(s.end):.2f} 秒")


@rule("hat_state_programmed", "同一格又写闭镲又写开镲", "electronic hiphop pop", "应当", "程序鼓组里闭镲与开镲同在一格：它们互相掐断，只有一个出得来，写了两个、谱上印两个，听见的是一个",
      fix="开镲那一格的闭镲改成休止，让下一格的闭镲去截断它", source="鼓机的开闭镲共用一个发声通道（TR-808、TR-909）", exceptions="真人鼓手另有“踩镲同时又开又闭”；没写进同一套鼓的两轨",
      bad=dict(d=(dict(hat="xxxx", openhat="..x."), dict(role='perc', idiom='electronic')), idiom='electronic'), good=dict(d=(dict(hat="xx.x", openhat="..x."), dict(role='perc', idiom='electronic')), idiom='electronic'))
def _(w):
    from .rhythm import _human, _drums
    for tr, d in _drums(w).items():
        if _human(w, tr): continue
        o = {round(n.beat, 2) for n in d.get('openhat', ())}; c = sorted(o & {round(n.beat, 2) for k in ('hat', 'pedalhat') for n in d.get(k, ())})
        if c: yield Hit(c[0], (tr,), f"{tr} 有 {len(c)} 格又开又闭，每格只听得见一个")


# ───────── 声明的最高点 ─────────
def claimed_tops(w):
    """shape 的 top=、没写 top 时 peak 主张点名的那个音 → [N]：那一小节里主奏最高的音（按听到的）"""
    if w.song is None: return []
    w = ear(w, '停住')
    from .form import lead, nb, top as skyline
    from .core import CLAIMS
    S = w.song; out = []
    for k, wh, a, kw in S.claims:
        if k != 'shape': continue
        t = next((x[4:] for x in str(CLAIMS[k].bind(a, kw)['text']).split() if x.startswith('top=')), None)
        if not t: continue
        try: i, j, _, _ = S._bars_where(t)[0]
        except Exception: continue
        l = lead(w, i, min(j, nb(w))); ns = [n for n in (skyline(l) if l else ()) if S.barb[i] - E <= n.beat < S.barb[min(j, nb(w))] - E]
        if ns: m = max(n.midi for n in ns); out.append(next(n for n in ns if n.midi == m))
    return out


def _at_level(w, name, b):
    t = w.song.tracks.get(name)
    return None if t is None else next((u + (v - u) * (b - x) / (y - x) for x, y, u, v in t.written() if x - E <= b < y - E), None)


CLIMB = dict(form="A:4", claims=[("shape", "*", "one A top=A:3")])
@rule("climax_restruck", "主奏刚到最高点，伴奏整排重敲", "classical counterpoint romantic jazz film modal chinese pop", "建议", "声明的最高点按住两拍以上，主奏还没动，两个以上伴奏声部把正按着的同一个音原样重敲一遍，力度不低于主奏：刚到的高点被重敲盖过去",
      fix="伴奏在高点之前就到位，用延音按过去不重敲；要动就换音，或把这几拍的伴奏降一级", source="配器惯例：让位给到达的那个音", exceptions="短促反复的节奏型伴奏；鼓",
      bad=dict(CLIMB, v=T("1 2 3 5 | 5 6 7 - | 3' - - - | 2' 1' - .", "alto_sax", at="C5"), b=T("1 - - - | 5 - - - | 5 - 5 - | 5 - - .", "tenor_sax", role="counter", at="C4"), c=T("1 - - - | 1 - - - | 1 - 1 - | 1 - - .", "baritone_sax", role="counter", at="C3")),
      good=dict(CLIMB, v=T("1 2 3 5 | 5 6 7 - | 3' - - - | 2' 1' - .", "alto_sax", at="C5"), b=T("1 - - - | 5 - - - | 5 - - - | 5 - - .", "tenor_sax", role="counter", at="C4"), c=T("1 - - - | 1 - - - | 1 - - - | 1 - - .", "baritone_sax", role="counter", at="C3")))
def _(w):
    for n in claimed_tops(w):
        if n.dur < 2 - E: continue
        me = _at_level(w, n.line.of or n.line.name, n.beat) or 0; by = {}
        for l in w.lines:
            if l.drums or l is n.line or (l.of or l.name) == (n.line.of or n.line.name): continue
            for y in l.notes:
                p = y.prev
                if n.beat + .4 < y.beat < n.end - E and p is not None and p.beat <= n.beat + E and p.midi == y.midi and y.beat - p.end < .1 and p.dur >= 2 - E and y.dur >= 1 - E and not p.slur and (_at_level(w, l.of or l.name, y.beat) or 0) >= me - E: by.setdefault(round(y.beat, 3), set()).add(l.of or l.name)
        for b, who in sorted(by.items()):
            if len(who) >= 2: yield Hit(b, tuple(sorted(who)), f"{n.line.name} 的 {nn(n.midi)} 还按着，{'、'.join(sorted(who))} 把同一个音重敲了一遍"); break


@rule("climax_crossed", "冲向最高点时，主奏在收、伴奏在推", "classical romantic jazz film pop chinese", "建议", "声明的最高点那一小节或前一小节，主奏写着渐弱，同时两个以上别的声部写着渐强：谱上两股力互相抵消，最高点被盖住",
      fix="主奏在这两小节写平或渐强，到了之后再收", source="配器惯例", exceptions="最高点已经过去一拍以后的收尾",
      bad=dict(CLIMB, v=T("1 2 3 5 | 5 6 7 - | 3' - - - | 2' 1' - .", "alto_sax", at="C5", play=dict(dyn="mf | f>mp | f | mp")), b=T("1 - 2 - | 5 - 6 - | 5 - - - | 5 - - .", "tenor_sax", role="counter", at="C4", play=dict(dyn="p | mp<f | f | mp")), c=T("1 - 1 - | 1 - 2 - | 1 - - - | 1 - - .", "baritone_sax", role="counter", at="C3", play=dict(dyn="p | mp<f | f | mp"))),
      good=dict(CLIMB, v=T("1 2 3 5 | 5 6 7 - | 3' - - - | 2' 1' - .", "alto_sax", at="C5", play=dict(dyn="mf | mp<f | f | mp")), b=T("1 - 2 - | 5 - 6 - | 5 - - - | 5 - - .", "tenor_sax", role="counter", at="C4", play=dict(dyn="p | mp<f | f | mp")), c=T("1 - 1 - | 1 - 2 - | 1 - - - | 1 - - .", "baritone_sax", role="counter", at="C3", play=dict(dyn="p | mp<f | f | mp"))))
def _(w):
    for n in claimed_tops(w):
        i = w.bar_of(n.beat); a, me = w.bars[max(0, i - 1)], n.line.of or n.line.name; R = {t.name: ramps(t) for t in w.song.tracks.values() if t.plays and not t.drums}
        for x, y, u, v in R.get(me, ()):
            if not (a - E <= x < n.beat + 1 - E) or rank(u) - rank(v) < .9: continue
            up = [k for k, r in R.items() if k != me and any(min(y, q) - max(x, p) >= 1 - E and rank(z) - rank(s) >= .9 for p, q, s, z in r)]
            if len(up) >= 2: yield Hit(x, (me, *up), f"{me} 从 {word(u)} 收到 {word(v)}，{'、'.join(up)} 却在渐强"); break


def _peak_au(gain):
    """四小节，最后一小节是声明的最高点；gain = 那一小节比前面响几 dB"""
    from .core import snippet, from_song
    s = snippet(dict(tempo=60, a=("1 2 3 2 | 1 2 3 4 | 5 6 5 4 | 1' - 5 3", {}), claims=[("shape", "*", "one A top=A:4")], form="A:4")).song
    x = _tone(16.0); y = np.concatenate([x[:12 * SR], x[12 * SR:] * np.float32(10 ** (gain / 20))]); a = _au(y); a.song = s; a.work = from_song(s); return a


@audio_rule("climax_no_room", "声明的最高点并不比前面响", "*", "建议", "主奏在声明的最高点（shape 的 top=）写的力度是它自己全曲最强的一档，成品里这个音起音后半秒的响度，却没有比前四小节最响的一刻高出半个 dB",
            fix="前四小节让出 2–3 dB（减轨、降 level、推子往下走一点），比再推高点管用；高点已经顶到头了，推也推不动", source="响度是对比出来的：先退后进", exceptions="有意让最高音轻轻落下的，把那里的力度写轻就不查",
            bad=lambda: _peak_au(-2), good=lambda: _peak_au(4))
def _(au):
    if au.work is None or au.song is None or au.G.get('part'): return
    m = np.maximum(au.L['M'], -70.0); tm = au.song.tm
    for n in claimed_tops(au.work):
        me = n.line.of or n.line.name; t = au.song.tracks.get(me); line = t.written() if t else []; here = _at_level(au.work, me, n.beat)
        if here is None or rank(here) < rank(max(max(u, v) for _, _, u, v in line)) - .5: continue
        i = max(0, int(au.onset(me, n.beat) * 10)); j = max(0, int((tm(au.work.bars[max(0, au.work.bar_of(n.beat) - 4)]) - au.t0) * 10))
        if i + 6 > len(m) or i - j < 10: continue
        v, was = m[i:i + 6].max(), m[j:i - 3].max()
        if v < was + .5: yield Hit(n.beat, (me,), f"{me} 的 {nn(n.midi)} 到的时候 {v:.1f} LUFS，前四小节最响处是 {was:.1f}：{'反而轻了' if v < was else '只多出'} {abs(v - was):.1f} dB")


def _flat_au(gain):
    from .core import snippet, from_song
    s = snippet(dict(tempo=60, form="A:4 B:4", **{"a@A": ("1 2 3 2", dict(play=dict(dyn="mp"))), "a@B": ("5 6 5 4", dict(play=dict(dyn="ff")))})).song
    x = _tone(32.0); y = np.concatenate([x[:16 * SR], x[16 * SR:] * np.float32(10 ** (gain / 20))]); a = _au(y, secs=[('A', 0, 16), ('B', 16, 32)]); a.song = s; a.work = from_song(s); return a


@audio_rule("written_loud_flat", "谱上差两档，听起来一样响", "*", "建议", "两段平均写下的力度差一档半以上（如 mf 对 ff），成品的响度却差不到 1 LU，或反而倒了过来",
            fix="弱的那段把推子降 2–3 dB 或减轨；别去推强的那段，它多半已经顶到限幅器了", source="力度记号是给听的人的对比，不是给演奏者的命令", exceptions="一段在四秒以内；编制相差一倍以上的（少几件乐器自然会轻）",
            bad=lambda: _flat_au(.3), good=lambda: _flat_au(5))
def _(au):
    if au.work is None or au.song is None or au.loop or au.G.get('part'): return
    from .. import measure as M
    rows = []
    for (lab, a, b, _), (_, x, y) in zip(au.work.sections, au.sections):
        ns = [n for l in au.work.lines if l.role not in ('fx', 'texture') for n in l.notes if a - E <= n.beat < b - E]; d = sum(n.dur for n in ns)
        if y - x < 4 or not ns: continue
        rows.append((lab, a, sum(rank(n.vel) * n.dur for n in ns) / d, M.gated(au.L['e'][max(0, int(x * 10)):int(y * 10)]), len({n.line.of or n.line.name for n in ns})))
    worst = None
    for i, p in enumerate(rows):
        for q in rows:
            if q[2] - p[2] >= 1.5 and q[3] - p[3] < 1 and q[4] * 2 > p[4] and (worst is None or q[3] - p[3] < worst[0]): worst = (q[3] - p[3], p, q)
    if worst: g, p, q = worst; yield Hit(q[1], (), f"{q[0]} 写得比 {p[0]} 强 {q[2] - p[2]:.1f} 档，成品 {q[3]:.1f} 对 {p[3]:.1f} LUFS，{'反而低' if g < 0 else '只多'} {abs(g):.1f} dB")


@rule("two_shapes_on_one_note", "一个音上写了两种渐变", "*", "建议", "同一个音，dyn 里写着渐强或渐弱（两边差一档以上），音上又标了方向相反的 {cresc}、{dim}；或整条渐变底下只有这一个音，它又标了 {swell}：只有音上的那个算数，dyn 写的走向不会发生",
      fix="留一个：要音内鼓起就把 dyn 写平；要跟着整句走就去掉音上的记号", source="一个音只能有一种走法", bad=dict(a=T("C5{swell} - - - | D5 - - -", "violin", play=dict(dyn="p<f | f"))), good=dict(a=T("C5{swell} - - - | D5 - - -", "violin", play=dict(dyn="mf | f"))))
def _(w):
    if w.song is None: return
    for t in w.song.tracks.values():
        if not t.plays: continue
        R = [r for r in ramps(t) if abs(rank(r[3]) - rank(r[2])) >= .9]
        for l in w.lines if R else ():
            if (l.of or l.name) != t.name: continue
            for n in l.notes:
                if not n.marks or not (k := {'cresc', 'dim', 'swell'} & set(marks(n))): continue
                r = next((r for r in R if min(r[1], n.end) - max(r[0], n.beat) >= .75 * n.dur), None)
                if r and (('dim' if r[3] > r[2] else 'cresc') in k or 'swell' in k and not any(m is not n and r[0] - E <= m.beat < r[1] - E for m in l.notes)): yield Hit(n.beat, (l,), f"{l.name} 的 {nn(n.midi)} 自己标了音内渐变，dyn 又写着从 {word(r[2])} 到 {word(r[3])}")


def _mix_au(d):
    from .core import snippet, from_song
    s = snippet(dict(tempo=60, form="A:4", a=T("5 4 3 2 | 5 4 3 2", "violin", at="C5", play=dict(dyn="mf")), b=T("1 - 1 -", "viola", at="C4", play=dict(dyn="p")))).song
    x = _tone(16.0); a = _au(x); a.song = s; a.work = from_song(s); from .. import measure as M; b = M.thirds(x); a.stat = {'a': dict(bands=b, role='lead'), 'b': dict(bands=b * 10 ** (d / 10), role='counter')}; return a


@audio_rule("mix_against_dynamics", "谱上写得弱的，成品里反而盖过写得强的", "classical counterpoint romantic film chinese modal jazz", "建议", "同一族的两轨一起响八拍以上，一轨谱上写得明显强（平均半档多），成品里却比另一轨低 5 dB 以上：推子把写下的强弱层次倒过来了",
            fix="改 gain，让推子只补音量差，不改层次；或改谱面力度，写成真正想要的样子", source="照谱排练的人会得到和录音相反的平衡", exceptions="不同族的乐器（天生响度就不同）；一轨在另一轨的八度以外高低悬殊",
            bad=lambda: _mix_au(12), good=lambda: _mix_au(-3))
def _(au):
    from ..measure import HOP
    if au.work is None or au.song is None: return
    tm = au.song.tm; by = {}
    for l in au.work.lines:
        if not l.drums and l.family in ('bowed', 'winds', 'brass') and l.role not in ('fx', 'texture'): by.setdefault(l.of or l.name, []).extend(l.notes)
    fam = {l.of or l.name: l.family for l in au.work.lines}; ks = [k for k in by if k in au.stat and au.stat[k].get('bands') is not None]
    for lab, a, b, _ in au.work.sections:
        i, j = (max(0, int((tm(x) - au.t0) * SR / HOP)) for x in (a, b)); row = {}
        for k in ks:
            ns = [n for n in by[k] if a - E <= n.beat < b - E]; d = sum(n.dur for n in ns)
            if d < 8: continue
            B = au.stat[k]['bands'][i:j].astype(np.float64).sum(1); on = np.zeros(len(B), bool)
            for n in ns: on[max(0, int((tm(n.beat) - tm(a)) * SR / HOP)):int((tm(n.end) - tm(a)) * SR / HOP) + 1] = True
            if on.any(): row[k] = (sum(rank(n.vel) * n.dur for n in ns) / d, on, B, sum(n.midi * n.dur for n in ns) / d)
        for x in row:
            for y in row:
                if fam[x] != fam[y] or row[x][0] - row[y][0] < .6 or abs(row[x][3] - row[y][3]) > 19: continue
                m = row[x][1] & row[y][1]
                if m.sum() * HOP / SR < 5: continue
                g = DB(row[y][2][m].mean()) - DB(row[x][2][m].mean())
                if g > 5: yield Hit(a, (x, y), f"{x} 写得比 {y} 强 {row[x][0] - row[y][0]:.1f} 档，成品里却低 {g:.0f} dB")
