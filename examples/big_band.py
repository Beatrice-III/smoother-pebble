"""大乐队摇摆：F 大调十二小节布鲁斯，♩=196，八十来秒

一句话：萨克斯喊一声，铜管学着顶一句嘴，越吵越高；最后钢琴踮着脚把那句学一遍，全队一下收住。
曲式：落地嗵鼓 4｜短句 12｜铜管回嘴 12（末两小节全停，次中音独自冲出来）｜次中音与小号对吹 12｜鼓独奏 4｜升半音齐吼 12｜短句回来 8｜尾 5。
主旋律：两小节短句说四遍，第四遍尾音错高半音；第九小节同一个八度跳搬到高处，冲到全句最高音再滚下来。
  节奏是三个“短—长”：头两个落在反拍，第三个砸在第二拍上。铜管的回嘴就是那最后一下，高八度学回去。
谁干什么：萨克斯五支齐奏八度，只在滚下来那两小节分四部；小号四支、长号三支专管空处；吉他四下切奏，低音四下走。
  鼓从落地嗵换踩镲、换叮叮镲，过门替管乐报信；鼓独奏头两小节敲的就是短句。
  对吹到一半，小号把萨克斯那句抢去吹。齐吼时干脆对调：铜管喊，萨克斯顶嘴，第一小号半音半音爬，小号的最高音只在第 54 小节到一次。
  最后一遍空处全堵上，单簧管在头顶上哨。
"""
from yue import *

s = Song("大乐队摇摆", idiom="jazz", key="F major", tempo=196, form="intro:4 A:12 A':12 S:12 K:4 B:12 A'':8 coda:5",
         feel="swing_auto", level="f", seed=5, brief="big_band.brief.json")
s.key("B", "Gb major"); s.key("A''", "Gb major"); s.key("coda", "Gb major")

RIFF = "[5 5'] - . [b3' 1'] | [- 6] 1' . ."
s.claim("hook", "*", RIFF, 14, 9, .29)
s.claim("blues", "A' S B", "jazz")
s.claim("plan", "A", "a2 a2 a2 a'2 b4"); s.claim("plan", "A''", "a2 a2 a2 a'2")

# ── 力度 ──
s.level("intro", "ff"); s.level("A", "f"); s.level("A'", "f"); s.level("S:1-8", "mf"); s.level("S:9-12", "mf<ff")
s.level("K", "f<ff"); s.level("B", "ff"); s.level("A''", "ff"); s.level("coda", "ff | ff | ff | mp | f")

# ── 和声：低音 F Bb F F7 | Bb B C D 半音爬上去 | G C F D G C ──
s.chords("intro", "Iadd6")
s.chords("A S B", "Iadd6 | IV7 | Iadd6 | I7 | IV7 | #ivo7 | Iadd6/5 | VI7 | ii7 | V7 | Iadd6 VI7 | ii7 V7")
s.chords("S:12", "ii7@2 V7 [V7 bVI7]")               # 半音推上去的属和弦悬着，隔一段鼓独奏才落进降 G
s.chords("A':11-12", "Iadd6 | I7")
s.chords("K", "N.C.")
s.chords("A''", "Iadd6 | IV7 | Iadd6 | I7 | IV7 | #ivo7 | Iadd6/5 | VI7")
s.chords("coda", "ii7 | V7 | Iadd6 | Iadd6 | IV7@3 Iadd6")

def step(x):
    """各段换一个音量，到段头就换，不滑"""
    q = [w.split("=") for w in x.split()]
    return E.gain(db=at(" ".join([f"{q[0][0]}={q[0][1]}"] + [f"{k}={o[1]} {k}={v}" for o, (k, v) in zip(q, q[1:])])))


room = {"hall": -13}
s.bus("hall", E.reverb(type="hall", decay=1.5, predelay=18, damp=.5, mix=1))

# ── 主旋律 ──
riff = P("[5 5'!] - . [b3'{scoop .8 60} 1'~] | [- 6] 1'!{stacc} . .", name="riff")
rise = P("[5 5'!] - . [b3'{scoop .8 60} 1'~] | [- 6] #1'!{stacc} . .", name="riff")
tumble = P("[2' 2''!] - . [1'' 6'~] | [- 5'] [4' 2'~] [- 7~] [- 1'!]", name="tumble")
head = riff + riff + riff + rise + tumble

