"""规则不漏也不冤枉：每条都是写谱人报过的最小例子，或对任意分轨都成立的检查。python -m pytest tests/test_rules.py"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np
import pytest
from yue import P, build as B, say
from yue.rules import RULES, load_all
from yue.rules.core import played, run_claims, snippet
load_all()


def hits(spec, rule):
    w = snippet(spec) if isinstance(spec, dict) else spec; w.scope = set(RULES[rule].idioms); r = list(RULES[rule].fn(w) or ()); w.scope = None; return r
def false(spec): return [h.msg for _, _, hs in run_claims(snippet(spec)) for h in hs]
def pf(g, role, **k): return played(g, 'piano', role=role, player='钢琴', **k)


# —— 漏查 ——
TOP, MID, LOW = "G5 F5 G5 Eb5", "Eb4+G4 Db4+Ab4 B3+D4 C4", "C3 F2 G2 C3"
def bars(*vs):
    """几条声部（每小节一个音，+ 是双音）并成一轨"""
    return ' | '.join((lambda x: x[0] if len(x) == 1 else f"({' '.join(x)})")([p for v in c for p in v.split('+')]) + ' - - -' for c in zip(*[v.split() for v in vs]))
SPLIT = {'三轨': dict(s=pf(bars(TOP), 'lead'), m=pf(bars(MID), 'chords'), b=pf(bars(LOW), 'bass')), '两手': dict(r=pf(bars(MID, TOP), 'lead'), l=pf(bars(LOW), 'bass')), '低音在和弦轨里': dict(s=pf(bars(TOP), 'lead'), l=pf(bars(LOW, MID), 'chords')),
         '全在一轨': dict(p=pf(bars(LOW, MID, TOP), 'chords')), '踏板': dict(s=pf(bars(TOP), 'lead', pedal='chord'), m=pf(bars(MID), 'chords', pedal='chord'), b=pf("[C3 G3 C4 G3] - | [F2 Db3 F3 Db3] - | [G2 D3 G3 D3] - | C3 - ", 'bass', pedal='chord', at='C3'))}


@pytest.mark.parametrize('how', list(SPLIT))
def test_outer_octaves_do_not_depend_on_tracks(how):
    """同一首曲子怎么分轨，外声部的连续八度都查得到；高声部换成反向就不报"""
    w = dict(idiom='romantic', key='C minor', chords="i | N6 | V | i", **SPLIT[how]); assert [round(h.beat) for h in hits(w, 'outer_octaves')] == [8]


@pytest.mark.parametrize('sep', ['|', '||'])
def test_a_new_phrase_without_a_rest_is_no_excuse(sep):
    w = lambda top: dict(idiom='romantic', key='C minor', chords="i | N6 | V | i", s=f"G5 - - - | F5 - - - {sep} {top} | Eb5 - - -", b=f"C3 - - - | F2 - - - {sep} G2 - - - | C3 - - -")
    assert hits(w("G5 - - -"), 'outer_octaves') and not hits(w("D5 - - -"), 'outer_octaves') and not hits(w(". G5 - -"), 'outer_octaves')


# —— 冤枉 ——
def test_rewritten_last_bar_is_not_a_cut_phrase():
    s = snippet(dict(key='C', form="A:4 A':5", v="1 - - -")).song; t = s.track('x', played("1", 'violin')[1]['source'], 'counter', at='C5'); t.play("A", "1 2 3 4 | 5 4 3 2 | 1 2 3 4 | 5 - - -"); s._ready = False
    bad = lambda: [f for f in t.flags if f[0] == 'phrase_truncated']
    s.build(); t.snotes(); assert bad()
    s2 = snippet(dict(key='C', form="A:4 A':5", v="1 - - -")).song; t = s2.track('x', played("1", 'violin')[1]['source'], 'counter', at='C5'); t.play("A", "1 2 3 4 | 5 4 3 2 | 1 2 3 4 | 5 - - -"); t.play("A':5", "1 - - -"); s2._ready = False
    s2.build(); t.snotes(); assert not bad()


def test_one_breath_across_the_seam_is_not_a_break():
    v = lambda x: {'v@A': "3 5 3 1 | 4 6 4 -", 'v@B': x, 'form': 'A:2 B:2', 'key': 'C', 'chords': "I | IV", 'claims': [('plan', '*', 'a4:none')]}
    assert not hits(v("- 5 3 1 | 4 6 4 -"), 'mark_off_plan')                                        # 前一段的音延过来
    for a, n in (("[- 4]~ 5 3 1 | 4 6 4 -", 0),): assert len(hits(v(a), 'mark_off_plan')) == n


def test_open_drone_strings_do_not_move_the_left_hand():
    m, c = "[B3 . D4 .] [C#4 . B3 .] [B3 . D4 .] [C#4 . B3 .]", "[. D5 . D5] [. D5 . D5] [. D5 . D5] [. D5 . D5]"
    w = lambda c: dict(tempo=140, idiom='raga', key='D major', a=played(m, 'sitar', player='甲'), ch=played(c, 'sitar', role='arp', player='甲')); assert not hits(w(c), 'shift_too_fast')


def test_pedal_is_not_the_finger():
    w = lambda v: dict(key='C', chords='I', a=pf(v, 'lead', pedal='chord'), b=pf(". . C4 -", 'chords', pedal='chord')); assert not hits(w("C4 . E4 -"), 'same_key_twice') and hits(w("C4 - - -"), 'same_key_twice')


def test_double_stops_complete_the_chord():
    q = lambda v2, va: dict(key='C', idiom='classical', chords="I/3 | V", v1=played("C5 - - - | B4 - - -", 'violin'), v2=played(v2, 'violin', role='counter'), va=played(va, 'viola', role='counter'), vc=played("E3 - - - | D3 - - -", 'cello', role='bass'))
    assert hits(q("E4 - - - | G4 - - -", "C4 - - - | G3 - - -"), 'incomplete_inversion') and not hits(q("(E4 G4) - - - | G4 - - -", "C4 - - - | G3 - - -"), 'incomplete_inversion')


def test_accompaniment_is_not_the_melody():
    s = dict(key='C', form='A:3', v=("5 3 4 5 | - - . . | 6 5 3 1", dict(role='voice')), e=(". . . . | 5' 3' . . | . . . .", dict(role='counter', at='C5')))
    assert not false({**s, 'claims': [('shape', '*', 'one A top=A:3')]}) and false({**s, 'claims': [('shape', '*', 'one A top=A:1')]})


@pytest.mark.parametrize('tuning', ['werckmeister@C', 'meantone', 'just', 'stretched', '19edo'])
def test_temperament_does_not_change_the_notes(tuning):
    """换一套律只挪几音分，谱上还是那些音：同一段四部和声，除了专讲音准的规则，命中的一样"""
    from yue import Song, sf
    from yue.instruments import pname
    from yue.rules import from_song, run
    from yue.theory import satb
    cs = "I V65 I IV ii65 I64 V7 I V7/vi vi ii7 V7 I".split(); V = [sorted(v) for v in satb(cs, 'C')]
    def got(t):
        s = Song('t', idiom='classical', key='C', tempo=80, form=f"A:{len(cs)}", tuning=t); s.chords('A', ' | '.join(cs))
        for i, (n, i_, r) in enumerate((('b', 'cello', 'bass'), ('t', 'viola', 'counter'), ('a', 'violin', 'counter'), ('s', 'violin', 'lead'))): s.track(n, sf(i_), r, at='C4').play('A', ' | '.join(pname(v[i]) + ' - - -' for v in V))
        return {(r.id, h.beat) for r, hs in run(from_song(s)) for h in hs if r.ear != '音准'}
    assert got(tuning) == got(None)


def test_bass_on_the_organ_is_the_feet():
    """管风琴的低音角色就是脚键盘，不看轨名叫什么：不和手键盘的音合起来算一只手张多开；角色不是低音、轨名也没说踏板的，照旧算手上的"""
    w = lambda n, role: dict(idiom='counterpoint', key='C', **{k: played(g, 'church_organ', role=r, player='琴') for k, g, r in (('s', "D5 - - -", 'lead'), ('a', ". Bb3 - -", 'counter'), (n, "G2 - - -", role))})
    assert not hits(w('Pd', 'bass'), 'keyboard_tenth_held') and not hits(w('踏板', 'counter'), 'keyboard_tenth_held') and hits(w('t', 'counter'), 'keyboard_tenth_held')


@pytest.mark.parametrize('ch,tones', [('IV7', {2, 8, 10}), ('Bb6', {2, 7, 10}), ('ii7', {5, 7, 10}), ('V9', {0, 2, 4, 10})])
def test_shell_is_playable_on_a_guitar(ch, tones):
    """吉他的 shell 只有根、三、七（六），写明的九音另加，音域再窄也不添五音，左手按得出"""
    s = snippet(dict(idiom='jazz', key='F', form='A:1', chords=ch, g=played("x - - -", 'jazz_guitar', role='chords', at='D3', hi='D4', voicing='shell'))).song; ns = s.tracks['g'].snotes(); assert {round(n.midi) % 12 for n in ns} == tones
    from yue.rules import from_song
    assert not hits(from_song(s), 'fretted_chord')


# —— 主张 ——
def test_claims_can_name_their_line():
    s = dict(idiom='maqam', key='D bayati', a=("1 2 3 4 | 5 6 5 -", dict(role='lead')), q=("[1 2] [3 4] 3 . | 2 . 1 .", dict(role='lead')))
    for k, x in (('jins', ('bayati', 'D')), ('plan', ('a2:1',)), ('shape', ('one A end=1',))): assert false({**s, 'claims': [(k, '*' if k == 'shape' else 'A', *x, dict(line='a'))]}) and not false({**s, 'claims': [(k, '*' if k == 'shape' else 'A', *x, dict(line='q'))]}), k


def test_modulation_is_not_inherited_by_the_recapitulation():
    s = dict(key='C', form="S:4 S':4", keys={'S:3-4': 'G major', "S'": 'C'}, chords="I | vi | V7 | I", s="E5 | E5 | D5 | B4", b="C3 | A2 | D3 | G2"); assert not false({**s, 'claims': [('modulation', 'S', 'G major')]}) and false({**s, 'claims': [('modulation', "S S'", 'G major')]})


# —— 验收单 ——
def test_tail_is_measured_not_assumed():
    x = np.zeros((48000 * 3, 2), np.float32); x[:48000] = .1; x[48000:72000] = 10 ** (-50 / 20); x[72000:] = 10 ** (-75 / 20); assert abs(B.ends(x) - 1.5) < .01


def test_same_letter_is_described_as_it_is():
    def tell(b): s = snippet(dict(key='C', chords="I | IV | I | IV", v=f"3 5 3 1 | 4 6 4 - | {b}", claims=[('plan', 'A', "a2 a'2")])).song; return say.claim(s, *s.claims[0])
    assert '开头和第 1 句相同' in tell("3 5 3 1 | 4 6 4 -") and '移高或移低' in tell("4 6 4 2 | 5 7 5 -") and '音不同' in tell("3 5 1 5 | 1 6 3 -") and '相近' in tell("[3 5] 3 1 - | 4 6 4 -")


def test_row_form_and_augmentation_are_named():
    s = snippet(dict(key='C chromatic', a="B4 Bb4 D5 Eb5 | G4 F#4 G#4 E4 | F4 C5 C#5 A4", claims=[('row', 'A', "A C# C F E G# F# G D# D Bb B")])).song; assert '逆行' in say.claim(s, *s.claims[0])
    s = snippet(dict(key='C', v="3 - 5 - | 3 - 1 -", claims=[('tune', 'A', '3 5 3 1')])).song; assert '放长一倍' in say.claim(s, *s.claims[0])


def test_open_strings_count_what_is_held_over():
    s = lambda a: dict(vn=played(a, 'violin'), claims=[('open_strings', 'A:2', 'vn')]); assert false(s("A4 - E4 - | - - A4 -")) and not false(s("A4 - E4 - | A4 - D4 -"))


def test_avoid_words_the_program_can_check():
    d = dict(idiom=["classical", "例"], tempo=[100, "例"], meter=["4/4", "例"], key=["C", "例"], form=["A:4", "例"], forces=[["长笛"], "例"]); b = lambda a: dict(use="听", length=9.6, feel="安静", avoid=[a], derived=d)
    assert hits(dict(s="1 2 3 4", form="A:4", brief=b('一直有声音')), 'brief_avoid') and not hits(dict(s="1 2 . .", form="A:4", brief=b('一直有声音')), 'brief_avoid')
    assert hits(dict(s="1 2 3 4 | 5 4 3 2", form="A:8", chords="I | V | vi | IV", brief=b('四个和弦循环到底')), 'brief_avoid') and not hits(dict(s="1 2 3 4 | 5 4 3 2", form="A:4", chords="I | IV | V | I", brief=b('四个和弦循环到底')), 'brief_avoid')


def test_two_ties_on_one_pitch_are_not_mixed_up():
    """同一位键盘手两轨：上一小节抢拍的和弦连过来，另一个声部在这一小节又起了同一个音高并连出去。照谱读不能多出起音"""
    from yue import Song, sf
    s = Song('x', idiom='pop', key='C', tempo=100, meter='4/4', form='A:3', human=0); gaps = []
    s.track('ep', sf('rhodes'), 'chords', player='键盘').play('A', "(G3 B3 D4) . . [. (G3 C4 E4)] | - . . [. (C4 F4 A4)] | - . (E3 A3 C4) .")
    s.track('rh', sf('rhodes'), 'counter', player='键盘', at='C5').play('A', ". . . . | [. C5] D5 C4 - | C4 D4 E4 G4"); assert not B.readable(s, gaps) and not gaps


@pytest.mark.parametrize('x', ['卡农', '里克', '铃鼓', '康加', '二胡', 'violin'])
def test_brief_knows_common_names(x):
    from yue.brief import check
    d = dict(idiom=["maqam", "例"], tempo=[100, "例"], meter=["4/4", "例"], key=["C", "例"], form=["A:4", "例"], forces=[["乌德"], "例"]); check(dict(use="听", length=9.6, feel="安静", avoid=[], players=[x], derived=d))


def test_entries_at_the_same_moment_have_no_order():
    H = P("1 2 3 5", name="h"); s = lambda f: dict(form="A:2", a=(H.inv() + H, dict(at='C5')), b=(H + H, dict(at='C4')), claims=[("entries", "A", "h", "0 4 0", f)])
    assert not false(s("原形 倒影 原形 原形")) and not false(s("倒影 原形 原形 原形")) and false(s("原形 原形 倒影 原形"))
