# docker-compose.yml 编写说明

直接使用仓库根目录的 [docker-compose.yml](../docker-compose.yml)，一般只需要改端口、`PUID`/`PGID` 和下载文件夹。

## 最小可用写法

```yaml
services:
  douyin:
    image: douyin-downloader-docker:1.2.2
    pull_policy: never
    container_name: douyin-downloader-docker
    restart: unless-stopped
    stop_grace_period: 20s
    ports:
      - "5555:5555"
    environment:
      TZ: Asia/Shanghai
      PUID: "1000"
      PGID: "1000"
    volumes:
      - ./data:/data
      - ./downloads:/downloads
```

## 各项说明

| 项 | 能否修改 | 说明 |
|---|---|---|
| `image` | 升级时改 | 标签要与 `docker load` 导入的版本一致 |
| `pull_policy: never` | 不要改 | 镜像没有发布到 Docker Hub，去掉后可能会尝试联网拉取而失败 |
| `container_name` | 不建议改 | README 中查看日志、重置密码的命令使用这个名称 |
| `platform` | 不要改 | 镜像只支持 `linux/amd64`（x86_64） |
| `ports` | 改左边 | `"访问端口:5555"`。例如 `"35555:5555"`，访问 `http://NAS的IP:35555` |
| `TZ` | 一般不改 | 定时任务和日期按这个时区计算 |
| `PUID` / `PGID` | 建议改 | 在 NAS 上执行 `id` 查看。下载的文件归这个用户，必须加引号写成字符串 |
| `/data` 的左边 | 可改 | 数据库、Cookie、封面、升级备份。**含登录凭证，不要共享** |
| `/downloads` 的左边 | 建议改 | 视频存放位置，例如 `/volume1/视频/抖音:/downloads` |
| `logging` | 可改 | 限制容器日志大小，避免占满磁盘 |
| `stop_grace_period` | 不建议改 | 停止时保存进度，太短会被强制结束（重启后仍会续传） |

冒号**左边是 NAS 上的真实路径，右边是容器内路径，右边都不要改**。

## 注意

- 缩进用空格，不能用 Tab。
- 只能运行一个容器，不要让两个容器共用同一个 `data`。
- 没有 HTTPS，只在局域网使用，不要把端口映射到公网。
- 不要在这个文件里写 Cookie 或密码，它们在网页中设置。

## 常用命令

```sh
docker compose up -d          # 启动，或修改配置后重新应用
docker compose logs --tail 100
docker compose stop           # 停止
docker compose config         # 检查写法是否正确
```

## 升级

```sh
docker compose stop
cp -a data data-backup
docker load -i douyin-downloader-docker-新版本.tar.gz
# 把 image 的版本号改成新版本
docker compose up -d
```
