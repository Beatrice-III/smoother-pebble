"""故意改错（其余领域）：行家写法的正确片段，逐段造真错，看规则抓不抓得住。
python tests/mutate_more.py [组名…] [-v]
原段：一条“必须/应当”都不许命中，主张全部属实。改错：抓到 = 冒出原段没有的“必须/应当”命中或主张不实，位置在改动处前后一小节内（或整曲级）。"""
import collections, copy, random, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from yue.rules.core import load_all, run, run_claims, snippet
from yue.rules.orchestration import T
from yue.grid import YueError
load_all()
from yue.jazzstd import STD
from yue.rules import melody as ML, form as FM
from yue.modes import grammar
from yue.chordscale import chord_scale


# ═════ 片段 ═════
def cn(mode, text):
    """按宫调记的简谱（1=宫）→ 以调式主音为 1 的级数"""
    k = {'宫': 0, '商': 1, '徵': 4, '羽': 5}[mode]

    def f(m):
        d, o = int(m[1]) - 1 - k, m[2].count("'") - m[2].count(',') + (k > 2)      # 徵、羽调的主音取宫音下方那一个
        while d < 0: d += 7; o -= 1
        return str(d + 1) + ("'" * o if o > 0 else ',' * -o)
    return re.sub(r"(?<![\d.@])([1-7])([',]*)", f, text)


SW = dict(S='C', r='Db', R='D', g='Eb', G='E', m='F', M='F#', P='G', d='Ab', D='A', n='Bb', N='B')
def sg(text):
    """唱名（'N 低八度，S' 高八度）→ C 为 Sa 的音名"""
    return re.sub(r"('?)([SrRgGmMPdDnN])('?)", lambda m: f"{SW[m[2]]}{5 - bool(m[1]) + bool(m[3])}", text)


def drone(bars, notes="(1 5)"): return (' | '.join([f"{notes} - - -"] * bars), dict(role='pad', at='C3'))
def v(grid, words=None, at='C4', **k): return (grid, dict(role='voice', at=at, **(dict(play=dict(lyrics=words)) if words else {}), **k))


TIN = {"tabla_na": "x..x | x..x | x..x | x..x", "tabla_tin": ".xx. | .xx. | .xx. | .xx.", "baya_ge": "xxxx | xxxx | x... | .xxx"}
MAQ = {"darbuka_dum": "X...X...", "darbuka_tek": ".x.x..x."}
CN = dict(idiom='chinese')
CHINESE = {
    '茉莉花（徵）': dict(CN, key='C 徵', meter='4/4', lead=cn('徵', "3 [3 5] [6 1'] [1' 6] | 5 [5 6] 5 - | 3 [3 5] [6 1'] [1' 6] | 5 [5 6] 5 - | 5 5 5 [3 5] | 6 6 5 - | 3 [2 3] 5 [3 2] | 1 [1 2] 1 - | [3 2] [1 3] 2@1.5 3@0.5 | 5 [6 1'] 5 - | 2 [3 5] [2 3] [1 6,] | 5, - [6, 1] 2 | [2 3] [1 2] [1 6,] 6, | 5, - - -")),
    '跑马溜溜（羽）': dict(CN, key='D 羽', meter='2/4', lead=cn('羽', "[3 5] [6 [6 5]] | [6 -] [3 2] | [3 5] [6 [6 5]] | 6 3 | [3 5] [6 [6 5]] | [6 -] [3 2] | [5 3] [2 [3 2]] | 1 [2 6,] | 6 [5 3] | [2 [3 2]] [1 6,] | 6 [5 3] | [2 [3 2]] [1 6,] | 5 [3 2] | [1 2] 3 | [2 1] [6, 1] | 6, -")),
    '小白菜（徵）': dict(CN, key='G 徵', meter='3+2/4', lead=cn('徵', "5 [5 3] 3 2 - | 5 [5 3] 2 1 - | 1 [3 2] 1 6, - | 2 [1 6,] 1 5, -")),
    '宫调配和弦': dict(CN, key='D 宫', tempo=72, chords="I | vi | Iadd6/3 | V | I | vi | Vsus4 | I", lead="3 [3 5] 6 5 | 6 - 5 3 | 2 [3 5] 3 - | 2 - - - | 3 [3 5] 6 1' | 6 - 5 3 | 2 [3 5] 2 1 | 1 - - -", bass="1 - 5 - | 6 - 3 - | 3 - 5 - | 5 - 2 - | 1 - 5 - | 6 - 3 - | 5 - 5, - | 1 - - -"),
    '羽调配和弦': dict(CN, key='A 羽', tempo=66, chords="i | bVII | iv | i | bIII | bVII | v7sus4 | i", lead="1 [3 4] 5 - | 7 [5 7] 4 - | 4 [5 4] 3 [1 3] | 1 - - - | 3 [4 5] 7 - | 5 [4 5] 4 [3 4] | 1 [3 4] 7, - | 1 - - -", bass="1 - 5 - | 7, - 4 - | 4 - 1 - | 1 - 5, - | 3 - 7, - | 7, - 4 - | 5 - 5, - | 1 - - -"),
    '江南支声': dict(CN, key='D 宫', meter='2/4', lead="1 2 | 3 5 | 6 5 | 3 2 | 5 6 | 1' 6 | 5 3 | 2 1", erhu="[1 6,] 2 | [3 2 3 5] 5 | [6 1' 5 6] 5 | [3 5] 2 | [5 3] 6 | [1' 6 1' 2'] 6 | [5 6 5 3] 3 | [2 3] 1", claims=[('zhisheng', '*', 'lead+erhu')]),
    '板眼唱腔': dict(CN, key='E 宫', meter='4/4', voice=v("3 [5 6] 5 3 | 2 - [3 2] 1 | 6, 1 [2 3] 1 | 2 - - . | 5 [6 1'] 6 5 | 3 - [5 3] 2 | [1 2] [3 5] 2 [3 2] | 1 - - .", at='E4'), d={"ban": "x....... | " * 7 + "x.......", "bangu": "..x.x.x. | " * 7 + "..x.x.x."}, claims=[('banshi', '*', '一板三眼')]),
}
RG = dict(idiom='raga')
RAGAS = {
    'yaman': dict(RG, key='C raga yaman', lead=sg("'N R G - | R G M P | M D N - | N D P - | M G - R | G M P M | G R 'N R | S - - -"), pad=drone(8), claims=[('pakad', '*')]),
    'bhupali': dict(RG, key='C raga bhupali', lead=sg("G R S 'D | S R G - | P G R G | P D S' - | D P G - | P G R - | G R 'D R | S - - -"), pad=drone(8)),
    'malkauns 十六拍': dict(RG, key='C raga malkauns', lead=sg("'n S g m | g m d - | m d n S' | n d m - | g m d m | g m g S | 'd 'n S g | S - - -"), pad=drone(8, "(1 4)"), d=TIN, claims=[('tala', '*', 'tintal')]),
    'bageshri': dict(RG, key='C raga bageshri', lead=sg("'D 'n S - | g m D - | m D n D | m P D g | R - S - | g m D n | D m g R | S - - -"), pad=drone(8)),
    'khamaj': dict(RG, key='C raga khamaj', lead=sg("S G m P | D N S' - | n D P - | m P D m | G - m P | G m G R | 'N R S G | S - - -"), pad=drone(8)),
    'desh 十六拍': dict(RG, key='C raga desh', lead=sg("R m P - | N S' n D | P - m G | R - m P | D m G R | G R 'N - | S R m G | R 'N S -"), pad=drone(8), d=TIN, claims=[('tala', '*', 'tintal')]),
    'bhairav': dict(RG, key='C raga bhairav', lead=sg("S r G m | P d P - | m P d N | S' N d P | d P G m | r - G m | G m r - | S - - -"), pad=drone(8)),
}
MQ = dict(idiom='maqam')
MAQAMS = {
    'rast': dict(MQ, key='C rast', chords='I5', lead="1 2 3 4 | 5 - 4 3 | 2 3 4 3 | 2 - 1 - | 5 6 5 4 | 5 4 3 - | 4 3 2 3 | 1 - - -", pad=("x - - - | " * 7 + "x - - -", dict(role='pad', at='C3')), claims=[('jins', 'A', 'rast', 'C')]),
    'bayati 马克苏姆': dict(MQ, key='D bayati', lead="1 2 3 4 | 3 2 1 - | 3 4 5 4 | 3 2 3 - | 4 5 6 5 | 4 - 3 2 | 3 2 1 2 | 1 - - -", pad=drone(8, "(1 4)"), d=MAQ, claims=[('iqa', '*', 'maqsum')]),
    'hijaz': dict(MQ, key='D hijaz', lead="1 2 3 4 | 3 2 1 - | 3 4 5 - | 4 3 2 3 | 4 5 6 5 | 4 3 4 - | 3 2 3 2 | 1 - - -", pad=drone(8), d=MAQ, claims=[('iqa', '*', 'maqsum')]),
    'nahawand 配和弦': dict(MQ, key='C nahawand', chords="i | iv | V | i | iv | i | V | i", lead="5 4 3 2 | 4 - 3 4 | 5 #7, 1 2 | 3 - 1 - | 4 6 5 4 | 3 5 4 3 | 2 #7, 1 2 | 1 - - -", bass="1 - 5 - | 4 - 1 - | 5 - 2 - | 1 - 5, - | 4 - 1 - | 1 - 5, - | 5 - 5, - | 1 - - -"),
    'kurd 马尔福夫': dict(MQ, key='D kurd', meter='2/4', lead="[1 2] [3 4] | 5 4 | [3 4] [3 2] | 1 - | [3 4] [5 6] | 5 [4 3] | [2 3] [2 1] | 1 -", pad=(" | ".join(["(1 5) -"] * 8), dict(role='pad', at='D3')), d={"darbuka_dum": "x.......", "darbuka_tek": "...x..x."}, claims=[('iqa', '*', 'malfuf')]),
    'saba': dict(MQ, key='D saba', lead="1 2 3 4 | 3 2 1 - | 3 4 3 2 | 3 - 2 1 | 2 3 4 3 | 2 3 2 1 | 3 2 1 2 | 1 - - -", pad=drone(8, "1"), claims=[('jins', 'A', 'saba', 'D')]),
    'sikah': dict(MQ, key='Eqb sikah', lead="1 2 3 - | 3 4 3 2 | 1 - 2 3 | 4 3 2 1 | 3 4 5 4 | 3 - 2 3 | 2 1 2 1 | 1 - - -", pad=drone(8, "1"), d=MAQ, claims=[('iqa', '*', 'maqsum')]),
}


