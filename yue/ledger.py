"""对账：源码写的、声音里的、谱上印的，是不是同一首曲子。

    audit(song, xml_path=None) → [Gap…]，空 = 三样对得上

规则管写得好不好，这里只管有没有走样：起音多了少了，等长的音奏得不等长，写了渐弱却没有弱，谱上的力度、速度和声音各说各话。
Gap.who：'程序' = 工具自己的毛病，谱子没有错；'曲子' = 写法本身办不到，要改谱。
"""
import copy
from bisect import bisect_left, bisect_right
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
import numpy as np
from .song import LEVELS

_LV = sorted(LEVELS.values()); _NAME = sorted(LEVELS, key=LEVELS.get)


@dataclass
class Gap:
    who: str                 # 程序 曲子
    kind: str
    beat: "float|None"
    line: str                # 轨名
    msg: str


def _rank(v):
    """力度值 → 第几档（ppp=1 … ff=7，中间按比例）"""
    return float(np.interp(v, _LV, range(len(_LV))))


def _word(v): return _NAME[int(np.argmin([abs(v - x) for x in _LV]))]


def _end(n): return n.beat + n.p.get('wrote', n.beats)          # 写下的止点，不算踏板留的


def _at(pieces, b):
    """力度线在某拍的值；不在任何一段里 → None"""
    i = bisect_right([q[0] for q in pieces], b + 1e-6) - 1
    if i < 0 or b >= pieces[i][1] - 1e-6: return None
    x, y, u, v = pieces[i]; return u + (v - u) * (b - x) / (y - x)


