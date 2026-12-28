"""核心语义自测：python -m yue.selftest"""
import sys, warnings
import numpy as np
from fractions import Fraction as F
from yue import *

ok = bad = 0


def eq(got, want, what):
    global ok, bad
    try: r = bool(got == want) or np.allclose(np.asarray(got, float), np.asarray(want, float), atol=2e-3)
    except Exception: r = False
    if r: ok += 1
    else: bad += 1; print(f"✗ {what}\n   得到 {got}\n   应为 {want}")


def fails(f, part, what):
    global ok, bad
    try: f()
    except Exception as e:
        if part in str(e): ok += 1; return
        bad += 1; print(f"✗ {what}：报错里没有“{part}”：{e}"); return
    bad += 1; print(f"✗ {what}：本该报错")


def new(**k):
    d = dict(idiom="pop", key="C major", tempo=120, form="A:4 B:2 A':4", human=0); d.update(k)
    s = Song("t", **d); s.chords("*", "I | V/3 | vi | IV"); return s


def tr(s, src=None, role="lead", **k): return s.track(f"x{len(s.tracks)}", src or synth("lead_saw"), role, **k)
def on(t, a=0, b=1e9): return [n for n in t.snotes() if a - 1e-6 <= n.beat < b - 1e-6]
def mid(ns): return [n.midi for n in ns]