def row(name, r, grid, **k): return dict(idiom='atonal', key='C chromatic', a=grid, claims=[('row', 'A', r)], **k)


TWELVE = {     # 音列是公认作品的，节奏与音区自拟
    '勋伯格 op.25': row('op25', 'E F G Db Gb Eb Ab D B C A Bb', "E5 - [F5 G5] Db5 | [Gb5 Eb5] Ab5 - D5 | B4 [C5 A4] - Bb4 | . . . ."),
    '韦伯恩 op.24': row('op24', 'B Bb D Eb G F# G# E F C C# A', "[B4 Bb5 D5] . [Eb5 G4] F#5 | . [G#4 E5 F4] - . | [C5 C#6] - A4 -"),
    '贝尔格 小提琴协奏曲': row('vc', 'G Bb D F# A C E G# B C# D# F', "[G3 Bb3] [D4 F#4] A4 - | [C5 E5] G#5 - [B5 C#6] | [D#6 F6] - - ."),
    '韦伯恩 op.21': row('op21', 'A F# G Ab E F B Bb D C# C Eb', "A4 - . F#5 | [G4 Ab5] - E4 . | F5 . [B4 Bb5] - | D4 [C#5 C4] - Eb5"),
    '全音程列 两声部': row('all', 'F E C A G D Ab Db Eb Gb Bb B', "F4 - E5 . | [C5 A4] - G5 - | D5 . [Ab4 Db5] - | Eb5 Gb4 [Bb4 B5] -", b=("Eb3 . . [D3 Bb2] | . G3 [F3 C3] . | Gb3 - B2 - | [Db3 E3] - Ab2 A3", {})),
    '和弦式陈述': row('ch', '0 1 6 7 t e 5 4 3 2 9 8', "(C4 C#5 F#5) - . (G3 Bb4 B4) | . (F4 E5) - . | (Eb4 D5 A5) - Ab4 -"),
}
TWELVE['全音程列 两声部']['claims'] = [('row', 'A', 'F E C A G D Ab Db Eb Gb Bb B', dict(lines='a'))]
CL = dict(idiom='classical')
def q4(a, b, c, d, **k): return dict(CL, vn1=T(a, 'violin', role='lead'), vn2=T(b, 'violin', role='counter'), va=T(c, 'viola', role='counter'), vc=T(d, 'cello', role='bass'), **k)


