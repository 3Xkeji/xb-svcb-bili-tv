"""B 站电视 · XB-SVCB 插件后端。

只做一件事：把 B 站网页上的公开内容整理成“电视节目单”，由自带页面展示；
点播时用系统默认浏览器打开 B 站网页（插件页面是沙箱 iframe，无法直接播放
B 站视频，见 README 的说明）。

数据全部来自 B 站公开接口（不需要登录、不下载视频）：
- 排行：https://api.bilibili.com/x/web-interface/ranking/v2
- 番剧/国创/电影/纪录片：https://api.bilibili.com/pgc/season/index/result
- 直播：https://api.live.bilibili.com/room/v1/room/get_user_recommend

只允许 bilibili.com / b23.tv 域名，其它地址一律拒绝。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import time
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from xb_svcb_plugin import Plugin, PluginContext

PLUGIN_ID = "com.xbsvcb.bili-tv"
plugin = Plugin(PLUGIN_ID)

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
REFERER = "https://www.bilibili.com/"
TIMEOUT = 12.0
ALLOWED_HOSTS = (
    "bilibili.com",
    "www.bilibili.com",
    "m.bilibili.com",
    "b23.tv",
    "player.bilibili.com",
    "live.bilibili.com",
    "space.bilibili.com",
)

LANGS = ("zh", "en", "ja")

# 分区：排行榜 rid（0 = 全站）
SECTIONS = [
    {"id": "all", "kind": "rank", "rid": 0},
    {"id": "anime", "kind": "rank", "rid": 1},
    {"id": "guochuang", "kind": "rank", "rid": 168},
    {"id": "music", "kind": "rank", "rid": 3},
    {"id": "game", "kind": "rank", "rid": 4},
    {"id": "tech", "kind": "rank", "rid": 36},
    {"id": "movie", "kind": "rank", "rid": 181},
    {"id": "documentary", "kind": "rank", "rid": 177},
    {"id": "dance", "kind": "rank", "rid": 129},
    {"id": "life", "kind": "rank", "rid": 160},
    {"id": "food", "kind": "rank", "rid": 211},
    {"id": "bangumi", "kind": "pgc", "season_type": 1},
    {"id": "guochuang-pgc", "kind": "pgc", "season_type": 4},
    {"id": "cinema", "kind": "pgc", "season_type": 2},
    {"id": "doc-pgc", "kind": "pgc", "season_type": 3},
    {"id": "live", "kind": "live"},
]

_MSG: dict[str, dict[str, str]] = {
    "zh": {
        "plugin.name": "B 站电视",
        "plugin.description": "在插件里看电视节目单：B 站排行、番剧、电影、纪录片和直播，点一下就用浏览器打开 B 站网页播放。",
        "page.title": "B 站电视",
        "page.description": "只指向 B 站网页：排行 / 番剧 / 电影 / 纪录片 / 直播，选好节目用浏览器播放。",
        "ui.credits": "创作者：3X科技 · DeepSeek（AI 协作）",
        "ui.strings.credits": "创作者：3X科技 · DeepSeek（AI 协作）",
        "ui.strings.refresh": "刷新",
        "ui.strings.openBrowser": "在浏览器打开",
        "ui.strings.play": "播放",
        "ui.strings.loading": "正在加载…",
        "ui.strings.empty": "这个分区暂时没有节目。",
        "ui.strings.error": "加载失败",
        "ui.strings.searchPlaceholder": "粘贴 BV 号或 B 站链接",
        "ui.strings.search": "打开",
        "ui.strings.views": "播放",
        "ui.strings.danmaku": "弹幕",
        "ui.strings.author": "UP 主",
        "ui.strings.section": "分区",
        "ui.strings.onlyBilibili": "只支持 bilibili.com / b23.tv 链接。",
        "ui.strings.openFailed": "打开浏览器失败",
        "ui.strings.episodes": "集数",
        "ui.strings.score": "评分",
        "ui.strings.live": "直播",
        "ui.strings.people": "人气",
        "ui.strings.embedHint": "插件页面是沙箱，B 站播放器可能无法在内嵌窗口播放；点“在浏览器打开”最稳。",
        "section.all": "全站排行",
        "section.anime": "动画",
        "section.guochuang": "国创",
        "section.music": "音乐",
        "section.game": "游戏",
        "section.tech": "科技",
        "section.movie": "影视",
        "section.documentary": "纪录片",
        "section.dance": "舞蹈",
        "section.life": "生活",
        "section.food": "美食",
        "section.bangumi": "番剧",
        "section.guochuang-pgc": "国创番剧",
        "section.cinema": "电影",
        "section.doc-pgc": "纪录片（PGC）",
        "section.live": "直播",
    },
    "en": {
        "plugin.name": "Bilibili TV",
        "plugin.description": "A TV-style guide for Bilibili: rankings, anime, movies, documentaries and live rooms. One click opens the Bilibili web page in your browser.",
        "page.title": "Bilibili TV",
        "page.description": "Bilibili only: rankings / anime / movies / documentaries / live. Pick a show and play it in your browser.",
        "ui.credits": "Created by 3X Tech · DeepSeek (AI collaboration)",
        "ui.strings.credits": "Created by 3X Tech · DeepSeek (AI collaboration)",
        "ui.strings.refresh": "Refresh",
        "ui.strings.openBrowser": "Open in browser",
        "ui.strings.play": "Play",
        "ui.strings.loading": "Loading…",
        "ui.strings.empty": "Nothing in this section right now.",
        "ui.strings.error": "Failed to load",
        "ui.strings.searchPlaceholder": "Paste a BV id or Bilibili link",
        "ui.strings.search": "Open",
        "ui.strings.views": "views",
        "ui.strings.danmaku": "danmaku",
        "ui.strings.author": "Creator",
        "ui.strings.section": "Section",
        "ui.strings.onlyBilibili": "Only bilibili.com / b23.tv links are supported.",
        "ui.strings.openFailed": "Failed to open the browser",
        "ui.strings.episodes": "Episodes",
        "ui.strings.score": "Score",
        "ui.strings.live": "Live",
        "ui.strings.people": "Viewers",
        "ui.strings.embedHint": "The plugin page is sandboxed, so the Bilibili player may not play inline. “Open in browser” always works.",
        "section.all": "All rankings",
        "section.anime": "Animation",
        "section.guochuang": "Chinese animation",
        "section.music": "Music",
        "section.game": "Gaming",
        "section.tech": "Tech",
        "section.movie": "Film & TV",
        "section.documentary": "Documentaries",
        "section.dance": "Dance",
        "section.life": "Lifestyle",
        "section.food": "Food",
        "section.bangumi": "Anime series",
        "section.guochuang-pgc": "Chinese anime",
        "section.cinema": "Movies",
        "section.doc-pgc": "Documentaries (PGC)",
        "section.live": "Live",
    },
    "ja": {
        "plugin.name": "ビリビリテレビ",
        "plugin.description": "ビリビリの番組表：ランキング、アニメ、映画、ドキュメンタリー、ライブ。クリックするとブラウザーで B 站のページを開きます。",
        "page.title": "ビリビリテレビ",
        "page.description": "B 站のみ：ランキング / アニメ / 映画 / ドキュメンタリー / ライブ。番組を選んでブラウザーで再生します。",
        "ui.credits": "制作：3X科技 · DeepSeek（AI 協力）",
        "ui.strings.credits": "制作：3X科技 · DeepSeek（AI 協力）",
        "ui.strings.refresh": "更新",
        "ui.strings.openBrowser": "ブラウザーで開く",
        "ui.strings.play": "再生",
        "ui.strings.loading": "読み込み中…",
        "ui.strings.empty": "このセクションには番組がありません。",
        "ui.strings.error": "読み込みに失敗しました",
        "ui.strings.searchPlaceholder": "BV 番号または B 站リンクを貼り付け",
        "ui.strings.search": "開く",
        "ui.strings.views": "再生",
        "ui.strings.danmaku": "コメント",
        "ui.strings.author": "投稿者",
        "ui.strings.section": "セクション",
        "ui.strings.onlyBilibili": "bilibili.com / b23.tv のリンクのみ対応しています。",
        "ui.strings.openFailed": "ブラウザーを開けませんでした",
        "ui.strings.episodes": "話数",
        "ui.strings.score": "評価",
        "ui.strings.live": "ライブ",
        "ui.strings.people": "視聴者",
        "ui.strings.embedHint": "プラグインのページはサンドボックス内のため、ビリビリのプレーヤーが埋め込みで再生できない場合があります。「ブラウザーで開く」が確実です。",
        "section.all": "総合ランキング",
        "section.anime": "アニメ",
        "section.guochuang": "中国アニメ",
        "section.music": "音楽",
        "section.game": "ゲーム",
        "section.tech": "テクノロジー",
        "section.movie": "映画・ドラマ",
        "section.documentary": "ドキュメンタリー",
        "section.dance": "ダンス",
        "section.life": "ライフ",
        "section.food": "グルメ",
        "section.bangumi": "アニメシリーズ",
        "section.guochuang-pgc": "中国アニメ",
        "section.cinema": "映画",
        "section.doc-pgc": "ドキュメンタリー（PGC）",
        "section.live": "ライブ",
    },
}

_MSG_PLAY: dict[str, dict[str, str]] = {
    "zh": {
        "play.proxy_down": "本地播放代理没有启动成功：{error}。可以点“在浏览器打开”。",
        "play.no_target": "这条内容没有可播放的 ID。",
        "play.need_login": "这条内容需要登录或大会员才能播放（只能拿到 360P/预览）。",
        "play.failed": "拿不到播放地址：{error}",
        "play.quality": "清晰度",
        "play.segment": "第 {index}/{total} 段",
        "play.video_error": "播放失败，可能是链接过期或网络中断；刷新重试，或点“在浏览器打开”。",
    },
    "en": {
        "play.proxy_down": "The local playback proxy did not start: {error}. You can still use “Open in browser”.",
        "play.no_target": "This item has no playable ID.",
        "play.need_login": "This video needs a signed-in account or premium membership (only 360P/preview is available).",
        "play.failed": "Could not get a playback URL: {error}",
        "play.quality": "Quality",
        "play.segment": "Part {index}/{total}",
        "play.video_error": "Playback failed (expired URL or network issue). Retry, or use “Open in browser”.",
    },
    "ja": {
        "play.proxy_down": "ローカル再生プロキシを起動できませんでした：{error}。「ブラウザーで開く」も使えます。",
        "play.no_target": "この項目には再生可能な ID がありません。",
        "play.need_login": "この動画はログインまたはプレミアム会員が必要です（360P／プレビューのみ）。",
        "play.failed": "再生 URL を取得できませんでした：{error}",
        "play.quality": "画質",
        "play.segment": "{index}/{total} 番目",
        "play.video_error": "再生に失敗しました（URL の期限切れまたは通信エラー）。再試行するか「ブラウザーで開く」を使ってください。",
    },
}

for _play_lang, _play_table in _MSG_PLAY.items():
    _MSG.setdefault(_play_lang, {}).update(_play_table)

_MSG_ACCOUNT: dict[str, dict[str, str]] = {
    "zh": {
        "acc.not_login": "未登录",
        "acc.logged": "已登录：{name}",
        "acc.vip": "大会员",
        "acc.save_failed": "登录失败：{error}",
        "acc.empty": "请先填入 SESSDATA。",
        "acc.bad": "这个 SESSDATA 无效或已过期，请重新复制。",
        "acc.logged_out": "已退出登录。",
        "acc.need_login": "这个功能需要登录 B 站账号。",
        "search.empty": "请输入搜索关键词。",
        "search.none": "没有搜到结果。",
        "fav.none": "没有收藏夹，或需要登录。",
        "history.none": "没有观看记录，或需要登录。",
        "detail.failed": "读取视频信息失败：{error}",
        "play.qn_login": "1080P 需要登录（或大会员）。",
    },
    "en": {
        "acc.not_login": "Not signed in",
        "acc.logged": "Signed in: {name}",
        "acc.vip": "Premium",
        "acc.save_failed": "Sign-in failed: {error}",
        "acc.empty": "Paste your SESSDATA first.",
        "acc.bad": "This SESSDATA is invalid or expired; please copy it again.",
        "acc.logged_out": "Signed out.",
        "acc.need_login": "This feature requires a Bilibili account.",
        "search.empty": "Enter a keyword first.",
        "search.none": "No results.",
        "fav.none": "No favorites, or sign-in required.",
        "history.none": "No watch history, or sign-in required.",
        "detail.failed": "Failed to load video info: {error}",
        "play.qn_login": "1080P requires signing in (or premium).",
    },
    "ja": {
        "acc.not_login": "未ログイン",
        "acc.logged": "ログイン中：{name}",
        "acc.vip": "プレミアム",
        "acc.save_failed": "ログインに失敗しました：{error}",
        "acc.empty": "SESSDATA を入力してください。",
        "acc.bad": "この SESSDATA は無効か期限切れです。コピーし直してください。",
        "acc.logged_out": "ログアウトしました。",
        "acc.need_login": "この機能には B 站アカウントが必要です。",
        "search.empty": "キーワードを入力してください。",
        "search.none": "結果が見つかりません。",
        "fav.none": "お気に入りがないか、ログインが必要です。",
        "history.none": "視聴履歴がないか、ログインが必要です。",
        "detail.failed": "動画情報の取得に失敗しました：{error}",
        "play.qn_login": "1080P にはログイン（またはプレミアム）が必要です。",
    },
}

for _acc_lang, _acc_table in _MSG_ACCOUNT.items():
    _MSG.setdefault(_acc_lang, {}).update(_acc_table)

# B 站 App 搜索接口：网页版搜索现在有 v_voucher 风控，App 接口不需要登录。
_APP_KEY = "1d8b6e7d45233436"
_APP_SECRET = "560c52ccd288fed045859ed18bffd973"


def _app_sign(params: dict[str, Any]) -> dict[str, Any]:
    signed = dict(params)
    signed["appkey"] = _APP_KEY
    query = urllib.parse.urlencode(sorted(signed.items()))
    signed["sign"] = hashlib.md5((query + _APP_SECRET).encode("utf-8")).hexdigest()
    return signed

_MSG_UI_EXTRA: dict[str, dict[str, str]] = {
    "zh": {
        "ui.strings.accountEmpty": "请先填入 SESSDATA。",
        "ui.strings.accountHint": "登录后可以看 1080P、收藏夹和观看历史。",
        "ui.strings.sessdataHelp": "在浏览器登录 bilibili.com → F12 → Application → Cookies → 复制 SESSDATA 的值。只保存在本机插件配置里。",
        "ui.strings.favNone": "没有收藏夹，或需要登录。",
        "ui.strings.historyNone": "没有观看记录，或需要登录。",
        "ui.strings.searchNone": "没有搜到结果。",
        "ui.strings.resumeHint": "从上次位置继续：",
        "ui.strings.playVideoError": "播放失败，可能是链接过期或网络中断；刷新重试，或点“在浏览器打开”。",
    },
    "en": {
        "ui.strings.accountEmpty": "Paste your SESSDATA first.",
        "ui.strings.accountHint": "Sign in to unlock 1080P, favorites and watch history.",
        "ui.strings.sessdataHelp": "Sign in on bilibili.com in a browser → F12 → Application → Cookies → copy the SESSDATA value. It is stored only in this plugin's local config.",
        "ui.strings.favNone": "No favorites, or sign-in required.",
        "ui.strings.historyNone": "No watch history, or sign-in required.",
        "ui.strings.searchNone": "No results.",
        "ui.strings.resumeHint": "Resume from last position: ",
        "ui.strings.playVideoError": "Playback failed (expired URL or network issue). Retry, or use “Open in browser”.",
    },
    "ja": {
        "ui.strings.accountEmpty": "SESSDATA を入力してください。",
        "ui.strings.accountHint": "ログインすると 1080P・お気に入り・視聴履歴が使えます。",
        "ui.strings.sessdataHelp": "ブラウザーで bilibili.com にログイン → F12 → Application → Cookies → SESSDATA の値をコピー。このプラグインのローカル設定にのみ保存されます。",
        "ui.strings.favNone": "お気に入りがないか、ログインが必要です。",
        "ui.strings.historyNone": "視聴履歴がないか、ログインが必要です。",
        "ui.strings.searchNone": "結果が見つかりません。",
        "ui.strings.resumeHint": "前回の位置から再開：",
        "ui.strings.playVideoError": "再生に失敗しました（URL の期限切れまたは通信エラー）。再試行するか「ブラウザーで開く」を使ってください。",
    },
}

for _ui_lang, _ui_table in _MSG_UI_EXTRA.items():
    _MSG.setdefault(_ui_lang, {}).update(_ui_table)

_WBI_MIXIN_TAB = [
    46, 47, 18, 2, 53, 8, 23, 32, 15, 50, 10, 31, 58, 3, 45, 35, 27, 43, 5, 49,
    33, 9, 30, 39, 7, 42, 21, 19, 29, 28, 13, 11, 36, 16, 41, 22, 24, 25, 26, 14,
    17, 44, 1, 6, 40, 12, 48, 20, 38, 4, 55, 57, 51, 56, 54, 52,
]
_WBI_CACHE: dict[str, Any] = {"img": "", "sub": "", "at": 0.0}

_UI_STRINGS = (
    "refresh", "openBrowser", "play", "loading", "empty", "error", "searchPlaceholder",
    "search", "views", "danmaku", "author", "section", "onlyBilibili", "openFailed",
    "episodes", "score", "live", "people", "embedHint", "credits", "hosted", "previewBadge",
    "playQuality", "segment", "account", "search", "favorites", "history", "login", "logout", "searchHint",
    "accountEmpty", "accountHint", "sessdataHelp", "favNone", "historyNone", "searchNone", "resumeHint", "playVideoError",
)


def _t(lang: str, key: str, **kw: Any) -> str:
    table = _MSG.get(lang) or _MSG["zh"]
    text = table.get(key) or _MSG["zh"].get(key) or key
    return text.format(**kw) if kw else text


def _lang(values: dict[str, Any] | None, ctx: PluginContext) -> str:
    lang = str((values or {}).get("lang") or "").strip().lower()
    if lang not in LANGS:
        lang = str(ctx.config.get("lang") or "zh").strip().lower()
    if lang not in LANGS:
        lang = "zh"
    ctx.config["lang"] = lang
    return lang


_COOKIE_CACHE: dict[str, str] = {"value": ""}


def _buvid_cookie() -> str:
    """B 站对无 cookie 的请求更容易返回 412，这里取一次 buvid 并缓存。"""
    if _COOKIE_CACHE["value"]:
        return _COOKIE_CACHE["value"]
    try:
        request = urllib.request.Request(
            "https://api.bilibili.com/x/frontend/finger/spi",
            headers={"User-Agent": USER_AGENT, "Referer": REFERER, "Accept": "application/json, text/plain, */*"},
        )
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            data = json.loads(response.read().decode("utf-8", errors="replace"))
        body = data.get("data") or {}
        b3 = str(body.get("b_3") or "")
        b4 = str(body.get("b_4") or "")
        if b3:
            _COOKIE_CACHE["value"] = f"buvid3={b3}; buvid4={b4}"
    except Exception:  # noqa: BLE001 - 拿不到 cookie 也要能继续
        pass
    return _COOKIE_CACHE["value"]


def _sessdata(ctx: PluginContext | None) -> str:
    if ctx is None:
        return ""
    return str(ctx.config.get("sessdata") or "").strip()


def _api_cookie(ctx: PluginContext | None) -> str:
    parts = []
    buvid = _buvid_cookie()
    if buvid:
        parts.append(buvid)
    sess = _sessdata(ctx)
    if sess:
        parts.append(f"SESSDATA={sess}")
    return "; ".join(parts)


def _wbi_keys(ctx: PluginContext | None) -> tuple[str, str]:
    if _WBI_CACHE["img"] and _WBI_CACHE["sub"] and time.time() - float(_WBI_CACHE["at"]) < 3600:
        return str(_WBI_CACHE["img"]), str(_WBI_CACHE["sub"])
    data = _get_json("https://api.bilibili.com/x/web-interface/nav", ctx=ctx)
    body = data.get("data") or {}
    wbi = body.get("wbi_img") or {}
    img = str(wbi.get("img_url") or "").rsplit("/", 1)[-1].split(".")[0]
    sub = str(wbi.get("sub_url") or "").rsplit("/", 1)[-1].split(".")[0]
    if img and sub:
        _WBI_CACHE.update(img=img, sub=sub, at=time.time())
    return img, sub


def _wbi_sign(params: dict[str, Any], ctx: PluginContext | None) -> dict[str, Any]:
    img, sub = _wbi_keys(ctx)
    if not img or not sub:
        return dict(params)
    orig = img + sub
    mixin = "".join(orig[i] for i in _WBI_MIXIN_TAB if i < len(orig))[:32]
    signed = dict(params)
    signed["wts"] = int(time.time())
    cleaned = {}
    for key in sorted(signed):
        value = str(signed[key])
        cleaned[key] = "".join(ch for ch in value if ch not in "!'()*")
    query = urllib.parse.urlencode(cleaned)
    signed["w_rid"] = hashlib.md5((query + mixin).encode("utf-8")).hexdigest()
    return signed


def _get_json(url: str, retries: int = 2, ctx: PluginContext | None = None, signed: bool = False) -> dict[str, Any]:
    if signed:
        parsed = urllib.parse.urlparse(url)
        query = dict(urllib.parse.parse_qsl(parsed.query))
        query = _wbi_sign(query, ctx)
        url = urllib.parse.urlunparse(parsed._replace(query=urllib.parse.urlencode(query)))

    cookie = _api_cookie(ctx)
    headers = {
        "User-Agent": USER_AGENT,
        "Referer": REFERER,
        "Origin": "https://www.bilibili.com",
        "Accept": "application/json, text/plain, */*",
    }
    if cookie:
        headers["Cookie"] = cookie

    last_error: Exception | None = None
    payload = ""
    for attempt in range(retries + 1):
        request = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
                payload = response.read().decode("utf-8", errors="replace")
            break
        except urllib.error.HTTPError as exc:
            last_error = exc
            if exc.code in (412, 429) and attempt < retries:
                time.sleep(0.6 + attempt * 0.6)
                continue
            if exc.code in (412, 429):
                raise RuntimeError(f"B 站接口限流（{exc.code}），请稍后再试") from exc
            raise
        except urllib.error.URLError as exc:
            last_error = exc
            if attempt < retries:
                time.sleep(0.4)
                continue
            raise
    else:  # pragma: no cover
        raise RuntimeError(str(last_error) if last_error else "B 站接口请求失败")

    try:
        data = json.loads(payload)
    except ValueError as exc:
        raise RuntimeError("B 站接口返回的不是 JSON") from exc
    if not isinstance(data, dict):
        raise RuntimeError("B 站接口返回格式不对")
    return data


def _fmt_count(value: Any) -> str:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return ""
    if number >= 100000000:
        return f"{number / 100000000:.1f}亿"
    if number >= 10000:
        return f"{number / 10000:.1f}万"
    return str(number)


def _duration(seconds: Any) -> str:
    try:
        total = int(seconds)
    except (TypeError, ValueError):
        return ""
    if total <= 0:
        return ""
    return f"{total // 60:02d}:{total % 60:02d}"


def _safe_url(url: str) -> str:
    """只接受 B 站域名，其他一律拒绝（页面也用同一份白名单）。"""
    text = str(url or "").strip()
    if not text:
        return ""
    parsed = urllib.parse.urlparse(text)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in ("http", "https"):
        return ""
    if not any(host == item or host.endswith("." + item) for item in ALLOWED_HOSTS):
        return ""
    return text


def _cover(url: str) -> str:
    text = str(url or "").strip()
    if text.startswith("//"):
        text = "https:" + text
    if text.startswith("http://"):
        text = "https://" + text[len("http://") :]
    return text


def _rank_items(rid: int) -> list[dict[str, Any]]:
    data = _get_json(
        "https://api.bilibili.com/x/web-interface/ranking/v2?"
        + urllib.parse.urlencode({"rid": rid, "type": "all"})
    )
    if data.get("code") != 0:
        raise RuntimeError(f"B 站排行接口返回 {data.get('code')}：{data.get('message') or ''}")
    items = ((data.get("data") or {}).get("list")) or []
    result: list[dict[str, Any]] = []
    for item in items:
        bvid = str(item.get("bvid") or "")
        if not bvid:
            continue
        stat = item.get("stat") or {}
        result.append(
            {
                "type": "video",
                "id": bvid,
                "bvid": bvid,
                "title": str(item.get("title") or "").strip(),
                "cover": _cover(item.get("pic") or ""),
                "author": str((item.get("owner") or {}).get("name") or ""),
                "duration": _duration(item.get("duration")),
                "views": _fmt_count(stat.get("view")),
                "danmaku": _fmt_count(stat.get("danmaku")),
                "score": "",
                "episodes": "",
                "url": f"https://www.bilibili.com/video/{bvid}",
                "bvid": bvid,
                "ep_id": "",
                "embed": f"https://player.bilibili.com/player.html?bvid={bvid}&page=1&autoplay=1",
            }
        )
        if len(result) >= 36:
            break
    return result


def _pgc_items(season_type: int) -> list[dict[str, Any]]:
    query = {
        "season_type": season_type,
        "order": 3,
        "st": 1,
        "sort": 0,
        "page": 1,
        "pagesize": 36,
        "type": 1,
        "season_version": -1,
        "spoken_language_type": -1,
        "area": -1,
        "is_finish": -1,
        "copyright": -1,
        "season_status": -1,
        "season_month": -1,
        "year": -1,
        "style_id": -1,
    }
    data = _get_json(
        "https://api.bilibili.com/pgc/season/index/result?" + urllib.parse.urlencode(query)
    )
    if data.get("code") != 0:
        raise RuntimeError(f"B 站番剧接口返回 {data.get('code')}：{data.get('message') or ''}")
    items = ((data.get("data") or {}).get("list")) or []
    result: list[dict[str, Any]] = []
    for item in items:
        link = _safe_url(item.get("link") or "")
        if not link:
            continue
        ep_id = str((item.get("first_ep") or {}).get("ep_id") or "")
        result.append(
            {
                "type": "pgc",
                "id": str(item.get("media_id") or link),
                "title": str(item.get("title") or "").strip(),
                "cover": _cover(item.get("cover") or ""),
                "author": str(item.get("index_show") or ""),
                "duration": "",
                "views": _fmt_count(item.get("order")),
                "danmaku": "",
                "score": str(item.get("score") or ""),
                "episodes": str(item.get("index_show") or ""),
                "url": link,
                "bvid": "",
                "ep_id": ep_id,
                "embed": (
                    f"https://player.bilibili.com/player.html?ep_id={ep_id}&autoplay=1"
                    if ep_id
                    else ""
                ),
            }
        )
    return result


def _live_items() -> list[dict[str, Any]]:
    data = _get_json(
        "https://api.live.bilibili.com/room/v1/room/get_user_recommend?"
        + urllib.parse.urlencode({"page": 1, "page_size": 36})
    )
    if data.get("code") != 0:
        raise RuntimeError(f"B 站直播接口返回 {data.get('code')}：{data.get('message') or ''}")
    items = data.get("data") or []
    if isinstance(items, dict):
        items = items.get("list") or []
    result: list[dict[str, Any]] = []
    for item in items:
        room_id = str(item.get("roomid") or item.get("room_id") or "")
        if not room_id:
            continue
        result.append(
            {
                "type": "live",
                "id": room_id,
                "title": str(item.get("title") or "").strip(),
                "cover": _cover(item.get("system_cover") or item.get("user_cover") or item.get("cover") or ""),
                "author": str(item.get("uname") or ""),
                "duration": "",
                "views": _fmt_count(item.get("online")),
                "danmaku": "",
                "score": "",
                "episodes": "",
                "url": f"https://live.bilibili.com/{room_id}",
                "bvid": "",
                "ep_id": "",
                "embed": f"https://live.bilibili.com/{room_id}",
            }
        )
    return result


def _section_meta(lang: str, values: dict[str, Any]) -> dict[str, Any]:
    section_id = str(values.get("section") or "all").strip()
    for item in SECTIONS:
        if item["id"] == section_id:
            return item
    return SECTIONS[0]


@plugin.action("labels")
def labels(ctx: PluginContext, values: dict[str, Any]) -> dict[str, Any]:
    lang = _lang(values or {}, ctx)
    ctx.save_config()
    sections = [
        {"id": item["id"], "label": _t(lang, f"section.{item['id']}"), "kind": item["kind"]}
        for item in SECTIONS
    ]
    return {
        "lang": lang,
        "plugin": {"name": _t(lang, "plugin.name"), "description": _t(lang, "plugin.description")},
        "page": {"title": _t(lang, "page.title"), "description": _t(lang, "page.description")},
        "fields": [],
        "actions": [],
        "strings": {name: _t(lang, f"ui.strings.{name}") for name in _UI_STRINGS},
        "playback": "local-proxy",
        "sections": sections,
        "allowedHosts": list(ALLOWED_HOSTS),
    }


@plugin.action("feed")
def feed(ctx: PluginContext, values: dict[str, Any]) -> dict[str, Any]:
    lang = _lang(values or {}, ctx)
    ctx.save_config()
    section = _section_meta(lang, values or {})
    try:
        if section["kind"] == "rank":
            items = _rank_items(int(section["rid"]))
        elif section["kind"] == "pgc":
            items = _pgc_items(int(section["season_type"]))
        else:
            items = _live_items()
    except urllib.error.URLError as exc:
        raise RuntimeError(f"{_t(lang, 'ui.strings.error')}：{exc.reason}") from exc
    except RuntimeError:
        raise
    except Exception as exc:  # noqa: BLE001 - 网络异常统一转成可读提示
        raise RuntimeError(f"{_t(lang, 'ui.strings.error')}：{type(exc).__name__}") from exc
    return {
        "section": section["id"],
        "label": _t(lang, f"section.{section['id']}"),
        "kind": section["kind"],
        "items": items,
        "count": len(items),
    }


_PATTERNS = (
    re.compile(r"(BV[0-9A-Za-z]{10})"),
    re.compile(r"bilibili\.com/video/(BV[0-9A-Za-z]{10})"),
    re.compile(r"b23\.tv/([0-9A-Za-z]+)"),
    re.compile(r"bilibili\.com/bangumi/play/(ss\d+|ep\d+)"),
    re.compile(r"bilibili\.com/bangumi/play/ep(\d+)"),
    re.compile(r"live\.bilibili\.com/(\d+)"),
)


@plugin.action("resolve")
def resolve(ctx: PluginContext, values: dict[str, Any]) -> dict[str, Any]:
    """把用户粘贴的 BV 号 / B 站链接解析成可播放的地址。"""
    lang = _lang(values or {}, ctx)
    raw = str(values.get("text") or "").strip()
    if not raw:
        raise ValueError(_t(lang, "ui.strings.searchPlaceholder"))
    space = raw.split()[0]
    if re.fullmatch(r"BV[0-9A-Za-z]{10}", space):
        bvid = space
        return {
            "type": "video",
            "url": f"https://www.bilibili.com/video/{bvid}",
            "bvid": bvid,
            "ep_id": "",
            "embed": f"https://player.bilibili.com/player.html?bvid={bvid}&page=1&autoplay=1",
            "title": bvid,
        }
    url = _safe_url(space)
    if not url:
        raise ValueError(_t(lang, "ui.strings.onlyBilibili"))
    match_bv = re.search(r"(BV[0-9A-Za-z]{10})", url)
    if match_bv:
        bvid = match_bv.group(1)
        return {
            "type": "video",
            "url": f"https://www.bilibili.com/video/{bvid}",
            "bvid": bvid,
            "ep_id": "",
            "embed": f"https://player.bilibili.com/player.html?bvid={bvid}&page=1&autoplay=1",
            "title": bvid,
        }
    match_ep = re.search(r"/bangumi/play/ep(\d+)", url)
    if match_ep:
        ep = match_ep.group(1)
        return {
            "type": "pgc",
            "url": url,
            "bvid": "",
            "ep_id": ep,
            "embed": f"https://player.bilibili.com/player.html?ep_id={ep}&autoplay=1",
            "title": f"ep{ep}",
        }
    match_ss = re.search(r"/bangumi/play/(ss\d+)", url)
    if match_ss:
        return {"type": "pgc", "url": url, "embed": "", "title": match_ss.group(1)}
    match_live = re.search(r"live\.bilibili\.com/(\d+)", url)
    if match_live:
        return {"type": "live", "url": url, "embed": url, "title": match_live.group(1)}
    return {"type": "link", "url": url, "embed": "", "title": url}


@plugin.action("open_url")
def open_url(ctx: PluginContext, values: dict[str, Any]) -> dict[str, Any]:
    """用系统默认浏览器打开 B 站页面（插件 iframe 内无法直接播放）。"""
    lang = _lang(values or {}, ctx)
    url = _safe_url(values.get("url") or "")
    if not url:
        raise ValueError(_t(lang, "ui.strings.onlyBilibili"))
    try:
        if os.name == "nt":
            os.startfile(url)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            subprocess.Popen(["xdg-open", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as exc:
        raise RuntimeError(f"{_t(lang, 'ui.strings.openFailed')}：{exc}") from exc
    return {"url": url, "opened": True}


@plugin.on_enable
def on_enable(ctx: PluginContext) -> None:
    ctx.config.setdefault("lang", "zh")
    ctx.save_config()


# ===================================================== 插件内播放（本地代理）
#
# 页面在 sandbox iframe 里没法直接嵌 B 站播放器；这里起一个只监听 127.0.0.1
# 的小代理，替页面补 Referer 并转发 Range，页面用原生 <video> 播放。

PROXY_HOST = "127.0.0.1"
_QN_OPTIONS = ((32, "360P"), (64, "720P"))
_QN_OPTIONS_LOGIN = ((32, "360P"), (64, "720P"), (80, "1080P"))


def _proxy_state_path(ctx: PluginContext) -> Path:
    return ctx.data_dir / "proxy.json"


def _read_proxy_state(ctx: PluginContext) -> dict[str, Any]:
    try:
        data = json.loads(_proxy_state_path(ctx).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _proxy_alive(port: int) -> bool:
    if not port:
        return False
    try:
        with urllib.request.urlopen(f"http://{PROXY_HOST}:{port}/health", timeout=2.0) as response:
            return response.status == 200
    except Exception:  # noqa: BLE001 - 探测失败就当没起来
        return False


def _ensure_proxy(ctx: PluginContext, lang: str) -> int:
    state = _read_proxy_state(ctx)
    port = int(state.get("port") or 0)
    if port and _proxy_alive(port):
        return port
    script = ctx.plugin_dir / "server.py"
    if not script.is_file():
        raise RuntimeError(_t(lang, "play.proxy_down", error="server.py missing"))
    port_file = _proxy_state_path(ctx)
    try:
        port_file.unlink()
    except OSError:
        pass
    python = getattr(ctx, "python_executable", None) or sys.executable
    try:
        subprocess.Popen(
            [
                str(python),
                "-B",
                str(script),
                "--port-file",
                str(port_file),
                "--idle-timeout",
                "600",
                "--max-lifetime",
                "21600",
            ],
            cwd=str(ctx.data_dir),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
            close_fds=True,
        )
    except OSError as exc:
        raise RuntimeError(_t(lang, "play.proxy_down", error=str(exc))) from exc
    for _ in range(50):
        time.sleep(0.2)
        state = _read_proxy_state(ctx)
        port = int(state.get("port") or 0)
        if port and _proxy_alive(port):
            return port
    raise RuntimeError(_t(lang, "play.proxy_down", error="timeout"))


def _view_info(bvid: str, ctx: PluginContext | None = None) -> dict[str, Any]:
    data = _get_json(
        "https://api.bilibili.com/x/web-interface/view?" + urllib.parse.urlencode({"bvid": bvid}),
        ctx=ctx,
    )
    if data.get("code") != 0:
        raise RuntimeError(f"view {data.get('code')}: {data.get('message') or ''}")
    return data.get("data") or {}


def _playurl_ugc(bvid: str, cid: str, qn: int, ctx: PluginContext | None = None) -> dict[str, Any]:
    query = urllib.parse.urlencode(
        {"bvid": bvid, "cid": cid, "fnval": 0, "fnver": 0, "fourk": 0, "qn": qn, "platform": "html5", "high_quality": 1}
    )
    data = _get_json("https://api.bilibili.com/x/player/playurl?" + query, ctx=ctx)
    return data


def _playurl_pgc(ep_id: str, qn: int, ctx: PluginContext | None = None) -> dict[str, Any]:
    query = urllib.parse.urlencode({"ep_id": ep_id, "fnval": 0, "fnver": 0, "fourk": 0, "qn": qn})
    data = _get_json("https://api.bilibili.com/pgc/player/web/playurl?" + query, ctx=ctx)
    return data


def _quality_label(qn: int) -> str:
    for value, label in _QN_OPTIONS:
        if value == qn:
            return label
    return f"{qn}P"


@plugin.action("play")
def play(ctx: PluginContext, values: dict[str, Any]) -> dict[str, Any]:
    lang = _lang(values or {}, ctx)
    ctx.save_config()
    bvid = str(values.get("bvid") or "").strip()
    ep_id = str(values.get("ep_id") or "").strip()
    raw_qn = str(values.get("qn") or "64").strip()
    try:
        qn = int(raw_qn)
    except ValueError:
        qn = 64
    allowed = [item[0] for item in (_QN_OPTIONS_LOGIN if _sessdata(ctx) else _QN_OPTIONS)]
    if qn not in allowed:
        qn = 64 if 64 in allowed else allowed[-1]
    if not bvid and not ep_id:
        raise ValueError(_t(lang, "play.no_target"))

    title = ""
    duration_ms = 0
    if bvid:
        info = _view_info(bvid, ctx)
        cid = str(info.get("cid") or "")
        title = str(info.get("title") or "")
        duration_ms = int(info.get("duration") or 0) * 1000
        payload = _playurl_ugc(bvid, cid, qn, ctx)
    else:
        payload = _playurl_pgc(ep_id, qn, ctx)

    code = payload.get("code")
    body = payload.get("data") or payload.get("result") or {}
    if code != 0:
        raise RuntimeError(_t(lang, "play.failed", error=f"{code}: {payload.get('message') or ''}"))
    durl = body.get("durl") or []
    if not durl:
        raise RuntimeError(_t(lang, "play.need_login"))

    port = _ensure_proxy(ctx, lang)
    base = f"http://{PROXY_HOST}:{port}/stream?u="
    segments = [
        {"url": base + urllib.parse.quote(str(item.get("url") or ""), safe=""), "size": int(item.get("size") or 0)}
        for item in durl
        if item.get("url")
    ]
    actual_qn = int(body.get("quality") or qn)
    return {
        "title": title,
        "duration_ms": duration_ms,
        "quality": actual_qn,
        "quality_label": _quality_label(actual_qn),
        "qualities": [
            {"qn": value, "label": label}
            for value, label in (_QN_OPTIONS_LOGIN if _sessdata(ctx) else _QN_OPTIONS)
        ],
        "segments": segments,
        "count": len(segments),
        "proxy_port": port,
        "pages": [
            {"page": int(item.get("page") or 0), "cid": str(item.get("cid") or ""), "part": str(item.get("part") or "")}
            for item in (info.get("pages") or [])
        ]
        if bvid
        else [],
    }


# ===================================================== 账号 / 搜索 / 收藏 / 历史 / 详情


def _account_payload(lang: str, ctx: PluginContext) -> dict[str, Any]:
    sess = _sessdata(ctx)
    if not sess:
        return {"logged": False, "name": "", "face": "", "mid": "", "vip": False, "label": _t(lang, "acc.not_login")}
    try:
        data = _get_json("https://api.bilibili.com/x/web-interface/nav", ctx=ctx)
    except Exception:  # noqa: BLE001 - 网络异常不影响已有登录态
        return {"logged": True, "name": str(ctx.config.get("uname") or ""), "face": "", "mid": str(ctx.config.get("mid") or ""), "vip": False, "label": ""}
    body = data.get("data") or {}
    if not body.get("isLogin"):
        return {"logged": False, "name": "", "face": "", "mid": "", "vip": False, "label": _t(lang, "acc.not_login")}
    name = str(body.get("uname") or "")
    vip = int(body.get("vipStatus") or 0) > 0
    ctx.config["uname"] = name
    ctx.config["mid"] = str(body.get("mid") or "")
    ctx.save_config()
    label = _t(lang, "acc.logged", name=name) + (f"（{_t(lang, 'acc.vip')}）" if vip else "")
    return {
        "logged": True,
        "name": name,
        "face": str(body.get("face") or ""),
        "mid": str(body.get("mid") or ""),
        "vip": vip,
        "label": label,
    }


@plugin.action("account")
def account(ctx: PluginContext, values: dict[str, Any]) -> dict[str, Any]:
    lang = _lang(values or {}, ctx)
    op = str(values.get("op") or "status").strip().lower()
    if op == "logout":
        ctx.config["sessdata"] = ""
        ctx.config["uname"] = ""
        ctx.config["mid"] = ""
        ctx.save_config()
        return {"ok": True, "message": _t(lang, "acc.logged_out"), "account": _account_payload(lang, ctx)}
    if op == "login":
        sess = str(values.get("sessdata") or "").strip()
        if not sess:
            raise ValueError(_t(lang, "acc.empty"))
        ctx.config["sessdata"] = sess
        info = _account_payload(lang, ctx)
        if not info.get("logged"):
            ctx.config["sessdata"] = ""
            ctx.save_config()
            raise ValueError(_t(lang, "acc.bad"))
        ctx.save_config()
        return {"ok": True, "message": info["label"], "account": info}
    info = _account_payload(lang, ctx)
    return {"ok": True, "account": info, "label": info.get("label") or ""}


def _video_item(bvid: str, title: str, cover: str, author: str, duration: int, views: str, danmaku: str = "") -> dict[str, Any]:
    return {
        "type": "video",
        "id": bvid,
        "bvid": bvid,
        "ep_id": "",
        "title": title,
        "cover": _cover(cover),
        "author": author,
        "duration": _duration(duration),
        "views": views,
        "danmaku": danmaku,
        "score": "",
        "episodes": "",
        "url": f"https://www.bilibili.com/video/{bvid}",
        "embed": "",
    }


@plugin.action("search")
def search(ctx: PluginContext, values: dict[str, Any]) -> dict[str, Any]:
    """搜索：用 App 接口（网页接口有 v_voucher 风控）。"""
    lang = _lang(values or {}, ctx)
    ctx.save_config()
    keyword = str(values.get("keyword") or "").strip()
    if not keyword:
        raise ValueError(_t(lang, "search.empty"))
    page_no = max(1, int(str(values.get("page") or "1").strip() or "1"))
    params = _app_sign(
        {
            "keyword": keyword,
            "page": page_no,
            "page_size": 30,
            "order": "totalrank",
            "platform": "android",
            "build": "7680200",
            "mobi_app": "android",
            "source": "bilibili",
        }
    )
    data = _get_json("https://app.bilibili.com/x/v2/search?" + urllib.parse.urlencode(params), ctx=ctx)
    if data.get("code") != 0:
        raise RuntimeError(f"{_t(lang, 'ui.strings.error')}：{data.get('code')} {data.get('message') or ''}")
    raw = ((data.get("data") or {}).get("item")) or []

    items: list[dict[str, Any]] = []
    for entry in raw:
        if str(entry.get("goto") or "") != "av":
            continue
        aid = str(entry.get("param") or "").strip()
        if not aid.isdigit():
            continue
        title = str(entry.get("title") or "").strip()
        cover = str(entry.get("cover") or "")
        bvid = ""
        # App 只给 aid，换 bvid 才能播放
        try:
            info = _get_json(
                "https://api.bilibili.com/x/web-interface/view?" + urllib.parse.urlencode({"aid": aid}),
                ctx=ctx,
            )
            if info.get("code") == 0:
                body = info.get("data") or {}
                bvid = str(body.get("bvid") or "")
                title = title or str(body.get("title") or "")
                cover = cover or str(body.get("pic") or "")
        except Exception:  # noqa: BLE001 - 单条失败不影响整体
            continue
        if not bvid:
            continue
        items.append(_video_item(bvid, title, cover, "", 0, ""))
        if len(items) >= 30:
            break

    if not items:
        return {"items": [], "count": 0, "keyword": keyword, "message": _t(lang, "search.none")}
    return {"items": items, "count": len(items), "keyword": keyword}


@plugin.action("favorites")
def favorites(ctx: PluginContext, values: dict[str, Any]) -> dict[str, Any]:
    lang = _lang(values or {}, ctx)
    ctx.save_config()
    if not _sessdata(ctx):
        raise RuntimeError(_t(lang, "acc.need_login"))
    account_info = _account_payload(lang, ctx)
    mid = str(account_info.get("mid") or ctx.config.get("mid") or "")
    if not mid:
        raise RuntimeError(_t(lang, "acc.need_login"))
    media_id = str(values.get("media_id") or "").strip()
    if not media_id:
        data = _get_json(
            "https://api.bilibili.com/x/v3/fav/folder/created/list-all?" + urllib.parse.urlencode({"up_mid": mid}),
            ctx=ctx,
        )
        if data.get("code") != 0:
            raise RuntimeError(_t(lang, "fav.none"))
        folders = (data.get("data") or {}).get("list") or []
        return {
            "folders": [
                {"id": str(item.get("id") or ""), "title": str(item.get("title") or ""), "count": int(item.get("media_count") or 0)}
                for item in folders
            ],
            "items": [],
            "count": 0,
        }
    data = _get_json(
        "https://api.bilibili.com/x/v3/fav/resource/list?"
        + urllib.parse.urlencode({"media_id": media_id, "pn": 1, "ps": 30, "platform": "web"}),
        ctx=ctx,
    )
    if data.get("code") != 0:
        raise RuntimeError(_t(lang, "fav.none"))
    raw = ((data.get("data") or {}).get("medias")) or []
    items = []
    for entry in raw:
        bvid = str(entry.get("bvid") or "")
        if not bvid:
            continue
        items.append(
            _video_item(
                bvid,
                str(entry.get("title") or ""),
                str(entry.get("cover") or ""),
                str((entry.get("upper") or {}).get("name") or ""),
                int(entry.get("duration") or 0),
                _fmt_count((entry.get("cnt_info") or {}).get("play")),
            )
        )
    return {"folders": [], "items": items, "count": len(items), "media_id": media_id}


@plugin.action("history")
def history(ctx: PluginContext, values: dict[str, Any]) -> dict[str, Any]:
    lang = _lang(values or {}, ctx)
    ctx.save_config()
    if not _sessdata(ctx):
        raise RuntimeError(_t(lang, "acc.need_login"))
    data = _get_json("https://api.bilibili.com/x/web-interface/history/cursor?ps=30&type=archive", ctx=ctx)
    if data.get("code") != 0:
        raise RuntimeError(_t(lang, "history.none"))
    raw = ((data.get("data") or {}).get("list")) or []
    items = []
    for entry in raw:
        bvid = str(entry.get("history", {}).get("bvid") or entry.get("bvid") or "")
        if not bvid:
            continue
        items.append(
            _video_item(
                bvid,
                str(entry.get("title") or ""),
                str(entry.get("cover") or ""),
                str(entry.get("author_name") or ""),
                int(entry.get("duration") or 0),
                _fmt_count((entry.get("stat") or {}).get("view")),
            )
        )
    return {"items": items, "count": len(items)}


@plugin.action("detail")
def detail(ctx: PluginContext, values: dict[str, Any]) -> dict[str, Any]:
    lang = _lang(values or {}, ctx)
    ctx.save_config()
    bvid = str(values.get("bvid") or "").strip()
    if not bvid:
        raise ValueError(_t(lang, "play.no_target"))
    try:
        info = _view_info(bvid, ctx)
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(_t(lang, "detail.failed", error=str(exc))) from exc
    stat = info.get("stat") or {}
    return {
        "bvid": bvid,
        "title": str(info.get("title") or ""),
        "desc": str(info.get("desc") or "")[:800],
        "cover": _cover(info.get("pic") or ""),
        "author": str((info.get("owner") or {}).get("name") or ""),
        "author_face": _cover((info.get("owner") or {}).get("face") or ""),
        "duration_ms": int(info.get("duration") or 0) * 1000,
        "pubdate": int(info.get("pubdate") or 0),
        "stat": {
            "view": _fmt_count(stat.get("view")),
            "danmaku": _fmt_count(stat.get("danmaku")),
            "like": _fmt_count(stat.get("like")),
            "coin": _fmt_count(stat.get("coin")),
            "favorite": _fmt_count(stat.get("favorite")),
            "reply": _fmt_count(stat.get("reply")),
        },
        "pages": [
            {"page": int(item.get("page") or 0), "cid": str(item.get("cid") or ""), "part": str(item.get("part") or "")}
            for item in (info.get("pages") or [])
        ],
    }


def _progress_path(ctx: PluginContext) -> Path:
    folder = ctx.data_dir / "progress"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / "progress.json"


@plugin.action("progress")
def progress(ctx: PluginContext, values: dict[str, Any]) -> dict[str, Any]:
    """读写观看进度（继续播放）。"""
    path = _progress_path(ctx)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    bvid = str(values.get("bvid") or "").strip()
    if not bvid:
        return {"items": data}
    seconds = values.get("seconds")
    if seconds is None:
        return {"bvid": bvid, "seconds": float(data.get(bvid) or 0)}
    try:
        value = max(0.0, float(seconds))
    except (TypeError, ValueError):
        value = 0.0
    if value < 5:
        data.pop(bvid, None)
    else:
        data[bvid] = round(value, 1)
    try:
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
    return {"bvid": bvid, "seconds": value}


# ------------------------------------------------------------- 进程清理

def _kill_pid(pid: int) -> bool:
    if pid <= 0 or pid == os.getpid():
        return False
    try:
        completed = subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return completed.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _stop_proxy(ctx: PluginContext) -> bool:
    state = _read_proxy_state(ctx)
    pid = int(state.get("pid") or 0)
    killed = _kill_pid(pid) if pid else False
    try:
        _proxy_state_path(ctx).unlink()
    except OSError:
        pass
    return killed


@plugin.action("shutdown")
def shutdown(ctx: PluginContext, values: dict[str, Any]) -> dict[str, Any]:
    """结束本地播放服务（页面关闭 / 用户点“结束后台”时调用）。"""
    pid = int(_read_proxy_state(ctx).get("pid") or 0)
    killed = _stop_proxy(ctx)
    return {"ok": True, "killed": killed, "pid": pid}


@plugin.on_disable
def on_disable(ctx: PluginContext) -> None:
    """禁用插件时立刻关掉本地代理，不留下 python 进程。"""
    try:
        _stop_proxy(ctx)
    except Exception:  # noqa: BLE001
        pass