# ───────── 源码对声音 ─────────
def _sound(song, tr, raw, kept, folks):
    from .perform import ARTS, PROFILES, RESTRIKE, art_name, get_feel, lead, spread, tied
    from .instruments import generic
    sn, out = raw[tr.name]; tm = song.tm; got = [[] for _ in sn]
    for e in out:
        for i in e.src: got[i].append(e)
    kinds = [{ARTS[art_name(m[0])].cat for m in n.marks} for n in sn]; names = [{art_name(m[0]) for m in n.marks} for n in sn]
    say = lambda who, kind, b, msg: Gap(who, kind, b, tr.name, msg)
    many = lambda i: 'split' in kinds[i] or sn[i].glide or 'glide' in names[i]
    lag, chord = {}, {}                                      # 琶音、扫弦：写在一个音上管整个和弦，从低到高第几个音就晚几份
    for i, n in enumerate(sn):
        if got[i] and got[i][0].src[0] == i: chord.setdefault(round(n.beat, 6), []).append(i)
    for q in chord.values():
        for nm in ('arp', 'strum'):
            if len(q) > 1 and (a := next((a for i in q for x, a in sn[i].marks if art_name(x) == nm), None)):
                for k, i in enumerate(sorted(q, key=lambda i: sn[i].midi)): kinds[i].add('split'); lag[i] = lag.get(i, 0) + spread(nm, a, k, len(q))
    ons = sorted({n.beat for n in sn})
    for i, n in enumerate(sn):                               # 弓、管、人声的拍前装饰和主音是一口气：起音就是装饰的开头
        if len(got[i]) == 1 and got[i][0].src[0] == i:
            k = bisect_left(ons, n.beat); lag[i] = lag.get(i, 0) - sum(lead(art_name(x), a, tm(n.beat) - tm(ons[k - 1]) if k else 9) for x, a in n.marks)
    # 每个起音恰好响一次
    for i, n in enumerate(sn):
        es = got[i]
        if not es: yield say('程序', '少了起音', n.beat, "谱上有这个音，声音里没有"); continue
        first = es[0].src[0] == i
        if first and len(es) > 1 and not many(i): yield say('程序', '多了起音', n.beat, f"写的是一个音，响了 {len(es)} 次")
        if not first:
            a = sn[es[0].src[es[0].src.index(i) - 1]]
            if not tied(a, n) or abs(_end(a) - n.beat) > .01: yield say('程序', '少了起音', n.beat, "被并进前一个音，没有重新敲响；谱上并不是延音线")
        if first and (tr.name, es[0].src, es[0].t) not in kept:                 # 一个人的两轨同刻要同一个键：琴只响一次，另一轨要真的响着
            if not any(abs(e.t - es[0].t) < .05 and round(e.pitch[0, 1]) == round(es[0].pitch[0, 1]) and (o, e.src, e.t) in kept for o in folks if o != tr.name for e in raw[o][1]):
                yield say('程序', '少了起音', n.beat, "和同一位奏者的另一轨撞键，两边都没有响")
        if first and 'free' not in n.p:
            s = lag.get(i, 0); z = tm(n.beat) + n.p.get('late', 0) / 1000; spb = tm(n.beat + 1) - tm(n.beat); own = sorted((s, min(s, .8 * (tm(n.beat + n.beats) - tm(n.beat)))))      # 和弦短、展得开的，最多挤到八成处
            t = min((e.t for e in es), key=lambda t: abs(t - z - s)); want = max(0, z + float(np.clip(t - z, *own)))
            if abs(t - want) > .06 + .36 * spb: yield say('程序', '起音错位', n.beat, f"该在 {want:.2f} 秒，响在 {t:.2f} 秒")
        if first and (short := min(min(e.dur, e.p.get('choke', 9)) for e in es)) < .01: yield say('程序' if tm(_end(n)) - tm(n.beat) > .015 else '曲子', '被掐断', n.beat, f"只响了 {short * 1000:.1f} 毫秒，等于没响")
    # 单音乐器：前一个音不压在后一个上
    ins = tr.instr if tr.instr is not None and tr.instr.family == tr.family else None if tr.drums else generic(tr.family)
    if ins is not None and (ins.mono or tr.family == 'voice'):
        for a, b in zip(out, out[1:]):
            if a.src and b.src and a.src != b.src and not b.tie and a.t + a.dur - b.t > .02 and _end(sn[a.src[-1]]) <= sn[b.src[0]].beat + .02:
                yield say('程序', '重叠', sn[b.src[0]].beat, f"单音乐器两个音叠在一起 {1000 * (a.t + a.dur - b.t):.0f} 毫秒")
    # 写着等长的相邻三个起音，奏出来也等长（摇摆的那一格除外）
    lanes = {}
    for i, n in enumerate(sn):
        if 'free' not in n.p and not many(i) and got[i] and got[i][0].src[0] == i: lanes.setdefault((n.p.get('drum'), getattr(n, 'voice', 0)), {}).setdefault(round(n.beat, 5), (n, got[i][0].t))
    for ln in lanes.values():
        q = [ln[b] for b in sorted(ln)]
        for (a, ta), (b, tb), (c, tc) in zip(q, q[1:], q[2:]):
            g = b.beat - a.beat
            if g > 1.01 or abs(c.beat - b.beat - g) > 1e-4 or any(x.p.get('late') for x in (a, b, c)): continue
            F = get_feel(tr.feel or song.feel_at(song._bar(a.beat)))[0]
            if abs(g - F.grid) < 1e-4 and any(r != 1 for r in (F.swing, *F.role_swing.values())): continue
            u, v = (tb - ta) / (tm(b.beat) - tm(a.beat)), (tc - tb) / (tm(c.beat) - tm(b.beat))
            if max(u, v) > 1.6 * max(min(u, v), 1e-3) and abs(u - v) * (tm(b.beat) - tm(a.beat)) > .03: yield say('程序', '长短走样', a.beat, f"写的是等长的音，奏成 {1000 * (tb - ta):.0f} 和 {1000 * (tc - tb):.0f} 毫秒")
    # 力度：音头照写下的线，按住的音跟着渐变走
    line = tr.written(steps=True); touch = tr.instr is None or tr.instr.touch
    for i, n in enumerate(sn):
        if not got[i] or got[i][0].src[0] != i: continue
        w = _at(line, n.beat); e = got[i][0]
        if w is not None and not n.p.get('own') and not n.p.get('pickup') and abs(_rank(w) - _rank(n.vel)) > 1: yield say('程序', '力度走样', n.beat, f"这里写的是 {_word(w)}，音头却按 {_word(n.vel)} 奏")
        if touch and not kinds[i] & {'dyn', 'split', 'tone'} and not names[i] & {'staccatissimo', 'tenuto', 'martele'} and not .45 < e.vel / (top := max([n.vel, *(v for _, v in n.p.get('line') or ())])) < 1.8: yield say('程序', '力度走样', n.beat, f"写的力度 {top:.2f}，奏成 {e.vel:.2f}")
        ln = n.p.get('line'); z = _at(line, _end(n) - .02) if ins is not None and ins.shape and 'free' not in n.p and w is not None else None
        if not ln and z is not None and abs(40 * np.log10(z / w)) >= 2 and not names[i] & {'cresc', 'dim', 'swell', 'fp', 'reverse'} and not any(abs(p[2] - q[3]) > .02 for q, p in zip(line, line[1:]) if n.beat < p[0] < _end(n) - 1e-6):
            yield say('程序', '渐变没有发生', n.beat, f"这个音按着的时候该从 {_word(w)} 走到 {_word(z)}，声音却没有跟着变")
        if ln and names[i] & RESTRIKE and len(got[i]) >= 8 and abs(d := 40 * np.log10(ln[-1][1] / ln[0][1])) >= 6 and not ln[0][1] < max(v for _, v in ln[1:-1] or ln[-1:]) > ln[-1][1]:      # 滚奏：一下一下跟着线走
            k = len(got[i]) // 4; a, b = (np.mean([x.vel for x in q]) for q in (got[i][:k], got[i][-k:]))
            if 40 * np.log10(b / a) * np.sign(d) < .3 * abs(d): yield say('程序', '渐变没有发生', n.beat, f"滚奏写了{'渐强' if d > 0 else '渐弱'} {abs(d):.0f} dB，声音变了 {40 * np.log10(b / a):.1f} dB")
        if ln and len(got[i]) == 1 and not names[i] & {'portato', 'martele', 'spiccato', 'sautille'}:      # 这几种弓法自己带音头音尾
            g = e.gain if e.gain is not None else np.zeros((1, 2)); ts = [tm(b) - tm(n.beat) for b, _ in ln] if 'free' not in n.p else [b - ln[0][0] for b, _ in ln]
            for x, y, (b, _) in zip(ts, ts[1:], ln):
                x, y = max(x, .15), min(y, e.dur * .97); d = float(np.diff(np.interp([x, y], ts, [40 * np.log10(v) for _, v in ln]))[0]) if y > x else 0
                if abs(d) < 2: continue
                q = np.linspace(x, y, 99); got_ = float(np.polyfit(q, np.interp(q, g[:, 0], g[:, 1]), 1)[0]) * (y - x)      # 揉弦、气颤让强弱来回摆，看的是整段的走向，不是头尾两点
                if got_ * np.sign(d) < .3 * abs(d): yield say('程序', '渐变没有发生', b, f"按住的音写了{'渐强' if d > 0 else '渐弱'} {abs(d):.0f} dB，声音变了 {got_:.1f} dB")