QUARTET = {
    '主调 句尾 PAC': q4("G5 - E5 C5 | D5 - B4 D5 | E5 D5 D5 - | C5 - - -", "E5 - G4 G4 | G4 - G4 - | G4 A4 G4 F4 | E4 - - -", "C4 - C4 E4 | B3 - D4 - | C4 C4 B3 - | C4 - - -", "C3 - C3 C3 | G2 - G3 - | E3 F3 G3 G2 | C3 - - -", key='C', tempo=84, chords="I | V | I/3@1 ii7/3@1 V7@2 | I", claims=[('plan', 'A', 'a4:PAC')]),
    '重复八分伴奏': q4("D5 - - F#5 | A5 - F#5 D5 | E5 - G5 E5 | F#5 - - .", "[F#4 F#4] [F#4 F#4] [F#4 F#4] [F#4 F#4] | [F#4 F#4] [F#4 F#4] [F#4 F#4] [F#4 F#4] | [G4 G4] [G4 G4] [G4 G4] [G4 G4] | [F#4 F#4] [F#4 F#4] F#4 .", "[A3 A3] [A3 A3] [A3 A3] [A3 A3] | [D4 D4] [D4 D4] [D4 D4] [D4 D4] | [C#4 C#4] [C#4 C#4] [C#4 C#4] [C#4 C#4] | [D4 D4] [D4 D4] D4 .", "D3 . . . | D3 . . . | A2 . . . | D3 . . .", key='D', tempo=120, chords="I | I | V7 | I"),
    '大提琴旋律': dict(CL, key='F', tempo=66, chords="I | V7/3 | I | IV/3 | V7 | I", vn1=T("C5 - - - | C5 - - - | C5 - - - | Bb4 - - - | Bb4 - - - | A4 - - -", 'violin', role='counter'), vn2=T("A4 - - - | G4 - - - | A4 - - - | F4 - - - | E4 - - - | F4 - - -", 'violin', role='counter'), vc=T("F4 - A3 C4 | Bb3 - G3 Bb3 | A3 - F4 C4 | D4 - Bb3 F3 | G3 - C4 G3 | F3 - - -", 'cello', role='lead'),
                  va=T("F3 - - - | E3 - - - | F3 - - - | D3 - - - | C3 - - - | F3 - - -", 'viola', role='bass')),
    '二重奏双音': dict(CL, key='G', tempo=72, chords="I | V7/5 | I/3 | V", vn1=T("B4 - D5 G5 | F#5 - E5 D5 | G5 - B4 C5 | A4 - - -", 'violin', role='lead'), va=T("(G3 D4) - - - | (A3 F#4) - - - | (B3 G4) - - - | (D4 F#4) - - -", 'viola', role='counter'), vc=T("G2 - - - | A2 - - - | B2 - - - | D3 - - -", 'cello', role='bass')),
    '小调慢板': q4("A4 - C5 E5 | E5 D5 - B4 | C5 - B4 A4 | G#4 - - -", "E4 - A4 A4 | G#4 G#4 - G#4 | A4 - G#4 E4 | E4 - - -", "C4 - E4 C4 | B3 B3 - E4 | E4 - D4 C4 | B3 - - -", "A2 - A2 A3 | E3 E3 - E3 | A2 - E3 A2 | E3 - - -", key='A minor', tempo=60, chords="i | V7 | i@2 V7 i | V", claims=[('plan', 'A', 'a4:HC'), ('shape', '*', 'one A end=HC')]),
    '拨奏低音': q4("C5 - D5 | Eb5 - C5 | F5 - C5 | D5 - . | Eb5 - F5 | G5 - Eb5 | D5 C5 B4 | C5 - .", "G4 - G4 | G4 - G4 | Ab4 - F4 | D4 - . | G4 - Ab4 | G4 - G4 | F4 Eb4 D4 | Eb4 - .", "Eb4 - B3 | C4 - Eb4 | C4 - C4 | B3 - . | C4 - C4 | C4 - C4 | Ab3 G3 G3 | G3 - .", "C3{pizz} . G2{pizz} | C3{pizz} . . | F2{pizz} . Ab2{pizz} | G2{pizz} . . | C3{pizz} . F2{pizz} | C3{pizz} . . | F2{pizz} . G2{pizz} | C3{pizz} - .", key='C minor', meter='3/4', tempo=96),
}
def org(g, role, **k): return T(g, 'church_organ', role=role, player='琴', stops='8', **k)
WRITTEN = {     # 写了就要做到：音栓、按得住、收得齐、渐强落得到实处
    '管风琴三部加音栓': dict(idiom='classical', key='C', tempo=72, form='A:2 B:2', chords="I | V", **{'s@A': org("G4 - E4 - | D4 - G4 -", 'lead', play=dict(dyn='mp')), 's@B': ("C5 - E5 - | D5 - - -", dict(play=dict(dyn='ff', stops='16 8 4 2'))),
                 'a@A': org("E4 - C4 - | B3 - D4 -", 'counter', play=dict(dyn='mp')), 'a@B': ("E4 - G4 - | B4 - - -", dict(play=dict(dyn='ff', stops='16 8 4 2'))), 'pedal@A': org("C3 - - - | G2 - - -", 'bass', play=dict(dyn='mp')), 'pedal@B': ("C3 - - - | G2 - - -", dict(play=dict(dyn='ff', stops='16 8')))}),
    '弦乐齐断': dict(CL, key='C', tempo=80, chords="I | V | I | V", vn1=T("G4 - C5 - | B4 - D5 - | E5 D5 [C5 .] . | B4 - - -", 'violin', role='lead'), vn2=T("E4 - G4 - | G4 - G4 - | G4 G4 [G4 .] . | G4 - - -", 'violin', role='counter'), va=T("C4 - E4 - | D4 - B3 - | C4 B3 [E4 .] . | D4 - - -", 'viola', role='counter'),
                 vc=T("C3 - C3 - | G3 - G2 - | C3 G3 [C3 .] . | G3 - - -", 'cello', role='bass'), claims=[('gap', 'A:3', 4)]),
    '钢琴渐强': dict(idiom='romantic', key='C', tempo=72, chords="I | V | I | I", rh=T("E5 D5 C5 G4 | D5 E5 F5 D5 | E5 - D5 - | C5 - - -", 'piano', role='lead', player='钢琴'), lh=T("C3 G3 E3 G3 | G2 D3 B2 D3 | C3 G3 E3 G3 | C3 - - -", 'piano', role='bass', player='钢琴', play=dict(dyn="p | p<f | f | mf")))}
def pf(g, role, **k): return T(g, 'piano', role=role, player='钢琴', **k)
PIANO = {    # 一架钢琴拆成几轨：外声部可能在旋律轨、和弦轨、分解音型里
    '四轨夜曲': dict(idiom='romantic', key='F# minor', tempo=63, meter='3/4', chords="i | V43 | i/3 | iiø65 | i64@2 V7 | i", sop=pf(". A4 G#4 | G#4 B4 D5 | C#5 - - | B4 D5 B4 | A4 - G#4 | F#4 - -", 'lead', pedal='chord'), ten=pf("C#4 - - | D4 - - | C#4 - - | D4 - - | C#4 - B3 | A3 - -", 'counter', pedal='chord'),
                 mid=pf(". [. A3] [C#4 A3] | . [. B3] [E#4 B3] | . [. F#3] [C#4 F#3] | . [. G#3] [B3 G#3] | . [. A3] [B3 E#3] | . [. F#3] -", 'chords', pedal='chord'), bas=pf("F#2 - - | G#2 - - | A2 - - | B2 - - | C#3 - C#2 | F#2 - -", 'bass', pedal='chord')),
    '两手和弦': dict(idiom='romantic', key='C', tempo=80, chords="I | ii | V | vi", rh=pf("(G4 C5 E5) - (G4 C5 G5) - | (A4 D5 F5) - - (A4 D5) | (D4 G4 B4) - (G4 B4 D5) - | (E4 A4 C5) - - .", 'lead'), lh=pf("(C2 C3) - (E3 G3) - | (D2 D3) - (F3 A3) - | (G1 G2) - (D3 G3) - | (A1 A2) - - .", 'chords')),
    '分解低音': dict(idiom='classical', key='G', tempo=112, chords="I | IV | V | vi", rh=pf("B4 - D5 - | E5 - C5 - | A4 - D5 F#4 | G4 - B4 .", 'lead'), lh=pf("[G2 D3 B2 D3] [G2 D3 B2 D3] | [C3 G3 E3 G3] [C3 G3 E3 G3] | [D3 A3 F#3 A3] [D3 A3 F#3 A3] | [E3 B3 G3 B3] [E3 .]", 'arp')),
    '三部赋格段': dict(idiom='counterpoint', key='C minor', tempo=72, chords="i V43 | i/3 iv | V V42 | i/3", s=pf("Eb5 - D5 [C5 B4] | C5 - C5 [D5 C5] | B4 - B4 [C5 D5] | C5 - - -", 'lead'), a=pf("G4 - G4 - | G4 - Ab4 - | G4 - G4 - | G4 - - -", 'counter'), b=pf("C3 - D3 - | Eb3 - F3 - | G3 - F3 - | Eb3 - - -", 'bass'))}
