"""原画：探测（取总大小和文件头/尾，解析宽高编码）与选择规则（纯函数）。

规则见 05 第 3.3 节（2026-12-30 用 90 个真实视频校准）：
1. 原画请求失败、大小未知：用列表
2. 宽高都已知：长边不同选长边大的；相同则继续
3. 比较文件大小。列表是 H.265 而原画是 H.264 时，原画要达到列表的 1.5 倍才选；其余情况原画更大就选
4. 原画宽高读不出：文件大小达到列表的 1.5 倍才选
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .fetcher import FetchError
from .mediainfo import SparseReader, find_moov, parse_moov

if TYPE_CHECKING:
    from .clock import Clock
    from .fetcher import Fetcher

log = logging.getLogger(__name__)

HEAD_BYTES = 64 * 1024
TAIL_MAX = 1024 * 1024
REQUEST_TIMEOUT = 10.0
TOTAL_TIMEOUT = 40.0
RETRIES = 2  # 超时、403、连接错误最多重试 2 次
RETRY_WAIT = 1.0
H265_OVER_H264 = 1.5
UNKNOWN_DIMS_RATIO = 1.5


@dataclass
class VideoSpec:
    """一个候选视频：宽、高、大小、编码。都可能未知。"""
    width: int | None
    height: int | None
    size: int | None
    codec: str | None


def _norm_codec(c: str | None) -> str | None:
    if not c:
        return None
    c = c.lower()
    if c in ("h265", "hevc", "hvc1", "hev1", "bytevc1"):
        return "h265"
    if c in ("h264", "avc", "avc1", "avc3"):
        return "h264"
    return c


def choose_source(lst: VideoSpec, orig: VideoSpec | None) -> str:
    """返回 "original" 或 "list"。"""
    if orig is None or not orig.size:
        return "list"
    if lst.width and lst.height and orig.width and orig.height:
        ll, ol = max(lst.width, lst.height), max(orig.width, orig.height)
        if ol != ll:
            return "original" if ol > ll else "list"
    if not lst.size:
        return "list"  # 无法比较大小时保持 1.0.0 的行为
    if not (orig.width and orig.height):
        return "original" if orig.size >= lst.size * UNKNOWN_DIMS_RATIO else "list"
    if _norm_codec(lst.codec) == "h265" and _norm_codec(orig.codec) == "h264":
        return "original" if orig.size >= lst.size * H265_OVER_H264 else "list"
    return "original" if orig.size > lst.size else "list"


class ProbeFailed(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


async def _get(fetcher: "Fetcher", clock: "Clock", url: str, headers: dict[str, str], start: int, end: int
               ) -> tuple[int, int | None, bytes]:
    """带重试地取一段。返回 (起点, 总大小, 数据)。"""
    last = "请求失败"
    for attempt in range(RETRIES + 1):
        if attempt:
            await clock.sleep(RETRY_WAIT)
        try:
            return await fetcher.fetch_range(url, headers, start, end, timeout=REQUEST_TIMEOUT)
        except FetchError as e:
            last = e.message
            retry = e.kind == "connection" or e.status in (403, 408, 429, 500, 502, 503, 504)
            if not retry:
                break
    raise ProbeFailed(last)


async def probe_original(fetcher: "Fetcher", clock: "Clock", url: str, headers: dict[str, str]) -> VideoSpec:
    """探测原画。失败抛 ProbeFailed（含超时）。宽高编码读不出时为 None，总大小必有值。"""
    try:
        async with asyncio.timeout(TOTAL_TIMEOUT):
            start, total, head = await _get(fetcher, clock, url, headers, 0, HEAD_BYTES - 1)
            if not total:
                raise ProbeFailed("原画大小未知")
            r = SparseReader(total)
            r.add(start, head)
            m = find_moov(r)
            if isinstance(m, int) and 0 < m < total:
                end = min(total - 1, m + TAIL_MAX - 1)
                try:
                    s2, _t, tail = await _get(fetcher, clock, url, headers, m, end)
                    r.add(s2, tail)
                    m = find_moov(r)
                except ProbeFailed as e:
                    log.info("原画文件尾读取失败：%s", e.message)
                    m = None
            info = parse_moov(r, *m) if isinstance(m, tuple) else None
    except TimeoutError as e:
        raise ProbeFailed("原画查询超时") from e
    if info is None:
        return VideoSpec(None, None, total, None)
    return VideoSpec(info.width, info.height, total, info.codec)
