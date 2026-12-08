# Story-Luna V0.1

双人异地状态面板。当前版本为响应式网页及 FastAPI 服务，后续接入手机桌面和电脑常驻组件。

## 本地启动

需要 Python 3.12。打开此目录，在终端中执行：

```sh
python -m venv .venv
# macOS/Linux:
source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

给两个账号分别设置至少 12 字符的不同密码。macOS/Linux 示例（把示例值替换成自己生成的强密码）：

```sh
export STORY_PASSWORD='替换为Story强密码'
export LUNA_PASSWORD='替换为Luna强密码'
export SECURE_COOKIE=0
python -m uvicorn app:app --reload
```

Windows PowerShell 使用 `$env:STORY_PASSWORD = '...'`、`$env:LUNA_PASSWORD = '...'` 和 `$env:SECURE_COOKIE = '0'`。本地 HTTP 仅用于开发；默认启用 Secure cookie。打开 http://127.0.0.1:8000，用两个浏览器或普通/无痕窗口分别登录 Story 和 Luna。

首次启动初始化账户，已有数据库时环境变量不会重置密码。数据文件位于 data/story-luna.db。

## 测试

```sh
python -m pip install -r requirements-dev.txt
python -m tests.test_app
```

## 公网部署

准备 Linux 云服务器、Docker Compose、解析到公网 IP 的域名，放行 TCP 80/443，SSH 仅开放给管理人员。将本目录上传，复制 .env.example 为 .env，填写两个不同的强密码和域名（不要带 https://）。运行：

```sh
docker compose up -d --build
docker compose ps
docker compose logs --tail=80 app caddy
```

Caddy 在域名解析与网络配置正确后自动处理 HTTPS；访问 https://你的域名。用不同网络分别登录，修改并观察两端状态。禁止把 .env、SQLite 数据库或真实凭证提交 Git。更新后用 docker compose up -d --build 重启。持久卷保存数据库；不要执行 docker compose down -v（会删除数据）。部署后应安排 SQLite 一致性备份。

## 验收

- Story 修改为学习中、30 分钟后结束，Luna 页面在保持活跃联网时下一次 15 秒轮询看到更新。
- Luna 修改状态，Story 同样可见；切换账号验证只能修改本人。
- 重启服务、刷新页面确认持久化。断网时显示最后同步时间及失败状态，再联网自动恢复。
- 手机小组件、Mac 菜单栏、Windows 托盘和自动设备状态尚待后续迭代。

PRD 与技术方案见同目录 Markdown 文档。

浏览器端可选自动化冒烟测试（需安装 Playwright 及 Chromium）：`python -m pip install playwright`，`python -m playwright install chromium`，`python -m tests.browser_smoke`。如使用系统 Chromium，可设置 CHROMIUM_PATH。