SONGS = {f'英 {i + 1}': s for i, s in enumerate(ML.songs(ML.SONGS_EN[:5]))} | {f'中 {i + 1}': s for i, s in enumerate(ML.songs(ML.SONGS_ZH))}
POP = {k: s for k, s in STD.items() if s['idiom'] in ('pop', 'hiphop')}
JAZZ = {k: s for k, s in STD.items() if s['idiom'] in ('jazz', 'blues')}
FORMS = {f'曲式 {i + 1}': s for i, s in enumerate([*FM.TUNES[:5], FM.GP, FM.GS])}
SETS = dict(爵士=JAZZ, 流行=POP, 中国=CHINESE, 印度=RAGAS, 阿拉伯=MAQAMS, 十二音=TWELVE, 四重奏=QUARTET, **{'四重奏·声部': QUARTET}, 歌曲=SONGS, 曲式=FORMS, 写与奏=WRITTEN, 钢琴=PIANO)


# ═════ 核对 ═════
def bad(w):
    out = {(r.id, None if h.beat is None else round(h.beat, 2)): h.msg for r, hs in run(w, levels=('必须', '应当')) for h in hs}
    return out | {('主张 ' + c.split()[0], None if h.beat is None else round(h.beat, 2)): h.msg for c, _, hs in run_claims(w) for h in hs}


# ═════ 改错的手法 ═════
# work 类：f(w) → [(拍, 改法)]，改法就地改这份 Work；spec 类（名字前有 *）：f(spec) → [(拍或 None, 新 spec)]，编译时当场报错也算抓到
def to(n, m, d=0):
    def f(): n.midi += m; n.dia = None if n.dia is None else n.dia + d
    return f


def drop(n): return lambda: n.line.notes.remove(n)
def both(*fs): return lambda: [f() for f in fs]
def acc(w): return [l for l in w.lines if not l.drums and l.role in ('chords', 'pad', 'arp')]
def tune(w): return [l for l in w.lines if not l.drums and not l.poly and l.role in ('lead', 'voice')]
def basses(w): return [l for l in w.lines if l.role == 'bass' and not l.drums]
def sec(w, n): return n.dur * 60 / w.tempo
def rc(w, n): c = w.chord_at(n.beat); return None if c is None or c.root_pc is None else round(n.midi - c.root_pc) % 12
def span(w, t): return next((x for x in w.chords if x[0] - 1e-6 <= t < x[1] - 1e-6), None)


def held_wrong(w):
    """旋律停住的长音错到和弦外、可用延伸外，前后都不级进"""
    for l in tune(w):
        for n in l.notes:
            x = span(w, n.beat)
            if n.dur < 1 or sec(w, n) < .6 or x is None or x[2] is None or n.end > x[1] + 1e-6 or not n.next or not n.prev: continue
            nx = next((c for a, b, c in w.chords if a > x[1] - 1e-6 and c is not None and c.symbol != x[2].symbol), None); cs = chord_scale(x[2], n.key, nx)
            if cs is None: continue
            for d in (1, -1):
                m = n.midi + d; r = round(m - n.key.tonic_pc) % 12
                if n.key.contains(m) or r in (3, 6, 10) or cs.ok(m) or min(abs(m - n.next.midi), abs(m - n.prev.midi)) <= 2: continue
                yield n.beat, to(n, d)


def third_flip(w):
    """和声轨把大三度弹成小三度，或相反"""
    for l in acc(w):
        for n in l.notes:
            c = w.chord_at(n.beat); t = c and c.degree(3)
            if t is None or round(t) not in (3, 4) or rc(w, n) != round(t) or {3, 4} <= {round(s) % 12 for _, s in c.tones}: continue
            if round(t) == 4 and w.idiom in ('jazz', 'blues') and c.degree(7) == 10: continue        # 属和弦上的 #9 可以是有意的
            yield n.beat, to(n, 1 if round(t) == 3 else -1)


def seventh_flip(w):
    """和声轨把大七、小七弹反"""
    for l in acc(w):
        for n in l.notes:
            c = w.chord_at(n.beat); s = c and c.degree(7)
            if s is not None and round(s) in (10, 11) and rc(w, n) == round(s) and round(c.degree(5) or 7) == 7: yield n.beat, to(n, 1 if round(s) == 10 else -1)


def bass_slip(w):
    """换和弦的第一拍，低音按错半音"""
    for l in basses(w):
        for a, b, c in w.chords:
            n = l.at(a)
            if n and abs(n.beat - a) < 1e-6 and b - a >= 2 and n.dur >= .5 and c and rc(w, n) == round(c.bass() - c.root_pc) % 12:
                for d in (1, -1):
                    if round(n.midi + d - c.root_pc) % 12 in {round(s) % 12 for _, s in c.tones}: continue
                    if n.prev and n.next and (n.next.midi - n.midi - d) * d in (1, 2) and (n.prev.midi - n.midi - d) * d in (-1, -2) or d > 0 and c.degree(7) == 10 and round(c.degree(3) or 0) == 4: continue      # 级进穿过；属和弦上的 b9 可以是有意的
                    yield a, to(n, d)


def bass_gap(w):
    """行走低音中间漏掉一拍"""
    for l in basses(w):
        q = {round(n.beat, 3) for n in l.notes}
        for i in range(1, len(w.bars) - 1):
            if all(round(w.bars[j] + b, 3) in q for j in (i - 1, i, i + 1) for b in w.meters[j].beats) and w.meters[i].num == 4:
                n = l.at(w.bars[i] + w.meters[i].beats[2]); yield n.beat, drop(n)


def mud(w):
    """和声轨整体移到低音区"""
    for k in {l.of for l in acc(w)}:
        ls = [l for l in acc(w) if l.of == k]; ns = [n for l in ls for n in l.notes]
        if basses(w) and len({round(n.beat, 3) for n in ns}) < len(ns): yield None, both(*[to(n, -24 if min(m.midi for m in ns) > 55 else -12, -14 if min(m.midi for m in ns) > 55 else -7) for n in ns])


def over(w):
    """和声轨整体抬高两个八度，盖过旋律"""
    m = w.melody
    for k in {l.of for l in acc(w) if l.role == 'chords'}:
        ns = [n for l in acc(w) if l.of == k for n in l.notes]
        if m and m.role in ('lead', 'voice') and sum(n.midi for n in m.notes) / len(m.notes) + 5 < min(n.midi for n in ns) + 24 and len({round(n.beat, 3) for n in ns}) < len(ns): yield None, both(*[to(n, 24, 14) for n in ns])


