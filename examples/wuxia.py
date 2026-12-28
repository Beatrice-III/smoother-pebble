"""武侠

一句话：同一句话跳三回，一回比一回开；第三回到末段才唱全。

曲式：鼓 2｜二胡 8｜笛来支声 8｜换 D 宫，静 6 加锣鼓 2｜抬一个全音全体 8｜尾 4
主旋律：弱起一个低音，跳五度，打个旋抢半拍落住；再说一遍，跳八度；第三遍冲到最高的 5'，前两段到这里就洒下来，末段才在高八度把整句唱完。
和声：低音自己成句，D A 降B C｜F E G A；中段 D 宫的主和弦，就是下一段 E 羽的 VII；尾是 VI VII i。
谁干什么：
  二胡主唱，长音先直后揉；曲笛高八度支声，二胡停它才走
  筝在句尾的空里答话；中段由第二张筝唱，头一张歇着移码
  低弦跑马蹄，三三二的重音和大鼓同一处；圆号只在末段接话
每段一样新的：前八小节过半进弦乐、堂鼓、马铃｜笛和满堂鼓，中间断两拍｜换宫抽掉鼓｜急急风收在一记仓，空一拍｜弦乐齐唱、转调｜拉宽，筝一刮，一声鼓
"""
from yue import *

s = Song("武侠", idiom="chinese", key="D 清乐羽", tempo=108, meter="4/4", form="intro:2 A:8 A':8 B:8 A'':8 coda:4",
         human=.45, seed=6, brief="wuxia.brief.json")
s.key("B", "D 清乐宫"); s.key("A'' coda", "E 清乐羽")
s.tempo("coda:3-4", "104>70")

s.chords("intro", "i"); s.chords("A", "i | v7 | VI | VII | III | VII/3 | iv | v7")
s.chords("A':7-8 A'':7-8", "iv@2 v7@2 | i")
s.chords("A'':6", "v7/5"); s.chords("B", "I | V/3 | vi | IV | ii7 | V7sus4 | I | vi"); s.chords("coda", "VI | VII | i | i")

s.level("intro", "ff"); s.level("A", "f"); s.level("A'", "f"); s.level("B:1-4", "mp"); s.level("B:5-8", "mp<f")
s.level("A''", "ff"); s.level("coda", "ff")

s.claim("hook", "*", "5 - [7 5] [4 5] | - -", 9, 14, .35)
s.claim("shape", "*", "aaba INTRO=intro A=A,A',A'' B=B CODA=coda top=A'':5 end=1")
s.claim("zhisheng", "A'", lines="erhu+dizi")

s.bus("hall", E.reverb(type="hall", decay=2.3, predelay=28, damp=.5, lowcut=240, highcut=8500, width=1.4, mix=1), gain=0)
s.bus("room", E.reverb(type="room", decay=.8, predelay=8, lowcut=120, mix=1), gain=-2)

# ── 主旋律 ─────────────────────────────────────
SW   = "{vib 5.6 34 .3; swell 4 .45}"
LONG = "{slide_in -2 95; vib 5.6 32 .35}"
hook = P("5" + LONG + " - [7~ 5] [4~ 5" + SW + "] | - - - [. 1]", name="hook")
ans  = "1'{slide_in -3 110; vib 5.6 32 .35} - [3'~ 1'] [7~ 1'" + SW + "] | - - - [. 1']"
high = "5'!{slide_in -3 120; vib 5.8 34 .3} - [4'~ 3'] [1'~ 4'{vib 5.6 32 .3}] | - - [3' 4' 3' 1']~ [7 5]"
full = "5'!{slide_in -3 120; vib 5.8 36 .3} - [7'~ 5'] [4'~ 5'" + SW + "] | - - [3' 4' 3' 1']~ [7 5]"           # 末段才唱全
q    = "1'{slide_in -2 80; vib 5.6 30 .3} - [- 7]~ [5 4] | 5{vib 5.4 34 .35} - - [. 1]"          # 悬着
z    = "1'{slide_in -2 80; vib 5.6 30 .3} - [- 7]~ [5 4] | [5 3]~ 1{vib 5.4 34 .3} - "            # 收住
erhu = s.track("erhu", sf("erhu"), "lead", at="D4", pan=-.05, gain=at("intro=0 A=0 B=0 A''=1.5 end=1.5"), send={"hall": -11},
               fx=[E.eq(lowcut=180, f1=420, g1=-1.5, q1=.9, f2=2400, g2=2, q2=.8), E.comp(ratio=2.5)])
