"""巴洛克：管风琴，C 小调托卡塔与帕萨卡利亚

主旋律一小节一口气：绕一下，向上跳六度，按住不放（脚下换了和弦，它成了七音），再落一级。低一级说一遍，第三遍跳到最高。
低音四小节一圈：C F | Bb Eb | Ab D | G A B，落五度、升四度，末了三级爬回主音；每圈停在属和弦上，不收，推着下一圈走。
I 八度宣告，跌到底，空一口气；减七和弦从脚下往上叠｜A 旋律，四部｜B 右手加三度，左手八分流动｜C 旋律到左手，右手十六分
D 降 E 大调，只留八尺，两层键盘低五度、隔一拍的卡农｜E 踏板独奏：左脚踩根音，右脚唱主旋律｜F 两手换着说｜G 三部紧接，每拍一部进来
H 全音栓，踏板走音阶，顶到键盘尽头，断｜Z 慢，那个六度最后一次跳上去，是还原 E；踏板走到最低的 C
"""
from yue import *

s = Song("巴洛克", idiom="classical", key="C minor", tempo=96, meter="3/4",
         form="I:4 A:4 B:4 C:4 D:4 E:4 F:4 G:4 H:4 Z:3", level="f", brief="baroque.brief.json")
s.tempo("I", 72); s.tempo("Z", 60)
s.chords("*", "i@2 iv7 | VII7@2 IIImaj7 | VImaj7@2 iiø7 | V7@2 V65")
s.chords("I", "N.C.@2 viio7 | viio7 i@2 | N.C. viio7@2 | viio7@2 V65")
s.chords("B:4", "V7@2 V/3"); s.key("D", "Eb major"); s.chords("D", "I@2 IVmaj7 | viiø7@2 iii7 | vi7 IV/3 ii7 | V7 I viio7/vi")
s.chords("H:3", "VImaj7@2 bII"); s.chords("H:4", "V7"); s.chords("Z", "viio7/V@2 N.C. | i64 V7@2 | I")
s.level("I", "ff"); s.level("A", "mf"); s.level("B", "f"); s.level("C", "f"); s.level("D", "mp"); s.level("E", "ff")
s.level("F", "f"); s.level("G", "f"); s.level("H", "ff"); s.level("Z", "ff")
s.hold("I:1.2", .5); s.hold("I:3.1", .35); s.hold("Z:1.3", .5); s.hold("Z:3.3", 1.7)

hook  = P("[5 [6 5]] 3' [- 2']", name="hook")
theme = hook | "[4 [5 4]] 2' [- 1'] | [1' [2' 1']] 6' [- 5'] | [4' 3'] [2' 1'] 2'"
s.claim("hook", "*", "[5 [6 5]] 3' [- 2']", 24, 14, .4)
s.claim("shape", "*", "freevariations INTRO=I T=A VAR=B,C,D,E,F,G,H CODA=Z end=IAC")
s.claim("canon", "D:1-3", "S", "T", 1/3, -4, free=1)
s.claim("withhold", "Z:3", "C2", lines="pedal")
s.claim("withhold", "Z:1", "C6"); s.claim("plan", "A", "a4:open")

s.allow("voice_spacing", "A:3 G:3", "旋律单独弹在一层键盘上，和声在另一层；中间空出来，跳到最高的那个音才听得清")

s.bus("nave", E.reverb(type="cathedral", decay=3.4, predelay=30, lowcut=180, mix=1), E.gain(db=at("start=0 I:2.3.6=0 I:2.3.9=8 I:3.1.9=8 I:3.2=0 Z:1.2.6=0 Z:1.2.9=8 Z:1.3.9=8 Z:2.1=0")), gain=-1)
org = lambda: sf("church_organ")
full, mix = "16 8 4 2 混合", "8 4 2 混合"
S  = s.track("S",  org(), "voice", at="C4", pan=.12, gain=at("start=3 I:2.3=3 I:3=0"), stops="8 4 2", send={"nave": -9})
A  = s.track("A",  org(), "voice", at="C4", pan=.05, stops="8 4 2", send={"nave": -9})
T  = s.track("T",  org(), "voice", at="C3", pan=-.12, gain=at("start=3 I:2.3=3 I:3=0"), stops="8 4 2", send={"nave": -9})
Pd = s.track("pedal", org(), "bass",  at="C2", pan=0, gain=at("start=0 E=3 F=0"), stops="16 8", send={"nave": -12.5})