def wrong_symbol(w):
    """一个和弦记号整个写高了半音，奏的没有变"""
    from yue.theory import parse_chord
    for i, (a, b, c) in enumerate(w.chords):
        if b - a < 3 or not c.symbol or c.root_pc is None or not any(n.beat < b and n.end > a for l in acc(w) for n in l.notes): continue
        m = re.match(r"([A-G][#b]*)(.*?)(/.*)?$", c.symbol); names = ['C', 'Db', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'Ab', 'A', 'Bb', 'B']
        try: x = parse_chord(names[(round(c.root_pc) + 1) % 12] + m[2], w.key_at(a))
        except Exception: continue
        def f(i=i, a=a, b=b, x=x): w.chords[i] = (a, b, x)
        yield a, f


def gong(n):
    from yue.modes import gong_of
    return gong_of(n.key)[0]
def cn_slip(w):
    """一拍以上的音错到宫系统外，前后都不是半音邻音"""
    for l in tune(w):
        for n in l.notes:
            for d in (1, -1):
                m = n.midi + d
                if n.dur >= 1 and gong(n) is not None and round(m - gong(n)) % 12 in (1, 3, 8) and all(o is None or abs(o.midi - m) > 1.1 for o in (n.prev, n.next)): yield n.beat, to(n, d)


def last_wrong(w):
    """全曲末音没有落在调式主音（raga、日本：能停的音）上"""
    l = w.melody; n = l.notes[-1]; k = n.key; g = grammar(k); ok = {round(x * 2) for x in (g.rests if g and g.trad == 'raga' else g.finals if g else (0,))}
    for s, x in enumerate(k.scale.steps):
        if round(x * 2) not in ok and x < 9: yield n.beat, to(n, x, s)


def cn_tritone(w):
    """相邻两个音错成清角、变宫，直接相跳"""
    for l in tune(w):
        for a, b in l.steps(.01):
            if gong(a) is None or a.dur < .5: continue
            g = gong(a) + 12 * round((a.midi - gong(a) - 5) / 12)
            if abs(g + 5 - a.midi) <= 2 and abs(g + 11 - b.midi) <= 4: yield b.beat, both(to(a, g + 5 - a.midi), to(b, g + 11 - b.midi))


def pian(w):
    """两处强拍上的正音换成偏音，跳进跳出"""
    for l in tune(w):
        c = []
        for n in l.notes:
            if gong(n) is None or n.dur < 1 or w.strength(n.beat) > 1: continue
            for d in (1, -1, 2, -2):
                if round(n.midi + d - gong(n)) % 12 in (5, 11) and any(o is None or abs(o.midi - n.midi - d) > 3.1 for o in (n.prev, n.next)): c.append((n, d)); break
        for x, y in zip(c, c[1:]):
            if x[0].dur + y[0].dur > .05 * sum(n.dur for n in l.notes): yield x[0].beat, both(to(x[0], x[1]), to(y[0], y[1]))


def bar_up(w):
    """一整小节抄高了半音"""
    for l in tune(w):
        for i in range(1, len(w.bars) - 1):
            ns = [n for n in l.notes if w.bar_of(n.beat) == i]
            if len(ns) >= 3: yield w.bars[i], both(*[to(n, 1) for n in ns])


def ban_late(w):
    """板打到了眼上"""
    for l in w.lines:
        if l.name.endswith('.ban'):
            def f(l=l):
                for n in l.notes: n.beat += 1; n.end += 1
            yield None, f


def raga_slip(w):
    """raga 里没有的音"""
    for l in tune(w):
        for n in l.notes:
            g = grammar(n.key)
            for d in (1, -1):
                if n.dur >= .5 and min(abs((n.midi + d - n.key.tonic_pc) % 12 - t) for t in (*g.tones, 12)) > .6: yield n.beat, to(n, d)


def varjit(w):
    """级进上行时穿过了上行该省去的音"""
    for l in tune(w):
        for a, n in l.steps(.01):
            c = n.next; g = grammar(n.key)
            if not c or not a.midi < c.midi <= a.midi + 7: continue
            for m in range(int(a.midi) + 1, int(c.midi)):
                if (m - round(n.key.tonic_pc)) % 12 in g.varjit and not any([round(x - n.key.tonic_pc) % 12 for x in (a.midi, m, c.midi)] == [y % 12 for y in p[i:i + 3]] for p in g.phrases for i in range(len(p))): yield n.beat, to(n, m - n.midi)


def maq_slip(w):
    """木卡姆里没有的音，孤零零一个"""
    for l in tune(w):
        for n in l.notes:
            g = grammar(n.key)
            for d in (1, -1):
                r = (n.midi + d - n.key.tonic_pc) % 12
                if n.dur >= 1 and min(abs(r - t) for t in (*g.tones, 12)) > .6 and all(o is None or abs(o.midi - n.midi - d) > 1.1 for o in (n.prev, n.next)): yield n.beat, to(n, d)


def neutral_acc(w):
    """伴奏把中立音奏成平均律的音"""
    k = w.keys[0]; x = next((s for s in k.scale.steps if abs(s - round(s)) > .3), None)
    if x is None: return
    for l in acc(w):
        for n in l.notes: yield n.beat, to(n, ((x + .5 + k.tonic_pc) - n.midi) % 12)


def dum_late(w):
    """一圈里的 dum 打晚了半拍"""
    for l in w.lines:
        if l.name.endswith('_dum'):
            for n in l.notes[1:-1]:
                def f(n=n): n.beat += .5; n.end += .5
                yield n.beat, f


def on_piano(s):
    if any(x % 1 for x in snippet(s).keys[0].scale.steps): g, k = s['lead'] if isinstance(s['lead'], tuple) else (s['lead'], {}); yield None, dict(s, lead=(g, dict(k, family='keys')))


def claimed(w): c = next((p for k, _, a, p in w.song.claims if k == 'row'), {}); x = c.get('lines'); return [l for l in w.lines if not x or (l.of or l.name) in x.split()]
def row_note(w):
    """音列里错一个音"""
    for l in claimed(w):
        for n in l.notes:
            if n.beat < w.end: yield n.beat, to(n, 1)


def row_swap(w):
    """两个音次序颠倒"""
    for l in claimed(w):
        for a, b in zip(l.notes, l.notes[1:]):
            if b.beat > a.beat + 1e-6:
                def f(a=a, b=b): a.midi, b.midi, a.dia, b.dia = b.midi, a.midi, b.dia, a.dia
                yield a.beat, f


def row_miss(w):
    for l in claimed(w):
        for n in l.notes[1:-1]: yield n.beat, drop(n)


def row_twice(w):
    """一个音过早重复：把第 k 个音换成第 k-3 个音（隔一个音的来回摆动是允许的）"""
    for l in claimed(w):
        for a, b, c in zip(l.notes, l.notes[1:], l.notes[3:]):
            if a.beat < b.beat < c.beat: yield c.beat, to(c, a.midi - c.midi)


def row_text(s):
    """声明的音列抄错两位"""
    k, wh, r, *x = s['claims'][0]; t = r.split()
    for i in (2, 6): u = list(t); u[i], u[i + 3] = u[i + 3], u[i]; yield None, dict(s, claims=[(k, wh, ' '.join(u), *x)])


def too_low(w):
    """低于乐器最低音"""
    for l in w.lines:
        for n in l.notes:
            if n.midi - 12 < l.inst.lo - 1: yield n.beat, to(n, -12, -7)


