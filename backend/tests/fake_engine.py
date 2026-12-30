"""FakeEngine：实现 DouyinEngine 协议，不访问网络（文件地址指向本地假文件服务器）。"""

from __future__ import annotations

import asyncio
import copy
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import AsyncIterator, Callable

from app.engine import (
    EmptyBody,
    LinkError,
    NotLoggedIn,
    Profile,
    RemoteFile,
    RateLimited,
    RemoteWork,
    RequestFailed,
    WorkGone,
)
from app.links import find_short_link

BASE_TIME = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)


def video(aweme_id: str, url: str, title: str = "", *, days_ago: int = 0, is_top: bool = False,
          cover_url: str | None = None, author: str = "", key: str | None = None, duration: int | None = 4,
          width: int | None = None, height: int | None = None, size: int | None = None, codec: str | None = None,
          uri: str = "") -> RemoteWork:
    """uri 非空时可以查询原画（FakeEngine.original_base 设置后，原画地址为 {base}/f/orig-{uri}）。"""
    return RemoteWork(
        aweme_id=aweme_id, title=title or f"视频 {aweme_id}", type="video",
        published_at=BASE_TIME - timedelta(days=days_ago), duration=duration,
        share_url=f"https://www.douyin.com/video/{aweme_id}", is_top=is_top, cover_url=cover_url,
        files=[RemoteFile(url=url, key=key or uri or f"uri-{aweme_id}", kind="video", width=width, height=height,
                          size=size, codec=codec, uri=uri)],
        author_name=author,
    )


def gallery(aweme_id: str, urls: list[str], title: str = "", *, days_ago: int = 0, is_top: bool = False,
            live: list[bool] | None = None, author: str = "") -> RemoteWork:
    kinds = live or [False] * len(urls)
    files = [RemoteFile(url=u, key=f"img-{aweme_id}-{i}", kind="video" if k else "image")
             for i, (u, k) in enumerate(zip(urls, kinds))]
    return RemoteWork(
        aweme_id=aweme_id, title=title or f"图集 {aweme_id}", type="live_photo" if any(kinds) else "gallery",
        published_at=BASE_TIME - timedelta(days=days_ago), duration=None,
        share_url=f"https://www.douyin.com/note/{aweme_id}", is_top=is_top, cover_url=None, files=files,
        author_name=author,
    )


@dataclass
class FakeUser:
    sec_user_id: str
    nickname: str
    uid: str
    works: list[RemoteWork] = field(default_factory=list)  # 新的在前
    aweme_count: int | None = -2  # -2 表示按作品数自动计算
    avatar_url: str | None = None
    empty_list: bool = False  # 列表为空（主页仍显示有作品）