# ── 萨克斯组：两支中音齐奏，次中音两支，上低音 ──
alto = s.track("alto", sf("alto_sax"), "lead", at="F3", players=2, pan=-.12, send=room, late=8, gain=2, fx=[E.eq(f3=2300, g3=3), E.sat(type="tube", drive=5, mix=.5), step("intro=0 B=-4 A''=0")])
t1 = s.track("tenor1", sf("tenor_sax"), "counter", at="F2", player="次中音一", pan=-.3, send=room, late=8)
t2 = s.track("tenor2", sf("tenor_sax"), "counter", at="F2", pan=.02, send=room, late=8)
bari = s.track("bari", sf("baritone_sax"), "counter", at="F2", pan=-.42, send=room, late=8, gain=-1)
alto.play("A", head + "- . . . | . . . .", dyn="f")
for t in (t1, t2): t.play("A", head + "- . . . | . . . .", dyn="f")
bari.play("A:9-12", tumble + "- . . . | . . . .", dyn="f")

sax4 = {t1: "[2' 6''!] - . [6'' 4''~] | [- 2''] [2'' 7'~] [- 4'~] [- 6'!]",      # 滚下来时分四部
        t2: "[2' 4''!] - . [4'' 2''~] | [- 7'] [7' 5'~] [- 2'~] [- 3'!]",
        bari: "[2' 1''!] - . [2'' 1''~] | [- 4'] [5' 4'~] [- 5~] [- 5!]"}
low = riff + riff + riff + rise
alto.play("A'", head + "- . . . | . . . .", dyn="f")
for t in (t1, t2, bari): t.play("A'", low + sax4[t] + "- . . . | . . . .", dyn="f")

# ── 小号四、长号三 ──
tp1 = s.track("trumpet1", sf("trumpet"), "counter", at="F3", player="小号一", pan=.2, send=room, gain=1, fx=[step("intro=2 S=6 K=0 B=3 A''=2")])
tps = s.track("trumpets", sf("trumpet"), "chords", at="F3", players=3, pan=.34, send=room, gain=4, fx=[step("intro=0 B=1 A''=0")])
tbs = s.track("trombones", sf("trombone"), "chords", at="F2", players=3, pan=.12, send=room, gain=3)

# 开场：低处吼两声
tbs.play("intro", ". . . . | (1 5 1'){growl} - [- (b3 b7 b3')!{stacc}] . | . . . . | [. (b3 b7 b3')] (1 5 1')!{growl; fall 4 240} - .", dyn="f")
bari.play("intro", ". . . . | 1{growl} - [- b3!{stacc}] . | . . . . | [. b3] 1!{growl; fall 4 240} - .", dyn="f")
# 第一遍：长号含着嗓子学一句，越学越像
tbs.play("A", ". . . . | . . . . | . . . . | . . [. (3 6 2'){scoop}] (b7 3' 5')!{stacc} | . . . . | . . . . "
              "| . . . . | . . [. (5 #1' 3'){scoop}] (#1' 5' b7')!{fall 3 200} | . . . . | . . . . "
              "| . [. (#1' 5' b7')!] - . | . [. (4' 6' 1'')!] - (7 4' 6')!{stacc}", dyn="mf<f")
tp1.play("A:11-12", ". [. 6'!] - . | . [. 1''!] - 2''!{stacc}", dyn="ff")
tps.play("A:11-12", ". [. (#1' 3' 5')!] - . | . [. (4' 5' 6')!] - (5' 6' 7')!{stacc}", dyn="ff")
# 第二遍：小号、长号“叭、叭”
tp1.play("A':1-8", ". . . . | . . [. 6'!{stacc}] 1''!{marcato} | . . . . | . . [. 6'!{stacc}] 1''!{fall 5 260} "
                   "| . . . . | . . [6'! 1''!~] [b3''! 1''!{stacc}] | . . . . | . . [. 6'!] #1''!{shake}", dyn="f")
