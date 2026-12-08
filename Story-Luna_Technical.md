# Story-Luna 技术方案

版本 0.1 · 2026-12-09

## 1. 架构

Android 原生 App + Glance、Electron（macOS/Windows）、响应式网页通过统一 HTTPS JSON API 访问 FastAPI。初期单实例 SQLite 持久化，后续需要时迁移数据库。网页和 API 同源。客户端手动状态以服务端存储为准；服务器维护一个用户一个状态，设备独立注册。

## 2. V0.1 实现约定

- FastAPI + Python 3.12，SQLite（Python 标准库），原生 HTML/CSS/JS，无前端构建步骤。
- 初期仅两个固定账户，密码经带随机盐的 PBKDF2-HMAC-SHA256 存储。通过环境变量初始化（每人不同的强密码），数据库已有账户时保持实际密码；不提供公开注册。会话用随机不透明 token，数据库只保留哈希及过期时间，浏览器使用 HttpOnly、SameSite=Strict cookie，HTTPS 部署使用 Secure。移动和桌面后续通过独立 token 接口扩展。
- 登录失败限速；修改 API 检查认证且只能写入当前用户，JSON 写入接口拒绝跨站请求（同源校验或严格 Content-Type + SameSite，不允许 CORS）。
- 数据模型：users(id, username, password hash); sessions(token hash, user_id, expires_at); statuses(user_id, kind, note, expires_at, updated_at)。SQLite 使用参数化查询、事务、数据库文件目录持久化。
- API 约定：POST /api/login，POST /api/logout，GET /api/status（返回本人和伴侣），PUT /api/status/me（写给自己），GET /health。状态枚举 available/studying/busy/resting/chat/unknown，备注长度限制 80 字，日期 UTC ISO 8601 存储，客户端本地时间显示。过期保留原始状态并标记 is_expired。
- 网页轮询 15 秒一次，重新获得可见性或联网立即刷新；展示上次成功同步时间与失败提示。状态变化由用户发起，不保留日常状态历史。

## 3. 后续客户端和同步

Android：Kotlin、Compose、Jetpack Glance、HTTP 客户端、设备本地缓存与 WorkManager。标准 Android widget 可直接安装 APK 后添加；WorkManager 周期任务最低 15 分钟，且有省电影响。V0.2 独立做推送验证，检查 Google 服务、厂商推送的可用性、权限/接入条件、息屏/省电/重启/断网恢复；不依赖 Android 后台固定 3 分钟轮询。推送仅通知有更新，接收端重新认证拉取状态。三分钟是目标，不是保证。

电脑：Electron 使用同一 API，复用网页样式，Mac 菜单栏文字及点击展开，Windows 托盘图标和可选置顶弹窗。支持用户选择开机/登录启动；Mac 签名和 Windows 打包需分别在目标系统验证。常驻时每 30 秒拉取状态，重连/唤醒立即刷新；未来如有价值再使用 WebSocket。

自动状态：设备表维护 owner、platform、last_seen 和主动授权的设备字段；电脑每 60 秒上报使用/空闲/锁屏，超过 3 分钟无心跳显示未知（可根据实测调整），多设备不覆盖同一条手动状态；手机电量共享需用户开启，具体后台能力测试确定。

## 4. 部署及运维

建议初始 Linux 2C2G、1–3 Mbps（估计足够两人文本使用），如服务器还承载其他项目，可考虑 4C4G。Ubuntu LTS + Docker Compose，SQLite 挂载到持久卷或主机数据目录。公网用 Caddy/反向代理 TLS，域名解析到公网 IP，仅开放实际需要的端口；密码通过本地 .env 设置，不进 Git。备份 SQLite 使用一致性备份方式。

开发流程：本地运行测试 -> 两个浏览器独立会话验收 -> 公网部署 -> 两部设备不同网络测试。使用私有 Git 仓库协作（仓库由用户提供后再同步）。

## 5. 资料

- Android Glance 刷新：https://developer.android.com/develop/ui/compose/glance/glance-app-widget
- Android WorkManager 周期任务：https://developer.android.com/reference/androidx/work/PeriodicWorkRequest
- Electron 托盘：https://www.electronjs.org/docs/latest/api/tray/
- Electron 设备状态：https://www.electronjs.org/docs/latest/api/power-monitor/