erhu.play("intro:2", ". . . [. 1]", dyn="f")
erhu.play("A", hook | ans | high | q, dyn="f")
erhu.play("A'", hook | ans | high | z + ".", dyn="f")
erhu.play("B:2", ". . [. 3'] [2' 1']", dyn="mp")
erhu.play("B:4", ". [5' 3'] [2' 3'] 1'", dyn="mp")
erhu.play("B:5-6", "6{slide_in -2 90; vib 5.4 28 .4} - 1' - | 2'{slide_in -2 90; vib 5.4 30 .4} - 3' -", dyn="mp | mp<mf")
erhu.play("B:8", ". . . [. 2]", dyn="f")
erhu.play("A''", hook | ans | full | z + "[. 1]", dyn="f | f | f | f<ff | ff | ff | ff | ff")
erhu.play("coda", hook | "1'!{slide_in -3 110; vib 5.6 32 .35} - [3'~ 1'] [7~ 1'{vib 5.8 36 .3}] | - - . .", dyn="ff | ff | ff | f>mf")

# ── 曲笛：开场一声喊；A' 高八度支声；末段齐唱 ───────────────
dizi = s.track("dizi", sf("dizi"), "counter", at="D5", pan=.22, gain=-3, send={"hall": -9}, fx=[E.eq(lowcut=350, high_f=8000, high_g=-2)])
dizi.play("intro", ". [. 5 7 1'] 3'{flutter} - | - [1' 7]~ 5{breath} .", dyn="f | f>mf")
dizi.play("A'", "[5 7 5 4] 5 [7~ 5] [4~ 5] | - [7 5 4 3]~ [1 3 4 5]~ 7 | 1' [- 3' 1' 7] [3'~ 1'] [7~ 1'] | - [3' 1' 7 5]~ [7 1' 3' 4']~ . "
                "|| 5'{trill} - [4'~ 3'] [1'~ 4'] | - - [3' 4' 3' 1']~ [7 5] | 1' - [- 7]~ [5 4] | [5 3] 1 - .", dyn="mf | mf | mf | mf<f | f | f | mf | mf")
dizi.play("A''", "5 - [7~ 5] [4~ 5] | - - - . | 1' - [3'~ 1'] [7~ 1'] | - - - . || 5'!{trill} - - [4'~ 5'] | - - [3' 4' 3' 1']~ [7 5] | 1' - [- 7]~ [5 4] | [5 3] 1 - .", dyn="f")
dizi.play("coda", "5 - [7~ 5] [4~ 5] | - - - . | 1'! - [3'~ 1'] [7~ 1'] | - - . .", dyn="f")

# ── 筝：两张。头一张定 F 宫，中段歇着移码成 G 宫；第二张定 D 宫，只唱中段 ─────
WU = ["1", "3", "4", "5", "7"]
def st(k): o, i = divmod(k, 5); return WU[i] + ("'" * o if o >= 0 else "," * -o)
def shui(k, up=True):
    """一小节十六分流水，从第 k 根弦起"""
    w = [0, 3, 5, 6, 8, 10, 11, 10, 8, 6, 5, 3, 5, 6, 8, 10] if up else [10, 8, 6, 5, 8, 6, 5, 3, 6, 5, 3, 1, 3, 5, 6, 8]
    n = [st(k + d) for d in w]; return " ".join("[" + " ".join(n[i:i + 4]) + "]" for i in range(0, 16, 4))
