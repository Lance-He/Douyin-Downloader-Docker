"""A8：续传。206 接着写；返回 200、总大小或 ETag 变化时从头写；最终文件哈希一致。"""

from __future__ import annotations

import pytest

from app.fetcher import Fetcher, FetchError, parse_content_range
from tests.conftest import blob, sha
from tests.fake_clock import FakeClock

SIZE = 300_000
CUT = 100_000


class _Resumed:
    """匹配 bytes=N-，0 < N <= CUT（服务器断开时，客户端实际收到的字节可能略少于 CUT）。"""

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, str) or not other.startswith("bytes=") or not other.endswith("-"):
            return False
        n = int(other[6:-1])
        return 0 < n <= CUT

    def __repr__(self) -> str:
        return "'bytes=N-'"


RESUMED = _Resumed()


@pytest.fixture
async def fetcher(tmp_path):
    f = Fetcher(tmp_path / "tmp", FakeClock())
    yield f
    await f.close()


async def test_resume_with_206(fetcher, files):
    data = blob(SIZE, 1)
    spec = files.add("r.mp4", data, drops=[CUT])
    res = await fetcher.download(url=files.url("r.mp4"), key="uri-1", name="w_0", headers={})
    assert sha(res.path.read_bytes()) == sha(data) and res.size == SIZE and res.mime == "video/mp4"
    assert spec.ranges_seen == ["bytes=0-", RESUMED]
    assert fetcher.clock.sleeps == [5]


async def test_resume_across_fetcher_instances(tmp_path, files):
    """进程重启后（新的 Fetcher 实例）仍能续传。"""
    data = blob(SIZE, 2)
    spec = files.add("p.mp4", data, drops=[CUT, 0, 0, 0])
    f1 = Fetcher(tmp_path / "tmp", FakeClock())
    with pytest.raises(FetchError) as ei:
        await f1.download(url=files.url("p.mp4"), key="uri-2", name="w_0", headers={})
    assert ei.value.kind == "connection"
    await f1.close()
    part = tmp_path / "tmp" / "w_0.part"
    assert 0 < part.stat().st_size <= CUT  # 第一次写到约 CUT，之后三次续传请求都在 0 字节处断开
    f2 = Fetcher(tmp_path / "tmp", FakeClock())
    res = await f2.download(url=files.url("p.mp4"), key="uri-2", name="w_0", headers={})
    await f2.close()
    assert sha(res.path.read_bytes()) == sha(data)
    assert spec.ranges_seen[-1] == RESUMED


async def test_server_without_range_restarts(fetcher, files):
    data = blob(SIZE, 3)
    spec = files.add("nr.mp4", data, ranges=False, drops=[CUT])
    res = await fetcher.download(url=files.url("nr.mp4"), key="k", name="w_0", headers={})
    assert sha(res.path.read_bytes()) == sha(data) and res.size == SIZE
    assert spec.ranges_seen == ["bytes=0-", RESUMED]  # 第二次服务器忽略 Range 返回 200，从头写


async def test_etag_change_restarts(fetcher, files):
    old, new = blob(SIZE, 4), blob(SIZE, 5)
    spec = files.add("e.mp4", old, etag='"v1"', drops=[CUT])
    with pytest.raises(FetchError):
        fetcher.backoff = ()
        await fetcher.download(url=files.url("e.mp4"), key="k", name="w_0", headers={})
    fetcher.backoff = (5, 15, 45)
    spec.data, spec.etag = new, '"v2"'
    res = await fetcher.download(url=files.url("e.mp4"), key="k", name="w_0", headers={})
    assert sha(res.path.read_bytes()) == sha(new)
    assert spec.ranges_seen == ["bytes=0-", RESUMED, "bytes=0-"]


async def test_total_size_change_restarts(fetcher, files):
    old, new = blob(SIZE, 6), blob(SIZE + 1234, 7)
    spec = files.add("s.mp4", old, etag=None, drops=[CUT])
    fetcher.backoff = ()
    with pytest.raises(FetchError):
        await fetcher.download(url=files.url("s.mp4"), key="k", name="w_0", headers={})
    fetcher.backoff = (5, 15, 45)
    spec.data = new
    res = await fetcher.download(url=files.url("s.mp4"), key="k", name="w_0", headers={})
    assert sha(res.path.read_bytes()) == sha(new) and res.size == SIZE + 1234
    assert spec.ranges_seen == ["bytes=0-", RESUMED, "bytes=0-"]


async def test_different_resource_key_restarts(fetcher, files):
    """刷新后的地址是另一个资源（不同码率）时不拼接。"""
    a, b = blob(SIZE, 8), blob(SIZE, 9)
    files.add("a.mp4", a, drops=[CUT])
    spec_b = files.add("b.mp4", b)
    fetcher.backoff = ()
    with pytest.raises(FetchError):
        await fetcher.download(url=files.url("a.mp4"), key="uri-a", name="w_0", headers={})
    fetcher.backoff = (5, 15, 45)
    res = await fetcher.download(url=files.url("b.mp4"), key="uri-b", name="w_0", headers={})
    assert sha(res.path.read_bytes()) == sha(b)
    assert spec_b.ranges_seen == ["bytes=0-"]


