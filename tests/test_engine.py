"""引擎与文档：核心语义、例子过谱面关、文档里的每个写法都真的能用、命令行的退出码。整首渲染不在这里跑（慢），见 .github/workflows。"""
import json, os, re, subprocess, sys
from pathlib import Path
import pytest

ROOT = Path(__file__).parents[1]; sys.path.insert(0, str(ROOT)); os.chdir(ROOT)
from yue import *                                        # noqa: E402,F403
from yue.grid import YueError                            # noqa: E402
from yue.meter import Meter                              # noqa: E402

DOCS = [ROOT / 'AGENTS.md', ROOT / 'README.md', *sorted((ROOT / 'docs').glob('*.md'))]
LANG = (ROOT / 'docs' / 'language.md').read_text(encoding='utf-8')


def run(*a):
    return subprocess.run([sys.executable, '-m', *a], capture_output=True, text=True, encoding='utf-8', cwd=ROOT, env={**os.environ, 'PYTHONIOENCODING': 'utf-8'})


def new(**k): return Song('t', **{**dict(idiom='pop', key='C', form='A:4', human=0), **k})
def notes(grid, chords=None, play={}, song={}, **tr):
    s = new(**song)
    if chords: s.chords('A', chords)
    return s.track('a', sf('piano'), **{**dict(role='lead', at='C4'), **tr}).play('A', grid, **play).snotes()


def test_selftest():
    r = run('yue.selftest'); assert r.returncode == 0, r.stdout + r.stderr


def test_beats_in_a_position():
    """位置里的拍：复拍子按附点拍，其余按分母；小数是一拍的几成，.33 .67 恰好落在附点拍的第二、三个八分上"""
    at = lambda m, w: new(meter=m).pos(w)[0] % Meter.parse(m).bar
    for m, w, b in [("4/4", "A:1.4.5", 3.5), ("3/2", "A:1.3", 4), ("2+2+3/8", "A:1.7", 3), ("6/8", "A:1.2", 1.5), ("6/8", "A:1.2.33", 2), ("6/8", "A:1.2.67", 2.5), ("12/8", "A:1.4.667", 5.5), ("6/8", "A:1.1.5", .75), ("4/4", "A:1.1.3", .3)]: assert abs(at(m, w) - b) < 1e-9, (m, w)
    with pytest.raises(YueError, match=r"A:1\.2\.67"): new(meter="6/8").pos("A:1.6")
    s = new(meter="6/8"); s.hold("A:1.2.67", .5); s.build(); a, b = s.tm(2.5), s.tm(3); s.track("p", sf("piano"), "lead", at="C4").play("A", "1 - - 3 2 1"); assert s.where(2.5).endswith("第 2.67 拍") and abs(b - a - .5 - 30 / 100) < 1e-6      # 停在写着的那个八分上，不提前半步


# —— 例子与命令行 ——
@pytest.mark.parametrize('f', sorted((ROOT / 'examples').glob('*.py')), ids=lambda f: f.stem)
def test_example_passes_score_gate(f):
    r = run('yue', 'check', str(f)); assert r.returncode == 0, r.stdout + r.stderr


def test_command_line(tmp_path):
    b = json.loads(re.search(r'```json\n(.*?)```', (ROOT / 'docs' / 'brief.md').read_text(encoding='utf-8'), re.S)[1])
    src = tmp_path / 'x.brief.json'; src.write_text(json.dumps(b, ensure_ascii=False), encoding='utf-8'); py = tmp_path / 'x.py'
    assert run('yue', 'new', str(src), str(py)).returncode == 0
    r = run('yue', 'check', str(py)); assert r.returncode in (1, 2), '空骨架不该通过'
    py.write_text(py.read_text(encoding='utf-8') + '\ns.track("a", sf("piano"), "lead").play("A", "1 2 3")\n', encoding='utf-8')
    r = run('yue', 'check', str(py)); assert r.returncode == 2 and '分不匀' in r.stdout, r.stdout
    del b['feel']; src.write_text(json.dumps(b, ensure_ascii=False), encoding='utf-8')
    r = run('yue', 'new', str(src), str(tmp_path / 'y.py')); assert r.returncode == 2 and 'feel' in r.stdout
    r = run('yue', 'find', 'blues', 'raga marwa', 'E.filter').stdout; assert '布鲁斯' in r and '特征句' in r and 'cutoff' in r
    r = run('yue', 'rules', 'jazz'); assert r.returncode == 0 and '[必须]' in r.stdout and 'cn_pian' not in r.stdout
    assert run('yue', 'check', str(py), 'b').returncode == 2