zheng = s.track("zheng", sf("guzheng"), "arp", at="D4", pan=-.5, gain=at("intro=5 A=4 A'=3 A''=2.5 end=2.5"), send={"hall": -11}, fx=[E.eq(lowcut=110, f1=2800, g1=1.5, q1=.8)])
zheng.play("intro", "(1, 1)! [5'! 4' 3' 1' 7 5 4 3] [1 7, 5, 4, 3, 4, 5, 7,] [1 3 4 5 7 1' 3' 4'] | (1, 5, 1)!{strum down 30} . [1 3 4 5] [7 1' 3' .]", dyn="f | mf")
zheng.play("A", """(1, 5, 1){arp} . . . | . [1' 7 5 4] [5 7 1' 3'] 4' | (1, 3, 1){arp} . . . | . [3' 1' 7 5] [7 1' 3' 4'] 5'
                 | (3, 1 5){arp} . [1 3 5 1'] . | (1, 5, 1){arp} . . . | (4, 1 4){arp} . [4 5 7 1'] . | . [5 4 3 1] [3 4 5 7] 1'""", dyn="mf")
zheng.play("A'", " | ".join([shui(-5), shui(-2, False), shui(-4), "[7 4 1 7,] [4 1 7, 4,] . .", shui(-4), shui(-6, False), shui(-3), "(1, 5, 1){arp} . . ."]), dyn="mf")
zheng.play("A''", " | ".join([shui(-5), shui(-2, False), shui(-4), shui(-6, False), shui(-4), shui(-6, False), shui(-3), "(1, 5, 1){arp} . . ."]), dyn="f")
zheng.play("coda", shui(-4) + " | " + shui(-6, False) + " | (1, 5, 1){arp} . . . | . (1,, 1,)!{hua 24 700} . .", dyn="f")

zh2 = s.track("zheng2", sf("guzheng"), "lead", at="D4", pan=.1, gain=3, player="筝二", send={"hall": -9}, fx=[E.eq(lowcut=90, f1=2600, g1=1.5, q1=.8)])
zh2.play("A':8", ". . . [. 1]", dyn="mf")
zh2.play("B", ["5{let_ring 4} - [6 5] [3 5{vib}] | - - . [. 1] | 1'{let_ring 4} - [2' 1'] [6 1'{vib}] | - - . . | [6 5] [3 5] [1' 6] [5 6] | [2' 1'] [6 1'] [3' 2'] [1' 2'] | (5, 5'){let_ring} . . . | . . . .",
               "[1, 5,] [1 3] . . | [6,, 5,] 1 . . | [6,, 3,] [6, 1] . . | [5,, 1,] [5, 1] . . | [2, 6,] . [2, 6,] . | [5,, 2,] . [5,, 5,] . | . . . . | . . . ."], dyn="mf | mf | mf | mf | mp | mp<mf | mf | mf")

# ── 琵琶：扫弦当鼓使 ────────────────────────────────
SAO = "(1 4 5 1')!{strum down 18; stacc .6}"
pipa = s.track("pipa", sf("pipa"), "chords", at="D3", pan=.55, gain=-2, send={"room": -10, "hall": -18}, fx=[E.eq(lowcut=160)])
def sao(r): return f"[(1 4 5 1')!{{strum down 18}} . {r} {r}] [{r} . (1 4 5 1')!{{strum down 18}} {r}] [{r} . {r} {r}] [(1 4 5 1')!{{strum down 18}} . {r} {r}]"
pipa.play("intro:2", "[%s . %s .] [%s . %s .] [%s . %s %s] [%s 5 5 .]" % ((SAO,) * 8), dyn="mp<f")
pipa.play("A':5-8", " | ".join([sao("5"), sao("5"), sao("4"), "[(1 4 5 1')!{strum down 18} .] (1 4 5 1')!{strum down 18} . ."]), dyn="mf<f | f | f | f")
pipa.play("A''", " | ".join([sao("5"), sao("5"), sao("1'"), sao("1'"), sao("5"), sao("5"), sao("4"), "[(1 4 5 1')!{strum down 18} .] (1 4 5 1')!{strum down 18} . ."]), dyn="f")

