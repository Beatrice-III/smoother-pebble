"""拍号：全系统只有这一处决定哪里是拍、哪里强。

Meter.parse("4/4")  "6/8"  "2+2+3/8"  "3+2/4"  "2/2"
位置一律用四分音符计（小节头 = 0）。
"""
import re
from dataclasses import dataclass
from functools import cached_property, lru_cache
from .grid import YueError

DEFAULT = {(5, 4): (3, 2), (7, 4): (4, 3), (8, 8): (3, 3, 2)}


@dataclass(frozen=True)
class Meter:
    num: int
    den: int
    groups: tuple        # 每一拍含几个分母单位：4/4 → (1,1,1,1)；6/8 → (3,3)；2+2+3/8 → (2,2,3)
    text: str

    @staticmethod
    @lru_cache(None)
    def parse(t):
        m = re.fullmatch(r"\s*(\d+(?:\+\d+)*)\s*/\s*(\d+)\s*", str(t))
        if not m: raise YueError(f"拍号“{t}”要写成 4/4、6/8 或 2+2+3/8")
        parts = tuple(int(x) for x in m[1].split('+')); num, den = sum(parts), int(m[2])
        if den not in (1, 2, 4, 8, 16, 32) or num < 1: raise YueError(f"拍号“{t}”的分母只能是 1 2 4 8 16 32")
        if den >= 8:
            if len(parts) > 1: g = parts
            elif num % 3 == 0 and num > 3: g = (3,) * (num // 3)
            elif num in (1, 2, 3, 4): g = (1,) * num if num < 4 else (2, 2)
            elif (num, den) == (8, 8): g = DEFAULT[8, 8]
            else: raise YueError(f"{t} 要写明分组，如 {({5: '3+2', 7: '2+2+3', 10: '3+3+2+2', 11: '2+2+3+2+2'}).get(num) or '+'.join(['2'] * ((num - 3) // 2) + ['3'] if num % 2 else ['2'] * (num // 2))}/{den}")
        else: g = (1,) * num
        return Meter(num, den, g, str(t).replace(' ', ''))

    @property
    def unit(self): return 4 / self.den                      # 分母单位等于几个四分音符
    @property
    def bar(self): return self.num * self.unit
    @property
    def compound(self): return self.den >= 8 and len(self.groups) > 1 and all(x == 3 for x in self.groups)
    @property
    def additive(self): return len(set(self.groups)) > 1

    @property
    def count(self):
        """位置里怎么数拍：(一小节几拍, 一拍几个四分音符)。复拍子按附点拍（6/8 是 2 拍），其余按分母（3/2 是 3 拍，2+2+3/8 是 7 拍）"""
        n = len(self.groups) if self.compound else self.num; return n, self.bar / n

    @cached_property
    def beats(self):
        """每一拍的起点"""
        out, a = [], 0
        for g in self.groups: out.append(a * self.unit); a += g
        return tuple(out)

    @cached_property
    def heads(self):
        """小节内的次强拍（不含小节头）"""
        n = len(self.groups)
        if self.additive: return self.beats[1:]              # 加法拍：每组头都重
        if '+' in self.text and self.den <= 4:
            a, out = 0, []
            for g in self.text.split('/')[0].split('+')[:-1]: a += int(g); out.append(a * self.unit)
            return tuple(out)
        if (self.num, self.den) in DEFAULT and self.den <= 4: return (DEFAULT[self.num, self.den][0] * self.unit,)
        return (self.beats[n // 2],) if n % 2 == 0 and n >= 4 or (self.compound and n == 2) else (self.beats[3], self.beats[6]) if self.compound and n == 9 else ()

    def strength(self, pos):
        """0 小节头  1 次强拍  2 其他拍  3 拍内主要划分  4 更细  5 不在网格上（连音内部）"""
        e = 1e-4; pos = pos % self.bar if pos >= self.bar else pos
        if pos < e or self.bar - pos < e: return 0
        if any(abs(pos - h) < e for h in self.heads): return 1
        if any(abs(pos - b) < e for b in self.beats): return 2
        q = pos / self.unit
        if len(self.groups) and max(self.groups) > 1:        # 拍内以分母单位划分（6/8 的八分）
            if abs(q - round(q)) < e: return 3
            return 4 if abs(2 * q - round(2 * q)) < e or abs(4 * q - round(4 * q)) < e else 5
        for k, s in ((2, 3), (4, 4), (8, 4)):
            if abs(k * q - round(k * q)) < e: return s
        return 5

    def weight(self, pos): return (1.0, .72, .5, .28, .12, .2)[self.strength(pos)]

    def cells(self, n):
        """一小节写 n 格是否自然：拍数的约数或整倍数；复拍子另许按分母单位"""
        if n != int(n): return False
        n = int(n); b = len(self.groups); ok = {1, self.num}
        if not self.additive:
            ok |= {d for d in range(1, b + 1) if b % d == 0} | {b * k for k in ((1, 2, 4, 8) if not self.compound else (1, 3, 6, 12))}
            if not self.compound: ok |= {b * 3, b * 6}
        ok |= {self.num * k for k in (1, 2, 4, 8)}
        return n in ok

    def hint(self): return f"{self.num} 格" + (f"或 {len(self.groups)} 格" if self.compound else "")


NOTE_LEN = {'w': 4, 'h': 2, 'q': 1, 'e': .5, 's': .25}


def bpm(v):
    """速度 → 每分钟四分音符数。裸数字 = 四分音符；"q.=60" 附点四分；"h=72"、"e=120" """
    if isinstance(v, (int, float)): return float(v)
    m = re.fullmatch(r"\s*(?:([whqes])(\.?)\s*=\s*)?(\d+(?:\.\d+)?)\s*", str(v))
    if not m: raise YueError(f"速度“{v}”认不出，写成 92、\"q.=60\"（附点四分）、\"h=72\"、\"88>60\"（渐变）")
    return float(m[3]) * (NOTE_LEN[m[1]] * (1.5 if m[2] else 1) if m[1] else 1)
