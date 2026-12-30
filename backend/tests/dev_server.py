"""联调用后端：FakeEngine + 本地假文件服务器，不访问抖音、不需要有效 Cookie。

在 backend 目录下运行：

    .venv\\Scripts\\python -m tests.dev_server                 # 默认 http://127.0.0.1:5555
    .venv\\Scripts\\python -m tests.dev_server --port 5555 --data D:\\tmp\\dy-dev --fast

- 数据默认放在系统临时目录（每次启动新建，启动时打印路径），用 --data 指定可保留数据；
- 内置几个博主（含真实可播放的短视频、图片、实况，以及 403/部分失败/私密等情况）；
- Cookie 随便填一个 key=value 格式即可；
- 仅供开发联调，不会进入正式镜像（.dockerignore 排除了 backend/tests）。

--scenario proc 供进程级测试（tests/test_process.py）使用。
"""

from __future__ import annotations

import argparse
import logging
import os
import tempfile
from pathlib import Path

import uvicorn

from app.config import Config
from app.context import AppContext
from app.engine import RequestFailed
from app.main import build_app
from app.redact import setup_logging
from tests.fake_engine import FakeEngine, gallery, video
from tests.fake_files import FakeFileServer

ASSETS = Path(__file__).resolve().parent / "assets"
LIST_SECS = [
    "MS4wLjABAAAAexample_FoodUser-000000000000000000000001",
    "MS4wLjABAAAAexample_TripUser-000000000000000000000002",
]
SEC_PAGING = "MS4wLjABAAAAdevPagingUser000000000000000001"
SEC_TROUBLE = "MS4wLjABAAAAdevTroubleUser00000000000000002"
SEC_PRIVATE = "MS4wLjABAAAAdevPrivateUser00000000000000003"
SEC_QUALITY = "MS4wLjABAAAAdevQualityUser00000000000000004"
SEC_SLOW = "MS4wLjABAAAAdevSlowUser0000000000000000005"
# 预置的 Cookie（--seed-cookies）：内容含 dev-invalid 的会被当作失效，含 dev-limited 的第 2 页起被临时限制
DEV_COOKIES = [
    ("会失效的 Cookie", "sessionid_ss=dev-invalid-0001; ttwid=dev-ttwid-a"),
    ("可用 Cookie", "sessionid_ss=dev-valid-0002; ttwid=dev-ttwid-b"),
    ("会被限制的 Cookie", "sessionid_ss=dev-limited-0003; ttwid=dev-ttwid-c"),
]


def rotate_landscape(mp4: bytes) -> bytes:
    """把竖版 MP4 的 tkhd 旋转矩阵改为 90°：浏览器按横版播放，后端读出的宽高也是横版。"""
    import struct

    out = bytearray(mp4)
    pos = 0
    while (i := out.find(b"tkhd", pos)) > 0:
        body = i + 4
        version = out[body]
        off = body + 4 + (32 if version == 1 else 20) + 16
        one = 0x10000
        out[off:off + 36] = struct.pack(">9i", 0, one, 0, -one, 0, 0, 0, 0, 0x40000000)
        pos = i + 4
    return bytes(out)


def _aid(n: int) -> str:
    return f"76{n:017d}"