# ───────── 演奏对 MIDI ─────────
def _midi(raw, path):
    import mido
    t, have = 0.0, []
    for m in mido.MidiFile(str(path), charset='utf-8'):
        t += m.time
        if m.type == 'note_on' and m.velocity: have.append(t)
    want = sorted(e.t for _, out in raw.values() for e in out for _ in range(1 + (16.0 in (e.p.get('stops') or ()))))      # 十六尺音栓在 MIDI 里多一层低八度
    if len(have) != len(want): yield Gap('程序', 'MIDI 音数不符', None, 'MIDI', f"演奏了 {len(want)} 个音，MIDI 里是 {len(have)} 个"); return
    d = np.array(sorted(have)) - want; d -= np.median(d)
    if len(d) and np.abs(d).max() > .03: i = int(np.abs(d).argmax()); yield Gap('程序', 'MIDI 时间不符', None, 'MIDI', f"第 {want[i]:.2f} 秒的音，MIDI 里差了 {1000 * d[i]:.0f} 毫秒（共 {int((np.abs(d) > .03).sum())} 个音差过 30 毫秒）")


# ───────── 源码对谱面 ─────────
def _paper(song, r, who):
    from .perform import ARTS, art_name, tied
    from .engrave import _once
    on = {}
    for x in r.notes: on.setdefault(x.track, []).append(x)
    for tr in song.tracks.values():
        w = copy.copy(tr); w.pedal, w.late = None, 0; sn = w.snotes(); xs = on.get(tr.name, [])
        sn = [n for n in sn if 'free' not in n.p] + _once(song, tr, [n for n in sn if 'free' in n.p])      # 按秒循环的，谱上只印第一遍
        if not sn: continue
        for n in sn:                                         # 泛音谱上印响出来的音
            if (k := next((m[1] for m in n.marks if m[0] == 'harmonic'), None)) is not None: n.midi += round(12 * np.log2(int((list(k.values()) if isinstance(k, dict) else list(k) or [2])[0])))
        if not xs: yield Gap('程序', '谱上缺轨', sn[0].beat, tr.name, "这一轨在谱上一个音也没有"); continue
        say = lambda kind, b, msg: Gap('程序', kind, b, tr.name, msg)
        at = {}; line = tr.written()
        for n in sn: at.setdefault((round(n.beat, 3), round(n.midi, 1)), n)
        cont = set()
        for n in sn:                                         # 延音线并掉的不另算起音
            b = at.get((round(n.beat + n.beats, 3), round(n.midi, 1)))
            if b is not None and tied(n, b): cont.add(id(b))
        head = [n for n in sn if id(n) not in cont]; pitched = not tr.drums and not tr.unpitched and any(x.midi is not None for x in xs)
        oct_ = tr.instr is None                              # 合成器的层自带升降八度，谱上按听见的高低印
        def slot(ns):                                        # 拍位 → 这一下的音；找的时候容两格（1/12 拍）和半音以内的微分音
            d = {}
            for n in ns: d.setdefault(round(n.beat * 24), []).append(n)
            return lambda b, m: next((y for k in (0, 1, -1, 2, -2) for y in d.get(round(b * 24) + k, ()) if not pitched or m is None or y.midi is None or abs(((y.midi - m + 6) % 12 - 6) if oct_ else y.midi - m) < .6), None)
        want, have = slot(head), slot(xs); seen = set()
        for n in head:
            k = (round(n.beat, 3), round(n.midi, 1) if pitched else 0)
            if k in seen: continue
            seen.add(k); x = have(n.beat, n.midi if pitched else None)
            if x is None and any(abs(y.beat - n.beat) < .1 and y.midi is not None and abs(y.midi - n.midi) < .6 for o in who.get(tr.name, ()) for y in on.get(o, ())): continue      # 同一位奏者的两轨同刻同键，谱上只印一个
            if x is None: yield say('谱上少了起音', n.beat, "源码写了这个音，谱上没有起音"); continue
            v = _at(line, n.beat)
            if (tr.instr is None or tr.instr.touch) and v is not None and not n.p.get('pickup') and not {m[0] for m in n.marks} & {'cresc', 'dim', 'swell', 'fp'}:
                if x.dyn is None: yield say('谱上没有力度', n.beat, f"这里写的是 {_word(v)}，谱上到这儿还没有力度")
                elif abs(_rank(v) - _rank(x.dyn)) > .75: yield say('谱上力度不符', n.beat, f"写的是 {_word(v)}，照谱读是 {_word(x.dyn)}")
                if (ln := n.p.get('line')) and not n.p.get('own') and not {m[0] for m in n.marks} & {'stacc', 'staccatissimo', 'spiccato', 'sautille', 'martele'} and x.dyn is not None and abs(_rank(ln[-1][1]) - _rank(n.vel)) > 1:      # 按住的音自己在渐变：谱上也要有线
                    z = r.level(ln[-1][0] - .05, x.part, x.staff, x.voice, x.track)[0]
                    if z is None or abs(_rank(z) - _rank(ln[-1][1])) > 1.05: yield say('谱上没画渐变', n.beat, f"按住的音从 {_word(n.vel)} 走到 {_word(ln[-1][1])}，照谱读停在 {_word(z or x.dyn)}")
        bent = [n for n in sn if n.glide or any(ARTS[art_name(m[0])].cat in ('pitch', 'split') for m in n.marks)]      # 弯音、滑音、刮奏的到位点会另写成一个音
        for x in xs:
            if want(x.beat, x.midi) is None and not x.grace and not any(n.beat - .01 < x.beat < n.beat + n.beats + .26 for n in bent): yield say('谱上多了起音', x.beat, f"谱上有 {x.name}，源码没有写")
    said = [m.beat for m in r.marks if m.bpm] or [1e9]; read = lambda x: r.tempo(x) if x >= said[0] - 1e-6 or r.sound(x) is None else r.sound(x)      # 散板不印数字，照文件里给播放软件的速度
    for a, b in zip(song.barb, song.barb[1:]):
        q = np.linspace(a, b, 9)[:-1] + (b - a) / 16; want = np.mean([1 / song.tm.bpm(x) for x in q]); have = np.mean([1 / max(read(x), 1) for x in q])
        if abs(have / want - 1) > .04: yield Gap('程序', '谱上速度不符', a, '速度', f"声音是每分钟 {1 / want:.0f} 个四分音符，照谱奏是 {1 / have:.0f}")


