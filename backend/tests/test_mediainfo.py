"""F11：从本地文件读宽、高、编码：横版、竖版、旋转、moov 在开头/末尾、图片、损坏文件；不整文件读入内存。"""

from __future__ import annotations

import io
import struct
from pathlib import Path

import pytest

from app import mediainfo
from app.mediainfo import FileReader, SparseReader, find_moov, parse_moov, probe_file
from tests.mp4gen import make_mp4

ASSETS = Path(__file__).resolve().parent / "assets"


@pytest.mark.parametrize("moov_at_end", [False, True])
@pytest.mark.parametrize("w,h,codec,rotate,expect", [
    (1920, 1080, "h264", 0, (1920, 1080, "h264")),     # 横版
    (1080, 1920, "h265", 0, (1080, 1920, "h265")),     # 竖版
    (1920, 1080, "h264", 90, (1080, 1920, "h264")),    # 横向编码 + 旋转 90°：按播放方向是竖版
    (1920, 1080, "h265", 270, (1080, 1920, "h265")),
    (1280, 720, "h264", 180, (1280, 720, "h264")),
    (720, 720, "av1", 0, (720, 720, "av1")),
])
def test_mp4_dims_codec(tmp_path, w, h, codec, rotate, expect, moov_at_end):
    p = tmp_path / "v.mp4"
    p.write_bytes(make_mp4(w, h, codec, rotate=rotate, moov_at_end=moov_at_end))
    info = probe_file(p, "video/mp4")
    assert (info.width, info.height, info.codec) == expect


def test_mp4_variants(tmp_path):
    p = tmp_path / "v.mp4"
    p.write_bytes(make_mp4(640, 360, "h264", large_mdat=True))  # 64 位 mdat 大小
    assert probe_file(p).width == 640
    p.write_bytes(make_mp4(640, 360, "h264", audio_first=False))
    assert probe_file(p).height == 360
    raw = make_mp4(640, 360, "mp4v")
    p.write_bytes(raw)
    assert probe_file(p).codec == "mpeg4"
    p.write_bytes(raw.replace(b"mp4v", b"xyz1"))
    assert probe_file(p).codec == "xyz1"  # 未知编码返回原始标识


def test_real_assets():
    for name, wh in (("video_a.mp4", (360, 640)), ("video_b.mp4", (360, 640)), ("live_clip.mp4", (360, 480))):
        info = probe_file(ASSETS / name, "video/mp4")
        assert (info.width, info.height, info.codec) == (*wh, "h264"), name
    for name, wh in (("image_1.jpeg", (360, 480)), ("cover_a.jpeg", (360, 640)), ("avatar_1.png", (128, 128))):
        info = probe_file(ASSETS / name, "image/jpeg")
        assert (info.width, info.height, info.codec) == (*wh, None), name


def _jpeg(w: int, h: int, orientation: int | None = None) -> bytes:
    out = b"\xff\xd8"
    if orientation is not None:
        tiff = b"MM\x00\x2a" + struct.pack(">I", 8) + struct.pack(">H", 1) + \
            struct.pack(">HHIHH", 0x0112, 3, 1, orientation, 0) + b"\x00" * 4
        app1 = b"Exif\x00\x00" + tiff
        out += b"\xff\xe1" + struct.pack(">H", len(app1) + 2) + app1
    sof = struct.pack(">BHHB", 8, h, w, 3) + b"\x01\x22\x00\x02\x11\x01\x03\x11\x01"
    out += b"\xff\xc0" + struct.pack(">H", len(sof) + 2) + sof + b"\xff\xda\x00\x02" + b"\x00" * 50 + b"\xff\xd9"
    return out


def test_images(tmp_path):
    p = tmp_path / "i"
    p.write_bytes(_jpeg(4000, 3000))
    assert probe_file(p, "image/jpeg") == mediainfo.MediaInfo(4000, 3000, None)
    p.write_bytes(_jpeg(4000, 3000, orientation=6))  # EXIF 旋转 90°
    assert probe_file(p, "image/jpeg") == mediainfo.MediaInfo(3000, 4000, None)
    p.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\x0dIHDR" + struct.pack(">II", 1080, 1920) + b"\x00" * 20)
    assert probe_file(p, "image/png") == mediainfo.MediaInfo(1080, 1920, None)
    vp8x = b"RIFF" + b"\x00" * 4 + b"WEBPVP8X" + struct.pack("<I", 10) + b"\x00" * 4 + \
        (1079).to_bytes(3, "little") + (1919).to_bytes(3, "little")
    p.write_bytes(vp8x)
    assert probe_file(p, "image/webp") == mediainfo.MediaInfo(1080, 1920, None)
    p.write_bytes(b"GIF89a" + struct.pack("<HH", 320, 240) + b"\x00" * 10)
    assert probe_file(p, "image/gif") == mediainfo.MediaInfo(320, 240, None)


@pytest.mark.parametrize("data", [
    b"", b"\x00" * 10, b"garbage" * 100, b"\xff\xd8\xff" + b"\x00" * 5,
    make_mp4(640, 360)[:300],  # 截断：moov 不在
    make_mp4(640, 360, moov_at_end=False)[:120],  # 截断在 moov 里
])
def test_corrupt_returns_none_or_partial(tmp_path, data):
    p = tmp_path / "bad"
    p.write_bytes(data)
    info = probe_file(p, "video/mp4")
    assert info is None or (info.width is None or info.width > 0)


def test_missing_file(tmp_path):
    assert probe_file(tmp_path / "none.mp4") is None


def test_does_not_read_whole_file(tmp_path, monkeypatch):
    """moov 在末尾的大文件：只读少量字节（按盒子跳过 mdat）。"""
    p = tmp_path / "big.mp4"
    p.write_bytes(make_mp4(1920, 1080, "h265", mdat=8_000_000))
    reads: list[int] = []
    orig = FileReader.read

    def spy(self, offset, n):  # noqa: ANN001, ANN202
        reads.append(n)
        return orig(self, offset, n)

    monkeypatch.setattr(FileReader, "read", spy)
    info = probe_file(p)
    assert (info.width, info.height, info.codec) == (1920, 1080, "h265")
    assert sum(min(n, p.stat().st_size) for n in reads) < 2_000_000  # 最多读一次 256 KB 的头，不读 mdat


def test_sparse_reader_tail_lookup():
    """探测原画：开头 64 KB 里没有 moov 时返回 mdat 的结束位置；补上末尾一段后可解析。"""
    data = make_mp4(1080, 1920, "h264", mdat=500_000)
    r = SparseReader(len(data))
    r.add(0, data[:65536])
    off = find_moov(r)
    assert isinstance(off, int) and off == data.index(b"moov") - 4
    r.add(off, data[off:off + 1024 * 1024])
    m = find_moov(r)
    assert isinstance(m, tuple)
    info = parse_moov(r, *m)
    assert (info.width, info.height, info.codec) == (1080, 1920, "h264")
    # moov 在开头：一次就够
    data2 = make_mp4(1080, 1920, "h265", moov_at_end=False)
    r2 = SparseReader(len(data2))
    r2.add(0, data2[:65536])
    assert isinstance(find_moov(r2), tuple)


def test_file_reader_bounds():
    r = FileReader(io.BytesIO(b"abc"), 3)
    assert r.read(5, 2) == b"" and r.read(1, 10) == b"bc" and r.read(-1, 2) == b""