# —— 输入、报告与 view ——
def D(**k):
    d = dict(idiom=['classical', '例'], tempo=[100, '例'], meter=['4/4', '例'], key=['C', '例'], form=['A:4', '例'], forces=[['钢琴'], '例']); d.update({a: [v, '例'] for a, v in k.items()}); return d
def brief(d, **k): return dict(dict(use='听', length=9.6, feel='静', avoid=[], derived=d), **k)


def test_brief_sections_and_avoid():
    from yue.brief import check, split
    check(brief(D(tempo='60 B=120', meter='4/4 B=2/4', form='A:4 B:8'), length=24)); assert split('q.=60 B=88>60') == ('q.=60', {'B': '88>60'})
    with pytest.raises(YueError) as e: check(brief(D(form='A:9')))
    assert '按段写明' in str(e.value)
    with pytest.raises(YueError): check(brief(D(tempo='60 Z=80')))
    check(brief(D(form='A:9')), written=True)                                                       # 谱写好以后不再估
    check(brief(D(), avoid=['像流行钢琴曲']))
    for a, f in (('钢琴', ['钢琴']), ('吉他', ['木吉他']), ('鼓声', ['鼓组']), ('弦乐', ['弦乐铺底'])):
        with pytest.raises(YueError): check(brief(D(forces=f), avoid=[a]))


def test_view_and_report_say_what_is_there():
    from yue.build import facts, landed, score_gate, summary
    from yue.view import view
    s = new(form="A:2 B:2 A':2", tempo=60); s.tempo('B', 90); s.meter('B', '3/4'); s.chords('*', 'I'); a = s.track('hi', sf('violin'), 'lead', at='C5'); a.play('A', '3 - 4 - | 5 - - -').play('B', '1 2 3'); s.track('lo', sf('cello'), 'bass', at='C3').play('*', '1')
    t = view(s, 'A:1'); assert '=根' in t and 'E5=三·大三' in t and 'F5=外·纯四' in t and '1.5=' in t, t
    f = facts(s); assert f == dict(tempo="每分钟四分音符数，A 60，B 90，A′ 60", meter="A 4/4，B 3/4，A′ 4/4")
    from yue.rules import load_all; load_all()
    from yue.rules.form import parse_plan
    s = new(idiom='chinese', key='D 徵', form='A:4'); ps = parse_plan('a2:1 b2:5')[0]; assert landed(s, 'A', ps[0], ps) == '落在 D（1=G 的 5）' and landed(s, 'A', ps[1], ps) == '落在 A（1=G 的 2）'
    s = new(form='A:8'); s.track('v', sf('piano'), 'lead', at='C4').play('A', '1{v .5}~ 1 ' * 2); x = score_gate(s); assert '--all' in summary(s, x) and '--all' not in summary(s, x, True)


# —— 文档与程序一致 ——
def test_language_example():
    g = {}; exec(re.search(r'```python\n(.*?)```', LANG, re.S)[1], g)
    from yue.build import score_gate, summary
    x = score_gate(g['s']); assert x['ok'], summary(g['s'], x)


def test_links_and_files():
    for d in DOCS:
        t = d.read_text(encoding='utf-8')
        for link in re.findall(r'\]\((?!http)([^)#]+)\)', t): assert (d.parent / link).exists(), f'{d.name} → {link}'
    for p in re.findall(r'`((?:docs|knowledge|examples|yue|tests)/[\w./*]+)`', (ROOT / 'AGENTS.md').read_text(encoding='utf-8')): assert list(ROOT.glob(p)), p


def test_readme_score_passes(tmp_path):
    p = tmp_path / 'x.py'; p.write_text(re.search(r'```python\n(.*?)```', (ROOT / 'README.md').read_text(encoding='utf-8'), re.S)[1], encoding='utf-8'); r = run('yue', 'check', str(p)); assert r.returncode == 0, r.stdout + r.stderr


def test_generated_docs_are_current():
    from yue.docsgen import claims, rules, synth, words
    for n, f in (('words', words), ('claims', claims), ('rules', rules), ('synth', synth)): assert (ROOT / 'docs' / f'{n}.md').read_text(encoding='utf-8') == f(), f'docs/{n}.md 过时了：python -m yue words'
    from yue.credits import FILE, page
    assert FILE.read_text(encoding='utf-8') == page(), '声音来源.md 过时了：python -m yue words'


def test_signatures_match():
    import inspect
    from yue.song import Track
    sig = lambda name: set(re.findall(r'(\w+)=', re.search(r'```\n(?:.*\n)?' + name + r'\((.*?)\)\n', LANG, re.S)[1]))       # 代码框里写的签名
    assert sig('Song') <= set(inspect.signature(Song.__init__).parameters)
    assert {p for p in inspect.signature(Song.__init__).parameters} - {'self', 'title'} <= sig('Song') | {'idiom'}
    assert {p for p in inspect.signature(Track.__init__).parameters} - {'self', 'song', 'name', 'source', 'role', 'lo'} <= sig(r't = s\.track')
    assert {p for p, v in inspect.signature(Track.play).parameters.items() if v.kind is v.KEYWORD_ONLY} <= sig(r't\.play')