def parallel(size):
    def f(w):
        for i, a in enumerate(w.lines):
            for b in w.lines[i + 1:]:
                if a.poly or b.poly: continue
                for (a0, b0), (a1, b1) in w.moves(a, b):
                    d = (a1.midi - b1.midi) - (a0.midi - b0.midi)
                    if (a0.midi - b0.midi) % 12 == size and a1.beat == b1.beat and a1.midi != a0.midi and d and abs(a1.midi - a0.midi) <= 5 and w.on_beat(a1.beat) and min(a1.beat - a0.end, b1.beat - b0.end) < 1e-3: yield b1.beat, to(b1, d, (a1.dia - b1.dia) - (a0.dia - b0.dia))
    return f


def _hands(w):
    """低音换到下一个和弦、隔一个级进的地方 [(低音前, 低音后, 上方在两刻最高的音)]；不看轨怎么分"""
    ls = [l for l in w.lines if l.notes]; now = lambda t: [n for l in ls for n in l.sounding(t) if n.off > t + 1e-3]
    for (a, _, c), (b, _, d) in zip(w.chords, w.chords[1:]):
        x = [n for l in ls for n in l.notes if a - 1e-6 <= n.beat < b - 1e-6]; y = [n for n in now(b) if n.beat > b - 1e-3]
        if not x or not y or c.pcs() == d.pcs(): continue
        b1 = min(y, key=lambda n: n.midi); b0 = min((n for n in x), key=lambda n: (n.midi, -n.beat)); a1 = max(now(b), key=lambda n: n.midi); a0 = max(now(b - .01), key=lambda n: n.midi)
        if 0 < abs(b1.midi - b0.midi) <= 2 and a1.beat > b - 1e-3 and a0.beat < b - .49 and a1.line is a0.line and a1 is not b1: yield b, b0, b1, a0, a1, now(b)


def outer8(cut=False, veil=False):
    """高声部改成和低音一起级进的八度。cut：两部正好都在这里换句，没有休止；veil：高声部在中间垫一个十六分音符"""
    def f(w):
        from yue.rules.core import N
        for t, b0, b1, a0, a1, _ in _hands(w):
            if veil and w.idiom != 'counterpoint': continue
            up = round((a0.midi - b0.midi) / 12); L = a0.line
            def g(b0=b0, b1=b1, a0=a0, a1=a1, up=up, L=L, t=t):
                for n, m in ((a0, b0), (a1, b1)): n.midi, n.dia = m.midi + 12 * up, m.dia + 7 * up
                for x in [n for n in L.notes if n is not a0 and n is not a1 and n.midi > a0.midi - 1 and t - 1 < n.beat < t + .5]: L.notes.remove(x)
                if cut:
                    for l in w.lines:
                        for n in l.notes: n.phrase = (1 + (n.beat >= t - 1e-3), 0)
                if veil: e = a0.end; a0.end = e - .25; m = N(e - .25, e, a0.midi + 3, a0.dia + 2, a0.vel); m.w, m.line, m.phrase = w, L, a0.phrase; L.notes.append(m)
            yield t, g
    return f


def parallel_rest(w):
    """平行五度，中间再隔一个半拍的休止：休止遮不住"""
    for t, f in parallel(7)(w):
        was = [(l, n.prev) for l in w.lines if (n := l.at(t)) and n.beat == t and n.prev and n.prev.end >= t - 1e-3 and n.prev.dur >= 1]
        if len(was) >= 2 and w.chord_at(t) is not w.chord_at(t - .01):
            def g(f=f, was=was):
                f()
                for _, n in was: n.end -= .5
            yield t, g


def hollow(w):
    """两拍以上的和弦里，唱三音的声部全改唱根音，只剩空五度"""
    for i, (a, b, c) in enumerate(w.chords):
        if not i or b - a < 2 or c.degree(3) is None or w.chords[i - 1][2].root_pc == c.root_pc: continue
        ns = [n for l in w.lines for n in l.notes if n.beat < b - 1e-6 and n.end > a + 1e-6]; d = round(c.degree(3)); th = [n for n in ns if round(n.midi - c.root_pc) % 12 == d]
        if th and all(n.beat >= a - 1e-6 and n.end <= b + 1e-6 for n in th) and {0, round(c.degree(5) or 7)} <= {round(n.midi - c.root_pc) % 12 for n in ns}: yield a, both(*[to(n, -d, -2) for n in th])


def semis(w):
    """强拍上的和弦音错半音，不再是和弦音，也不半音级进"""
    for l in w.lines:
        for n in l.notes:
            c = w.chord_at(n.beat)
            for d in (1, -1):
                if n.dur >= 1 and w.strength(n.beat) <= 1 and c and not any(round(n.midi + d - p) % 12 == 0 for p in c.pcs()) and all(o is None or abs(o.midi - n.midi - d) > 2.1 for o in (n.prev, n.next)): yield n.beat, to(n, d)


def seventh_leap(w):
    """旋律性声部突然跳大七度"""
    for l in w.lines:
        if l.poly or l.role == 'bass': continue
        for a, b in l.steps(.01):
            if b.dur >= 1 and a.midi != b.midi: yield b.beat, to(b, a.midi + 11 - b.midi, a.dia + 6 - b.dia)


def cello_third(w):
    """大提琴把根音奏成三音，和弦记号没有改（同一个和弦延续到第二小节，低音走到三音是正常的换位，不算）"""
    for l in basses(w):
        for n in l.notes:
            x = span(w, n.beat)
            if x and abs(x[0] - n.beat) < 1e-6 and n.dur >= .5 and not ((p := w.chord_at(x[0] - .01)) and p.pcs() == x[2].pcs()) and rc(w, n) == 0 and x[2].degree(3) and round(x[2].bass() - x[2].root_pc) % 12 == 0: yield n.beat, to(n, round(x[2].degree(3)), 2)


def mark(n, *k):
    def f(): n.marks = tuple((x, ()) if isinstance(x, str) else x for x in k)
    return f


def add(n, *iv):
    from yue.rules.core import N
    def f():
        for i in iv:
            m = N(n.beat, n.end, n.midi + i, None, n.vel); m.line, m.w = n.line, n.w; n.line.notes.append(m)
    return f