def build_dev_dataset(engine: FakeEngine, files: FakeFileServer, fast: bool) -> None:
    delay = 0.0 if fast else 0.03
    chunk = 64 * 1024

    def add(name: str, ctype: str, **kw) -> str:  # noqa: ANN003
        files.add(name, (ASSETS / name).read_bytes(), content_type=ctype, delay=delay, chunk=chunk, **kw)
        return files.url(name)

    va, vb, live = add("video_a.mp4", "video/mp4"), add("video_b.mp4", "video/mp4"), add("live_clip.mp4", "video/mp4")
    imgs = [add(f"image_{i}.jpeg", "image/jpeg") for i in range(1, 5)]
    ca, cb = add("cover_a.jpeg", "image/jpeg"), add("cover_b.jpeg", "image/jpeg")
    avatars = [add(f"avatar_{i}.png", "image/png") for i in range(1, 4)]

    # 博主一：视频，含一个置顶旧作品
    works = [video(_aid(i), va if i % 2 else vb, title=f"美食日记第 {i} 期 #家常菜", days_ago=i,
                   cover_url=ca if i % 2 else cb) for i in range(1, 7)]
    works[5].is_top = True
    works.insert(0, works.pop(5))
    engine.add_user(LIST_SECS[0], "美食小王", "100001", works, avatar_url=avatars[0])

    # 博主二：图集与实况
    engine.add_user(LIST_SECS[1], "旅行图集", "100002", [
        gallery(_aid(11), imgs[:3], title="周末去爬山，风景太好了", days_ago=1),
        gallery(_aid(12), [imgs[3], live, imgs[0]], title="实况照片：海边日落", days_ago=2, live=[False, True, False]),
        gallery(_aid(13), imgs[1:], title="", days_ago=3),
        video(_aid(14), va, title="一段旅行视频" + "很长的标题" * 20, days_ago=4, cover_url=ca),
    ], avatar_url=avatars[1])

    # 博主三：作品多，用于分页
    engine.add_user(SEC_PAGING, "分页测试博主", "100003", [
        video(_aid(100 + i), vb if i % 3 else va, title=f"分页作品 {i}", days_ago=10 + i, cover_url=cb)
        for i in range(1, 21)
    ], avatar_url=avatars[2])

    # 博主四：403 后刷新地址成功；一张图片第一次 4 次都失败（手动重试后成功）
    files.add("token.mp4", (ASSETS / "video_b.mp4").read_bytes(), tokens={"fresh"}, delay=delay, chunk=chunk)
    files.add("flaky.jpeg", (ASSETS / "image_2.jpeg").read_bytes(), content_type="image/jpeg",
              statuses=[500, 500, 500, 500])
    engine.add_user(SEC_TROUBLE, "异常情况博主", "100004", [
        video(_aid(201), files.url("token.mp4", "expired"), title="地址过期后刷新", days_ago=1),
        gallery(_aid(202), [imgs[0], files.url("flaky.jpeg"), imgs[2]], title="有一张图会失败", days_ago=2),
    ])

    def refresh(w):  # noqa: ANN001, ANN202
        for f in w.files:
            f.url = f.url.replace("t=expired", "t=fresh")
        return w

    engine.refresh = refresh

    # 博主五：私密账号（主页请求失败）
    engine.add_user(SEC_PRIVATE, "私密账号", "100005", [])
    engine.profile_errors[SEC_PRIVATE] = RequestFailed("该账号为私密账号，需要关注后才能获取作品")

    # 博主六：原画与列表不同（原画是 video_a，列表是更小的 video_b，同分辨率，按大小选原画）；横版与竖版
    engine.original_base = files.base
    files.add("orig-dev-q1", (ASSETS / "video_a.mp4").read_bytes(), delay=delay, chunk=chunk)
    landscape = rotate_landscape((ASSETS / "video_a.mp4").read_bytes())
    files.add("landscape.mp4", landscape, delay=delay, chunk=chunk)
    files.add("orig-dev-q2", landscape, delay=delay, chunk=chunk)
    vb_size = len((ASSETS / "video_b.mp4").read_bytes())
    engine.add_user(SEC_QUALITY, "原画与横竖版", "100006", [
        video(_aid(301), vb, title="原画比列表更清晰（会选原画）", days_ago=1, cover_url=ca, uri="dev-q1",
              width=360, height=640, size=vb_size, codec="h264"),
        video(_aid(302), files.url("landscape.mp4"), title="横版视频（原画与列表相同，用列表）", days_ago=2, cover_url=cb, uri="dev-q2",
              width=640, height=360, size=len(landscape), codec="h264"),
        video(_aid(303), va, title="竖版视频（原画查询失败，用列表）", days_ago=3, cover_url=ca, uri="dev-missing",
              width=360, height=640, size=len((ASSETS / "video_a.mp4").read_bytes()), codec="h264"),
        gallery(_aid(304), [imgs[0], imgs[1]], title="竖版图集", days_ago=4),
    ])

    # 博主七：运行较慢的任务（3 个 8 MB 文件限速下载，内容不可播放，只用来看进度、速度和取消）
    from tests.conftest import blob

    for i in range(3):
        files.add(f"slow{i}.mp4", blob(8 * 1024 * 1024, 70 + i), delay=0.0 if fast else 0.05, chunk=32 * 1024)
    engine.add_user(SEC_SLOW, "慢速博主", "100007", [
        video(_aid(401 + i), files.url(f"slow{i}.mp4"), title=f"大文件 {i + 1}（仅演示进度，无法播放）", days_ago=i)
        for i in range(3)
    ])

    engine.invalid_cookies = {"dev-invalid"}
    engine.limited_cookies = {"dev-limited"}
    engine.short_links.update({"dev-food": LIST_SECS[0], "dev-trip": LIST_SECS[1], "dev-page": SEC_PAGING,
                               "dev-quality": SEC_QUALITY, "dev-slow": SEC_SLOW})
    engine.page_size = 6
    engine.page_delay = 0.0 if fast else 0.5


