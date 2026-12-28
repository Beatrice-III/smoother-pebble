"""验收单和 check 摘要说的话都得是真的：由实参填出，不漏参数说明；速度行里有每一段的最快最慢。python -m pytest tests/test_say.py"""
import re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np
import pytest
from yue import Song
from yue.rules import CLAIMS, load_all
from yue.rules.core import snippet, played
from yue import build as B, say
load_all()
BRIEF = dict(use="听", length=9.6, feel="安静", avoid=[], derived=dict(idiom=["classical", "例"], tempo=[100, "例"], meter=["4/4", "例"], key=["C", "例"], form=["A:4", "例"], forces=[["长笛"], "例"]))


@pytest.mark.parametrize('kind', list(CLAIMS))
def test_claim_speaks_plainly(kind): assert say.check(kind) == []


def test_withhold_names_only_what_was_claimed():
    s = snippet(dict(form="A:1 B:1", **{"v@A": "1 2 3 5", "v@B": "1' - - -"}, claims=[("withhold", "B", "C5")])).song
    t = say.claim(s, *s.claims[0]); assert 'C5' in t and 'D6' not in t and 'Db' not in t


def bars(song, sec):
    """每小节取几个点的速度，按那一小节自己的拍算"""
    for i in range(sec.start, sec.start + sec.bars):
        a, b = song.barb[i], song.barb[i + 1]
        for x in np.linspace(.01, .99, 9): yield song.tm.bpm(a + (b - a) * x) / (1.5 if song.met[i].compound else 1)


CASES = {'不变': ([], []), '渐慢': ([("B", "100>60")], []), '赶了又停': ([("B:1-3", "68>114"), ("B:4", "114>50")], []), '中途换复拍子': ([("B", "81>138")], [("B:1-3", "12/8")]), '全是复拍子': ([("*", 90), ("B", "90>120")], [("*", "6/8")]),
         '来回四次': ([(f"B:{i}", v) for i, v in enumerate(("60>90", "90>50", "50>110", "110>70"), 1)], []), '一小节里又快又慢': ([("B:2", "60>140>60")], [])}


@pytest.mark.parametrize('name', list(CASES))
def test_tempo_line_holds_every_extreme(name):
    s = Song('t', idiom='classical', key='C', tempo=80, meter='4/4', form="A:2 B:4 A':2", human=0); T, M = CASES[name]
    for w, v in M: s.meter(w, v)
    for w, v in T: s.tempo(w, v)
    s.build(); line = say.facts(s)['tempo']; parts = re.split(r"[；，](?=[AB]′?(?:、| ))", line)
    for sec in s.secs:
        lab = sec.label.replace("'", '′'); p = next(x for x in parts if lab in re.split(r"\s", x)[0].split('、')) if len(parts) > 1 else line; ns = [float(x) for x in re.findall(r"\d+", p)]
        v = list(bars(s, sec)); assert abs(min(ns) - min(v)) <= 2 and abs(max(ns) - max(v)) <= 2, (name, lab, line)


def test_speed_unit_follows_the_bar():
    s = Song('t', idiom='classical', key='C', tempo=80, meter='4/4', form="A:2 B:2", human=0); s.meter("B", "12/8"); s.tempo("B", "81>138"); s.build()
    assert '附点四分音符 54→92' in say.facts(s)['tempo']


def _report(s):
    g = B.score_gate(s); return B.report(s, g, {'必须': [], '应当': [], '建议': []}, {'_': dict(master=dict(lufs=-16, tp=-1, why='语汇'), t0=0.0)}, [], int(s.tm(s.barb[-1]) * 48000))


def test_report_names_instruments_the_brief_forgot():
    ex = lambda forces: snippet(dict(s=played("1 2 3 4", 'flute'), c=played("1 - 5, -", 'cello', at='C3'), form="A:4", brief={**BRIEF, 'derived': {**BRIEF['derived'], 'forces': [forces, "例"]}}))
    assert '另' not in _report(ex(["长笛", "大提琴"]).song) and '实际还用到大提琴' in _report(ex(["长笛"]).song)