async def test_upstream_range_header_not_used(fetcher, files):
    data = blob(1000, 10)
    spec = files.add("h.mp4", data)
    await fetcher.download(url=files.url("h.mp4"), key="k", name="w_0", headers={"Range": "bytes=0-", "X": "1"})
    assert spec.ranges_seen == ["bytes=0-"]


async def test_slow_download_progress(fetcher, files):
    data = blob(64 * 1024, 11)
    files.add("slow.mp4", data, delay=0.02, chunk=8192)
    seen = []
    res = await fetcher.download(url=files.url("slow.mp4"), key="k", name="w_0", headers={},
                                 on_progress=lambda d, t: seen.append((d, t)))
    assert res.size == len(data)
    assert len(seen) > 3 and seen[-1] == (len(data), len(data))
    assert all(b >= a for (a, _), (b, _) in zip(seen, seen[1:]))


async def test_connection_errors_are_connection_kind(fetcher, files):
    spec = files.add("drop.mp4", blob(5000, 12), drops=[0, 0, 0, 0])
    with pytest.raises(FetchError) as ei:
        await fetcher.download(url=files.url("drop.mp4"), key="k", name="w_0", headers={})
    assert ei.value.kind == "connection" and spec.hits == 4
    assert fetcher.clock.sleeps == [5, 15, 45]
    fetcher.backoff = ()
    with pytest.raises(FetchError) as ei:  # 端口没有监听（连接被拒绝）
        await fetcher.download(url="http://127.0.0.1:1/x", key="k", name="w_1", headers={})
    assert ei.value.kind == "connection"


def test_parse_content_range():
    assert parse_content_range("bytes 10-99/100") == (10, 100)
    assert parse_content_range("bytes 0-0/*") == (0, None)
    assert parse_content_range("nonsense") is None


async def _partial_then_complete_part(fetcher, files, name, data):
    """下载完整但不 discard，临时文件和元数据留在 .tmp（模拟“已下完、未入库”）。"""
    spec = files.add(name, data)
    res = await fetcher.download(url=files.url(name), key="uri-x", name="w_0", headers={})
    assert res.size == len(data)
    return spec


async def test_complete_part_is_done_without_request(fetcher, files):
    """A8：临时文件大小已等于记录的总大小时直接视为完成，不再请求（否则服务器返回 416）。"""
    data = blob(SIZE, 21)
    spec = await _partial_then_complete_part(fetcher, files, "c.mp4", data)
    hits = spec.hits
    starts = []
    res = await fetcher.download(url=files.url("c.mp4"), key="uri-x", name="w_0", headers={},
                                 on_start=lambda off, total: starts.append((off, total)))
    assert spec.hits == hits  # 没有发请求
    assert sha(res.path.read_bytes()) == sha(data) and res.size == SIZE and res.mime == "video/mp4"
    assert starts == [(SIZE, SIZE)] and fetcher.clock.sleeps == []


async def test_416_discards_and_restarts(fetcher, files):
    """A8：遇到 416（临时文件不短于服务器上的文件、但记录的总大小未知或不一致）时清空后从头下载。"""
    data = blob(SIZE, 22)
    spec = await _partial_then_complete_part(fetcher, files, "x.mp4", data)
    part, metap = fetcher.part_paths("w_0")
    metap.write_text('{"key": "uri-x", "total": null, "etag": "\\"v1\\""}', "utf-8")  # 总大小未知
    res = await fetcher.download(url=files.url("x.mp4"), key="uri-x", name="w_0", headers={})
    assert sha(res.path.read_bytes()) == sha(data)
    assert spec.ranges_seen[-2:] == [f"bytes={SIZE}-", "bytes=0-"] and fetcher.clock.sleeps == []
    # 服务器上的文件变短了：本地完整文件比它长，也是 416，从头下载
    short = blob(SIZE // 2, 23)
    metap.write_text('{"key": "uri-x", "total": null, "etag": null}', "utf-8")
    spec.data = short
    res = await fetcher.download(url=files.url("x.mp4"), key="uri-x", name="w_0", headers={})
    assert sha(res.path.read_bytes()) == sha(short)


async def test_on_start_reports_resume_offset(fetcher, files):
    """续传时通过 on_start 报告起点，进度回调的 downloaded 含已有 offset，调用方据此只统计新收到的字节。"""
    data = blob(SIZE, 24)
    files.add("o.mp4", data, drops=[CUT])
    starts, progress = [], []
    await fetcher.download(url=files.url("o.mp4"), key="k", name="w_0", headers={},
                           on_start=lambda off, total: starts.append(off),
                           on_progress=lambda d, t: progress.append(d))
    assert starts[0] == 0 and 0 < starts[1] <= CUT and progress[-1] == SIZE