# ── 低弦：马蹄，重音三三二 ─────────────────────────────
MA  = "[h1! . h1 h1] [h1 . h5! h1] [h1 . h1 h1] [h5! . h1 h1]"
MA2 = "[h1! h1 h1 h1] [h1 h1 h5! h1] [h1 h1 h1 h1] [h5! h1 h1 h5]"
MA3 = "[h1! h1 h1 h5!] [h1 h1 h8! h1] [h1 h5! h1 h1] [h8! h1 h5! h1]"
vc = s.track("vc", sf("cello_section"), "chords", at="A2", pan=.28, gain=at("intro=3 A=3 A'=2 B=1 A''=1 end=1"), send={"hall": -16}, fx=[E.eq(lowcut=70, f1=1800, g1=2, q1=.8)])
vc.play("intro", "1,! . . . | " + MA, art="spiccato", dyn="f | mf")
vc.play("A", MA, art="spiccato", dyn="mf")
vc.play("A'", MA2, art="spiccato", dyn="f"); vc.play("A':4", "[h1! h1 h1 h1] [h1 h1 h5! .] . .", art="spiccato", dyn="f"); vc.play("A':8", "[1! .] 1! . .", art="martele", dyn="f")
vc.play("B:5-7", "[h1 h1] [h1 h1] [h1 h1] [h1 h1] | [h1 h1] [h1 h1] [h1 h1] [h1 h1] | " + MA2, art="spiccato", dyn="mp | mp<mf | mf<f")
vc.play("B:8", "[h1! h1 h1 h1] [h1 h1 h1 h1] h1!{stacc} .", art="spiccato", dyn="f<ff")
vc.play("A''", MA3, art="spiccato", dyn="f | f | f | f<ff | ff | ff | ff | ff"); vc.play("A'':8", "[1! .] 1! - .", art="martele", dyn="ff")
vc.play("coda", MA3 + " | " + MA3 + " | h1! - - - | - . 1,!{stacc} .", dyn="ff")

cb = s.track("cb", sf("bass_section"), "bass", at="E1", gain=at("intro=2 A=1.5 A'=0 A''=0 end=0"), send={"hall": -18})
cb.play("intro", "1! - - - | 1 - - -", dyn="f>mf | mf")
cb.play("A", "h0 - - -", dyn="mf")
cb.play("A'", "h0! - - h0 | h0 - - - | h0! - - h0 | h0 [- h0{stacc}] . . | h0! - - h0 | h0 - - - | h0 - h0 - | [h0! .] h0! . .", dyn="f")
cb.play("B:5-8", "h1 - - - | h1 - - - | h1 - - - | h1! - h1!{stacc} .", dyn="mp | mp<mf | mf<f | f<ff")
cb.play("A''", "h0! - - h0 | h0 - - - | h0! - - h0 | h0 - - - | h0! - - h0 | h0 - - - | h0 - h0 - | [h0! .] h0! - .", dyn="f | f | f | f<ff | ff | ff | ff | ff")
cb.play("coda", "h0! - - h0 | h0 - - - | h0! - - - | - . 1!{stacc} .", dyn="ff")

solo = s.track("cello", sf("cello"), "bass", at="D2", pan=.12, gain=1, send={"hall": -10})
solo.play("B:1-4", "1' - - - | 7 - - - | 6 - - - | 4 - 5 -", dyn="mp")