# 踏板：一圈四小节
ground = "C3 - F2 | Bb2 - Eb2 | Ab2 - D2 | G2 A2 B2"
Pd.play("A", ground); Pd.play("B C F G", ground, stops="16 8 4")

# ---------- I ----------
S.play("I", "[G4 [Ab4 G4]] Eb5 [- [D5 Ab4]] | [F4 D4 B3 D4] C4 - | . . . | . [Ab4 [G4 Ab4]] G4", stops=full)
T.play("I", "[G3 [Ab3 G3]] Eb4 [- [D4 Ab3]] | [F3 D3 B2 D3] C3 - | . . [F3 [G3 F3]] | - - -", stops=full)
A.play("I:4", "[D4 [Eb4 D4]] - -", stops=full)
Pd.play("I", "[G2 [Ab2 G2]] Eb3 . | . C3 - | . [B2 [C3 B2]] - | - - -", stops="16 8 4 2")

# ---------- A 旋律 ----------
S.play("A", hook | "[4 [5 4]] 2' [- 1'] | [1' [2' 1']] 6' [- 5'] | [4' 3'] [2' 1'] 2'{trill start=upper}")
S.play("B", theme, stops="8 4 2 2.67")
A.play("A", "C4 - - | D4 - Bb3 | C4 - - | B3 - G3")
T.play("A", "Eb3 - Ab3 | - - G3 | - - F3 | G3 - F3")

# ---------- B 右手三度，左手八分 ----------
A.play("B", "[Eb4 [F4 Eb4]] C5 [- Bb4] | [D4 [Eb4 D4]] Bb4 [- Ab4] | [Ab4 [Bb4 Ab4]] C5 - | [B4 C5] [B4 A4] G4", stops="8 4 2 2.67")
T.play("B", "[Eb3 G3] [C4 Eb4] [Ab3 F3] | [Ab3 F3] [Bb3 D4] [G3 Bb3] | [G3 Eb3] [C4 Eb4] [D4 F3] | [G3 D4] [F3 Eb3] [D3 G3]", stops="8 4 2 2.67")

# ---------- C 右手十六分，旋律在左手 ----------
T.play("C", theme, stops=mix)
S.play("C", """[Eb5 C5 D5 Eb5] [G5 F5 Eb5 G5] [F5 C5 Ab4 C5] | [D5 Bb4 C5 D5] [F5 Eb5 D5 F5] [Eb5 Bb4 G4 Bb4]
             | [C5 Eb5 Ab5 G5] [Ab5 Eb5 C5 Eb5] [F5 D5 C5 D5] | [B4 D5 G5 D5] [F5 D5 B4 D5] [G5 . . .]""", stops="8 4 2")

# ---------- D 降 E 大调，只留八尺：卡农 ----------
S.play("D", theme.oct(-1), stops="8")
T.play("D", ". [1 [2 1]] 6 | [- 5] [7, [1 7,]] 5 | [- 4] [4 [5 4]] 2' | [2' 7] [1' 6] [7 Ab3]", stops="8")
Pd.play("D", "Eb3 - Ab2 | D3 - G2 | C3 - F2 | Bb2 Eb3 B2", stops="16 8")

# ---------- E 踏板独奏 ----------
Pd.play("E", """[C3 G3 C3 Ab3] [C3 G3 C3 Eb4] [F3 Eb4 F3 D4] | [Bb2 F3 Bb2 G3] [Bb2 F3 Bb2 D4] [Eb3 D4 Eb3 C4]
              | [Ab2 C3 Ab2 D3] [Ab2 C3 Ab2 Ab3] [D3 Ab3 D3 G3] | [G2 A2 B2 C3] [D3 Eb3 F3 D3] [G3 F3 D3 B2]""", stops="16 8 4 2 混合")
