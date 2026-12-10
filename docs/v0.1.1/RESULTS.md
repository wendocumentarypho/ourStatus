# V0.1.1 本地验收记录

环境为 Windows、Python 3.12.16、Playwright 1.65.3 和 Chrome 159.0.8154.59。验收脚本在本机启动 Uvicorn，每项测试独立使用临时 SQLite。截图使用脚本生成的演示状态和备注。

## 复现

```powershell
python -m pip install -r requirements-dev.txt
python -m pip install playwright
python -m playwright install chromium
python -m tests.test_app
$env:STORY_LUNA_SCREENSHOTS = 'docs/v0.1.1/assets/screenshots'
python -m tests.browser_smoke
```

如果使用本机 Chrome，可设置 `CHROMIUM_PATH` 指向其可执行文件。省略 `STORY_LUNA_SCREENSHOTS` 时，浏览器测试不写入截图。

## 实测结果

| 场景 | 结果 |
| --- | --- |
| API 回归 | 8 项通过。覆盖账户初始化、认证与会话、限速、本人写入权限、状态校验、到期及持久化。 |
| 网页端到端 | 5 项通过。Story → Luna 自动同步 14.81 秒，Luna → Story 14.70 秒。验证保存中提示、快捷草稿、取消、旧轮询响应、断网重试、会话失效、刷新和真实进程重启。 |
| 时间输入 | 三列通过鼠标滚轮、方向键、直接输入及 Chromium 模拟触摸验收。覆盖 1 秒、30 分钟、23:59:59、全零与越界、重置、清除时间、保留有效截止时间和超短时长失败后重试。 |
| 倒计时 | 每秒本地更新且无每秒 API 请求。刷新恢复，切回页面校准，到期显示「等待确认」，原状态保留。 |
| 响应式 | 320、390、768、1440 px 检查通过。默认折叠，长备注可换行，按钮和滚轮保持在视口内，键盘焦点可见。 |

API 测试运行时 Starlette 对当前的 `httpx` 测试依赖发出弃用提示，8 项均通过。

## 截图

| 宽度 | 页面 |
| --- | --- |
| 320 px | [窄窗首页](assets/screenshots/status-320.png) |
| 390 px | [移动首页与展开的三列时分秒滚轮](assets/screenshots/status-390.png) |
| 1440 px | [桌面双列首页](assets/screenshots/status-1440.png) |

768 px 也执行了布局检查。手机视口和触屏滑动使用 Chromium 模拟，未在手机真机、Safari、Firefox 或屏幕阅读器上测试。跨网络同步和公网部署不在本地验收范围。
