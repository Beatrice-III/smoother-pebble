"""乐：用代码写曲。from yue import * 之后直接写谱。"""
import importlib
import os
for _k, _v in dict(OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", MKL_NUM_THREADS="1", NUMBA_NUM_THREADS="4").items(): os.environ.setdefault(_k, _v)   # 省内存

_CORE = {'P': 'grid', 'YueError': 'grid', 'euclid': 'grid', 'Song': 'song', 'at': 'song',
         'E': 'render', 'Clip': 'render', 'Fn': 'render'}


def __getattr__(name):
    if name == 'gen': return importlib.import_module('.gen', __name__)
    if name in _CORE: return getattr(importlib.import_module('.' + _CORE[name], __name__), name)
    raise AttributeError(name)


def _lazy(mod, name):
    def f(*a, **k): return getattr(importlib.import_module('.' + mod, __name__), name)(*a, **k)
    f.__name__ = name
    return f


sf = _lazy('sampler', 'sf')            # 采样乐器：sf("violin")
synth = _lazy('synth', 'synth')        # 合成器：synth("pad_warm", cutoff=900)
kit = _lazy('kit', 'kit')              # 鼓组：kit("808")
groove = _lazy('kit', 'groove')        # 鼓型：groove("boom_bap")
comp = _lazy('kit', 'comp')            # 伴奏织体：comp("alberti")
prog = _lazy('kit', 'prog')            # 和弦进行：prog("axis")
__all__ = ['P', 'YueError', 'euclid', 'Song', 'at', 'E', 'gen', 'Clip', 'Fn', 'sf', 'synth', 'kit', 'groove', 'comp', 'prog']


class _Pkg(type(importlib)):
    """synth、kit 既是子模块又是指令；导入子模块时不让它盖掉指令"""
    def __setattr__(self, k, v):
        if k in ('synth', 'kit') and isinstance(v, type(importlib)): return
        super().__setattr__(k, v)


import sys as _s
_s.modules[__name__].__class__ = _Pkg
