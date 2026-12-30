# 后端开发说明

Python 3.12 + FastAPI + SQLite。设计见 [../docs/01-架构设计.md](../docs/01-架构设计.md)，接口见 [../docs/02-接口约定.md](../docs/02-接口约定.md)。

## 环境

在 `backend/` 下执行（缓存放在项目内，不占 C 盘）：

```powershell
$env:UV_CACHE_DIR = ".uv-cache"
uv venv --python 3.12 .venv
uv pip install -r requirements.txt pytest pytest-asyncio httpx
```

## 测试

```powershell
.venv\Scripts\python.exe -m pytest -q
```

测试不访问抖音，也不需要真实 Cookie：`FakeEngine` 代替抖音接口，本地假文件服务器代替 CDN，时间用假时钟。

## 联调

用模拟数据启动完整后端：

```powershell
.venv\Scripts\python.exe -m tests.dev_server                                # http://127.0.0.1:5555
.venv\Scripts\python.exe -m tests.dev_server --static ..\frontend\dist      # 同时提供前端页面
```

| 参数 | 作用 |
|---|---|
| `--port` | 端口。Windows 会保留部分端口段，启动报 `winerror 10013` 时换一个 |
| `--data` | 数据目录；不填则每次新建临时目录 |
| `--fast` | 不限速，翻页不等待（Cookie 切换前的 60 秒等待仍保留，与正式行为一致） |
| `--seed-cookies` | 数据库里还没有 Cookie 时预置 3 个，用来演示切换与冷却（见下表） |

Cookie 填任意 `key=value` 即可。内置博主的链接见 `tests/dev_server.py`，短链接 `https://v.douyin.com/dev-food/`、`dev-trip`、`dev-page`、`dev-quality`、`dev-slow` 可直接粘贴。

1.1.0 联调用的数据与开关：

| 情况 | 怎么触发 |
|---|---|
| 多个 Cookie、失效后切换 | `--seed-cookies` 预置“会失效的 Cookie”“可用 Cookie”“会被限制的 Cookie”。也可以自己添加：内容含 `dev-invalid` 的 Cookie 一律返回未登录，含 `dev-limited` 的从列表第 2 页起返回“中途空内容”（临时限制，触发 60 分钟冷却）。第一个失效时，连续 2 个博主失败后等待 60 秒切换到下一个，受影响的博主重新处理 |
| 原画与列表不同 | 博主“原画与横竖版”（`dev-quality`）：第 1 个视频原画比列表大，选原画；第 2 个原画与列表相同，用列表；第 3 个原画查询失败（404），用列表 |
| 横版与竖版 | 同一博主：第 2 个视频是横版（640×360，靠旋转矩阵，浏览器按横版播放），第 1、3 个是竖版，另有竖版图集 |
| 运行较慢的任务 | 博主“慢速博主”（`dev-slow`）：3 个 8 MB 文件限速下载（`--fast` 下不限速），用来看进度、速度和取消；内容不可播放 |
| 原有情况 | 403 后刷新地址、一张图片 4 次都失败、私密账号、分页（20 个作品）、图集与实况，同 1.0.0 |

## 约束

- 只能单进程、单 worker：调度器和任务队列都在进程内。
- 只有 `app/engine/douyin.py` 可以导入上游 `src`；不要修改 `TikTokDownloader/`。
- 数据库结构变化时，在 `app/db.py` 的 `MIGRATIONS` 末尾追加新版本，不要改已发布的版本。复杂的迁移写成 Python 函数（见 `_migrate_v2`）。已有数据库升级前会用 `VACUUM INTO` 备份到 `DATA_DIR/backup/`（权限 0600，只留最近一份）；备份失败或迁移出错都会中止启动并回滚，数据保持原样。
- 原画的选择规则在 `app/original.py` 的 `choose_source`（纯函数）；宽高编码解析在 `app/mediainfo.py`，不依赖 ffmpeg。原画开关打开时，重新下载一个现有文件是原画（且仍在磁盘上）的作品，若这次只能拿到列表档，就保留原文件，作品为 completed 并记录“原画暂时获取不到，已保留现有的原画文件”，不会先下载列表档。原画开关关闭、或 `choose_source` 判断列表更好时照常替换。任务里有作品因原画不可用而用了列表档时，任务结束会写一条 warning 汇总。
- Cookie 保护规则（`app/worker.py` 的 `_cookie_strike`）：连续失败计数只在一个博主完整处理成功（重试任务是一个作品取到详情）时清零，所以列表第 2 页才被拒绝也能识别。若当前 Cookie 在本任务中成功过，而之后连续几次都是“200 空内容”（`EmptyBody`），就按临时限制处理：冷却 60 分钟、状态不变，能切换就切换；切换不了时任务以 `network_error` 结束，定时不暂停。
- 短链接解析（导入预览、批量添加）在接口层排队，最多同时 3 个；单个超时 15 秒只算它自己的解析时间，全部合计不超过 60 秒，超出的标为 error（可重试）。
- 测试里的 1.0.0 数据库由 `tests/build_v100_db.py` 用 `../.baseline/1.0.0/backend` 的代码现场生成（`tests/test_migration.py`）。仓库不包含 1.0.0 的源码，克隆后运行时这些迁移测试会自动跳过。