def main():
    sys.stdout.reconfigure(encoding='utf-8'); warnings.simplefilter('ignore')
    s = new(); t = tr(s, at="C4").play("A", "1 [2 3] 5' - | 4, . b7 #4 | % | (1 3 5) - - -")
    eq(mid(on(t, 0, 4)), [60, 62, 64, 79], "级数、八度"); eq([n.beats for n in on(t, 0, 4)], [1, .5, .5, 2], "时值")
    eq(mid(on(t, 4, 8)), [53, 70, 66], "低八度与临时升降"); eq(mid(on(t, 8, 12)), [53, 70, 66], "% 照抄"); eq(mid(on(t, 12, 16)), [60, 64, 67], "和弦")
    eq(len(on(t, 16, 24)), 0, "B 段不奏"); eq(mid(on(t, 24, 28)), [60, 62, 64, 79], "A' 继承 A")
    t.play("A':2", "1 1 1 1"); eq(mid(on(t, 28, 32)), [60] * 4, "A' 只改第 2 小节"); eq(mid(on(t, 4, 8)), [53, 70, 66], "A 不受影响"); eq(len(on(t, 32, 36)), 3, "A' 第 3 小节仍继承")
    t.play("A:1", None); eq(len(on(t, 0, 4)), 0, "None 静音")
    s = new(form="A:2 B:2 A:2"); t = tr(s).play("A", "1 - - -").play("A#2:2", "5 - - -"); eq(mid(t.snotes()), [60, 60, 60, 67], "A#2 只改第二次")
    # 跨小节延续、被覆盖处截断
    s = new(); t = tr(s).play("A", "1 - - - | - - 2 -"); eq([n.beats for n in on(t, 0, 8)], [6, 2], "跨小节延续"); t.play("A:2", "5 - - -"); eq([n.beats for n in on(t, 0, 8)], [4, 4], "被盖住的小节截断前一音")
    # 和弦音
    s = new(); b = tr(s, role="bass", at="E1").play("A", "h1 h3 h5 >h0 | h0 h1 h3 h8"); eq(mid(on(b, 0, 8)), [36, 40, 43, 35, 35, 31, 35, 43], "h 几度音、h0 低音、>h0")
    k = tr(s, role="chords", at="C4").play("A", "v1 v2 v3 v4"); v = mid(on(k, 0, 4)); eq(v == sorted(v) and v[3] == v[0] + 12, True, "v 排列音逐个往上")
    s = new(); k = tr(s, role="chords", at="C4", voicing="close").play("A", "x - - -"); eq(sorted({m % 12 for m in mid(on(k, 0, 4))}), [0, 4, 7], "x = 整个和弦")
    mv = [abs(a - b) for a, b in zip(mid(on(k, 8, 12)), mid(on(k, 12, 16)))]; eq(max(mv) <= 5, True, "声部小移动")
    s = new(); k = tr(s, role="chords", at="C3", hi="G5", voicing="satb").play("A", "x"); eq([len(on(k, i * 4, i * 4 + 4)) for i in range(4)], [4] * 4, "satb 四声部")
    # 调与五声
    s = new(key="D 宫"); t = tr(s, at="D4").play("A", "1 2 3 5 | 6 1' 6, 5,"); eq(mid(on(t, 0, 8)), [62, 64, 66, 69, 71, 74, 59, 57], "宫调")
    s = new(key="A 羽"); t = tr(s, at="A3").play("A", "1 3 4 5 | 7 1' . ."); eq(mid(on(t, 0, 8)), [57, 60, 62, 64, 67, 69], "羽调编号 13457")
    s = new(); s.key("B", "G minor"); t = tr(s, at="C4").play("A B", "1 3 5 1'"); eq(mid(on(t, 16, 20)), [55, 58, 62, 67], "换调取最近的主音"); eq(mid(on(t, 0, 4)), [60, 64, 67, 72], "原调")
    # 时间
    s = new(tempo=60); s.tempo("B", 120); s.build(); eq(s.tm(24), 16 + 4, "分段速度")
    s = new(tempo=60); s.tempo("B", "60>30"); s.build(); eq(s.tm(24) - s.tm(16), 60 * 8 / (30 - 60) * np.log(.5), "渐慢积分")
    s = new(tempo=60); s.hold("A:2.1", 2); s.build(); eq([s.tm(4), s.tm(5)], [4, 7], "延长号")
    s = new(tempo=100); s.fit("B", 9.0); s.build(); eq([s.tm(16), s.tm.bpm(20)], [9.0, 100], "卡点")
    s = new(tempo=100); s.tempo("A", "90>110"); s.fit("B", 10.5); s.fit("A'", 16); s.build(); eq([s.tm(16), s.tm(24)], [10.5, 16], "渐变中卡两点")
    s = new(meter="2+2+3/8", form="A:2"); t = tr(s).play("A", "1 2 3 4 5 6 7"); eq([n.beat for n in t.snotes()][:8], [0, .5, 1, 1.5, 2, 2.5, 3, 3.5], "7/8"); fails(lambda: tr(s).play("A", "1 2 3 4").snotes(), "7 格", "7/8 写 4 格")
    s = new(form="A:2"); s.meter("A:2", "3/4"); t = tr(s).play("A", "1 2 3 4 | 1 2 3"); eq([n.beat for n in t.snotes()], [0, 1, 2, 3, 4, 5, 6], "段内换拍号")
    # P
    s = new(); t = tr(s).play("A", P("1 2 3 .").span(F(3, 4))); eq([n.beat for n in on(t, 0, 7)], [0, .75, 1.5, 3, 3.75, 4.5, 6, 6.75], "3/4 小节复节拍")
    q = P("1 2 3 5"); s = new(); t = tr(s)
    for f, w, n in [(q.up(1), [62, 64, 65, 69], "模进"), (q.inv(), [60, 59, 57, 53], "倒影"), (q.rev(), [67, 64, 62, 60], "逆行"), (q.by("m2"), [61, 63, 65, 68], "移小二度"), (q.up(1).by(1), [63, 65, 66, 70], "先移级再移半音"), (q.rhythm("x . x x | x . . ."), [60, 62, 64, 67], "换节奏"), (q.mask("x.x."), [60, 64], "遮罩")]:
        t.play("A", f); eq(mid(on(t, 0, 4 * int(f.bars))), w, n)
    t.play("A", q.aug(2)); eq([n.beats for n in on(t, 0, 8)], [2] * 4, "扩大"); t.play("A", (q * 2).aug(.5)); eq([n.beats for n in on(t, 0, 4)], [.5] * 8, "缩小")
    t.play("A", "<1 5> - - -"); eq(mid(on(t, 0, 16)), [60, 67, 60, 67], "<> 轮换"); t.play("A", q.every(4, lambda p: p.rev(), at=3)); eq(mid(on(t, 8, 16)), [60, 62, 64, 67, 67, 64, 62, 60], "every")
    t.play("A", q.off(F(1, 4), lambda p: p.oct(1))); eq(sorted(mid(on(t, 1, 2))), [62, 72], "off 卡农"); t.play("A", "x(3,8)"); eq([n.beat for n in on(t, 0, 4)], [0, 1.5, 3], "欧几里得") if False else None
    d = s.track("d", kit("808"), "drums"); d.play("A", {"kick": "x(3,8)", "hat": "x*8"}); eq([n.beat for n in d.snotes() if n.p['drum'] == 'kick'][:3], [0, 1.5, 3], "欧几里得")
    # 力度、奏法、歌词、弱起
    s = new(); t = tr(s).play("A", "1 1 1 1", dyn="p<f"); v = [n.vel for n in t.snotes()][:16]; eq(all(a < b for a, b in zip(v, v[1:])), True, "渐强"); eq(v[0], .38, "p")
    t.play("A", "1{v .9} 2! 3{late 50} 4{+50c}"); n = on(t, 0, 4); eq([n[0].vel, n[2].beat, n[2].p["late"], n[3].midi], [.9, 2, 50, 65.5], "逐音力度、迟到（不进拍位）、音分"); eq(n[1].marks[0][0], 'accent', "重音")
    t.play("A", "1 2~ 3 5", lyrics="你 好 啊 " * 4); eq([x.p.get('lyric') for x in on(t, 0, 4)], ['你', '好', None, '啊'], "歌词与一字多音")
    s = new(); t = tr(s).play("B", "1 - - -", pickup=". . . [5, 6,]"); eq([x.beat for x in t.snotes()][:3], [15, 15.5, 16], "弱起")
    s = new(); t = tr(s, pedal="chord").play("A", "1 . . ."); eq(on(t, 0, 4)[0].beats, 4, "踏板")
    s = new(); a = at("A=0 A:3.2=1 B.end=2").resolve(s); eq(list(a[:, 0]), [0, s.tm(9), s.tm(24)], "自动化位置")
    eq([list(s.pos(w)) for w in ("A:3.end", "A:2-3.end", "A.end", "B:2.end")], [[12], [12], [16], [24]], "小节末、几小节之末、段末"); fails(lambda: s.pos("A:3.2.end"), "A:3.end", "拍后面又写 .end"); fails(lambda: s.pos("A:9.end"), "只有 4 小节", "小节末越界"); fails(lambda: s.pos("A:2-3"), "A:2-3.end", "一段当一个点")
    s = new(); t = tr(s).play("A", "1 [2 3 5]~ 1 ."); eq([n.slur for n in on(t, 0, 4)], [False, True, True, False, False], "[ ]~ 只连组内")
    s = new(); t = tr(s, pedal="chord").play("A", "1 3 1 ."); eq([n.beats for n in on(t, 0, 4)], [2, 3, 2], "踏板遇同音重奏")
    # 五声、答句、倒影、延后、动机
    s = new(key="C gong"); t = tr(s).play("A", P("1 2 3 5").up(1)); eq(mid(on(t, 0, 4)), [62, 64, 67, 69], "五声里移一级不出偏音")
    t.play("A", P("1 2 3 5").inv(3)); eq(mid(on(t, 0, 4)), [69, 67, 64, 62], "五声倒影")
    s = new(key="C minor"); t = tr(s).play("A", P("1 5 #7, 1").answer("real")); eq(mid(on(t, 0, 4)), [67, 74, 66, 67], "真答"); t.play("A", P("1 5 #7, 1").answer("tonal", head=2)); eq(mid(on(t, 0, 4)), [67, 72, 66, 67], "守调答")
    eq([n.dia for n in on(t, 0, 4)], [32, 35, 31, 32], "答句拼写 G C F# G")
    s = new(); t = tr(s).play("A", P("1 2 3 5").delay(1)); eq([n.beat for n in on(t, 0, 8)], [4, 5, 6, 7], "delay 不绕回"); t.play("A", P("1 2 3 5", name="hook").up(1)); eq(on(t, 0, 4)[1].p['motif'], ("hook", 1, "移+1级"), "动机出处")
    t.play("A", P("1 3").by("P5").inv(1, exact=True)) if False else None; t.play("A", P("1 3 5 1'").inv(1, exact=True)); eq(mid(on(t, 0, 4)), [60, 56, 53, 48], "半音精确倒影")
    eq([n.midi for n in on(tr(s).play("A", (P("<1 5> 2 3 4") * 4)), 0, 16)][::4], [60, 67, 60, 67], "P*n 里 < > 逐遍轮换")
    # 力度不渗透、复拍子、相对调名、速度单位
    s = new(form="A:2 B:2 C:2"); s.level("A", "p"); s.level("B", "f"); s.level("C", "p<f"); s.build(); eq([s.level_at(7.9), s.level_at(8), s.level_at(16), s.level_at(23.99)], [.38, .75, .38, .75], "段落力度互不渗透")
    s = new(meter="6/8", tempo="q.=60", form="A:2"); s.build(); eq(s.tm(3), 2, "附点四分=60"); eq([s.met[0].strength(x / 2) for x in range(6)], [0, 3, 3, 1, 3, 3], "6/8 强弱")
    s = new(form="A:2 B:2"); s.key("B", "vi"); s.build(); eq(s.keys[2].name, "A minor", "相对调名")
    # 写错就报
    for f, part, what in [(lambda: Song("x"), "idiom", "语汇必填"), (lambda: P("1 0 1"), "0 不是", "0 当休止"), (lambda: P("1 . - 2"), "休止后面", "休止后延续"), (lambda: new(meter="7/8"), "分组", "7/8 没写分组"), (lambda: new(form="end:4"), "位置词", "段名 end"),
                          (lambda: tr(new(key="A harmonic_minor")).play("A", "#7 1 1 1").snotes(), "导音", "已升再升"), (lambda: tr(new(key="D dorian")).play("A", "b7 1 1 1").snotes(), "第 6 级", "多利亚 b7"), (lambda: tr(new(key="C gong")).play("A", "4 1 1 1").snotes(), "没有第 4 级", "五声缺级"),
                          (lambda: new().level("A", "p>f"), "矛盾", "渐弱写反"), (lambda: tr(new()).play("A", "1 2 3 4", dyn="p", vel=.5), "只能给一个", "dyn 与 vel"), (lambda: tr(new(), pan=30), "越界", "声像"), (lambda: new().key("A:9", "G"), "只有 4 小节", "位置越界"), (lambda: new().chords("A#3", "I"), "只出现", "段落次数"),
                          (lambda: tr(new()).play("A", "13 1 1 1").snotes(), "加空格", "级数连写"), (lambda: tr(new()).play("A", "1 2 3 4", lyrics="你 好").snotes(), "对不上", "字数"), (lambda: new().track("x", synth("sub"), rol="bass"), "", "轨道参数"),
                          (lambda: new(meter="3/4", form="A:1").chords("A", "I V").build(), "分不匀", "三拍两和弦")]: fails(f, part, what)
    # 报错
    s = new(); fails(lambda: tr(s).play("C", "1"), "没有叫“C”", "段落名"); fails(lambda: tr(s).play("A:9", "1"), "只有 4 小节", "小节越界"); fails(lambda: E.reverbb(), "reverb", "效果名"); fails(lambda: E.delay(tim=3), "time", "参数名")
    fails(lambda: s.track("q", kit("std"), "drums").play("A", {"kik": "x"}).snotes() and __import__('yue.render', fromlist=['x']).performed(s, s.tracks['q']), "kick", "鼓件名"); fails(lambda: Song("t", idiom="pop", form="A:4").chords("A", "I | H7").build(), "H7", "和弦名")
    fails(lambda: tr(s).play("A", "1 2 3 ~"), "休止", "误用 ~"); fails(lambda: s.track("z", sf("violinn"), "lead"), "violin", "乐器名"); fails(lambda: s.level("A", "mff"), "mf", "力度名")
    # 接缝上的延续：P 相加、跨段；接不上就报
    s = new(form="A:2 B:2"); t = tr(s).play("A", P("1 - - 5") + "[- 6] 1' - -"); eq([(n.beat, n.beats) for n in on(t, 3, 8)], [(3, 1.5), (4.5, .5), (5, 3)], "[- 6] 接上一条的尾音")
    t.play("B", "- - 3 - | . . . ."); eq([(n.beat, n.beats) for n in on(t, 5, 12)], [(5, 5), (10, 2)], "以 - 开头的一段接上一段的尾音")
    s = new(form="A:2 B:2"); t = tr(s).play("A", ["1 - - - | 3 - - .", "5, - - - | 5, - - -"]).play("B", ["1 - - - | 1 - - -", "- - 6, - | 5, - - -"]); eq([n.beats for n in on(t, 4, 5)], [3, 6], "两声部各接各的")
    fails(lambda: (P("1 - - .") + "[- 6] 1 - -").query(0), "接缝", "接不上的 P 相加"); fails(lambda: tr(new()).play("A", "[- 6] 1 - -").snotes(), "前一个音", "开头接不上"); fails(lambda: tr(new()).play("A", "1 - - . | [- 6] 1 - -").snotes(), "休止", "小节头接在休止后")
    fails(lambda: tr(new()).play("A", "1 (3 [- 5]) - -").snotes(), "( )", "和弦里的延续")
    # 一个人几轨、按秒循环、音栓、打击角色的 x
    s = new(form="A:4 B:4"); a, b = (tr(s, sf("piano"), "lead" if i else "chords", at="C4").play("*", "1 - - -") for i in (0, 1)); eq(list(map(len, s.people().values())), [2], "独奏钢琴自动归一人"); fails(lambda: tr(s, sf("piano"), player=2), "players", "player 写成人数")
    s = new(form="A:4 B:4", tempo="60>120"); t = tr(s, sf("tanpura"), "pad", at="C3").play("*", "5, 1 1 1,", cycle=4.8); n = t.snotes(); eq([round(x.p['free'][0], 3) for x in n[:5]], [0, 1.2, 2.4, 3.6, 4.8], "按秒循环"); eq(max(abs(s.tm(x.beat) - x.p['free'][0]) for x in n) < .14, True, "谱面拍位是最近的十六分格")
    from yue.render import performed as _pf
    q = [x.t for x in _pf(s, t)[1]]; eq(max(abs(b - a - 1.2) for a, b in zip(q, q[1:])) < .02, True, "演奏时不跟速度曲线")
    s = new(); t = tr(s, sf("church_organ"), "bass", at="C2", stops="16 8").play("A", "1 - - -"); eq((t.snotes()[0].midi, t.snotes()[0].p['stops']), (36, (16.0, 8.0)), "音栓不改谱面音高"); fails(lambda: tr(s, sf("piano"), stops="16"), "音栓", "钢琴没有音栓")
    s = new(); t = tr(s, sf("piano"), "perc", at="C3").play("A", "x . x ."); eq(mid(on(t, 0, 4)), [48, 48], "打击角色 x 只打一下")
    s = new(tempo="66>40"); t = tr(s, late=18).play("A", P("1 2 3 4").slur() * 4); t.snotes(); eq([f for f in t.flags if f[0] == 'slur_into_silence'], [], "拖后加变速不误报连线")
    from yue.sources import check as _src
    eq(_src(), [], "型库、调式、主张骨架与出处的抄本逐点一致")
    # 确定性
    from yue.render import render as R
    def mk():
        s = new(form="A:1", human=.5); tr(s, sf("violin")).play("A", "1? 2{trill} 3/ 5"); s.track("d", kit("std"), "drums").play("A", groove("funk_basic")); return R(s, quiet=True)[0]
    a, b = mk(), mk(); eq(np.array_equal(a, b), True, "两次渲染逐样本相同")
    print(f"通过 {ok}，失败 {bad}"); sys.exit(bad > 0)


if __name__ == '__main__': main()