tps.play("A':1-8", ". . . . | . . [. (1' b3' 4')!{stacc}] (b3' 5' 6')!{marcato} | . . . . | . . [. (b7 3' 5')!{stacc}] (3' 5' b7')!{fall 5 260} "
                   "| . . . . | . . [(1' b3' #4')! (b3' #4' 6')!] [(#4' 6' 1'')! (b3' #4' 6')!{stacc}] | . . . . | . . [. (#1' 3' 5')!] (3' 5' b7')!{shake}", dyn="f")
tbs.play("A':1-8", ". . . . | . . [. (6 b3' 5')!{stacc}] (6 b3' 5')!{marcato} | . . . . | . . [. (b7 3' 5')!{stacc}] (b7 3' 5')!{fall 4 260} "
                   "| . . . . | . . (6 b3' #4')! [(6 b3' #4')! (6 b3' #4')!{stacc}] | . . . . | . . [. (5 #1' 3')!] (#1' 5' b7')!", dyn="f")
tp1.play("A':10-12", ". . [. 7'!{stacc}] [. 1''!] | - . . . | . . . .", dyn="f")
tps.play("A':10-12", ". . [. (4' 5' 6')!{stacc}] [. (3' 5' 6')!] | - . . . | . . . .", dyn="f")
tbs.play("A':10-12", ". . [. (7 4' 6')!{stacc}] [. (1' 3' 6')!] | - . . . | . . . .", dyn="f")

# ── 对吹 ──
ts = s.track("tenor_solo", sf("tenor_sax"), "counter", at="F3", player="次中音一", pan=-.2, send=room, late=14, gain=7)
ts.play("A':11-12", ". [. 5] [6 1'] [b3' 3'] | [5'!{growl} 3'] [1' 6] [b7 6] [b6 5]", dyn="ff")
ts.play("S:1-4", "[1'! 1'] [. 1'!] . [b3' 1'] | [. 6] [1' b3'!{growl}] - . | [. 1'] [b3' 3'] 5'! [3' 1'] | [b7 1' 3'] [5' 6'] b7'!{growl} [5' b5']", dyn="f")
tp1.play("S:5-8", "[5 5'!{shake}] - . [b3'{scoop .8 60} 1'~] | [- 6] 1'!{stacc} . [. 5'] | [6' 1''] b3''!{shake} - [. 1''] | [6' #1''!] [. 5'] [b7' 5'] [3' #1']", dyn="ff")
ts.play("S:9-12", "[. 2'] [4' 6'!] [. 5'] [4' 2'] | . . . . | [1' 3'] 5'! . . | [. 4'] 6'! . .", dyn="f<ff")
tp1.play("S:9-12", ". . . . | [. 4'] [6' 7'!] [. 6'] [4' 2'] | . . [3' 5'] #1''! | . . [5' 7'] [. 1''!{marcato}]", dyn="f<ff")
# 小号先把萨克斯那句抢过来吹，萨克斯只好顶铜管那句嘴；末了铜管推上去
for t in (alto, t2, bari): t.play("S:6", ". . [. 6!{stacc}] 1'!{marcato}", dyn="mf")
tps.play("S:1", "(3' 5' 6')!{stacc} . . .", dyn="f"); tbs.play("S:1", "(1' 3' 6')!{stacc} . . .", dyn="f")
tbs.play("S:9-12", "(1' 4' 6') - - . | (7 4' 6') - - . | (1' 3' 6')!{stacc} [. (#1' 5' b7')!] - . | . [. (7 4' 6')!] - [. (b6 1' #4')!{marcato}]", dyn="mp<f")
tps.play("S:11-12", "(3' 5' 6')!{stacc} [. (#1' 3' 5')!] - . | . [. (4' 5' 6')!] - [. (b3' #4' b7')!{marcato}]", dyn="f<ff")

