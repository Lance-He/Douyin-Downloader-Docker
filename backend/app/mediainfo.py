"""读取视频、图片的宽、高、编码，不依赖 ffmpeg。

- MP4 / MOV：解析 ``moov/trak``（tkhd 的宽高与旋转矩阵、stsd 的编码），``moov`` 在开头或末尾都可以；
  按需随机读取，不会把整个文件读进内存。
- 图片：JPEG（含 EXIF 方向）、PNG、GIF、WebP、HEIC/AVIF（ispe/irot）。
- 宽高按播放方向（已计入旋转）。读不出返回 None。

探测原画时只拿到文件的开头和末尾两段，用 ``SparseReader`` 包装，缺失的部分读出来是空，解析会在那里停下。
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Protocol

CODECS = {"avc1": "h264", "avc3": "h264", "hvc1": "h265", "hev1": "h265", "av01": "av1", "vp09": "vp9",
          "vp08": "vp8", "mp4v": "mpeg4"}
_MAX_BOX_READ = 64 * 1024  # 只整块读取这些小盒子（tkhd、hdlr、stsd 开头）


@dataclass
class MediaInfo:
    width: int | None
    height: int | None
    codec: str | None


class Reader(Protocol):
    size: int

    def read(self, offset: int, n: int) -> bytes: ...


class FileReader:
    def __init__(self, f: BinaryIO, size: int) -> None:
        self.f = f
        self.size = size

    def read(self, offset: int, n: int) -> bytes:
        if offset < 0 or offset >= self.size or n <= 0:
            return b""
        self.f.seek(offset)
        return self.f.read(min(n, self.size - offset))


class SparseReader:
    """只有部分区间的数据（探测时取到的开头和末尾）。"""

    def __init__(self, size: int | None) -> None:
        self.parts: list[tuple[int, bytes]] = []
        self.size = size or 0

    def add(self, offset: int, data: bytes) -> None:
        self.parts.append((offset, data))
        self.size = max(self.size, offset + len(data))

    def read(self, offset: int, n: int) -> bytes:
        for start, data in self.parts:
            if start <= offset < start + len(data):
                return data[offset - start:offset - start + n]
        return b""


# MP4 -------------------------------------------------------------------
def iter_boxes(r: Reader, start: int, end: int):  # noqa: ANN201
    """产出 (类型, 盒子起点, 正文起点, 盒子终点)。数据缺失或结构异常时停止。"""
    pos = start
    while pos + 8 <= end:
        hdr = r.read(pos, 16)
        if len(hdr) < 8:
            return
        size, typ = struct.unpack(">I4s", hdr[:8])
        hl = 8
        if size == 1:
            if len(hdr) < 16:
                return
            size = struct.unpack(">Q", hdr[8:16])[0]
            hl = 16
        elif size == 0:
            size = end - pos
        if size < hl:
            return
        try:
            name = typ.decode("latin-1")
        except UnicodeDecodeError:  # pragma: no cover
            return
        yield name, pos, pos + hl, min(pos + size, end) if size else end
        pos += size


def find_moov(r: Reader) -> tuple[int, int] | None | int:
    """返回 moov 的 (正文起点, 终点)；数据不全、需要去 offset 处再取时返回该 offset（int）；不是 MP4 返回 None。"""
    last_end = 0
    seen_any = False
    for typ, bstart, body, bend in iter_boxes(r, 0, r.size if r.size else 1 << 62):
        seen_any = True
        if typ == "moov":
            return body, bend
        last_end = bstart + (bend - bstart)
        if not r.read(last_end, 8):
            # 下一个盒子的头不在已有数据里（多为 moov 在 mdat 之后）
            return last_end
    return None if not seen_any else None


def _child(r: Reader, start: int, end: int, name: str) -> tuple[int, int] | None:
    for typ, _b, body, bend in iter_boxes(r, start, end):
        if typ == name:
            return body, bend
    return None


def _parse_trak(r: Reader, body: int, end: int) -> MediaInfo | None:
    mdia = _child(r, body, end, "mdia")
    if not mdia:
        return None
    hdlr = _child(r, *mdia, "hdlr")
    if not hdlr:
        return None
    hb = r.read(hdlr[0], 12)
    if len(hb) < 12 or hb[8:12] != b"vide":
        return None
    codec = sw = sh = None
    minf = _child(r, *mdia, "minf")
    stbl = _child(r, *minf, "stbl") if minf else None
    stsd = _child(r, *stbl, "stsd") if stbl else None
    if stsd:
        sb = r.read(stsd[0], 8 + 8 + 28 + 4)
        if len(sb) >= 16:
            fourcc = sb[12:16].decode("latin-1", "replace")
            codec = CODECS.get(fourcc, fourcc.strip() or None)
            if len(sb) >= 16 + 28:
                sw, sh = struct.unpack(">HH", sb[16 + 24:16 + 28])
    w = h = None
    rotated = False
    tkhd = _child(r, body, end, "tkhd")
    if tkhd:
        tb = r.read(tkhd[0], min(tkhd[1] - tkhd[0], 120))
        if tb:
            off = 4 + (32 if tb[0] == 1 else 20)
            off += 16  # reserved、layer、alternate_group、volume、reserved
            if len(tb) >= off + 36 + 8:
                a, b, _u, c, d = struct.unpack(">iiiii", tb[off:off + 20])
                rotated = a == 0 and d == 0 and b != 0 and c != 0
                tw, th = struct.unpack(">II", tb[off + 36:off + 44])
                w, h = tw >> 16, th >> 16
    if not w or not h:
        w, h = sw, sh
    if not w or not h:
        return MediaInfo(None, None, codec)
    if rotated:
        w, h = h, w
    return MediaInfo(int(w), int(h), codec)


def parse_mp4(r: Reader) -> MediaInfo | None:
    m = find_moov(r)
    if not isinstance(m, tuple):
        return None
    return parse_moov(r, *m)


def parse_moov(r: Reader, body: int, end: int) -> MediaInfo | None:
    for typ, _b, tbody, tend in iter_boxes(r, body, end):
        if typ == "trak":
            info = _parse_trak(r, tbody, tend)
            if info is not None:
                return info
    return None


# 图片 -------------------------------------------------------------------
def _jpeg_orientation(app1: bytes) -> int:
    if not app1.startswith(b"Exif\x00\x00"):
        return 1
    t = app1[6:]
    if len(t) < 8:
        return 1
    e = "<" if t[:2] == b"II" else ">" if t[:2] == b"MM" else None
    if e is None:
        return 1
    ifd = struct.unpack(e + "I", t[4:8])[0]
    if ifd + 2 > len(t):
        return 1
    n = struct.unpack(e + "H", t[ifd:ifd + 2])[0]
    for i in range(n):
        p = ifd + 2 + i * 12
        if p + 12 > len(t):
            break
        tag, _typ, _cnt = struct.unpack(e + "HHI", t[p:p + 8])
        if tag == 0x0112:
            return struct.unpack(e + "H", t[p + 8:p + 10])[0]
    return 1


def _jpeg(b: bytes) -> tuple[int, int] | None:
    i = 2
    orientation = 1
    while i + 4 <= len(b):
        if b[i] != 0xFF:
            i += 1
            continue
        marker = b[i + 1]
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7 or marker == 0xFF:
            i += 1 if marker == 0xFF else 2
            continue
        seg = struct.unpack(">H", b[i + 2:i + 4])[0]
        if marker == 0xE1:
            orientation = _jpeg_orientation(b[i + 4:i + 2 + seg])
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            if i + 9 > len(b):
                return None
            h, w = struct.unpack(">HH", b[i + 5:i + 9])
            if orientation in (5, 6, 7, 8):
                w, h = h, w
            return w, h
        if marker == 0xDA:
            return None
        i += 2 + seg
    return None


def _webp(b: bytes) -> tuple[int, int] | None:
    if len(b) < 30:
        return None
    kind = b[12:16]
    d = b[20:]
    if kind == b"VP8 " and len(d) >= 10:
        w, h = struct.unpack("<HH", d[6:10])
        return w & 0x3FFF, h & 0x3FFF
    if kind == b"VP8L" and len(d) >= 5:
        b0, b1, b2, b3 = d[1], d[2], d[3], d[4]
        return 1 + (b0 | (b1 & 0x3F) << 8), 1 + ((b1 >> 6) | b2 << 2 | (b3 & 0x0F) << 10)
    if kind == b"VP8X" and len(d) >= 10:
        return 1 + int.from_bytes(d[4:7], "little"), 1 + int.from_bytes(d[7:10], "little")
    return None


def _heif(r: Reader) -> tuple[int, int] | None:
    meta = _child(r, 0, r.size, "meta")
    if not meta:
        return None
    iprp = _child(r, meta[0] + 4, meta[1], "iprp")
    ipco = _child(r, *iprp, "ipco") if iprp else None
    if not ipco:
        return None
    best = None
    rot = 0
    for typ, _b, body, _e in iter_boxes(r, *ipco):
        if typ == "ispe":
            d = r.read(body, 12)
            if len(d) == 12:
                w, h = struct.unpack(">II", d[4:12])
                if best is None or w * h > best[0] * best[1]:
                    best = (w, h)
        elif typ == "irot":
            d = r.read(body, 1)
            rot = (d[0] & 3) if d else 0
    if best and rot in (1, 3):
        best = (best[1], best[0])
    return best


def parse_image(r: Reader) -> tuple[int, int] | None:
    b = r.read(0, 256 * 1024)
    if b[:3] == b"\xff\xd8\xff":
        return _jpeg(b)
    if b[:8] == b"\x89PNG\r\n\x1a\n" and len(b) >= 24:
        return struct.unpack(">II", b[16:24])
    if b[:4] == b"GIF8" and len(b) >= 10:
        return struct.unpack("<HH", b[6:10])
    if b[:4] == b"RIFF" and b[8:12] == b"WEBP":
        return _webp(b)
    if b[4:8] == b"ftyp":
        return _heif(r)
    return None


# 入口 -------------------------------------------------------------------
def probe_reader(r: Reader, mime: str = "") -> MediaInfo | None:
    head = r.read(0, 12)
    is_bmff = head[4:8] == b"ftyp"
    brand = head[8:12]
    if mime.startswith("image/") or (is_bmff and brand in (b"heic", b"heix", b"mif1", b"avif", b"msf1")) \
            or (head and not is_bmff and not mime.startswith("video/")):
        wh = parse_image(r)
        return MediaInfo(int(wh[0]), int(wh[1]), None) if wh and wh[0] and wh[1] else None
    return parse_mp4(r)


def probe_file(path: Path, mime: str = "") -> MediaInfo | None:
    """读取本地文件的宽、高、编码。任何错误都返回 None。"""
    try:
        with open(path, "rb") as f:
            size = path.stat().st_size
            return probe_reader(FileReader(f, size), mime)
    except (OSError, struct.error, ValueError, IndexError):
        return None