S.play("E", "[C5 .] . . | [D5 .] . . | [Eb5 [Eb5 Eb5]] [Eb5 .] . | [D5 .] . .", stops=full)
A.play("E", "[(Eb4 G4) .] . . | [(F4 Bb4) .] . . | [(Ab4 C5) [(Ab4 C5) (Ab4 C5)]] [(Ab4 C5) .] . | [(G4 B4) .] . .", stops=full)

# ---------- F 两手换着说 ----------
S.play("F", """[G4 [Ab4 G4]] Eb5 [- D5] | [Bb4 D5 F5 D5] [Bb5 F5 D5 F5] [Eb5 G5 Bb5 G5]
             | [C5 [D5 C5]] Ab5 [- G5] | [B4 C5 D5 Eb5] [F5 G5 Ab5 F5] [D5 Eb5 F5 D5]""")
T.play("F", """[Eb3 G3 C4 G3] [Eb4 C4 G3 C4] [Ab3 C4 F4 C4] | [F3 [G3 F3]] D4 [- C4]
             | [Eb3 Ab3 C4 Ab3] [Eb4 C4 Ab3 C4] [F3 Ab3 D4 Ab3] | [G3 A3 B3 C4] [D4 Eb4 F4 D4] [G3 F3 D3 F3]""")

# ---------- G 三部紧接 ----------
S.play("G", theme, stops=mix)
T.play("G", ". [C3 [D3 C3]] Ab3 | [- G3] [Bb2 [C3 Bb2]] G3 | [- F3] [Ab3 [Bb3 Ab3]] F3 | G3 [G3 [A3 G3]] F3", stops=mix)
A.play("G", ". . [F3 [G3 F3]] | D4 [- C4] [Eb3 [F3 Eb3]] | C4 - [D3 [Eb3 D3]] | [B3 [C4 B3]] D4 [G3 [Ab3 G3]]", stops=mix)

# ---------- H 全音栓 ----------
S.play("H", hook | "[4 [5 4]] 2' [- 1'] | [1' [2' 1']] 6' [- 5'] | [F5 Eb5 D5 F5] [G5 F5 G5 A5] B5", stops=full)
A.play("H", "Eb4 (G4 C5) (Ab4 C5) | (Bb3 D4) (F4 Bb4) (G4 Bb4) | (Eb4 Ab4) (C5 Eb5) (Db5 F5) | (G4 B4) - (D5 G5)", stops=full)
T.play("H", """[C4 G3 Eb3 G3] [C4 G3 Eb3 G3] [C4 Ab3 F3 Ab3] | [Ab3 F3 D3 F3] [Ab3 F3 D3 F3] [G3 Bb3 Eb4 Bb3]
             | [C4 G3 Eb3 G3] [C4 Ab3 Eb3 Ab3] [Db4 Ab3 F3 Ab3] | [G3 D3 G3 D4] [G3 F3 G3 D4] [G3 F3 D3 F3]""", stops=full)
Pd.play("H", "[C3 Bb2] [Ab2 G2] F2 | [Bb2 Ab2] [G2 F2] Eb2 | [Ab2 Bb2] [C3 Ab2] Db3 | G2 - -", stops="16 8 4 2")

# ---------- Z ----------
S.play("Z", "C6 - . | G4 - [G4 [Ab4 G4]] | E5 - -", stops=full)
A.play("Z", "(Eb5 A5) - . | Eb4 D4 - | (G4 C5) - -", stops=full)
T.play("Z", ["(A3 C4) - . | C4 B3{trill} - | (G3 C4) - -", ". . . | . F3 - | E3 - -"], stops=full)
Pd.play("Z", "F#2 - . | G2 - - | [C3 G2] [E2 D2] C2", stops="16 8 4 2")