# ── 齐吼：升半音 ──
tp1.play("B", "1''!{shake} - - [. 1''!~] | [- 6'] [- 1''!{stacc}] . . | 1''!{shake} - - [. 1''!~] | [- b3''] [- 1''!{stacc}] . . "
              "| b3''!{shake} - - [. 1''!~] | [- 6'] [- 1''!{stacc}] . . | 1''!{stacc} . [1''! 1''{stacc}] . | [. 1''!] - [. #1''!] - "
              "| 2''!{shake} - - [. 2''!~] | [- b3''~] [- 3''!{shake}] - [- 1''!] | - . . . | . . . .", dyn="ff")
tps.play("B", "(3' 5' 6')! - - [. (b3' 5' 6')!] | [- (1' b3' 4')] [- (b3' 5' 6')!{stacc}] . . | (3' 5' 6')! - - [. (3' 5' b7')!] | [- (3' 5' b7')] [- (3' 5' b7')!{stacc}] . . "
              "| (4' 6' 1'')! - - [. (b3' #4' 6')!] | [- (1' b3' #4')] [- (b3' #4' 6')!{stacc}] . . | (3' 5' 6')!{stacc} . [(3' 5' 6')! (3' 5' 6'){stacc}] . | [. (#1' 3' 5')!] - [. (3' 5' b7')!] - "
              "| (4' 6' 1'')! - - [. (4' 5' 7')!] | [- (4' 6' 7')] [- (4' 6' 7')!] - [- (3' 5' 6')!] | - . . . | . . . .", dyn="ff")
tbs.play("B", "(5 1' 3')! - - [. (6 b3' 5')!] | [- (6 b3' 4')] [- (6 b3' 5')!{stacc}] . . | (5 1' 3')! - - [. (b7 3' 5')!] | [- (b7 3' 5')] [- (b7 3' 5')!{stacc}] . . "
              "| (6 1' b3')! - - [. (6 b3' #4')!] | [- (6 b3' #4')] [- (6 b3' #4')!{stacc}] . . | (5 1' 3')!{stacc} . [(5 1' 3')! (5 1' 3'){stacc}] . | [. (5 #1' 3')!] - [. (#1' 5' b7')!] - "
              "| (1' 4' 6')! - - [. (7 4' 6')!] | [- (7 4' 6')] [- (7 4' 6')!] - [- (5 1' 3')!] | - . . . | . . . .", dyn="ff")
alto.play("B", f"1'! - - [. 1'!~] | [- 6] [- 1'{{stacc}}] [. 6!] 1'!{{stacc}} | 1'! - - [. 1'!~] | [- b3'] [- 1'{{stacc}}] [. 6!] 1'!{{stacc}} "
               f"| b3'! - - [. 1'!~] | [- 6] [- 1'{{stacc}}] [. 6!] 1'!{{stacc}} | 1'!{{stacc}} . [1'! 1'{{stacc}}] . | [. 1'!] - [. #1'!] - "
               "| 2'! - - [. 2'!~] | [- b3'~] [- 3'!] - [- 1'!] | - . [. 1''!] [6' 5'] | [b3' 1'] [6 1'] [b3' 1'] 6", dyn="ff")
low3 = "[. 1''!] [6' 5'] | [b3' 1'] [6 1'] [b3' 1'] 6"
t1.play("B", "6'! - - [. 6'!~] | [- 4'] [- 6'{stacc}] [. 6!] 1'!{stacc} | 6'! - - [. b7'!] | [- b7'] [- b7'{stacc}] [. 6!] 1'!{stacc} "
             "| 1''! - - [. 6'!~] | [- #4'] [- 6'{stacc}] [. 6!] 1'!{stacc} | 6'!{stacc} . [6'! 6'{stacc}] . | [. 5'!] - [. b7'!] - "
             "| 1''! - - [. 7'!] | [- 7'] [- 7'!] - [- 6'!] | - . " + low3, dyn="ff")
t2.play("B", "3'! - - [. 5'!~] | [- b3'] [- 5'{stacc}] [. 6!] 1'!{stacc} | 3'! - - [. 5'!] | [- 5'] [- 5'{stacc}] [. 6!] 1'!{stacc} "
             "| 6'! - - [. b3'!] | [- b3'] [- b3'{stacc}] [. 6!] 1'!{stacc} | 3'!{stacc} . [3'! 3'{stacc}] . | [. 3'!] - [. 5'!] - "
             "| 6'! - - [. 6'!] | [- 6'] [- 6'!] - [- 3'!] | - . " + low3, dyn="ff")
