"""律动：平还是摇，同一刻全体一个走法；段落能换律动；核对的那条规则一段一段地看。python -m pytest tests/test_feel.py"""
import sys, warnings
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1])); warnings.simplefilter('ignore')
import pytest
from yue import *
from yue import ledger
from yue.render import performed
from yue.rules.core import from_song, load_all, run

LICK = "[(1 5) - - (1 5)] [- - (1 5) -] [- - (1 5) -] [(1 5) - . .]"
def song(form='A:2', **k): return Song('t', form=form, **{'idiom': 'blues', 'key': 'E major', 'tempo': 100, 'human': 0, **k})
def add(s, name, g, src='clean_guitar', role='chords', where='A', **k): return s.track(name, kit('std') if src == 'std' else sf(src), role, **({} if src == 'std' else {'at': 'E3'}), **k).play(where, g)
def when(s, name, a=0, b=1e9):
    """{谱上的拍位: 实际落在哪一拍}"""
    sn, ns = performed(s, s.tracks[name]); late = s.tracks[name].late / 1000
    return {round(sn[x.src[0]].beat, 3): round((x.t - late) * 100 / 60, 2) for x in ns if a <= sn[x.src[0]].beat < b}
def together(s, *names):
    q = [when(s, n) for n in names or s.tracks]; return all(abs(x[b] - y[b]) < .02 for x in q for y in q for b in set(x) & set(y))


def test_one_track_with_sixteenths_flattens_the_beat_for_everyone():
    """鼓写了十六分的那一拍，别的轨只有后半一个音也跟着平；拖后的轨找的还是谱上那一拍"""
    s = song(feel='swing_medium'); s.chords('A', 'I7'); d = add(s, 'd', groove('bo_diddley'), 'std', 'drums'); add(s, 'g', LICK); add(s, 'b', "[1 . . 5] [. . 1' .] [. . b7 .] [1 . . .]", 'fingered_bass', 'bass', late=15); add(s, 'v', "[1 2] [3 5] [3 2] 1", 'harmonica', 'lead')
    assert together(s) and when(s, 'g', 0, 4) == {0: 0, .75: .75, 1.5: 1.5, 2.5: 2.5, 3: 3} and when(s, 'b')[1.5] == 1.5 and not ledger.audit(s)
    d.play('A', {'hat': 'xx' * 4}); v = when(s, 'v'); assert (v[.5], v[1.5], v[2.5]) == (.5, 1.67, 2.67)      # 只剩低音在第 1 拍写了十六分


def test_soloist_runs_while_the_band_swings():
    """独奏跑十六分，守着拍子的照旧摇；几支管一起跑，管乐都平；没有别人守拍子，全体都平"""
    s = song(idiom='jazz', feel='swing_medium'); s.chords('A', 'C6'); add(s, 'd', {'ride': 'x [x x] x [x x]'}, 'std', 'drums'); add(s, 'p', ". [. x] . [. x]", 'piano')
    x = add(s, 'x', "1 [1 2 3 4] 5 [5 3]", 'tenor_sax', 'lead'); add(s, 'y', "1 [1 3] 5 [5 3]", 'trumpet', 'counter')
    assert when(s, 'x', 1, 4) == {1: 1, 1.25: 1.25, 1.5: 1.5, 1.75: 1.75, 2: 2, 3: 3, 3.5: 3.67} and when(s, 'd')[1.5] == when(s, 'p')[1.5] == when(s, 'y')[1.5] == 1.67
    add(s, 'z', "1 [3 4 5 6] 5 [5 3]", 'trombone', 'counter'); assert when(s, 'y')[1.5] == 1.5 and when(s, 'd')[1.5] == 1.67
    s = song(idiom='jazz', feel='swing_medium'); add(s, 'r', "1 [1 2 3 4] 5 [5 3]", 'piano', 'lead'); add(s, 'l', "1, [1, 5,] 1, [1, 5,]", 'piano', 'chords')
    assert together(s) and when(s, 'l')[1.5] == 1.5 and when(s, 'l')[3.5] == 3.67                                   # 一个人的两只手


@pytest.mark.parametrize('feel', ['waltz_viennese', 'waltz_viennese:1.5'])
def test_early_second_beat_squeezes_the_first(feel):
    """圆舞曲第二拍提前，第一拍里的十六分、三连音按比例挤紧，不是只挤最后一个"""
    for g in ("[1 2 3 4] [5 6 7 1'] [3' 2' 1' 7]", "[1 2 3] [5 6 7] [3' 2' 1']", "[1 2 3 4 5 6 7 1'] 5 3", "[1 2] [3 4] 5"):
        s = song('A:2', idiom='film', key='G', meter='3/4', feel=feel); s.track('fl', sf('flute'), 'lead', at='G4').play('A', g); v = when(s, 'fl', 0, 3); assert v[0] == 0 and v[1] < .92 and not ledger.audit(s), (g, v)
        q = [v[b] for b in sorted(v) if b <= 1]; d = [b - a for a, b in zip(q, q[1:])]; assert max(d) - min(d) < .03, v


def test_own_feel_is_its_own():
    s = song(feel='shuffle'); s.chords('A', 'I7'); add(s, 'd', {'hat': 'xxxx' * 4}, 'std', 'drums'); add(s, 'g', "[x x] [x x] [x x] [x x]", feel='swing_medium'); assert when(s, 'g')[.5] == .67 and when(s, 'd')[.5] == .5
    s = song(); s.chords('A', 'I7'); add(s, 'p', comp('block_quarter'), 'piano'); add(s, 'd', {'hat': 'xxxx' * 4}, 'std', 'drums', feel='shuffle'); add(s, 'g', "[x x] [x x] [x x] [x x]", feel='shuffle'); assert when(s, 'g')[.5] == .5      # 全体不摇，两轨写了同一种：算一起


