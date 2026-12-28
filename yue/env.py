"""与机器有关的几件事都在这里：缓存放哪、ffmpeg 与 MuseScore 在哪、一次只渲染一首。

环境变量（都可以不设）：
  YUE_CACHE      缓存目录，默认是当前目录下的 work/cache；总量超过 1.5 GB 时删最久没用的
  YUE_FFMPEG     ffmpeg 可执行文件；不设就用 PATH 里的，再没有就用 imageio-ffmpeg 自带的
  YUE_MUSESCORE  MuseScore 4 可执行文件；不设就在 PATH 和各系统的默认安装位置里找，没有也不影响 MIDI 和 MusicXML
"""
import errno, os, re, shutil, subprocess, sys, tempfile, time
from functools import lru_cache
from pathlib import Path

CACHE_LIMIT = 1.5 * 2 ** 30


class EnvFault(RuntimeError):
    """机器的事：内存、磁盘、外部程序崩了。与谱子写得对不对无关，原样再跑就行"""


def fault(e):
    """这个报错是不是机器的事 → 一句人话；是谱子或程序的事 → ''。一路查到最初的起因"""
    while e is not None:
        code = getattr(e, 'winerror', None) or 0
        if isinstance(e, EnvFault): return str(e)
        if isinstance(e, MemoryError) or code in (8, 14, 1450, 1455) or getattr(e, 'errno', None) == errno.ENOMEM: return "内存不够了，多半是别的程序同时在跑"
        if code in (39, 112) or getattr(e, 'errno', None) == errno.ENOSPC: return "磁盘满了"
        if isinstance(e, (ImportError, OSError)) and re.search(r"DLL|\.dll|\.so\b|shared object|llvmlite", str(e)): return f"程序库没能载入，多半是内存不够（{str(e)[:120]}）"
        if isinstance(e, (subprocess.CalledProcessError, subprocess.TimeoutExpired)): return f"外部程序 {Path(str(e.cmd[0] if isinstance(e.cmd, (list, tuple)) else e.cmd)).name} {'没有响应' if isinstance(e, subprocess.TimeoutExpired) else '中途退出'}"
        e = e.__cause__ or e.__context__
    return ''


def cache_dir():
    p = Path(os.environ.get('YUE_CACHE') or Path('work') / 'cache'); p.mkdir(parents=True, exist_ok=True)
    return p


def trim_cache(limit=CACHE_LIMIT):
    """超出总量就从最久没用的删起"""
    fs = []
    for p in cache_dir().rglob('*.npy'):
        try: s = p.stat(); fs.append((s.st_mtime, s.st_size, p))
        except OSError: pass
    tot = sum(f[1] for f in fs)
    for _, size, p in sorted(fs, key=lambda f: f[0]):
        if tot <= limit: break
        try: p.unlink(); tot -= size
        except OSError: pass            # 别的进程正在读


@lru_cache(1)
def ffmpeg():
    """→ ffmpeg 的路径"""
    p = os.environ.get('YUE_FFMPEG') or shutil.which('ffmpeg')
    if p: return p
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def musescore():
    """→ MuseScore 的路径；没装返回 None"""
    p = os.environ.get('YUE_MUSESCORE')
    if p: return p if Path(p).exists() else shutil.which(p)
    for n in ('mscore4portable', 'MuseScore4', 'mscore4', 'musescore4', 'mscore', 'musescore', 'MuseScore'):
        if shutil.which(n): return shutil.which(n)
    spots = ['/Applications/MuseScore 4.app/Contents/MacOS/mscore'] if sys.platform == 'darwin' else \
        [str(Path(os.environ[k]) / 'MuseScore 4' / 'bin' / 'MuseScore4.exe') for k in ('ProgramFiles', 'ProgramW6432') if k in os.environ]
    return next((q for q in spots if Path(q).exists()), None)


class Slot:
    """同一时间只渲染一首，免得内存见底；其余排队。进程意外退出时系统会自动放开"""
    def __enter__(self):
        while True:
            f = open(Path(tempfile.gettempdir()) / 'yue_render.lock', 'a+')
            try: self._lock(f); self.f = f; return self
            except OSError: f.close(); time.sleep(1)

    def __exit__(self, *a): self.f.close()

    @staticmethod
    def _lock(f):
        if os.name == 'nt':
            import msvcrt
            f.seek(0); msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