bari.play("B", "1! - - [. 4!] | [- 4] [- 4{stacc}] [. 6!] 1'!{stacc} | 1! - - [. b7!] | [- b7] [- 5{stacc}] [. 6!] 1'!{stacc} "
               "| 4! - - [. #4!] | [- #4] [- 6{stacc}] [. 6!] 1'!{stacc} | 5!{stacc} . [5! 5{stacc}] . | [. 6!] - [. 6!] - "
               "| 2! - - [. 5!] | [- 5] [- 5!] - [- 1!] | - . " + low3, dyn="ff")

# ── 短句回来：空处全堵上 ──
alto.play("A''", low, dyn="ff")
for t in (t1, t2, bari): t.play("A''", low, dyn="ff")
tp1.play("A''", ". . 1''!{stacc} . | . . [. 6'!{stacc}] 1''!{marcato} | . . 1''!{stacc} . | . . [. 6'!{stacc}] 1''!{fall 5 260} "
                "| . . b3''!{stacc} . | . . [. 6'!{stacc}] 1''!{marcato} | . . 1''!{stacc} . | . . [. 6'!] #1''!{shake}", dyn="ff")
tps.play("A''", ". . (3' 5' 6')!{stacc} . | . . [. (1' b3' 4')!{stacc}] (b3' 5' 6')!{marcato} | . . (3' 5' 6')!{stacc} . | . . [. (b7 3' 5')!{stacc}] (3' 5' b7')!{fall 5 260} "
                "| . . (4' 6' 1'')!{stacc} . | . . [. (1' b3' #4')!{stacc}] (b3' #4' 6')!{marcato} | . . (3' 5' 6')!{stacc} . | . . [. (#1' 3' 5')!] (3' 5' b7')!{shake}", dyn="ff")
tbs.play("A''", ". . (5 1' 3')!{stacc} . | . . [. (6 b3' 5')!{stacc}] (6 b3' 5')!{marcato} | . . (5 1' 3')!{stacc} . | . . [. (b7 3' 5')!{stacc}] (b7 3' 5')!{fall 4 260} "
                "| . . (6 b3' 5')!{stacc} . | . . [. (6 b3' #4')!{stacc}] (6 b3' #4')!{marcato} | . . (5 1' 3')!{stacc} . | . . [. (5 #1' 3')!] (#1' 5' b7')!", dyn="ff")

# 单簧管在最上头哨着，专挑短句换气的地方
cl = s.track("clarinet", sf("clarinet"), "counter", at="F4", pan=-.25, send=room, gain=0)
cl.play("A'':5-8", ". [. 1'] [b3' 4'] 6'~ | - - [1'' 6'] . | . [. 3'] [5' 6'] 5'~ | - - [6' 5'] .", dyn="f")
s.allow("tessitura", "A'' coda", "摇摆年代的单簧管就是在全队齐奏的头顶上哨高音，只吹六小节、七秒，低了会埋进小号里")
cl.play("coda:1-3", "6'{trill 2} - - - | 5' - . . | . . . .", dyn="f<ff | ff | ff")

# ── 尾 ──
alto.play("coda", tumble | "- . . . | . . . . | . . [. 6!{stacc}] 1'!{marcato}", dyn="ff")
last = {t1: "[. 4'!{stacc}] 6'!{marcato}", t2: "[. b3'!{stacc}] 3'!{marcato}", bari: "[. 4!{stacc}] 1!{marcato}"}
for t in (t1, t2, bari): t.play("coda", sax4[t] + " | - . . . | . . . . | . . " + last[t], dyn="ff")
tp1.play("coda", ". . . . | . . [. 7'!{stacc}] [. 1''!] | - . . . | . . . . | . . [. 6'!{stacc}] 1''!{marcato}", dyn="ff")
tps.play("coda", ". . . . | . . [. (4' 5' 6')!{stacc}] [. (3' 5' 6')!] | - . . . | . . . . | . . [. (1' b3' 4')!{stacc}] (3' 5' 6')!{marcato}", dyn="ff")
tbs.play("coda", ". . . . | . . [. (7 4' 6')!{stacc}] [. (5 1' 3')!] | - . . . | . . . . | . . [. (6 b3' 5')!{stacc}] (5 1' 3')!{marcato}", dyn="ff")