def audit(song, xml_path=None):
    """→ [Gap]。xml_path 给了就连谱面一起对；旁边有同名 .mid 也对"""
    from .render import one_keyboard, performed
    song.build(); raw = {t.name: performed(song, t) for t in song.tracks.values() if t.plays}; raw = {k: v for k, v in raw.items() if v[0]}; out = []
    kept = {(k, e.src, e.t) for k, v in one_keyboard(song, {k: [copy.copy(e) for e in v[1]] for k, v in raw.items()}).items() for e in v}
    who = {t.name: [x.name for x in ts if x.name in raw] for ts in song.people().values() for t in ts}
    for k in raw: out += _sound(song, song.tracks[k], raw, kept, who.get(k, ()))
    if xml_path is not None:
        from .readback import read
        mid = Path(xml_path).with_suffix('.mid')
        if mid.exists(): out += _midi(raw, mid)
        out += _paper(song, read(xml_path), who)
    return out


def tell(song, gaps, per=3):
    """对账结果说成人话，一类一行"""
    c = Counter((g.who, g.kind) for g in gaps); ls = []
    for (who, kind), n in sorted(c.items()):
        ls.append(f"[对账·{who}] {kind} {n} 处")
        for g in [g for g in gaps if (g.who, g.kind) == (who, kind)][:per]: ls.append(f"      {g.line}{song.where(g.beat) if g.beat is not None else ''}　{g.msg}")
    return ls


if __name__ == '__main__':
    import sys, tempfile
    from .build import load, readable
    sys.stdout.reconfigure(encoding='utf-8'); bad = 0
    for p in sys.argv[1:]:                                   # python -m yue.ledger 曲.py …：不渲染，只对账
        s, gs = load(p), []; why = readable(s, gs); bad += bool(gs or why); print(f"《{s.title}》", why or (f"{len(gs)} 处" if gs else '对得上')); print('\n'.join(tell(s, gs)), end='\n' if gs else '')
    sys.exit(bad > 0)
