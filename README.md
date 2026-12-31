<img src="frontend/public/logo.svg" width="72" alt="">

# Douyin-Downloader-Docker

**抖音订阅下载器 · Docker / NAS 版**

在 NAS 上运行的抖音博主订阅下载工具：网页管理订阅，每天在指定时段自动下载新作品。基于 [DouK-Downloader](https://github.com/JoeanAmier/TikTokDownloader) 二次开发。

主要功能：

- 批量添加博主，首次下载全部历史作品，之后只下载新作品
- 按时段和星期自动运行，断点续传，失败重试，中断后续跑
- 优先下载原画；支持视频、图集、实况
- 多个 Cookie，失效或被限制时自动切换
- 网页中浏览、连续播放、重新下载、删除作品；电脑和手机都可用
- 抖音模式：上下滑动连续播放已下载的作品，可随机或按最新顺序
- 订阅清单导出为 CSV，也可以导入

> **免责声明**：仅供个人学习使用。请遵守当地法律和抖音的用户协议，尊重作者的著作权，不要传播或商用下载的内容。本项目与抖音官方无关，使用产生的后果由使用者自行承担。

## 界面预览

截图中的博主、作品和数据都是虚构的。界面有浅色和深色两种主题。

### 抖音模式

![电脑端抖音模式](docs/images/feed-desktop.webp)

### 电脑端

| 概览 | 作品 |
|---|---|
| ![概览](docs/images/dashboard.webp) | ![作品](docs/images/works.webp) |
| **博主订阅** | **任务与日志** |
| ![博主订阅](docs/images/subscriptions.webp) | ![任务与日志](docs/images/runs.webp) |

多个 Cookie 的管理：

![多个 Cookie 的管理](docs/images/cookies.webp)

### 手机端

| 概览 | 作品 | 抖音模式 | 删除确认 |
|---|---|---|---|
| ![手机概览](docs/images/mobile-dashboard.webp) | ![手机作品页](docs/images/mobile-works.webp) | ![手机抖音模式](docs/images/mobile-feed.webp) | ![手机删除确认](docs/images/mobile-delete.webp) |

抖音模式点“旋转”后的横屏画面：

![手机抖音模式横屏](docs/images/mobile-rotated.webp)

## 部署到绿联 NAS（DX4600+）

从 [Releases](../../releases/latest) 下载两个文件：镜像 `douyin-downloader-docker-1.2.1.tar.gz` 和 `docker-compose.yml`。其他 x86_64 的 NAS 或 Linux 主机步骤相同。

### 1. 放好文件

在 NAS 的共享文件夹里新建一个目录，例如 `docker/douyin`，把两个文件放进去。

### 2. 查看用户 ID

在 NAS 设置中开启 SSH，用你的 NAS 账号登录后执行：

```sh
id
```

记下 `uid=` 和 `gid=` 后面的数字，填到 `docker-compose.yml` 的 `PUID` 和 `PGID`。这样下载的文件归你的账号所有，在文件管理器里可以正常移动和删除。

### 3. 修改 docker-compose.yml

每一项的含义见 [docker-compose 编写说明](docs/docker-compose说明.md)。

- **下载位置**：把 `./downloads` 改成想存放视频的文件夹，例如 `/volume1/视频/抖音`。冒号右边的 `/downloads` 不要改。实际路径以 NAS 上 `pwd` 显示的为准。
- **端口**：5555 被占用时，改冒号左边的数字。

### 4. 启动

进入刚才的目录（路径以实际为准）：

```sh
cd /volume1/docker/douyin
sudo docker load -i douyin-downloader-docker-1.2.1.tar.gz
sudo docker compose up -d
```

也可以在绿联的 Docker 应用里导入镜像，再用 `docker-compose.yml` 创建项目。

### 5. 打开网页

浏览器访问 `http://NAS的IP:5555`，设置管理员密码。**请在启动后马上设置**，设置之前局域网内任何人都可以抢先设置。

## 开始使用

1. **填 Cookie**：在“系统设置 → 抖音账号”添加抖音 Cookie（获取方法见下）。
2. **添加博主**：在“博主订阅”点“添加博主”，粘贴主页链接或分享链接，每行一条，预览后确认。
3. **检测 Cookie**：回到“抖音账号”点“检测”。
4. **设置定时**：选择时段和星期并开启。也可以随时点“立即下载”。

需要知道的规则：

- 新订阅的博主会下载**全部历史作品**，之后只下载新作品。首次下载可能很久，请留意磁盘空间。
- 时段只决定**何时开始**。任务开始后会一直运行到全部处理完，可能超过结束时间。
- 单个文件失败后最多重试 3 次，仍失败就停止，以后不会自动再试，可在“作品”页手动重试。
- 删除的作品以后不会自动下载，可手动“重新下载”。
- **原画**默认打开（“系统设置 → 下载与画质”）：分辨率通常与普通最高档相同，但压缩少得多，文件平均约大 10 倍，且更常见 H.265 编码。取不到原画时会用普通最高档。
- 已下载的作品不会自动换成原画。需要时在“作品”页批量勾选后重新下载，新文件完整下好才替换旧文件。
- 磁盘剩余空间低于设定值（默认 10 GB）时，任务会停止。

### 抖音模式

从导航进入，只播放已下载完成的作品，图集和实况也会播放。

- 手机：上下滑动切换，单击暂停，图集左右滑动看图；点“旋转”把画面转成横屏，再点恢复。
- 电脑：滚轮或 ↑↓ 键切换，空格暂停。
- 不想要的作品可点“删除”，确认后删掉 NAS 上的文件，以后不会自动下载。
- 没有声音时，点“点击开声音”。

iPhone 的浏览器不允许网页隐藏工具栏。需要全屏时，在分享菜单选择“添加到主屏幕”，再从桌面图标打开，可能需要重新登录一次。

### 多个 Cookie

可以保存最多 10 个，同一时间只用一个，按列表顺序选用。当前的失效或被临时限制时，等待 60 秒后自动换下一个，每个任务最多换 2 次。

这只是备用，不能防止封号：同一网络下的多个账号仍可能被平台关联。

### 导出和导入订阅

在“博主订阅”右上角“⋯”中操作。导出的 CSV 可以用 Excel 编辑，包含主页链接、昵称、备注和启用状态；不含 Cookie、密码和下载记录，**不是完整备份**。导入时先预览再确认，已有的博主保持不变。

### 获取抖音 Cookie

1. 在电脑浏览器打开 `https://www.douyin.com` 并登录。
2. 按 F12 打开开发者工具，切到“网络”（Network），刷新页面。
3. 点击任意一个发往 `www.douyin.com` 的请求，在“请求标头”里找到 `Cookie`，复制冒号后的全部内容。

Cookie 相当于你的登录凭证，不要发给别人。它会过期，失效时页面顶部会提示，重新获取并保存即可。退出网页登录通常也会让它失效。

## 环境变量

| 变量 | 默认值 | 说明 |
|---|---|---|
| `PUID` / `PGID` | `1000` | 运行服务、拥有下载文件的用户和组 |
| `TZ` | `Asia/Shanghai` | 时区，影响定时和日期 |
| `PORT` | `5555` | 容器内端口，一般不用改 |

## 维护

**查看日志**

```sh
sudo docker logs --tail 100 douyin-downloader-docker
```

**忘记密码**

```sh
sudo docker exec -it douyin-downloader-docker python -m app.cli reset-password
```

**备份**：先停止容器，再复制 `data` 目录，最后启动。作品文件在下载目录，另行备份。

```sh
sudo docker compose stop
sudo cp -a data data-backup
sudo docker compose start
```

**升级**：先备份，导入新镜像，把 `docker-compose.yml` 里的版本号改成新版本，再执行 `sudo docker compose up -d`。`data` 和下载目录会保留。

早期版本的镜像和容器名是 `douyin-subscription`，现已改为 `douyin-downloader-docker`。从旧名称切换时，先在原目录执行 `sudo docker compose down`（不会删除 `data` 和下载目录），再换上新的 `docker-compose.yml`，把端口、`PUID`/`PGID` 和文件夹改成与原来一致后启动。

从 1.0.0 升级时，首次启动会自动转换数据库，并把原数据库备份到 `data/backup/`。升级后不能直接换回 1.0.0；需要退回时，停止容器，用升级前备份的 `data` 目录替换现在的，再改回旧版本号启动。

## 安全说明

- 只适合在局域网使用，没有 HTTPS，不要把端口直接映射到公网。
- 抖音 Cookie **以明文**保存在 `data/app.db` 中（升级时的自动备份 `data/backup/` 里也有），仅靠文件权限保护。不要分享 `data` 目录及其备份。

## 常见问题

| 现象 | 处理 |
|---|---|
| 容器反复重启，日志提示“无法写入” | 检查文件夹权限，或核对 `PUID`/`PGID` |
| 提示 Cookie 失效 | 重新获取并更新，或添加另一个。如果确认有效，点“检测”恢复 |
| 有的视频只有声音没有画面 | 浏览器不支持该编码（H.265，原画中较常见），下载到本机播放，或换用支持的浏览器 |
| 所有博主突然都获取失败 | 可能是抖音接口变化，需要更新上游代码并重新构建 |

## 自行构建镜像

上游源码以 Git 子模块引用（固定在提交 `c2028c7`），克隆时要一并取回：

```sh
git clone --recurse-submodules https://github.com/Lance-He/Douyin-Downloader-Docker.git
cd Douyin-Downloader-Docker
docker build --platform linux/amd64 -t douyin-downloader-docker:1.2.1 .
docker save douyin-downloader-docker:1.2.1 | gzip > douyin-downloader-docker-1.2.1.tar.gz
```

开发说明见 [backend/README.md](backend/README.md)，设计见 [docs](docs/)。

只开发前端时可使用内置的模拟数据，不需要后端：

```sh
cd frontend
npm ci
npm run dev:mock   # http://localhost:5173
npm run test
```

## 许可

本项目基于 GPL-3.0 许可的 [DouK-Downloader](https://github.com/JoeanAmier/TikTokDownloader)（作者 JoeanAmier），同样以 [GPL-3.0](LICENSE) 发布，感谢原作者。界面参照了 LeiBox 等组件的设计，署名见 [frontend/NOTICE.md](frontend/NOTICE.md)。自己使用没有限制；向他人提供镜像时，需要同时提供完整源代码。