def too_high(w):
    for l in w.lines:
        n = max(l.notes, key=lambda n: n.midi); yield n.beat, to(n, 12 * (1 + int(l.inst.hi + 3 - n.midi) // 12), None if n.dia is None else 7 * (1 + int(l.inst.hi + 3 - n.midi) // 12))


def bad_stop(w):
    """双音的两个音隔了近两个八度，手张不到"""
    for l in w.lines:
        for n in l.notes:
            if not l.poly and '#' not in l.name and n.dur >= 1 and n.midi + 22 <= l.inst.hi and n.midi > l.inst.strings[1] and not n.marks: yield n.beat, add(n, 22)


def five_notes(w):
    for l in w.lines:
        n = l.notes[0]; yield n.beat, add(n, 7, 12, 16, 19)


def wrong_art(w):
    """管乐、弹拨的奏法写给了弓弦"""
    for l in w.lines:
        for k in ('flutter', 'lunzhi'): n = l.notes[-1]; yield n.beat, mark(n, k)


def one_bow(w):
    """整条线一条连线到底"""
    for l in w.lines:
        d = (l.notes[-1].end - l.notes[0].beat) * 60 / w.tempo
        if d > 12 and '#' not in l.name and not any(n.marks for n in l.notes):
            def f(l=l):
                for a, b in zip(l.notes, l.notes[1:]): a.slur = True; a.end = b.beat; a.midi += 0
                for a, b in zip(l.notes, l.notes[1:]): b.midi += a.midi == b.midi
            yield None, f


def pizz_flip(w):
    """弓奏中间突然一个拨奏，前后没有空当"""
    for l in w.lines:
        for a, b in zip(l.notes, l.notes[1:]):
            if b.next and b.beat - a.end < .02 and b.next.beat - b.end < .02 and not a.marks and not b.marks: yield b.beat, both(*[mark(m, 'pizz') for x in w.lines if x.of == l.of and (m := x.at(b.beat))])


def words(s): k = next(k for k in s if k in ('v', 'voice')); return k, *s[k]
def with_words(s, t): k, g, o = words(s); return dict(s, **{k: (g, dict(o, play=dict(lyrics=t)))})
def word_drop(s): t = words(s)[2]['play']['lyrics'].split(); yield None, with_words(s, ' '.join(t[:-1]))
def word_glue(s):
    """两个字挤在一个音上"""
    t = words(s)[2]['play']['lyrics'].split()
    if t[0].isascii(): yield None, with_words(s, ' '.join([t[0] + t[1]] + t[2:]))


def shifted_words(s):
    """英文：整行词错后一个音，重音全歪"""
    k, g, o = words(s); t = o['play']['lyrics'].split()
    if re.search('[a-z]', ' '.join(t)): yield None, with_words(s, ' '.join(['oh'] + t[:-1]))


def big_jump(w):
    """一个音写高（低）了一个八度"""
    for l in tune(w):
        for a, b in l.steps(.24):
            if b.dur >= .5 and a.dur < 2 and b.midi >= a.midi + 1 and not (a.phrase and b.phrase and a.phrase[0] != b.phrase[0]): yield b.beat, to(b, 12, 7)


def breath_in_word(w):
    """一个词中间断气"""
    for l, ss in ML.worded(w):
        for a, b in zip(ss, ss[1:]):
            if a.joined and a.dur >= 1 and b.beat - a.end < 1e-3:
                def f(n=a.notes[-1]): n.end -= .5
                yield a.end, f


def reversed_tone(w):
    """上声字反着唱：旋律与字调走反五度"""
    from yue import lyrics as L
    for l, ss in ML.worded(w):
        for a, b in zip(ss, ss[1:]):
            d = L.strong_dir(a, b) if a.lang == 'zh' == b.lang and a.joined else 0
            if d and len(a.notes) == len(b.notes) == 1: yield b.beat, to(b.notes[0], a.notes[0].midi - 7 * d - b.notes[0].midi, None if b.notes[0].dia is None else a.notes[0].dia - 4 * d - b.notes[0].dia)


def fast(s):
    k = s.get('tempo', 100)
    if len(words(s)[2]['play']['lyrics'].split()) > 12: yield None, dict(s, tempo=min(k * 4.2, 420))


def tie_same(w):
    """同音之间误加连线"""
    for l in tune(w):
        for a, b in l.steps(.001):
            if a.midi == b.midi:
                def f(a=a): a.slur = True
                yield a.beat, f


def plan_of(s): return next(((i, c) for i, c in enumerate(s['claims']) if c[0] == 'plan'), None)
def claim_as(s, i, c): return dict(s, claims=[c if j == i else x for j, x in enumerate(s['claims'])])
def plan_len(s):
    x = plan_of(s)
    if x: i, c = x; yield None, claim_as(s, i, (*c[:2], re.sub(r"(\d+)(?=[^\d]*$)", lambda m: str(int(m[1]) + 1), c[2])))


def plan_cad(s):
    x = plan_of(s)
    if x and ('PAC' in x[1][2] or 'HC' in x[1][2]): i, c = x; yield None, claim_as(s, i, (*c[:2], re.sub('PAC|HC', lambda m: {'PAC': 'HC', 'HC': 'PAC'}[m[0]], c[2])))


def end_vi(s): r = s['chords'].rsplit(' ', 1); yield None, dict(s, chords=r[0] + (' vi' if r[1][0] == 'I' else ' bVI'))
def end_five(w):
    b = w.bar_of(w.melody.notes[-1].beat); ns = [n for n in w.melody.notes if w.bar_of(n.beat) == b and n.midi == w.melody.notes[-1].midi]; yield ns[0].beat, both(*[to(n, 7, 4) for n in ns])


def new_start(w):
    """声明为同一材料的后一句，开头换成了别的东西"""
    for x, y in FM.pairs(w):
        ns = [n for n in w.melody.notes if y.a <= w.bar_of(n.beat) < y.a + 2]; hi = max(n.midi for n in ns) + min(n.midi for n in ns)
        if len(ns) >= 5:
            def f(ns=ns, hi=hi):
                b = sorted({n.beat for n in ns}); t = w.bars[y.a]; e = max(n.end for n in ns)
                for i, n in enumerate(ns): n.midi = hi - n.midi + (3 if i % 2 else -2); n.beat = t + (e - t) * (i + (.33 if i % 2 else 0)) / len(ns); n.end = t + (e - t) * (i + 1) / len(ns)
            yield w.bars[y.a], f


def shape_type(s):
    for i, c in enumerate(s['claims']):
        if c[0] == 'shape': yield None, claim_as(s, i, (*c[:2], ' '.join(['ternary5' if c[2].startswith('rounded') else 'binary'] + c[2].split()[1:])))


def shape_end(s):
    for i, c in enumerate(s['claims']):
        if c[0] == 'shape' and 'end=PAC' in c[2]: yield None, claim_as(s, i, (*c[:2], c[2].replace('end=PAC', 'end=HC')))


def dot_long(w):
    """长过一拍的音标上断奏点"""
    for l in w.lines:
        for n in l.notes if not l.drums else ():
            if n.dur > 1: yield n.beat, mark(n, 'stacc')


def stops_same(s):
    for k, x in s.items():
        if k.endswith('@B') and isinstance(x, tuple): yield 8.0, dict(s, **{k: (x[0], dict(play={a: b for a, b in x[1]['play'].items() if a != 'stops'}))})


def tenth(w):
    """三个音散到上下各差十度：怎么分手都有一只手要张开十度"""
    ls = [l for l in w.lines if l.family == 'organ' and 'pedal' not in l.name]
    if len(ls) < 2: return
    lo, hi = sorted(ls, key=lambda l: sum(n.midi for n in l.notes) / len(l.notes))[0], w.lines
    for n in lo.notes:
        up = [m for l in ls if l is not lo and (m := l.at(n.beat))]
        if up and n.dur >= 1:
            def f(n=n, u=up[0]):
                from yue.rules.core import N
                n.midi = u.midi - 31; n.dia = u.dia - 18; m = N(n.beat, n.end, u.midi - 16, u.dia - 9, n.vel); m.w = w; m.line = lo; lo.notes.append(m)
            yield n.beat, f


def cut_ragged(s):
    for k, x in s.items():
        if isinstance(x, tuple) and re.search(r"\[\w+ \.\] \.", x[0]): yield 8.0, dict(s, **{k: (re.sub(r"\[(\w+) \.\] \.", r"\1 .", x[0]), x[1])})


def empty_ramp(s):
    if 'lh' in s: yield 4.0, dict(s, lh=(s['lh'][0].replace("G2 D3 B2 D3", "G2 - - -"), s['lh'][1]), rh=(s['rh'][0].replace("D5 E5 F5 D5", "D5 - - -"), s['rh'][1]))


sp = lambda f: ('spec', f)
KINDS = {
    '爵士': {'旋律停在错音': held_wrong, '三音弹反': third_flip, '七音弹反': seventh_flip, '低音踩偏半音': bass_slip, '行走低音漏拍': bass_gap, '和弦轨沉到低音区': mud, '和弦记号写错': wrong_symbol},
    '流行': {'旋律停在错音': held_wrong, '三音弹反': third_flip, '低音踩偏半音': bass_slip, '和弦轨沉到低音区': mud, '和弦轨盖过旋律': over, '和弦记号写错': wrong_symbol},
    '中国': {'错到宫系统外': cn_slip, '末音没收住': last_wrong, '清角变宫相跳': cn_tritone, '偏音当正音': pian, '一小节抄高半音': bar_up, '板打在眼上': ban_late},
    '印度': {'raga 外的音': raga_slip, '末音没收住': last_wrong, '上行穿过省去的音': varjit, '换了和弦': sp(lambda s: [(None, dict(s, chords='I5 | IV'))]), '中途挪主音': sp(lambda s: [(None, dict(s, keys={'A:5-8': s['key'].replace('C ', 'D ', 1)}))]),
           '抽掉持续音': sp(lambda s: [(None, {k: x for k, x in s.items() if k != 'pad'})]), '空拍段打了 Ge': sp(lambda s: [(None, dict(s, d=dict(s['d'], baya_ge="xxxx")))] if 'd' in s else [])},
    '阿拉伯': {'孤零零的外来音': maq_slip, '末音没收住': last_wrong, '伴奏奏平均律三音': neutral_acc, 'dum 打晚半拍': dum_late, '中立音交给钢琴': sp(on_piano)},
    '十二音': {'错一个音': row_note, '次序颠倒': row_swap, '漏一个音': row_miss, '过早重复': row_twice, '音列抄错': sp(row_text)},
    '四重奏': {'低于最低音': too_low, '高过上限': too_high, '双音张不到': bad_stop, '一把琴五个音': five_notes, '奏法张冠李戴': wrong_art, '一弓拉不完': one_bow, '拨弓换不过来': pizz_flip},
    '四重奏·声部': {'平行五度': parallel(7), '平行八度': parallel(0), '平行五度隔休止': parallel_rest, '掏空三音': hollow, '错半音': semis, '大七度跳进': seventh_leap, '低音与记号不符': cello_third},      # 归对位与和声的规则，主要由 tests/mutate.py 考；这里另看一种织体
    '歌曲': {'少一个字': sp(word_drop), '两字挤一音': sp(word_glue), '重音全歪': sp(shifted_words), '写错八度': big_jump, '词中断气': breath_in_word, '字调走反': reversed_tone, '快到唱不清': sp(fast), '同音误加连线': tie_same},
    '写与奏': {'断奏点标在长音': dot_long, '力度变了音栓没变': sp(stops_same), '手里要按十度': tenth, '齐断长短不一': sp(cut_ragged), '空渐强': sp(empty_ramp)},
    '钢琴': {'外声部平行八度': outer8(), '外声部平行八度跨句界': outer8(cut=True), '外声部八度垫一个十六分': outer8(veil=True)},
    '曲式': {'句长写错': sp(plan_len), '终止写反': sp(plan_cad), '末和弦换成 vi': sp(end_vi), '末音落 5': end_five, '后句换了材料': new_start, '曲式名写错': sp(shape_type), '结尾写错': sp(shape_end)},
}
AT_MOST = 6          # 每段每种最多试几处


def trial(s, f, base, rng):
    """→ [(说明, 抓到的规则名 或 None)]"""
    out = []; isspec = isinstance(f, tuple)
    if isspec: todo = [(b, None, x) for b, x in f[1](s)]
    else: k = len(list(f(snippet(s)))); todo = [(None, i, None) for i in (range(k) if k <= AT_MOST else sorted(rng.sample(range(k), AT_MOST)))]
    for b, i, x in todo:
        try:
            if isspec: w = snippet(x)
            else:
                w = snippet(s); b, g = list(f(w))[i]; g()
                for l in w.lines: l.__post_init__()
            new = {k: m for k, m in bad(w).items() if k not in base or base[k] != m}
        except YueError as e: out.append((b, '当场报错')); continue
        if b is not None: d = w.where(b).strip() + '　' + '；'.join(f"{l.name} " + ' '.join(repr(n).split('@')[0] for n in l.notes if abs(n.beat - b) <= 4) for l in w.lines if not l.drums and any(abs(n.beat - b) < 1e-3 for n in l.notes))[:150] + f"　和弦 {getattr(w.chord_at(b), 'symbol', '')}"
        else: d = ''
        bar = w.meter_at(b).bar if b is not None else 0
        got = [k[0] for k in new if b is None or k[1] is None or abs(k[1] - b) <= bar + 1e-6]
        out.append((d, got[0] if got else None))
    return out


def main(only=(), verbose=False):
    rng = random.Random(1); allt = allc = false = 0
    for g, S in SETS.items():
        if only and g not in only: continue
        tab = collections.defaultdict(lambda: [0, 0]); by = collections.defaultdict(collections.Counter); per = collections.Counter()
        for k, s in S.items():
            base = bad(snippet(s)); false += len(base)
            for x, m in base.items(): print('✗ 误报', g, k, *x, m[:120])
            for kind, f in KINDS[g].items():
                r = trial(s, f, base, rng); per[k] += bool(r)
                for d, c in r:
                    tab[kind][0] += 1; tab[kind][1] += c is not None; by[kind][c] += 1
                    if c is None and verbose: print('  漏', g, k, kind, d)
        t, c = map(sum, zip(*tab.values()))
        if '·' not in g: allt += t; allc += c
        print(f"{g}：{len(S)} 段，抓到 {c}/{t} = {c / t:.0%}；" + '，'.join(f"{k} {b}/{a}" for k, (a, b) in tab.items()))
        few = [k for k, n in per.items() if n < 5]
        if few and verbose: print('  不足五种错法的段：', '、'.join(f"{k}（{per[k]}）" for k in few))
        if verbose:
            for k, x in by.items(): print('   ', k, dict(x.most_common(5)))
    print(f"合计 {allc}/{allt} = {allc / max(allt, 1):.1%}（不含“·声部”），原段误报 {false}"); return allc >= .95 * allt and not false


if __name__ == '__main__' and '--clean' not in sys.argv:
    sys.stdout.reconfigure(encoding='utf-8'); a = sys.argv[1:]; sys.exit(not main([x for x in a if x[0] != '-'], '-v' in a))
if __name__ == '__main__' and '--clean' in sys.argv:
    sys.stdout.reconfigure(encoding='utf-8'); only = [a for a in sys.argv[1:] if a[0] != '-']
    for g, S in SETS.items():
        if only and g not in only: continue
        for k, s in S.items():
            try: b = bad(snippet(s))
            except Exception as e: print('✗', g, k, type(e).__name__, str(e)[:200]); continue
            for x, m in b.items(): print('✗', g, k, *x, m[:170])
        print(g, len(S), '段')