def test_triplets_do_not_flatten():
    """三连音照写的奏，旁边的八分落在第三个三连音上，摇摆比是多少都一样"""
    s = song(feel='swing_hard'); s.chords('A', 'I7'); add(s, 'd', {'snare': ". . . [x x x]", 'hat': "[x x] [x x] [x x] [x x]"}, 'std', 'drums'); add(s, 'g', "[x x] [x x] [x x] [x x]")
    assert when(s, 'g')[3.5] == when(s, 'd')[3.667] == when(s, 'd')[3.5] == 3.67 and when(s, 'g')[2.5] == 2.75
    s = song(feel='swing_medium'); s.chords('A', 'I7'); add(s, 'd', {'snare': ". . . [x x x x x x]"}, 'std', 'drums'); add(s, 'g', "[x x] [x x] [x x] [x x]"); assert when(s, 'g')[3.5] == when(s, 'd')[3.5] == 3.5      # 六连音把半拍分细了


def test_section_changes_feel():
    """过门改平再换回来；A 写的 A' 也算；写 None 就跟鼓型；长音按过换律动的地方不和后面叠"""
    s = song("A:2 D:1 A':2", feel='shuffle'); s.chords("A D", 'I7'); add(s, 'g', "[x x] [x x] [x x] [x x]", where='*'); add(s, 'x', "[1 2] [3 5] [3 2] 1 | [1 2] [3 5] [3 2] [3 2]", 'tenor_sax', 'lead').play('D', "[- 3] 2 1 .")
    s.feel('D', 'straight'); assert [s.feel_at(i) for i in range(5)] == ['shuffle'] * 2 + ['straight'] + ['shuffle'] * 2
    g = when(s, 'g'); assert (g[4.5], g[8.5], g[12.5]) == (4.67, 8.5, 12.67) and together(s) and not ledger.audit(s)
    s.feel('A:2', 'straight'); g = when(s, 'g'); assert (g[.5], g[4.5], g[12.5], g[16.5]) == (.67, 4.5, 12.67, 16.5)
    s = song("A:1 B:1", feel='shuffle'); s.chords("A B", 'I7'); add(s, 'd', groove('bo_diddley'), 'std', 'drums', where='*'); s.feel('B', None); assert (s.feel_at(0), s.feel_at(1)) == ('shuffle', 'straight')
    with pytest.raises(YueError): s.feel('A', 'shufle')
    with pytest.raises(YueError): s.feel('C', 'shuffle')


def test_drum_pattern_sets_the_feel_for_all():
    """鼓型和织体各带各的律动时，跟鼓"""
    s = song(tempo=100); s.chords('A', 'I7'); add(s, 'd', groove('shuffle'), 'std', 'drums'); add(s, 'g', comp('charleston')); add(s, 'b', "[1 1] [3 3] [5 5] [6 5]", 'fingered_bass', 'bass')
    assert comp('charleston').feel != 'shuffle' and s.feel_at(0) == 'shuffle' and together(s)


def test_swing_clash_looks_at_each_section():
    """只有一段错拍也要报；扫弦的末一根弦、第四个十六分不是后半拍"""
    load_all(); hits = lambda s: [h for r, hs in run(from_song(s), only={'swing_clash'}) for h in hs]
    for f in (None, 'shuffle'):
        s = song("A:12 D:2", feel='shuffle'); s.chords("A D", 'I7'); add(s, 'd', groove('shuffle'), 'std', 'drums').play('D', groove('bo_diddley')); add(s, 'g', "[x x] [x x] [x x] [x x]", where='*', feel=f)
        h = hits(s); assert len(h) == bool(f) and all(x.beat >= 48 for x in h)                                       # 吉他自己写了 feel：只有 D 段撞上
    s = song(form='A:4'); s.chords('A', 'I7'); add(s, 'd', groove('bo_diddley'), 'std', 'drums'); E_ = "(1 5 1' 3' 5' 1''){strum}"; add(s, 'g', f"[{E_} - - {E_}] [- - {E_} -] [- - {E_} -] [{E_} - . .]"); add(s, 'b', "[1 - - 5] [- - 1' -] [- - b7 -] [1 - . .]", 'fingered_bass', 'bass')
    assert not hits(s)


def test_written_together_sounds_together():
    """随手写的几轨节奏，律动怎么摇，写在同一刻的就响在同一刻，先写的先响"""
    import random
    cells = ['x', '.', '[x x]', '[. x]', '[x . x]', '[x x x]', '[x x x x]', '[x . . x]', '[. . x .]', '[x [x x x]]', '[x x x x x x]', '[x x x x x]']
    for seed in range(12):
        r = random.Random(seed); s = song('A:2 B:2', feel=r.choice(['swing_medium', 'swing_hard', 'swing=1.4', 'swing=60,grid=16']), seed=seed); s.chords('A B', 'I7')
        if seed % 3 == 0: s.feel('B', r.choice(['straight', 'swing=1.8']))
        g = lambda: ' | '.join(' '.join(r.choice(cells) for _ in range(4)) for _ in range(2))
        s.track('d', kit('std'), 'drums').play('*', {k: g() for k in ('kick', 'snare', 'hat')}); add(s, 'g', g(), where='*'); add(s, 'b', g().replace('x', '1'), 'fingered_bass', 'bass', where='*')
        assert together(s) and (seed % 4 or not ledger.audit(s)), seed
        for n in s.tracks: q = [t for _, t in sorted(when(s, n).items())]; assert all(b >= a - .011 for a, b in zip(q, q[1:])), (seed, n)