def test_tune_over_the_rest_and_the_hook_are_told_in_numbers():
    """主旋律逐段比伴奏高多少、几成听不清，hook 实际几遍、占几成、几秒唱完；没有主旋律轨、没声明 hook 就不说"""
    from yue import sf
    from yue.ir import SR
    from yue.measure import HOP
    H = "5 1' 3' 5'"; s = Song('t', idiom='pop', key='C', tempo=120, form="A:4 A':4", human=0); s.track('m', sf('flute'), 'lead', at='C5').play('*', f"{H} | 4' 3' 1' - | {H} | 1' - - -"); s.track('p', sf('piano'), 'chords', at='C4').play('*', "(1 3 5) - - -"); s.claim('hook', '*', H, 4, 8, .3)
    n = int(16 * SR / HOP); mel, pno = np.zeros((n, 30)), np.zeros((n, 30)); mel[:, 15] = 1; pno[:, 15] = .1; pno[int(n * .75):, 15] = 100      # 后一段的后一半被盖住
    info = {'_': dict(t0=0.0), 'm': dict(role='lead', bands=mel), 'p': dict(role='chords', bands=pno)}; a, b = B.heard(s, info)
    assert 'A +10' in a and re.search(r"A' [+-]\d+（(49|50|51)% 的时间听不清）", a) and '4 遍' in b and '占 50%' in b and '第一遍 2.0 秒唱完' in b
    assert len(B.heard(s, {**info, 'm': dict(role='pad', bands=mel)})) == 1; s.claims.clear(); assert not B.heard(s, {'_': dict(t0=0.0)})


def test_avoid_family_words_are_checked():
    from yue.brief import ban
    assert ban('人声') and ban('铺底合成器') and ban('合成器铺底') and ban('鼓') and ban('钢琴') and not ban('像流行钢琴曲') and not ban('像电梯音乐')


@pytest.mark.parametrize('p', sorted(Path(__file__).resolve().parents[1].joinpath('examples').rglob('*.py')), ids=lambda p: p.stem)
def test_reports_of_examples_are_clean(p):
    s = B.load(p)
    if s.brief is None: pytest.skip('没有输入')
    t = _report(s); body = t.split('## 你没说')[1].split('## 响度')[0]
    assert not re.search(r"None|True|False|网格谱|轨名|\{|\}|s\.\w+\(", body), re.search(r".*(None|True|False|网格谱|轨名|\{|\}|s\.\w+\().*", body)[0]


@pytest.mark.filterwarnings('ignore')
@pytest.mark.parametrize('inst', ['violin', 'flute', 'nylon_guitar'])
def test_marks_called_unprintable_are_not_in_the_score(inst, tmp_path):
    """说“五线谱没有通用记号”的，带记号和不带记号的谱必须一字不差；印出来了就不能这么说"""
    from yue import sf
    from yue.engrave import song_tracks, score_parts
    from yue.export import to_musicxml
    from yue.perform import ARTS
    def xml(mark):
        s = Song('x', idiom='film', key='C', tempo=80, meter='4/4', form='A:2', human=0); s.track('a', sf(inst), 'lead', at='C5').play('A', f"5 1{mark} - 3 | 5 - - -")
        tr, meta, notes = song_tracks(s); to_musicxml(*score_parts(tr, meta), tmp_path / 'x.musicxml'); return (tmp_path / 'x.musicxml').read_text(encoding='utf-8'), ' '.join(notes)
    base = xml('')[0]; wrong = []
    for a in ARTS:
        try: t, say_ = xml('{' + dict(string='string 2').get(a, a) + '}')
        except Exception: continue
        if re.search(rf"(?<!\w){a}(?!\w)", say_) and t != base: wrong.append(a)
    assert not wrong
    assert 'cry' not in B._note('（这些演奏法五线谱没有通用记号，只在声音和 MIDI 里：cry）')


def test_no_audit_no_boast():
    s = B.load(next(Path(__file__).resolve().parents[1].joinpath('examples').rglob('*.py'))); assert '逐音对过账' not in _report(s)