def test_methods_exist():
    sec = LANG[LANG.index('## 5 P'):LANG.index('## 6 ')]
    for m in set(re.findall(r'`\.([a-z]+)\(', sec)): assert hasattr(P, m), m
    for m in set(re.findall(r'gen\.([a-z]+)', sec)): assert hasattr(gen, m), m
    from yue import sets
    for m in set(re.findall(r'sets\.(\w+)', sec)): assert hasattr(sets, m), m


@pytest.mark.parametrize('g', ['1 [- 2] 3 -', '1 2 3 4 | %', '[1 2 3]@2 4 5', '1*4', '1(3,8)', '1(3,8,2)', '<1 5> 2 3 4', '1? 2 3 4', '1?0.3 2 3 4', "1 #4 b7 5'", "8 9 5, 1''", '5!~ 6 3{trill 2; vib 5 30} 4{+30c}',
                               '1{v .8} 2{late 15} 3 4', '[2 3 5]~ 4 5 6', '(1 3 5)! - - -', 'F#4 1 2 3', '1/ 5 . .', '1 2 || 3 4', ". . 1' - | - - 7 - | 1' - - - | .", '1{mordent_up} 2{mordent_down} 3{turn_up} 4{turn_down}'])
def test_grid_forms(g): assert notes(g)


@pytest.mark.parametrize('c', 'I/3 V7/7 I64 V65 V43 V42 IV/^5 Iadd6 V7/V viio7/ii It6 Fr6 Ger6 N6 Dm9 C/E F#7b9 {0,1,4,6} T3{0,1,4,6} bIII bVI bVII'.split())
def test_chord_forms(c): assert notes('x', c, role='chords', at='C3')


@pytest.mark.parametrize('v', re.search(r'\*\*voicing\*\*：`([^`]+)`', LANG)[1].split() + ['upper:II'])
def test_voicings(v): assert notes('x', 'ii7' if v == 'so_what' else 'V7', role='chords', at='C3', voicing=v)


@pytest.mark.parametrize('k,g', [('C 宫', '1 2 3 5 6 .'), ('C 商', '1 2 4 5 7 .'), ('C 角', '1 3 4 6 7 .'), ('C 徵', '1 2 4 5 6 .'), ('C 羽', '1 3 4 5 7 .'), ('D 清乐', '1 2 3 4 5 6'), ('D 雅乐', '1 2 3 4 5 6'), ('D 燕乐', '1 2 3 4 5 6'),
                                 ('1=D', '1 2 3 4 5 6'), ('D rast', '1 2 3 4 5 6'), ('C 19edo', '1 2 3 4 5 6'), ('C slendro', '1 2 3 5 6 .'), ('C steps:0,2,3,6,7', '1 2 3 4 5 .'), ('C cents:0,204,386,498,702,884,1088', '1 2 3 4 5 6')])
def test_keys(k, g): assert len(notes(g, song=dict(key=k, meter='6/4'))) == 4 * sum(x != '.' for x in g.split())


@pytest.mark.parametrize('t', ['just', 'pythagorean', 'meantone', 'werckmeister', 'kirnberger', 'vallotti', '19edo', 'cents:0,112,204,316,386,498,590,702,814,884,1018,1088'])
def test_tunings(t): assert abs(notes('3', song=dict(tuning=t))[0].midi - 64) < .5


@pytest.mark.parametrize('ly,g', [('月 亮 出 来', '1 2~ 3 4 | 5 - - .'), ('月亮 _ 出来', '1 2 3 4 | 5 - - .'), ('花儿 开 了 呀 啊', '1 2 3 4 | 5 - - .'), ('行:hang2 路 我:ngo5 走 啊', '1 2 3 4 | 5 - - .'), ('a- ˈgain and a- ˈgain', '1 2 3 4 | 5 - - .')])
def test_lyrics(ly, g): assert notes(g, play=dict(lyrics=ly), song=dict(form='A:2'), role='voice')


@pytest.mark.parametrize('f,say', [(lambda: notes('0 1 2 3'), '0 不是音级'), (lambda: notes('b7 1 2 3', song=dict(key='A minor')), '已经是降的'), (lambda: notes('2 1 3 4', song=dict(key='D 羽')), '没有第 2 级'), (lambda: notes('x', 'I6'), 'Iadd6'),
                                   (lambda: notes('1 2 3 4 5'), '分不匀'), (lambda: new(meter='7/8'), '分组'), (lambda: notes('1 2 3 4 | 5 - - .', play=dict(lyrics='月 亮'), song=dict(form='A:2')), '对不上'), (lambda: Song('t'), '语汇'),
                                   (lambda: notes(P('1 2 3 4').by('P5').up(1)), '次序'), (lambda: E.reverb(decay=at('A=1 A.end=3')), '不能随时间变'), (lambda: new(form='end:4'), '位置词'), (lambda: new().allow('parallel_perfect', 'A', ''), '')])
