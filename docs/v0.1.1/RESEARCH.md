# ourStatus V0.1.1 竞品调研

核对日期：2026-12-10。依据官方帮助、商店页面及开源仓库 README，未进行各应用真机测试。链接包含可查看的官方界面示例或产品截图。仓库内的线框图使用虚构的演示数据。

## 结论

首屏优先回答「对方正在做什么、预计什么时候结束」。本人状态卡保持紧凑，快捷状态用于带入编辑草稿，确认后再发布。手动状态、预计结束、数据新鲜度分别表达。保留轻量文字备注和两人共享模型。

| 参考 | 可核对的机制 | 本轮设计决定 | 来源 |
| --- | --- | --- | --- |
| Widgetable | 桌面群组小组件能扫读朋友当前活动；提供活动预设 | 将伴侣卡做成可独立阅读的一块，优先展示图标和状态词，减少操作和滚动 | [Google Play 功能及截图](https://play.google.com/store/apps/details?id=com.widgetable.theme.android&hl=en) |
| Slack | 可用预设、Emoji、文字和清除时限；手动状态与 active/away 分开 | 保留预设、备注和可选时长。同步异常只说明数据可能陈旧，不当作伴侣离线 | [状态设置](https://slack.com/help/articles/201864558-Set-your-Slack-status-and-availability)、[状态与在线](https://docs.slack.dev/apis/web-api/user-presence-and-status/) |
| Discord | 个人菜单进入状态编辑；自定义状态时长与在线状态独立；保存后生效 | 默认收起编辑器，每次显式保存；采用自有时分秒滚轮。到期保留「等待确认」语义 | [自定义状态与界面截图](https://support.discord.com/hc/en-us/articles/360035407531-Custom-Status) |
| Locket | 好友照片直达主屏，避免反复打开应用找更新 | 将查看和更新状态的入口缩短。图片发送作为未来方向 | [App Store 产品页](https://apps.apple.com/us/app/locket-widget/id1600525061) |
| Between | 一对一空间里组织照片、纪念日、计划 | 保持温和、私密的双人空间语气。共享日程排到后续版本 | [官网与产品图](https://between.us/?lang=en) |
| 心动日常 | 提供情侣空间和生活记录，也描述定位、轨迹和设备活动记录 | 私人空间的信息组织可参考。V0.1.1 只发布用户主动填写的信息 | [App Store 产品页](https://apps.apple.com/cn/app/id1534020402) |
| Statusboard | 面向常驻小屏的可用性看板，可配置状态名称与颜色 | 320px 检查伴侣卡可扫读，提取通用卡片和状态样式，网页继续沿用登录模型 | [GitHub README](https://github.com/jwoglom/statusboard) |

后续模块参考：[PairNest](https://github.com/YourSigh/pairnest) 的双人空间、[Homestead](https://github.com/phattbeats/homestead) 的共享清单、[Musubi](https://github.com/f-tuma/musubi) 的共享日历、[SharedMoments](https://github.com/tech-kev/SharedMoments) 的纪念与清单。上述仓库未做代码质量或许可证审计，本版仅采用交互思路。

## 结合 V0.1 的改动优先级

1. **P0 首屏**：V0.1 两张卡片加常驻表单，查看和编辑视觉权重接近。伴侣卡放在首位，把预计结束与剩余时长放在同组。首页不展开完整表单。
2. **P0 状态更新时间与失效**：相对更新时间、预计结束时间和最近一次成功同步分别展示。预计结束到了不等于对方有空，断网也不等于对方不在线。
3. **P0 编辑**：使用用户指定的三列滚轮「时 / 分 / 秒」替换固定时长下拉菜单。页面查看状态无需编辑。只在确认保存后写入。
4. **P0 跨宽度**：手机、窄网页、电脑均使用一套响应式界面，交付实际开发后的浏览器截图。
5. **后续**：活动类别和沟通意愿可分开，但现有状态枚举继续使用；小组件、原生客户端、邀请和共享清单暂缓。

原创 [布局线框图](assets/layout-wireframes.svg) 是结构参考，具体行为以 [改版任务书](CODEX_TASK.md) 为准。
