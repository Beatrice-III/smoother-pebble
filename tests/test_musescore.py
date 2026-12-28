"""排版软件读到的和我们写下的是不是同一份谱：交给 MuseScore 排一遍、让它写回来，逐音比。没装 MuseScore 就跳过。python -m pytest tests/test_musescore.py"""
import random
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1])); sys.path.insert(0, str(Path(__file__).resolve().parent))
from yue import *                               # noqa: E402,F403
from yue import engrave as G, export as X       # noqa: E402
from yue.instruments import instr, names, pname # noqa: E402
from yue.patterns import DRUMS                  # noqa: E402

pytestmark = pytest.mark.skipif(not X.musescore(), reason="没装 MuseScore 4")


def paper(s, path, **k):
    t, m, _ = G.song_tracks(s)
    return X.to_musicxml(*G.score_parts(t, m), path, **k)


def test_every_instrument(tmp_path):
    """乐器表里每一件，实音总谱和移调谱各一份：音高、时值、谱号、调号、力度、渐变、连线、断奏都排成写下的样子"""
    out, all_ = [], list(names())
    for i in range(0, len(all_), 12):
        s = Song("t", idiom="classical", key="D", tempo=90, form="A:2")
        for n in all_[i:i + 12]:
            s.track(n, sf(n), at=pname(round(sum(instr(n).best) / 2))).play("A", "1 [2 3] #4{accent} b3, | 5{stacc} . 1 -", dyn="mf<f | p")
        out += [paper(s, tmp_path / f"{i}.musicxml"), paper(s, tmp_path / f"{i}移.musicxml", transposed=True)]
    assert not (bad := X.typeset(out)), bad[:9]


def test_every_drum_and_scale(tmp_path):
    """鼓件逐件、歌词、中立音调号、散板、滑音接滑音、几个声部挤在一行"""
    out, ks = [], list(DRUMS)
    for i in range(0, len(ks), 8):
        s = Song("t", idiom="pop", tempo=90, form="A:2")
        s.track("d", kit("std"), "drums").play("A", {k: ["x...x...", ".x..X..o", "..x...x.", "...xo..x"][j % 4] for j, k in enumerate(ks[i:i + 8])}, dyn="mp<f | f")
        out.append(paper(s, tmp_path / f"鼓{i}.musicxml"))
    s = Song("t", idiom="maqam", key="C rast", tempo=60, form="taqsim:2 A:4")
    s.track("v", sf("女中音"), "voice", at="C4").play("A", "1 2 3 4~ | 3 - 5 - | 1{breath} 2 [3 2] 1 | 1 - - .", lyrics="Kum ba- ya, my Lord! “Kum ba- ya,” 你 好 吗？")
    s.track("k", sf("ney"), at="C4").play("taqsim A", "1/ 2/ 3 4 | 5{sfz} - 1 -"); s.track("o", sf("oud"), at="D3").play("*", "1 2 3 4", dyn="p<mp")
    out.append(paper(s, tmp_path / "木.musicxml"))
    assert not (bad := X.typeset(out)), bad[:9]


def test_key_signature_from_nothing(tmp_path):
    """开头没有升降号、中途才有的，后面才进来的分部也一样：它不存“零个升降号”，不能当成不一致。真排错了调号还得说"""
    out = []
    for i, (a, b) in enumerate((("C", "Eb"), ("D", "C"))):
        s = Song("t", idiom="film", key=a, tempo=100, form="A:2 B:2 C:2"); s.key("B", b); s.key("C", "E")
        s.track("ob", sf("oboe"), at="C5").play("*", "1 2 3 5"); s.track("fl", sf("flute"), "counter", at="C5").play("B C", "3 - 1 -"); s.track("pf", sf("piano"), "chords", at="C4").play("C", "(1 3 5) - - -"); out.append(paper(s, tmp_path / f"{i}.musicxml"))
    assert not (bad := X.typeset(out)), bad[:9]
    keep = X._dress
    def wrong(*a): c = keep(*a); c[0][3][0] = 5; return c
    try: X._dress = wrong; assert any("调号" in b for b in X.typeset(out[:1]))
    finally: X._dress = keep


def test_scribbles_engraved(tmp_path):
    """随手乱写的曲子"""
    from test_ledger import band, scribble
    assert not (bad := X.typeset([paper((scribble if k % 3 else band)(random.Random(k)), tmp_path / f"{k}.musicxml") for k in range(24)])), bad[:9]


def test_catches_a_misread(tmp_path):
    """去掉标准音色名，流行女声会被认成打击乐，整条旋律印在一条线上：查得出"""
    s = Song("t", idiom="pop", form="A:1"); s.track("v", sf("流行女声"), "voice", at="C4").play("A", "1 2 3 4", dyn="p<f"); p = paper(s, tmp_path / "a.musicxml")
    assert not X.typeset([p]) and p.with_suffix(".pdf").exists()
    p.write_text(re.sub(r"\s*<instrument-sound>.*?</instrument-sound>", "", p.read_text("utf-8")), "utf-8")
    assert any("没有排出来" in b for b in X.typeset([p]))


def test_export_song_reports(tmp_path):
    """导出一首曲子：总谱、分谱的 PDF 都在，排版没有走样；上次留下的旧分谱清掉"""
    s = Song("小样", idiom="film", form="A:2", brief=None); s.track("fl", sf("flute"), at="C5").play("A", "1 2 3 4 | 5 - - -"); s.track("cl", sf("clarinet"), at="C4").play("A", "1 - 5, - | 1 - - -")
    G.export_song(s, tmp_path / "x", parts=True); d = tmp_path / "x_分谱"
    assert (tmp_path / "x.pdf").exists() and sorted(p.name for p in d.iterdir()) == ["单簧管.musicxml", "单簧管.pdf", "长笛.musicxml", "长笛.pdf"]