# ── 节奏组 ──
bass = s.track("bass", sf("upright_bass"), "bass", at="F1", send={"hall": -24}, gain=1)
walk = P("1 5 1' 3 | 4 6 1' 7 | 1' 6 5 3 | 1 2 b3 3 | 4 1' 6 4 | #4 6 1' #4 | 5 3 5 b6 | 6 #1' 3' b3' | 2' 1' 6 b6 | 5 4 2 b2 | 1 3 6 b3 | 2 4 5 b2")
walk2 = P("1' 5 6 3 | 4 6 1' b2' | 1' 5 3 5 | 1 3 5 b5 | 4 6 1' 4' | #4' 1' b3' #4' | 5' 3' 1' b7 | 6 #1' 3' b3' | 2' 3' 4' #4' | 5' 4' 2' 7 | 1' 3 6 b3 | 2 4 5 b2")
bass.play("intro:3-4", "1 5 1 5 | 1 5 6 b2", dyn="mf<f")
bass.play("A", walk); bass.play("A'", walk2); bass.play("A':11-12", "1 . . . | . . . .")
bass.play("S", walk); bass.play("S:11-12", "1 3 6 b3 | 2 4 5 [5 b6]")
bass.play("B", walk2); bass.play("B:11-12", "1 3 6 b3 | 2 4 5 b2")
bass.play("A''", walk.cut(1, 8))
bass.play("coda", "2' 1' 6 b6 | 5 4 [. 7,] [. 1!] | - . . . | . . . . | . . [. 4!{stacc}] 1!{marcato}")

gtr = s.track("guitar", sf("jazz_guitar"), "chords", at="F2", pan=.45, send=room, gain=-3)
def four(*g): return " | ".join(f"{a}{{stacc}} {a}!{{stacc}} {b}{{stacc}} {b}!{{stacc}}" for a, b in (x if isinstance(x, tuple) else (x, x) for x in g))
I6, IV, I7, dim, I5, VI, ii, V = "(6 1' 3')", "(6 1' b3')", "(5 b7 3')", "(6 b3' #4')", "(5 1' 3')", "(5 #1' 3')", "(6 1' 4')", "(5 7 4')"
gtr.play("A' S B", four(I6, IV, I6, I7, IV, dim, I5, VI, ii, V, (I6, VI), (ii, V)), dyn="mf")
gtr.play("S:12", f"{ii}{{stacc}} {ii}!{{stacc}} {V}{{stacc}} [{V}!{{stacc}} .]", dyn="mf")
gtr.play("A':11-12", "(6 1' 3'){stacc} . . . | . . . .", dyn="mf")
gtr.play("A''", four(I6, IV, I6, I7, IV, dim, I5, VI), dyn="mf"); gtr.play("coda:1-2", four(ii, V), dyn="mf")

pno = s.track("piano", sf("piano"), "chords", at="F3", player="钢琴", hi="D5", voicing="rootless", pan=-.4, send=room, gain=1)
pno.play("A:2", ". . [. (b3'' 6'' 6''')] (b3'' 1''' 1''''){stacc}", dyn="ff"); pno.play("A:6", ". . [. (b3'' 6'' 6''')] (b3'' 1''' 1''''){stacc}", dyn="ff")
pno.play("A' A''", None)
pno.play("S:1-4", "x{stacc} [. x{stacc}] . . | . [. x{stacc}] . x{stacc} | . . [. x{stacc}] . | x{stacc} . . [. x{stacc}]", dyn="f")
pno.play("S:5-8", ". . . [. x{stacc}] | . . x{stacc} . | . . . [. x{stacc}] | . . x{stacc} .", dyn="mf")
pno.play("coda:5", ". . [. x!{stacc}] x!{stacc}", dyn="f")
plink = s.track("piano_top", sf("piano"), "counter", at="F3", player="钢琴", pan=-.2, send=room, gain=6)
plink.play("coda:4-5", "[5' 5''] - . [b3'' 1''~] | [- 6'] 1''{stacc} . .", dyn="mf | f")

