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

## 在插件里播放（本地代理）

点节目卡片后，视频直接在插件内的播放器里播放，不再跳浏览器。

实现方式：

- 插件页面在宿主里是 sandbox=allow-scripts 的 iframe（没有 same-origin），
  B 站官方播放器嵌不进来，所以改成**原生 <video> + 本地播放代理**；
- 代理是插件自带的 server.py：只监听 127.0.0.1 的随机端口，替页面补上
  Referer: https://www.bilibili.com/ 并透传 Range 请求（所以能拖动进度条）；
- 普通视频（BV）B 站给的是 MP4 直链，代理和直连都能播；
  番剧 / 电影（PGC）的 CDN 会校验 Referer，只有走代理才能播；
- 代理只允许 B 站视频域名（*.bilivideo.com、*.bilibili.com 等），不是通用代理；
- 画质：未登录时能拿到 **360P / 720P** 的 MP4；1080P 需要登录（当前版本不读登录态）。

支持情况：

| 内容 | 插件内播放 |
| --- | --- |
| 普通视频（BV，排行榜/分区） | ✅ 360P / 720P |
| 番剧 / 电影 / 纪录片（免费集） | ✅ 一般 360P |
| 需要大会员或付费的内容 | ⚠️ 会提示拿不到地址，可点「在浏览器打开」 |
| 直播 | ⚠️ 直播是 FLV/HLS，插件内暂不支持，建议浏览器观看 |

## 文件

```text
xb-svcb-bili-tv/
├─ xb-svcb-plugin.json        清单（runtime = hybrid）
├─ plugin.py                  后端动作：labels / feed / resolve / play / open
├─ server.py                  本地播放代理（127.0.0.1，补 Referer + 透传 Range）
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

**2.0.0（插件内播放）**

- 改成插件内播放：页面用原生 <video>，插件自带本地代理 server.py 补 Referer、透传 Range；
- 普通视频 360P / 720P、免费番剧可在插件内直接看，支持拖动进度条与多段自动连播；
- 新增 play 动作；接口请求加 buvid cookie 与 412 限流重试；
- 拿不到地址（大会员/付费）时给出提示并保留「在浏览器打开」兜底。

**1.0.1**

- 修复「未注册 Python 动作：open_url」：动作注册名与清单 handler 现在一致；
- 「在浏览器打开」可以正常调起系统浏览器。

**1.0.0**

- 首个版本：B 站排行 / 番剧 / 电影 / 纪录片 / 直播节目单；
- 分区切换、BV/链接直达、内嵌播放 + 浏览器兜底；
- 中英日三语界面，现代化电视墙样式。