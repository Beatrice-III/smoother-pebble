"""中间表示：所有指令最终都编译成 Note 列表。"""
from dataclasses import dataclass, field
import numpy as np

SR = 48000


@dataclass
class Note:
    t: float
    dur: float
    pitch: np.ndarray
    vel: float = 0.7
    gain: "np.ndarray|None" = None
    bright: "np.ndarray|None" = None
    tie: bool = False
    p: dict = field(default_factory=dict)


def curve(v):
    """标量或 [[t,v],...] → (k,2) float64"""
    if np.isscalar(v):
        return np.array([[0.0, float(v)]])
    a = np.asarray(v, dtype=np.float64)
    if a.ndim != 2 or a.shape[1] != 2:
        raise ValueError(f"曲线要写成 [[秒,值],...]，收到形状 {a.shape}")
    return a


def sample_curve(c, t):
    """在时间数组 t（秒）上取曲线值"""
    c = curve(c)
    return np.interp(t, c[:, 0], c[:, 1])


@dataclass
class SNote:
    """谱面音（还没演奏）。perform 把它变成 Note。"""
    beat: float              # 全曲绝对拍位（以四分音符为 1）
    beats: float             # 记谱时值（四分音符数）
    midi: float              # 音高；鼓组时为 GM 鼓键号
    vel: float = 0.7
    marks: list = field(default_factory=list)   # [(名字, [参数...])]，如 ("trill",[2.0])、("stacc",[])
    slur: bool = False       # 与下一音相连（不重新起音）
    glide: bool = False      # 滑到下一音
    stack: int = 0           # 同一起点和弦里的第几个音（从低到高，0 起）
    bar_beat: float = 0.0    # 在小节内的拍位（0 起，四分音符数）
    bar_len: float = 4.0     # 本小节长度（四分音符数）
    phrase: tuple = (0, 0.0) # (乐句序号, 在乐句中的位置 0..1)
    key: object = None       # 当时的调（theory.Key），邻音装饰用
    p: dict = field(default_factory=dict)
    dia: "int|None" = None    # 自然音级序号（C0=0，每个字母 +1）；和 midi 一起确定拼写
    meter: object = None     # meter.Meter
    inst: object = None      # instruments.Instr


class TempoMap:
    """拍 → 秒。points: [(拍, bpm)]，相邻点之间 bpm 随拍线性变化；holds: [(拍, 额外秒数)]（延长号）"""
    def __init__(self, points, holds=()):
        pts = sorted(points)
        if pts[0][0] > 0: pts.insert(0, (0.0, pts[0][1]))
        self.b = np.array([p[0] for p in pts], float); self.q = np.array([p[1] for p in pts], float)
        self.holds = sorted(holds)
        s = [0.0]
        for i in range(len(pts) - 1):
            s.append(s[-1] + self._seg(self.b[i + 1] - self.b[i], self.q[i], self.q[i + 1]))
        self.s = np.array(s)

    @staticmethod
    def _seg(db, q0, q1):
        if db <= 0: return 0.0
        return 60 * db / q0 if abs(q1 - q0) < 1e-9 else 60 * db / (q1 - q0) * np.log(q1 / q0)

    def bpm(self, beat): return float(np.interp(beat, self.b, self.q))

    def __call__(self, beat):
        if beat < 0: return beat * 60 / self.q[0]
        i = int(np.searchsorted(self.b, beat, side='right') - 1)
        t = self.s[i]
        if i + 1 < len(self.b):
            f = (beat - self.b[i]) / (self.b[i + 1] - self.b[i])
            t += self._seg(beat - self.b[i], self.q[i], self.q[i] + f * (self.q[i + 1] - self.q[i]))
        else:
            t += 60 * (beat - self.b[i]) / self.q[i]
        return float(t + sum(h for b, h in self.holds if b < beat - 1e-9))
