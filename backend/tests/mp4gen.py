"""测试用的合成 MP4：只含解析宽高编码需要的盒子（ftyp、mdat、moov/trak/tkhd、mdia/hdlr、minf/stbl/stsd）。"""

from __future__ import annotations

import struct

from tests.conftest import blob

FOURCC = {"h264": b"avc1", "h265": b"hvc1", "av1": b"av01"}


def box(typ: bytes, body: bytes) -> bytes:
    return struct.pack(">I", 8 + len(body)) + typ + body


def full(typ: bytes, body: bytes, version: int = 0) -> bytes:
    return box(typ, bytes([version, 0, 0, 0]) + body)


def _matrix(rotate: int) -> bytes:
    one, zero, w = 0x10000, 0, 0x40000000
    a, b, c, d = {0: (one, zero, zero, one), 90: (zero, one, -one, zero), 180: (-one, zero, zero, -one),
                  270: (zero, -one, one, zero)}[rotate]
    return struct.pack(">9i", a, b, 0, c, d, 0, 0, 0, w)


def trak(width: int, height: int, codec: str, rotate: int = 0, handler: bytes = b"vide",
         tkhd_version: int = 0) -> bytes:
    if tkhd_version == 1:
        head = struct.pack(">QQIIQ", 0, 0, 1, 0, 1000)
    else:
        head = struct.pack(">IIIII", 0, 0, 1, 0, 1000)
    tkhd = full(b"tkhd", head + b"\x00" * 8 + struct.pack(">hhhh", 0, 0, 0, 0) + _matrix(rotate)
                + struct.pack(">II", width << 16, height << 16), tkhd_version)
    hdlr = full(b"hdlr", b"\x00" * 4 + handler + b"\x00" * 12 + b"VideoHandler\x00")
    entry = box(FOURCC.get(codec, codec.encode()), b"\x00" * 6 + struct.pack(">H", 1) + b"\x00" * 16
                + struct.pack(">HH", width, height) + b"\x00" * 50)
    stsd = full(b"stsd", struct.pack(">I", 1) + entry)
    mdia = box(b"mdia", full(b"mdhd", b"\x00" * 20) + hdlr + box(b"minf", box(b"stbl", stsd)))
    return box(b"trak", tkhd + mdia)


def make_mp4(width: int, height: int, codec: str = "h264", *, rotate: int = 0, moov_at_end: bool = True,
             mdat: int = 200_000, seed: int = 1, audio_first: bool = True, large_mdat: bool = False) -> bytes:
    ftyp = box(b"ftyp", b"isom\x00\x00\x02\x00isomiso2avc1mp41")
    traks = b""
    if audio_first:
        traks += trak(0, 0, "mp4a", handler=b"soun")
    traks += trak(width, height, codec, rotate)
    moov = box(b"moov", full(b"mvhd", b"\x00" * 96) + traks)
    payload = blob(mdat, seed)
    if large_mdat:  # 64 位大小
        md = struct.pack(">I", 1) + b"mdat" + struct.pack(">Q", 16 + len(payload)) + payload
    else:
        md = box(b"mdat", payload)
    free = box(b"free", b"\x00" * 8)
    return ftyp + free + md + moov if moov_at_end else ftyp + moov + free + md
