"""把曲子打印出来给写谱的 AI 核对：谁在场（presence）、逐拍网格与纵向音程（view）、每段的起音重合与弯音终点。"""
from dataclasses import replace
import numpy as np
from .theory import quarter_name

N = ['C', 'C#', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'Ab', 'A', 'Bb', 'B']


def nm(m, dia=None):
    if q := quarter_name(m): return q
    r = int(round(m)); c = round((m - r) * 100); t = f"{c:+d}" if abs(c) > 3 else ''
    if dia is None: return f"{N[r % 12]}{r // 12 - 1}{t}"
    o, l = divmod(dia, 7); a = r - 12 * (o + 1) - (0, 2, 4, 5, 7, 9, 11)[l]        # 按谱面拼写
    return 'CDEFGAB'[l] + ('#' * a if a > 0 else 'b' * -a) + str(o) + t


HEAD = '每格是平均每小节几个音，· 是不在场；数字后的 = 表示这一段整段照抄同名的前一段，≈ 表示照抄之外另写了几小节'
IV = '同度 小二 大二 小三 大三 纯四 增四 纯五 小六 大六 小七 大七'.split()
NUM = {1: '根', 3: '三', 5: '五', 7: '七', 9: '九', 11: '十一', 13: '十三', 2: '二', 4: '四', 6: '六'}


def taken(song, name, sec):
    """这一轨在这一段的内容是不是继承来的"""
    t = song.tracks[name]; own = [t._owner(sec, i) for i in range(sec.bars)]
    k = sum(o is not None and o['body'] is not None and o['label'] not in (sec.label, '*') for o in own)
    return '' if not k else '=' if k == sec.bars else '≈'


def presence(song, rows):
    """段落 × 声部在场表：每格 = 每小节音数"""
    out = ['段落        ' + ''.join(f"{s.label[:7]:>8}" for s in song.secs)]
    for name, sn, _ in rows:
        cells = []
        for s in song.secs:
            a, b = song.barb[s.start], song.barb[s.start + s.bars]
            k = sum(1 for n in sn if a <= n.beat + 1e-6 < b) / s.bars
            cells.append(f"{k:7.1f}{taken(song, name, s) or ' '}" if k else f"{'·':>7} ")
        out.append(f"{name:<12}" + ''.join(cells))
    return '\n'.join(out)


def heard(song, n):
    """这个音起音时比写下的高几个半音（泛音、预推、没有八尺的音栓）"""
    from .rules.core import _stays
    return _stays(n, song.tm(n.beat + n.beats) - song.tm(n.beat))[0][1] if n.marks or n.p.get('stops') else 0


def mute(t):
    """这一轨没有音高（合成的风、浪、镲：各层全是噪声）"""
    from .engrave import _timbre
    return not isinstance(t.source, dict) and t.instr is None and not getattr(t.source, 'trigger', False) and _timbre(t.source, t.role)[4]


def vertical(song, rows, b0, b1):
    """逐个起音时刻的纵剖面，按实际响的音高：每个音是当时和弦的几度（外 = 不是和弦音），以及它比最低音高出的音程（八度以内）"""
    ns = [n if not (u := heard(song, n)) else replace(n, midi=n.midi + u, dia=None) for k, sn, dr in rows if not dr and not mute(song.tracks[k]) for n in sn if n.beat < b1 - 1e-6 and n.beat + n.beats > b0 + 1e-6]; out = []
    M = song.met[song._bar(b0 + 1e-6)]
    for t in sorted({round(n.beat, 3) for n in ns if n.beat > b0 - 1e-3}):
        on = {round(n.midi, 2): n for n in sorted(ns, key=lambda n: -n.beat) if n.beat <= t + 1e-3 and n.beat + n.beats > t + 1e-3}
        if len(on) < 2: continue
        ch, _ = song.chord_at(t + 1e-6) or (None, 0); low = min(on); cells = []
        for m in sorted(on):
            d = None if ch is None or ch.root_pc is None else next((NUM.get(k, str(k)) for k, x in ch.tones if k and abs((ch.root_pc + x - m + 6) % 12 - 6) < .4), '外')
            i = round(m - low); cells.append(nm(m, on[m].dia) + (f"={d}" if d else '') + ('' if m == low else f"·{'八度' if i % 12 == 0 and i else IV[i % 12]}"))
        out.append(f"  {(t - b0) / M.unit + 1:>5.4g} 拍  " + '  '.join(cells))
    return out


def view(song, only=None):
    song.build()
    rows = [(k, t.snotes(), isinstance(t.source, dict)) for k, t in song.tracks.items()]
    out = [presence(song, rows)]
    spans = [(a, b) for w in (only or '').split() for a, b, r, _ in song._bars_where(w) if r >= 2 or w == '*']
    for a, b in spans:
        for i in range(a, b):
            b0, L, M = song.barb[i], song.barlen(i), song.met[i]
            step = 0.25 if L <= 4.01 else 0.5; n = int(round(L / step))
            ch = ' '.join(f"{c[3]}@{(c[0]-b0)*1/M.unit+1:g}" for c in song.ch if c[0] < b0 + L - 1e-6 and c[1] > b0 + 1e-6)
            out.append(f"\n—{song.where(b0).rsplit('第', 1)[0]} ({M.text}) 和弦 {ch}")
            for name, sn, dr in rows:
                cells = [''] * n; used = False
                for x in sn:
                    if x.beat + x.beats <= b0 + 1e-6 or x.beat >= b0 + L - 1e-6: continue
                    used = True; k = int((x.beat - b0) / step + 1e-6)
                    if x.beat >= b0 - 1e-6:
                        t = ({True: 'X'}.get(x.vel > .8, 'x' if x.vel > .4 else 'o') + ':' + x.p['drum'][:2]) if dr else nm(x.midi, x.dia) + (f"响{nm(x.midi + u)}" if (u := heard(song, x)) else '')
                        off = (x.beat - b0) / step - k
                        cells[k] = (cells[k] + '+' if cells[k] else '') + t + ("'" if off > .02 else '')
                    for j in range(max(k + 1, 0), min(n, int(np.ceil((x.beat + x.beats - b0) / step - 1e-6)))):
                        if not cells[j]: cells[j] = '-'
                if used: out.append(f"{name:<8}" + ' '.join(c or '.' for c in cells))
            if v := vertical(song, rows, b0, b0 + L): out += ['纵向（音=和弦几度·对最低音的音程）', *v]
    return '\n'.join(out)