def test_mistakes_are_reported(f, say):
    with pytest.raises(YueError) as e: f()
    assert say in str(e.value)


def test_breath():
    s = new(form='A:2'); t = s.track('ob', sf('oboe'), 'lead', at='C5'); t.play('A', "5 6 5{breath} [3 4] | [5 4 3]~{换气} 1 2 -"); ph = [n.phrase[0] for n in t.snotes()]
    assert ph == [0, 0, 0, 1, 1, 1, 1, 1, 2, 2] and [n.slur for n in t.snotes()][5:8] == [True, True, False]
    from yue.render import performed
    ns = performed(s, t)[1]; assert ns[3].t - ns[2].t - ns[2].dur > .1                                       # 真的让出了一口气
    for g in ('5{breath}~ 6 5 4', '5/{气口} 6 5 4'):
        with pytest.raises(YueError): notes(g)
    with pytest.raises(YueError): P('5 6').mark('breath')
    assert [e.slur for e in P('5 6{breath} 5 4').slur().query(0)] == [True, False, True, False]


def test_markov_skips_leading_tie(): assert gen.markov(P('- 1 2 3 | 5 3 2 1'), bars=2).query(0)


def test_claim_lines():
    """主张里写轨名：这一段是单音就能核对，别处有双音不要紧；有双音说清在哪"""
    from yue.rules import core; core.load_all()
    two = "(1 3) (2 4) (3 5) (1 3)"; g = dict(key='C', form='A:4', claims=[('tune', 'A:1-2', '1 1 5 5 | 6 6 5 -', 'v')])
    assert not any(h for _, _, h in core.run_claims(core.snippet({**g, 'v': f'1 1 5 5 | 6 6 5 - | {two} | {two}'})))
    with pytest.raises(YueError) as e: core.run_claims(core.snippet({**g, 'v': f'(1 3) 1 5 5 | 6 6 5 - | {two} | {two}'}))
    assert '第 1 小节' in str(e.value) and '双音' in str(e.value)
    with pytest.raises(YueError) as e: core.run_claims(core.snippet({**g, 'w': two}))
    assert '不存在' in str(e.value)


@pytest.mark.parametrize('word,want', [('八位机', '移位寄存器'), ('chiptune', '占空比'), ('红白机', '四个声道'), ('大乐队', 'big_band'), ('华尔兹', 'waltz_viennese'), ('华尔兹', 'waltz_oompah')])
def test_find_knows_what_people_call_it(word, want):
    from yue.docsgen import lookup
    assert want in lookup(word)


def test_low_h0_is_spelled_in_its_own_octave():
    """h0' h0, h0,,：音名跟着八度走，view 和谱上都不会拼成一长串升降号"""
    from yue.view import nm, view
    got = lambda g, **k: [nm(n.midi, n.dia) for n in notes(g, **k) if n.beat < 4]
    assert got("h0' h0, h0,, h1'", chords='IV', song=dict(key='A')) == ['D5', 'D3', 'D2', 'D5'] and got("h0, #h0' h0 .", chords='bVI', song=dict(key='C')) == ['Ab3', 'A5', 'Ab4']
    s = new(meter='3/4', key='E minor', form='A:2'); s.chords('A', 'i | V7/3'); s.track('p', sf('piano'), 'chords', at='E3').play('A', comp('waltz_oompah')); assert not re.search('bb|##', view(s, 'A'))


def test_said_in_docs():
    s = new(form="A:4 A':4 A'':4"); s.key('A:3-4', 'G'); s.key("A'", 'F'); s.build(); assert [k.tonic for k in s.keys] == list('CCGG' 'FFFF' 'CCGG')          # A'' 继承 A，连同转调
    s = new(form='A:4'); s.fit('end', 10); s.build(); assert abs(s.tm(16) - 10) < 1e-6
    v = [n.vel for n in notes('1 1 1 1', play=dict(dyn='p | mf | mf>p | p<mf'))]; assert v[:8] == [.38] * 4 + [.62] * 4 and v[8] > v[9] > v[10] > v[11] > v[12] < v[13] < v[15]      # 单写一个力度整格不动，写了 < > 才滑
    a, b = notes('6')[0], notes('6', song=dict(a4=415))[0]; assert a.midi == b.midi == 69