# ── 鼓 ──
d = s.track("drums", kit("room"), "drums", player="鼓手", send={"hall": -18}, gain=8, fx=[step("intro=1 A=0 S=1.5 K=.5 B=-1")])
toms = s.track("toms", kit("room"), "drums", player="鼓手", send={"hall": -14}, gain=6,
               fx=[E.eq(f2=220, g2=2, f4=3600, g4=5), E.comp(threshold=-20, ratio=3, attack=14, release=90, makeup=3), E.sat(type="tape", drive=6), step("intro=4 A=0 K=4 B=2")])
def hit(pos, pat, **k):
    """一个鼓手，两条轨：嗵鼓另走一条，好单独加厚"""
    for t, on in ((toms, True), (d, False)):
        x = {n: g for n, g in pat.items() if (n in ("floor", "tom1", "tom2")) == on}
        if x: t.play(pos, x, **k)
tomA = {"floor": "[x X] [x x] [x x] [x X] | [x x] X [x x] [x x]", "kick": "X o o o", "pedalhat": ". x . x"}
hit("intro A", tomA)
hit("intro:2", {"floor": "[x x] X [x x] .", "tom1": ". . . [. X]", "tom2": ". . . X", "kick": "X o o o", "pedalhat": ". x . x"})
hit("intro:4", {"floor": "[X x] [X x] X .", "tom1": ". . . [X x]", "snare": ". . . [. X]", "kick": "X o o X", "pedalhat": ". x . x"})
hit("A:1", {"floor": "[x X] [x x] [x x] [x X]", "kick": "X o o o", "pedalhat": ". x . x", "crash": "X . . ."})
hit("A:12", {"snare": "[x X] [x X] [X x] [X X]", "floor": "[X .] [X .] [. x] .", "kick": "X [. X] . X", "pedalhat": ". x . x"})
toms.play("A' A''", None)
hh = {"openhat": "x . x .", "hat": ". [X x] . [X x]", "kick": "o o o o", "snare": ". x . x"}
bap = {"openhat": "x . x .", "hat": ". [X x] . .", "kick": "o o [o X] X", "snare": ". x [. X] X"}
hit("A':1", dict(hh, crash="X . . ."))
for i in (3, 5, 7): hit(f"A':{i}", hh)
for i in (2, 4): hit(f"A':{i}", bap)
hit("A':6", {"openhat": "x . . .", "hat": ". [X x] . .", "kick": "o o X [X X]", "snare": ". x [X x] [X X]"})
hit("A':8", {"openhat": "x . . .", "hat": ". [X x] . .", "kick": "o o [o X] X", "snare": ". [x x] [x X] X"})
hit("A':9", hh)
hit("A':10", {"openhat": "x . . .", "hat": ". [X x] . .", "kick": "o o [o X] [o X]", "snare": ". x [. X] .", "crash": ". . . [. X]"})
hit("A':11-12", {"pedalhat": ". x . x"})
rd = {"ride": "x [X x] x [X x]", "pedalhat": ". x . x", "kick": "o o o o", "snare": ". . . [. o] | . [. o] . ."}
hit("S", rd)
hit("S:1", dict(rd, crash="X . . .", ride=". [X x] x [X x]", kick="X o o o", snare="X . . [. o]"))
hit("S:4", dict(rd, snare=". [. x] . [x X]"))
hit("S:5", dict(rd, crash="X . . .", snare=". . . [. o]"))
hit("S:6-7", {"ride": "x [X x] x [X x]", "pedalhat": ". x . x", "kick": "o [o X] o o | o o [o X] o", "snare": "[. o] . [. x] . | . [. X] . [x o]"})
hit("S:8", dict(rd, snare="[. x] . [x X] [. X]"))
hit("S:11-12", {"ride": "x [X x] x [X x] | x [X x] X .", "pedalhat": ". x . x", "kick": "X [o X] o o | o [o X] o [. X]", "snare": "X [. X] . [x x] | . [x X] [. x] [x X]"})
# 鼓独奏：头两小节敲的就是短句，后面三连音滚起来
hit("K", {"floor": "[X .] [x x] [x x] [x x] | [x x] [. x] [x x] [. x] | . . . [X x X] | . . . .",
          "tom1": ". . . [X .] | . . . . | . [X x X] . . | . . . .",
          "tom2": ". . . [. X] | [. X] . . . | . . [X x X] . | . . . .",
          "snare": "[. X] . . . | . X [. X] X | [X x X] . . . | [x x x] [x x x] [x X x] [X X X]",
          "crash": "[. X] . . . | . X . X | . . . . | . . . .",
          "kick": "[X X] o o [X X] | [o X] X [o X] X | X o X o | X X X [X . X]",
          "pedalhat": ". x . x"})
