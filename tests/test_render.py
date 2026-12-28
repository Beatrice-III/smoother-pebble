"""渲染这一层守的约定：滚奏跟着渐变走、同一位奏者坐在一处、量的时刻按真正响起的一刻、只渲一段不崩、机器的毛病不赖谱子、响度够不着就直说"""
import errno, subprocess, sys
from pathlib import Path
import numpy as np
import pytest
sys.path.insert(0, str(Path(__file__).parents[1]))
from yue import *
from yue import __main__ as cli, env, ledger, measure as M, render as R
from yue.instruments import INSTR
from yue.ir import SR
from yue.perform import ARTS, misfit
from yue.sampler import load_font


def song(form='A:2', **k): return Song('t', form=form, **{'idiom': 'classical', 'key': 'C', 'tempo': 60, 'human': .5, **k})


# —— 滚奏 ——
@pytest.mark.parametrize('art', ['roll', 'tremolo', 'lunzhi', 'yaozhi'])
def test_restruck_notes_follow_the_hairpin(art):
    """全部一敲、一拨就衰减的乐器：长音写了反复起音的奏法，dyn 的 < > 就要一下一下走出来"""
    for x in INSTR.values():
        if x.sustain or not x.touch or x.gm < 0 or x.gm >= 113 or (x.bank, x.gm) not in load_font().presets or misfit([(art, [])], x): continue
        for dyn, want in (('ff>p | p', -14.4), ('p<ff | ff', 14.4)):
            s = song(); t = s.track('a', sf(x.name), 'lead').play('A', '1{' + art + '} - - - | .', dyn=dyn); v = [n.vel for n in R.performed(s, t)[1]]; k = max(1, len(v) // 6)
            d = 40 * np.log10(np.mean(v[-k:]) / np.mean(v[:k])); assert d / want > .6, (x.name, art, dyn, round(d, 1))
            assert not ledger.audit(s), (x.name, art)


def test_roll_is_heard():
    s = song(human=0); t = s.track('a', sf('timpani'), 'bass', at='C3').play('A', '1{roll} - - - | .', dyn='ff>p | p'); x = R.dry(s, t, R.performed(s, t)[1], 0, 5 * SR)
    L = [10 * np.log10((x[int((i + .1) * SR):int((i + .9) * SR)] ** 2).mean()) for i in range(4)]; assert L[0] - L[3] > 5 and np.all(np.diff(L) < 0), L


# —— 一位奏者 ——
def test_one_player_one_seat():
    def go(**k):
        s = song(tempo=120, human=0); s.track('rh', sf('piano'), 'lead', **k).play('A', 'C4 D4 E4 F4 | G4 - - -'); s.track('lh', sf('piano'), 'counter', **k).play('A', 'C4 D4 E4 F4 | G4 - - -'); s.track('v', sf('violin'), 'pad').play('A', 'C5 - - - | - - - -')
        s.build(); return s, R.seats(s, R.idioms.get('classical')['roles'])
    s, seat = go(player='钢琴'); assert seat['rh'] == seat['lh'] == ('lead', 'lead') and 'v' not in seat
    i = R.render(s, tracks=['lh'], quiet=True, master=False)[1]['lh']; j = R.render(s, tracks=['rh'], quiet=True, master=False)[1]['rh']; assert abs(i['lufs'] - j['lufs']) < .6 and i['pan'] == j['pan'] == 0
    assert go()[1] == {}                                                      # 没说是同一个人的，还是各按各的角色


# —— 按真正响起的一刻量 ——
def test_late_swing_is_not_silence():
    """慢速大摇摆再拖后，后半拍比谱面晚 0.17 秒才响：不能说它没响"""
    from yue.rules import AUDIO_RULES, from_song, load_all
    load_all(); s = song('A:3', idiom='jazz', tempo=66, feel='swing_medium'); s.track('sax', sf('tenor_sax'), 'lead', at='C4', late=18, dry=True).play('A', ". . . . | . [. #4'] - - | 3' - . .")
    mix, info = R.render(s, quiet=True); au = R.audio_view(s, mix, info, from_song(s)); assert not list(AUDIO_RULES['note_unheard'].fn(au))
    late = [au.onset('sax', b) + au.t0 - s.tm(b) for b in (5.5,)]; assert late[0] > .1, late
    k = int((au.onset('sax', 5.5) - .02) * SR); mix[k:k + SR // 2] = 0; assert list(AUDIO_RULES['note_unheard'].fn(R.audio_view(s, mix, info, from_song(s))))      # 真的没响还得查出来


# —— 只渲一段 ——
def test_draft_from_the_middle():
    for seed in range(8):
        s = song('A:4', tempo=120, human=1, seed=seed); s.track('a', sf('violin'), 'lead').play('A', '1 2 3 4'); s.track('k', sf('piano'), 'chords').play('A', '(1 3 5) - 1 -'); s.track('d', kit('std'), 'drums').play('A', dict(kick='X...', hat='x x x x'))
        x, _ = R.render(s, sections='A:3', quiet=True, master=False); assert len(x) > SR and np.isfinite(x).all()


def test_sidechain_does_not_need_to_be_asked_for():
    """只渲贝斯，贝斯的侧链是底鼓：底鼓照样触发，只是不进混音；这一段里底鼓不响就没有动作；两条轨互相让也行"""
    s = song('A:2 B:2', idiom='electronic', tempo=120, human=0); s.track('bass', synth('acid'), 'bass', at='E1', fx=[E.duck(side='kick')]).play('*', '1 1 1 1'); s.track('kick', kit('909'), 'drums').play('A', {'kick': 'X...X...X...X...'})
    go = lambda s, **k: R.render(s, quiet=True, master=False, **k)[1]; both = go(s, tracks=['kick', 'bass'])['bass']['fx'][0]['gr99']; i = go(s, tracks=['bass']); assert set(i) == {'bass', '_'} and i['bass']['fx'][0]['gr99'] == both > 3
    assert go(s, tracks=['bass'], sections='B')['bass']['fx'][0]['gr99'] < .1
    s = song('A:1', idiom='electronic', human=0); s.track('a', synth('pluck'), 'chords', fx=[E.duck(side='b')]).play('A', '1 3 5 3'); s.track('b', synth('pad_warm'), 'pad', fx=[E.duck(side='a')]).play('A', '1 - - -'); assert set(go(s)) == {'a', 'b', '_'}


def test_bus_gain_can_move():
    """总线的 gain 也能写成曲线；越界、位置写错在 check 时就报，不等渲染"""
    from yue.build import score_gate
    def go(g): s = song('A:4', idiom='pop', tempo=120, human=0); s.bus('b', gain=g); s.track('a', sf('piano'), 'lead', out='b', send={'room': -80}).play('A', '1 1 1 1'); return s
    x, _ = R.render(go(at('A=0 A:3=0 A:3=-30')), quiet=True, master=False); e = lambda a, b: 10 * np.log10((x[int(a * SR):int(b * SR)] ** 2).mean()); assert 25 < e(1, 3) - e(6, 8) < 35
    for g, why in ((60, '越界'), (at('A=0 A.end=60'), '越界'), (at('A:9=0 A.end=0'), '只有 4 小节')):
        with pytest.raises(YueError, match=why): score_gate(go(g))


def test_sudden_stop_is_not_cut_off():
    x = np.zeros((4 * SR, 2), np.float32); s = np.sin(np.arange(SR) * .06)[:, None] * .5; x[:SR] = s; assert R._trim(x)[1] < -60              # 自己停下的
    x[:] = np.sin(np.arange(4 * SR) * .06)[:, None] * np.exp(-np.arange(4 * SR) / SR)[:, None] * .5; assert R._trim(x)[1] > -50          # 还响着就到头了


def test_empty_send_is_dry():
    def tail(**k): s = song('A:2', idiom='pop', tempo=120, human=0); s.track('a', sf('trumpet'), 'lead', **k).play('A', '1{stacc} . . . | . . . .'); x, _ = R.render(s, master=False, quiet=True); return float(np.abs(x[int(1.0 * SR):]).max(initial=0))
    wet, none, dry = tail(), tail(send={}), tail(dry=True); assert none < wet * .05 and dry < wet * .05, (wet, none, dry)


def test_gated_reverb_is_the_drum():
    """混响后面接门：一收就切，是鼓声，不算湿声；没有门、门在混响前面的照旧算"""
    from yue.rules import AUDIO_RULES, load_all
    load_all(); rev, gate = E.reverb(decay=3, mix=1), E.gate(side='sn', threshold=-34, range=70, hold=170, release=35)
    for ch, wet in (([rev], 1), ([rev, gate], 0), ([gate, rev], 1)):
        s = song('A:2', idiom='pop', tempo=100, human=0); s.bus('big', *ch); s.track('sn', kit('909'), 'drums', send={'big': 2}).play('A', {'snare': '....X......X....'}); mix, info = R.render(s, quiet=True); assert len(list(AUDIO_RULES['too_wet'].fn(R.audio_view(s, mix, info)))) == wet, [f.name for f in ch]


def test_out_is_checked_first(tmp_path, monkeypatch, capsys):
    p = tmp_path / 'x.py'; p.write_text("from yue import *\ns = Song('t', idiom='pop', key='C', form='A:1')\ns.track('a', sf('piano'), 'lead').play('A', '1 2 3 4')\n", encoding='utf-8')
    monkeypatch.setattr(R, 'render', lambda *a, **k: pytest.fail('还没查文件名就开始渲染')); monkeypatch.setattr(sys, 'argv', ['yue', 'draft', str(p), '--out', str(tmp_path / 'abc')])
    with pytest.raises(SystemExit) as e: cli.main()
    assert e.value.code == 2 and '.wav' in capsys.readouterr().out


# —— 机器的毛病 ——
SICK = {'MemoryError()': 4, 'np.core._exceptions._ArrayMemoryError((9, 9), np.dtype(float))': 4, 'OSError(22, "页面文件太小", "x.dll", 1455)': 4, 'ImportError("DLL load failed while importing _x")': 4, 'OSError(28, "No space left on device")': 4,
        'subprocess.CalledProcessError(3221225477, ["ffmpeg"])': 4, 'ValueError("谱子写错")': 2, 'FileNotFoundError(2, "没有这个采样", "a.wav")': 2}


@pytest.mark.parametrize('what', SICK)
def test_machine_faults_are_not_the_score(what, tmp_path, monkeypatch, capsys):
    p = tmp_path / 'x.py'; p.write_text(f"import subprocess, warnings; warnings.simplefilter('ignore')\nimport numpy as np\nraise {what}\n", encoding='utf-8'); monkeypatch.setattr(sys, 'argv', ['yue', 'check', str(p)])
    with pytest.raises(SystemExit) as e: cli.main()
    out = capsys.readouterr().out; assert e.value.code == SICK[what], out
    assert ('谱子不用改' in out) == (SICK[what] == 4)


# —— 响度 ——
def test_target_out_of_reach_says_so():
    from yue.fx import master
    g = np.random.default_rng(0); x = g.standard_normal((6 * SR, 2)).astype(np.float32) * .01; x[::SR // 4] = .9; x[1::SR // 4] = -.9      # 又尖又薄：推不响
    y, r = master(x, SR, lufs=-9.0, chain='transparent'); L = M.lufs(y); assert L < -9.5 and '-9 LUFS 达不到' in r['note'] and f'{L:.1f}' in r['note'] and f'差 {-9 - L:.1f} dB' in r['note'], r
    y, r = master(np.tanh(x * 0 + g.standard_normal((6 * SR, 2)).astype(np.float32) * .1), SR, lufs=-20.0, chain='transparent'); assert r['note'] == '响度达标'