# ── 高弦：A 后半悄悄进；A' 在二胡的长音底下跑；末段齐唱 ───────────────
v1 = s.track("v1", sf("violin_section"), "counter", at="D4", pan=-.5, width=1.3, label="小提琴组", gain=-1, send={"hall": -12}, fx=[E.eq(lowcut=200)])
va = s.track("va", sf("viola_section"), "counter", at="D3", pan=.45, width=1.3, label="中提琴组", gain=-1, send={"hall": -13}, fx=[E.eq(lowcut=150)])
v1.play("A:5-8", "1' - - - | 7 - - - | 6 - - - | 5 - [7 5] 4", dyn="p<mp | mp | mp | mp<mf")
va.play("A:5-8", "5 - - - | 4 - - - | 4 - - - | 2 - - -", dyn="p<mp | mp | mp | mp<mf")
v1.play("A'", "3 - - - | 2 - [2 3] [4 5] | 6 - - - | 5 - [5 6] [7 2'] | 3' - - - | 2' - 1' - | 6 - 5 - | [5 3]{stacc} 1!{stacc} . .", dyn="mf | mf<f | mf | mf<f | f | f | f | f")
va.play("A'", "1 - - - | 7, - - - | 3 - - - | 2 - - - | 5 - - - | 4 - - - | 4 - 7, - | [5 3]{stacc} 1!{stacc} . .", dyn="mf")
v1.play("B:3-8", "1 - - - | 7, - - - | 2 - 4 - | 5 - 1' - | [5 5 6 6] [1' 1' 2' 2'] [3' 3' 2' 2'] [3' 3' 5' 5'] | [6' 5' 3' 2'] [3' 2' 1' 6] 1'!{stacc} .", dyn="p | p | p<mp | mp<mf | mf<f | f<ff")
va.play("B:3-8", "3 - - - | 1 - - - | 6 - - - | 1' - - - | 3{tremolo} - 5{tremolo} - | 6{tremolo} - 6!{stacc} .", dyn="p | p | p<mp | mp<mf | mf<f | f<ff")
qi = "5! - [7 5] [4 5] | - - - [. 1] | 1'! - [3' 1'] [7 1'] | - - - [. 1'] | 5'! - [7' 5'] [4' 5'] | - - [3' 4' 3' 1'] [7 5] | 1' - [- 7] [5 4] | [5 3] 1 - [. 1]"
v1.play("A''", qi, dyn="f | f | f | f<ff | ff | ff | ff | ff"); va.play("A''", qi, dyn="f | f | f | f<ff | ff | ff | ff | ff")
v1.play("coda", "5! - [7 5] [4 5] | - - - [. 1] | 1'! - [3' 1'] [7 1'] | - - . .", dyn="ff | ff | ff | ff>mf")
va.play("coda", "5! - [7 5] [4 5] | - - - [. 1] | 1'! - [3' 1'] [7 1'] | - - . .", dyn="ff | ff | ff | ff>mf")

# ── 圆号：末段在长音里接话 ─────────────────────────────
hn = s.track("horn", sf("french_horn"), "counter", at="D3", players=4, pan=-.15, gain=0, send={"hall": -10})
hn.play("A''", "1 - - - | . [. 1] [3 4] [5 7] | 1' - - - | . [. 7] [5 7] [1' 3'] | 3 - 5 - | 2 - 5 7 | 4 - 5 - | [5 3] 1 - .", dyn="mf | mf<f | f | f | ff | ff>f | f | ff")
hn.play("coda", "3 - - - | . [. 1] [3 4] [5 7] | 1' - - - | - - . .", dyn="f | f<ff | ff | ff>mf")

# ── 鼓 ──────────────────────────────────────
gu = s.track("gu", kit("power"), "drums", gain=at("intro=4 A=2.5 A'=4 B=4 B:5=2 B:7=5 A''=5 A''=-1.5 A'':4.4=-1.5 A'':5=1 A'':8=1 coda=0 end=1"), send={"hall": -14, "room": -10})
def bars(where, *b, **k):
    ks = sorted({x for d in b for x in d}); gu.play(where, {x: " | ".join(d.get(x, "................") for d in b) for x in ks}, **k)
bars("intro", dict(dagu="X.....X...x.X...", grancassa="X...............", floor="....x.x.x.xxX...", tanggu="..............xx"),
              dict(dagu="X.....X.........", tanggu="x.xxx.xxX.XxXxX.", floor="........x.x.x.X."))
a1 = dict(dagu="X.............X.", tanggu_rim="x.oox.xox.oox.oo"); a2 = dict(dagu="........x.....x.", tanggu_rim="x.oox.xox.oox.oo")
a3 = dict(dagu="X.....x.......X.", tanggu="x.oox.xox.oox.oo"); a4 = dict(dagu="......x...x...X.", tanggu="x.oox.xox.oox.oo")
a5 = dict(dagu="X.....X...x.X...", tanggu="x.xxx.xxX.xxX.XX", floor="............x.xx")
bars("A", a1, a2, a1, a2, a3, a4, a3, a5)
b1 = dict(dagu="X.....X.....x.X.", grancassa="X.............X.", tanggu="X.xxx.Xxx.xxX.xx"); b2 = dict(dagu="....x.X...x.x...", tanggu="x.xxx.Xxx.xxX.xx", floor="............x.xx")
b8 = dict(dagu="X...X...........", grancassa="X...X...........", tanggu="X...X...........")
b4 = dict(dagu="....x.X.........", tanggu="x.xxx.X.........", grancassa="......X.........")
bars("A'", b1, b2, b1, b4, b1, b2, dict(dagu="X.....X.X.....X.", tanggu="X.xxX.xxX.xxXxXx", floor="........x...x.x."), b8)
bars("B:5-8", dict(tanggu_rim="x...x...x...x.x."), dict(tanggu_rim="x.x.x.x.x.x.x.xx", dagu="x.......x......."), dict(dagu="X...X...X.X.X.X.", tanggu="x.xxx.xxxxxxxxxx"),
              dict(dagu="X.X.X.X.X.......", grancassa="........X.......", tanggu="XxxxXxxxX......."))
