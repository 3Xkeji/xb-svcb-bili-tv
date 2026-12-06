# B 站电视（XB-SVCB 插件）

在 XB-SVCB 里看电视节目单：把 B 站网页上的**排行、番剧、电影、纪录片、直播**整理成
一块“电视墙”，选好节目后用浏览器打开 B 站网页播放。

**只指向 B 站**：插件只接受 `bilibili.com` / `b23.tv` 域名，任何其它地址（YouTube、
普通网页、`javascript:` 等）都会被拒绝。

创作者：**3X科技 · DeepSeek（AI 协作）**

---

## 功能

| 区域 | 内容 |
| --- | --- |
| 分区条 | 全站排行、动画、国创、音乐、游戏、科技、影视、纪录片、舞蹈、生活、美食、番剧、国创番剧、电影、PGC 纪录片、直播 |
| 节目卡 | 封面、标题、UP 主 / 集数、播放量、时长、排名、直播标记 |
| 搜索框 | 粘贴 BV 号或 B 站链接（视频 / 番剧 ep / 直播间），直接定位 |
| 播放弹窗 | 先尝试内嵌播放；内嵌不行就点「在浏览器打开」 |
| 语言 | 中文 / English / 日本語 |

数据来自 B 站公开接口，**不需要登录**，也不下载视频：

- 排行：`api.bilibili.com/x/web-interface/ranking/v2`
- 番剧/电影/纪录片：`api.bilibili.com/pgc/season/index/result`
- 直播：`api.live.bilibili.com/room/v1/room/get_user_recommend`

## 为什么播放要交给浏览器

插件页面运行在宿主的 `sandbox="allow-scripts"` iframe 里（opaque origin），这个沙箱
会**继承给页面里再嵌套的 iframe**，所以把 B 站播放器嵌进来时，它的脚本拿不到正常
的 origin，播放器内部的鉴权和取流请求容易被浏览器拦掉。

因此本插件的策略是：

1. 先在内嵌窗口尝试播放（部分视频可以）；
2. 不行就点「在浏览器打开」，用系统默认浏览器打开 `bilibili.com` 对应页面 —— 这条路永远可用。

插件页面不会绕过沙箱，也不做任何破解或去广告行为。

## 文件

```text
xb-svcb-bili-tv/
├─ xb-svcb-plugin.json        清单（runtime = hybrid）
├─ plugin.py                  后端动作：labels / feed / resolve / open
├─ dist/frontend/index.html   电视墙页面（原生 HTML/CSS/JS，无构建）
└─ README.md
```

## 权限

| 权限 | 用途 |
| --- | --- |
| `python.execute` | 运行读取节目单、打开浏览器的动作 |
| `filesystem.data` | 保存语言偏好等配置 |
| `network` | 读取 B 站公开接口（HTTPS） |
| `process` | 调起系统默认浏览器打开 B 站页面 |

## 数据与卸载

- 配置：`plugin-data/com.xbsvcb.bili-tv/`
- 独立环境（1.0 起）：`plugin-environments/com.xbsvcb.bili-tv/`
- 卸载会删除代码、`plugin-data/com.xbsvcb.bili-tv` 与 `plugin-environments/com.xbsvcb.bili-tv`。

## 已知限制

- 只读公开数据：不登录、不投币、不点赞、不下载；
- 排行榜和直播列表随 B 站接口变化，接口抽风时会显示加载失败；
- 封面图来自 B 站 CDN，网络不通时显示占位字母 `B`；
- 内嵌播放受宿主沙箱限制，不保证成功，推荐「在浏览器打开」；
- 直播在内嵌窗口里可能需要登录，建议直接用浏览器看。

## 兼容性

- XB-SVCB 0.1.x 与 1.0：清单在两代解析器上都校验通过（hybrid + `frontend.entry` + `python.entry`）；
- 只在有网的环境下有用；离线时页面会提示加载失败。

## 更新记录

**1.0.1**

- 修复「未注册 Python 动作：open_url」：动作注册名与清单 handler 现在一致；
- 「在浏览器打开」可以正常调起系统浏览器。

**1.0.0**

- 首个版本：B 站排行 / 番剧 / 电影 / 纪录片 / 直播节目单；
- 分区切换、BV/链接直达、内嵌播放 + 浏览器兜底；
- 中英日三语界面，现代化电视墙样式。