class FakeEngine:
    def __init__(self, page_size: int = 3) -> None:
        self.users: dict[str, FakeUser] = {}
        self.page_size = page_size
        self.cookie: str | None = None
        self.cookies_set: list[str] = []
        self.page_errors: dict[str, dict[int, Exception]] = {}
        self.profile_errors: dict[str, Exception] = {}
        self.not_logged_in = False
        self.gone: set[str] = set()
        self.short_links: dict[str, str] = {}
        self.short_errors: dict[str, Exception] = {}
        self.page_calls: list[tuple[str, int]] = []
        self.detail_calls: list[str] = []
        self.refresh: Callable[[RemoteWork], RemoteWork] | None = None
        self.page_delay = 0.0
        self.headers = {"Referer": "https://www.douyin.com/", "Cookie": ""}
        self.closed = False
        # 多 Cookie：当前 Cookie 含其中任一子串时的行为
        self.invalid_cookies: set[str] = set()  # 返回未登录
        self.invalid_from_page = -1  # >=0 时：主页正常，列表第 n 页起返回未登录
        self.limited_cookies: set[str] = set()  # 第 limited_from_page 页起返回“中途空内容”（临时限制）
        self.limited_from_page = 1
        self.calls: list[tuple[str, str, str | None]] = []  # (接口, 博主或作品, 当时的 Cookie)
        self.original_base: str | None = None
        # (Cookie 子串, 博主 sec 或作品 id)：主页 / 详情接口返回 200 空内容（EmptyBody）
        self.empty_rules: set[tuple[str, str]] = set()
        self.resolve_delay = 0.0  # 每个短链接解析耗时（秒）
        self._resolve_sem = asyncio.Semaphore(3)  # 与真实引擎一样，同时最多解析 3 个

    def _cookie_has(self, keys: set[str]) -> bool:
        return bool(self.cookie) and any(k in self.cookie for k in keys)  # type: ignore[operator]

    def _rejected(self) -> bool:
        return self.not_logged_in or (self.invalid_from_page < 0 and self._cookie_has(self.invalid_cookies))

    def _empty(self, target: str) -> bool:
        return any(c in (self.cookie or "") and t == target for c, t in self.empty_rules)

    def original_url(self, uri: str) -> str:
        return f"{self.original_base}/f/orig-{uri}" if self.original_base else ""

    def original_headers(self) -> dict[str, str]:
        return {k: v for k, v in self.headers.items() if k.lower() != "cookie"}

    def add_user(self, sec: str, nickname: str, uid: str, works: list[RemoteWork] | None = None,
                 **kwargs) -> FakeUser:  # noqa: ANN003
        for w in works or []:
            w.author_name = w.author_name or nickname
            w.author_sec_user_id = sec
        user = FakeUser(sec, nickname, uid, list(works or []), **kwargs)
        self.users[sec] = user
        return user

    def find(self, aweme_id: str) -> RemoteWork | None:
        for u in self.users.values():
            for w in u.works:
                if w.aweme_id == aweme_id:
                    return w
        return None

    # 协议 ----------------------------------------------------------------
    async def set_cookie(self, cookie: str) -> None:
        self.cookie = cookie
        self.cookies_set.append(cookie)
        self.headers["Cookie"] = cookie

    def download_headers(self) -> dict[str, str]:
        return dict(self.headers)

    async def resolve_link(self, text: str) -> str:
        url = find_short_link(text)
        if not url:
            raise LinkError("没有找到短链接")
        if url in self.short_errors:
            raise self.short_errors[url]
        if self.resolve_delay:
            async with self._resolve_sem:
                await asyncio.sleep(self.resolve_delay)
        code = url.rstrip("/").rsplit("/", 1)[-1]
        if code in self.short_errors:
            raise self.short_errors[code]
        if code in self.short_links:
            return self.short_links[code]
        raise LinkError("短链接指向的不是博主主页")

    async def get_profile(self, sec_user_id: str) -> Profile:
        self.calls.append(("profile", sec_user_id, self.cookie))
        if sec_user_id in self.profile_errors:
            raise self.profile_errors[sec_user_id]
        if self._rejected():
            raise NotLoggedIn()
        if self._empty(sec_user_id):
            raise EmptyBody()
        u = self.users.get(sec_user_id)
        if u is None:
            raise RequestFailed("账号不存在")
        count = len(u.works) if u.aweme_count == -2 else u.aweme_count
        return Profile(sec_user_id, u.uid, u.nickname, u.avatar_url, count)

    async def iter_pages(self, sec_user_id: str, remote_count: int | None = None) -> AsyncIterator[list[RemoteWork]]:
        self.calls.append(("pages", sec_user_id, self.cookie))
        if self._rejected():
            raise NotLoggedIn()
        u = self.users.get(sec_user_id)
        if u is None:
            raise RequestFailed("账号不存在")
        if u.empty_list:
            return
        errors = self.page_errors.get(sec_user_id, {})
        works = list(u.works)
        for i in range(0, max(len(works), 1), self.page_size):
            page_no = i // self.page_size
            self.page_calls.append((sec_user_id, page_no))
            if page_no in errors:
                raise errors[page_no]
            if page_no >= self.limited_from_page and self._cookie_has(self.limited_cookies):
                raise RateLimited()
            if 0 <= self.invalid_from_page <= page_no and self._cookie_has(self.invalid_cookies):
                raise NotLoggedIn("作品列表接口缺少作品字段，Cookie 可能未登录或已失效")
            if self.page_delay:
                await asyncio.sleep(self.page_delay)
            chunk = works[i:i + self.page_size]
            if chunk:
                yield [copy.deepcopy(w) for w in chunk]

    async def get_work(self, aweme_id: str) -> RemoteWork:
        self.detail_calls.append(aweme_id)
        self.calls.append(("detail", aweme_id, self.cookie))
        if self._rejected():
            raise NotLoggedIn()
        if self._empty(aweme_id):
            raise EmptyBody()
        if aweme_id in self.gone:
            raise WorkGone()
        w = self.find(aweme_id)
        if w is None:
            raise WorkGone()
        if self.refresh:
            w = self.refresh(w)
        return copy.deepcopy(w)

    async def close(self) -> None:
        self.closed = True
