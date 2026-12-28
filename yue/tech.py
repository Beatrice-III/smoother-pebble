"""知识库的检验：每条的“写法”真的编译一遍，确认它让结果变了，并且在它的语汇下不违反任何“必须”规则。
  python -m yue.tech knowledge/*.json     逐条报 过/错/没效果/违规
条目格式见 AGENTS.md。写法里可直接用下面 BASE 备好的 s 和各轨，也可以自己新建 Song（变量名用 s）；
wav 是一段现成录音的路径，写采样类技法时当外来音频用。
"""
import glob, json, sys, warnings
from pathlib import Path

BASE = '''
from yue import *
s = Song("t", idiom=IDIOM, key="C major", tempo=100, form="A:4 B:4", human=0)
s.chords("A B", "I | vi | IV | V7")
lead = s.track("lead", sf("flute"), "lead", at="C5"); lead.play("A B", "1 2 3 5 | 6 - 5 3 | 4 [3 2] 1 2 | 5 - - .")
bass = s.track("bass", synth("sub"), "bass", at="E1"); bass.play("A B", "h1 - - -")
keys = s.track("keys", sf("piano"), "chords", at="F3"); keys.play("A B", "x - x -")
strings = s.track("strings", sf("violin"), "counter", at="G4")
drums = s.track("drums", kit("std"), "drums"); drums.play("A B", {"kick": "x...x...", "snare": "..x...x."})
'''


SNIPPET = {'dead_statement', 'phrase_truncated', 'home_ending', 'plan_length'}      # 片段不是整曲，这几条不适用


def _wav():
    """两秒钟的短录音，给采样类技法当素材"""
    import numpy as np, soundfile as sf
    from .env import cache_dir
    p = cache_dir() / 'tech_sample.wav'
    if not p.exists():
        t = np.arange(96000) / 48000; y = sum(np.sin(2 * np.pi * 220 * k * t) / k for k in range(1, 9)) * np.exp(-3 * (t % .5)) * .2
        sf.write(p, np.stack([y, y], 1), 48000)
    return str(p)


def finger(g):
    from .song import Song
    from .render import performed, _key, FxCall
    s = g['s']
    if not isinstance(s, Song): raise ValueError("s 不是 Song")
    s.build(); out = [s.tm(s.barb[-1]), s.loop, sorted(s.master_opts.items()), len(s.buses)]
    n = 0
    for t in s.tracks.values():
        sn, no = performed(s, t); n += len(no)
        for f in t.fx + [f for c, _ in s.buses.values() for f in c]:
            if not isinstance(f, FxCall): raise ValueError(f"fx 里要放 E.xxx(...)，收到 {f!r}")
        out.append((t.name, _key([no, t.source if not isinstance(t.source, dict) else sorted(t.source), t.fx, t.gain, t.pan, t.width, t.send, t.role])))
    out.append(_key([c for c in s.buses.values()]))
    return repr(out), n


def run(entry, base):
    idi = (entry.get('语汇') or ['pop'])[0]; idi = 'pop' if idi == '*' else idi
    g = {'wav': _wav(), 'IDIOM': idi}
    exec(BASE, g)
    exec(entry['写法'], g)
    f, n = finger(g)
    if not n: return '没音', ''
    if f == base: return '没效果', ''
    from .rules import from_song, load_all, run, run_claims
    load_all(); w = from_song(g['s']); s = g['s']; ok = {r for r, _, _ in s.allows}
    bad = [f"{r.id}：{h[0].msg}" for r, h in run(w, levels=('必须',)) if r.id not in ok and r.id not in SNIPPET]
    bad += [f"主张 {c}：{h[0].msg}" for c, _, h in run_claims(w) if h]
    return ('违规', '；'.join(bad[:3])) if bad else ('过', '')


def main():
    sys.stdout.reconfigure(encoding='utf-8'); warnings.simplefilter('ignore')
    g = {'IDIOM': 'pop'}; exec(BASE, g); base = finger(g)[0]; tot = {}
    for p in [q for a in sys.argv[1:] for q in (sorted(glob.glob(a)) or [a])]:     # Windows 的命令行不展开 *
        for e in json.loads(Path(p).read_text(encoding='utf-8')):
            if not e.get('写法'): tot['纯说明'] = tot.get('纯说明', 0) + 1; continue
            try: r, msg = run(e, base)
            except Exception as ex: r, msg = '错', f"{type(ex).__name__}: {str(ex)[:260]}"
            tot[r] = tot.get(r, 0) + 1
            if r != '过': print(f"[{r}] {e.get('id')}：{msg}")
    print('合计', tot); sys.exit(any(tot.get(k) for k in ('错', '没效果', '没音', '违规')))


if __name__ == '__main__': main()