def build_proc_dataset(engine: FakeEngine, files_url: str) -> None:
    """进程级测试：两个大文件，由测试进程里的假文件服务器提供。"""
    engine.add_user("MS4wLjABAAAAprocUser000000000000000000001", "进程测试", "900001", [
        video(_aid(901), f"{files_url}/f/p1.mp4", title="大文件一", days_ago=0),
        video(_aid(902), f"{files_url}/f/p2.mp4", title="大文件二", days_ago=1),
    ])
    engine.page_size = 10


class DevContext(AppContext):
    def __init__(self, *a, seed_cookies: bool = False, **k) -> None:  # noqa: ANN002, ANN003
        super().__init__(*a, **k)
        self.seed_cookies = seed_cookies

    async def start(self) -> None:
        await super().start()
        if self.seed_cookies and not await self.db.scalar("SELECT COUNT(*) FROM cookies"):
            for name, value in DEV_COOKIES:
                await self.cookies.create(name, value)


def main() -> None:
    p = argparse.ArgumentParser(description="FakeEngine 联调后端")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=5555)
    p.add_argument("--data", help="数据根目录（其下 data/ 与 downloads/）；默认新建临时目录")
    p.add_argument("--static", default=os.environ.get("STATIC_DIR"), help="前端构建产物目录（可选）")
    p.add_argument("--fast", action="store_true", help="不限速，翻页不等待")
    p.add_argument("--scenario", choices=["dev", "proc"], default="dev")
    p.add_argument("--files-url", help="使用外部假文件服务器（proc 场景）")
    p.add_argument("--seed-cookies", action="store_true",
                   help="数据库里没有 Cookie 时预置 3 个：会失效、可用、会被临时限制（演示切换与冷却）")
    args = p.parse_args()

    setup_logging()
    root = Path(args.data) if args.data else Path(tempfile.mkdtemp(prefix="douyin-dev-"))
    config = Config(data_dir=root / "data", download_dir=root / "downloads",
                    static_dir=Path(args.static) if args.static else None, dev=True,
                    tz_name=os.environ.get("TZ") or "Asia/Shanghai")
    engine = FakeEngine()
    files = None
    if args.scenario == "proc":
        build_proc_dataset(engine, args.files_url)
    else:
        files = FakeFileServer().start()
        build_dev_dataset(engine, files, args.fast)
    ctx = DevContext(config, engine=engine, seed_cookies=args.seed_cookies)
    app = build_app(ctx)
    logging.getLogger("app").info("联调后端：http://%s:%s  数据目录：%s  文件服务器：%s", args.host, args.port, root,
                                  files.base if files else args.files_url)
    print(f"DEV_SERVER_READY data={root}", flush=True)
    server = uvicorn.Server(uvicorn.Config(app, host=args.host, port=args.port, log_config=None,
                                           timeout_graceful_shutdown=5))
    server.run()


if __name__ == "__main__":
    main()