c1 = dict(dagu="X.....X.....X.X.", grancassa="X.....X.......X.", tanggu="XxxxxxXxxxxxXxxx", floor="X.....X.....X.X."); c2 = dict(dagu="....X.X...X.X.X.", tanggu="XxxxxxXxxxxxXxXx", floor="....x.X.....X.xx")
c4 = dict(dagu="X.....X.....X...", tanggu="XxxxxxXxXxXxXXXX", floor="........X...X.X."); c5 = dict(dagu="X.....X.X.....X.", grancassa="X.......X.....X.", tanggu="X.xxX.xxX.xxXxxx", floor="X.....X.X.....X.")
bars("A''", c1, c2, c1, c4, c5, c2, dict(dagu="X...X...X...X.X.", grancassa="X.......X.......", tanggu="X.xxX.xxX.xxXxXx", floor="X...X...X...X.X."), b8)
bars("coda", c1, c2, dict(dagu="X.....X...X.X.X.", grancassa="X...............", tanggu="x.xxx.xxxxxxxxxx"), dict(dagu="........X.......", grancassa="........X.......", floor="........X......."))

luo = s.track("luo", kit("std"), "perc", gain=at("start=0 B=0 B:7=4 A''=4 A''=1 end=1"), pan=-.1, send={"hall": -13})
luo.play("intro:1", dict(daluo="X...............", naobo="X..............."))
luo.play("A:1", dict(naobo="..............x."))
ma = s.track("ling", kit("std"), "perc", gain=-8, pan=.35, label="马铃", send={"hall": -14})
ma.play("A:5-8 A'", dict(tambourine="..o...x...o...x.")); ma.play("A':4 A':8", dict(tambourine="..x.............")); ma.play("A'':1-7 coda:1-2", dict(tambourine="..o.x.o...o.x.o."))
luo.play("A':1-8", dict(crash="X...............|................|................|................|X...............|................|................|................",
                        naobo="..............X.|................|..............X.|................|..............X.|................|................|X...X...........", daluo="................|................|................|................|................|................|................|....X..........."))
luo.play("B:7-8", dict(daluo="X.......X...X...|X...X...X.......", naobo="....X.....X...X.|..X...X.X......."))
luo.play("A''", dict(crash="X...............|................|................|................|X.......X.......|................|................|................",
                     china="..............X.|................|..............X.|................|..............X.|................|................|X...X...........", suscymbal="................|................|................|x---------------|................|................|................|................", daluo="X...............|................|................|................|X...............|................|................|....X..........."))
luo.play("coda", dict(crash="X...............|................|X...............|................", china="..............X.|................|................|................", daluo="................|................|................|........X......."))

tp = s.track("timp", sf("timpani"), "perc", at="D2", pan=.1, gain=-1, send={"hall": -12})
tp.play("intro", "1! . . . | . . . [5 5]", dyn="f"); tp.play("B:7-8", "1{roll} - - - | . . 6! .", dyn="mp<f | f<ff")
tp.play("A''", "1! . . [. 5] | . . 5 [1 1] | 6! . . . | . . 5 [5 5]", dyn="f"); tp.play("A'':5-8", "5! . 5! [. 5] | . . 5 . | 4 . 5 . | 1! 1! . .", dyn="f"); tp.play("coda", "6! . . . | . . 5 [1 1] | 1{roll} - - - | - . 1! .", dyn="f | f | mf<ff | ff")

s.master(chain="orchestral", fx=[E.eq(f1=320, g1=-1, q1=.8, high_f=6500, high_g=2.5)])