sh = {"ride": "X [X x] x .", "crash": ". . . [. X]", "kick": "X o o [o X]", "snare": ". x . [x X]", "pedalhat": ". x . x"}
shb = {"ride": ". . . [X x]", "crash": ". [. X] . .", "kick": "[o x] [o X] [o X] X", "snare": "[. x] [x X] [x X] X", "tom1": ". . . .", "pedalhat": ". x . x"}
for i in (1, 3, 5, 9): hit(f"B:{i}", dict(sh, crash="X . . [. X]", ride=". [X x] x ."))
for i in (2, 4, 6): hit(f"B:{i}", shb)
hit("B:7", {"crash": "X . . .", "ride": ". [X x] . [X x]", "kick": "X o [X X] o", "snare": "X x [X X] [. x]", "pedalhat": ". x . x"})
hit("B:8", {"crash": "[. X] . [. X] .", "kick": "[x X] x [x X] x", "snare": "[x X] x [x X] [x x]", "pedalhat": ". x . x"})
hit("B:10", {"crash": ". [. X] . [. X]", "kick": "[o x] [o X] o [o X]", "snare": "[. x] [x X] . [x X]", "ride": ". . X .", "pedalhat": ". x . x"})
hit("B:11-12", {"ride": ". [X x] x [X x] | x [X x] . .", "kick": "o o o o | X o X X", "snare": ". x . x | . [. x] [X x] [X X]", "tom1": ". . . . | . . . .", "pedalhat": ". x . x"})
big = {"openhat": "X . X .", "hat": ". [X x] . [X x]", "kick": "X o X o", "snare": ". X . X"}
bigb = {"openhat": "X . X .", "hat": ". [X x] . .", "kick": "X o [o X] X", "snare": ". X [. X] X"}
hit("A'':1", dict(big, crash="X . . ."))
for i in (3, 5, 7): hit(f"A'':{i}", big)
for i in (2, 4, 6, 8): hit(f"A'':{i}", bigb)
hit("coda:1-2", {"openhat": "X . X . | X . . .", "hat": ". [X x] . [X x] | . [X x] . .", "kick": "X o X o | X o [o X] [o X]", "snare": ". X . X | . X [. X] .", "crash": ". . . . | . . . [. X]"})
hit("coda:5", {"crash": ". . . X", "kick": ". . [. X] X", "snare": ". . [. X] X"}, dyn="ff")

# ── 母线：开头是一张老唱片，窄、沙、只有中间一条；铜管一开口才全打开。结尾钢琴那一小节又缩回唱片里 ──
def disc(old, new, tail=""): return at(f"start={old} A'={old} A'={new} coda:4={new} coda:4={old} coda:5={old} coda:5={new} {tail}")
s.master(fx=[E.width(width=disc(0, 1)), E.reverb(type="room", decay=.5, predelay=6, lowcut=150, highcut=5000, mix=.12),
             E.lofi(wow=disc(.12, 0), flutter=disc(.1, 0), noise=disc(-46, -62, "coda:5.4=-62 coda.end=-96"), crackle=disc(.5, 0), lowcut=disc(170, 65), highcut=disc(4300, 8000), drive=disc(9, 7))])
