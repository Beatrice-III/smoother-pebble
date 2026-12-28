"""每件乐器都一样守的几条：写什么音高响什么音高，写多重响多重，写在拍上就在拍上响，写了不揉就不揉；录音包里的拨奏、跳弓、震音也一样查。量波形，不看代码。
全库逐音复查用 python -m yue.calibrate --check（几分钟）；这里每件乐器抽几个音。python tests/test_calib.py [乐器名 …]"""
import sys, warnings
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1])); sys.stdout.reconfigure(encoding='utf-8'); warnings.simplefilter('ignore')
import numpy as np
from scipy.signal import hilbert
from yue import *
from yue import calibrate as C, render as R
from yue.instruments import INSTR
from yue.ir import SR
from yue.sampler import _PROMPT, _SLOW, load_font

HAVE = {k: v[2] for k, v in C.presets(load_font()).items()}


def wave(x, m, art='', beats=2, lv='mf', human=.5):
    """照曲子里的样子奏一个长音 → (单声道波形, 拍点在第几个样本)"""
    s = Song('t', idiom='classical', key='C', form='A:2', tempo=60, human=human, level=lv); t = s.track('a', sf(x.name), 'lead', dry=True)
    s.build(); t.play('A', f"{note(m)}{art} {'- ' * (beats - 1)}{'. ' * (4 - beats)}| ."); return R.dry(s, t, R.performed(s, t)[1], -.1, 5 * SR).mean(1).astype(float), int(.1 * SR)


def note(m): return ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B'][m % 12] + str(m // 12 - 1)


def wobble(y, m):
    """长音中段的音高摆幅（±音分）：前四个分音各自滤出来，看解析信号的瞬时频率，按能量合成一条。快听不见的那几毫秒里相位乱跳，按能量算就不算数"""
    f0 = 440 * 2 ** ((m - 69) / 12); X = np.fft.rfft(y); f = np.fft.rfftfreq(len(y), 1 / SR); w = int(.03 * SR); num = den = 0
    for h in range(1, 5):
        z = hilbert(np.fft.irfft(X * np.exp(-.5 * ((f - h * f0) / min(.12 * f0 * h, .3 * f0)) ** 2), len(y))); p = np.unwrap(np.angle(z)); q = 1200 * np.log2(np.maximum((p[w:] - p[:-w]) * SR / (2 * np.pi * w) / (h * f0), .5))
        e = np.abs(z[w // 2:][:len(q)]) ** 2; num, den = num + np.convolve(q * e, np.ones(w), 'valid'), den + np.convolve(e, np.ones(w), 'valid')
    q = num / den; i = np.argsort(q); c = np.cumsum(den[i]) / den.sum(); return float(q[i[np.searchsorted(c, .97)]] - q[i[np.searchsorted(c, .03)]]) / 2


def run(names=()):
    bad = []; ins = [x for x in INSTR.values() if (x.bank, x.gm) in HAVE and (not names or x.name in names)]
    bad += [f"{x.name}：修正表里没有它，跑一遍 python -m yue.calibrate" for x in ins if sf(x.name)._table is None]
    bad += [f"{n} {note(m)}：{w}" for n, m, w in C.check([x.name for x in ins], levels=('pp', 'mf', 'ff'), quiet=True, arts=True)]
    def one(x):
        out = []
        for m in {x.best_lo, (x.best_lo + x.best_hi) // 2, x.best_hi}:
            if x.family in _PROMPT and x.gm not in _SLOW:
                y, a = wave(x, m); w = 480; e = np.sqrt((y[:len(y) // w * w].reshape(-1, w) ** 2).mean(1)); on = (np.argmax(e > .5 * np.percentile(e[:int(1.9 * SR / w)], 85)) * w - a) / SR
                if on > .08: out.append(f"{x.name} {note(m)}：写在拍上，{1000 * on:.0f} 毫秒后才响到离稳定音量 6 dB 以内")
            if sf(x.name)._solo:
                y, a = wave(x, m, '{novib}'); v = wobble(y[a + int(.35 * SR):a + int(1.7 * SR)], m)
                if v > 6: out.append(f"{x.name} {note(m)}：写了 novib，音高还在摆 ±{v:.0f} 音分")
                if x.vibrato:
                    y, a = wave(x, m, '{vib 5 30}', human=0); v = wobble(y[a + int(.7 * SR):a + int(1.7 * SR)], m)
                    if not 20 < v < 38: out.append(f"{x.name} {note(m)}：写了 vib 30 音分，实际 ±{v:.0f}")
        return out
    with ThreadPoolExecutor(4) as ex: bad += [q for r in ex.map(one, ins) for q in r]
    print('\n'.join(bad) or '全部通过'); print(f"{len(ins)} 件乐器，{len(bad)} 处不对"); return len(bad)


def test_calib(): assert run() == 0, "看上面打印的各行"


if __name__ == '__main__': sys.exit(run(sys.argv[1:]) > 0)
