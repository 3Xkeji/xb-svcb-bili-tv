"""B 站电视插件的本地播放代理。

为什么需要它：
- 插件页面跑在 sandbox iframe 里，没有 same-origin，B 站官方播放器嵌进来拿不到播放地址；
- B 站 CDN 对番剧/电影校验 Referer，浏览器 <video> 又没法自带 Referer。

所以由这个小服务在本机 127.0.0.1 上转发视频流：补上 Referer / UA，透传 Range
（支持拖动进度条），把视频原样交给页面里的 <video>。

只监听 127.0.0.1，只允许白名单域名的 https 地址，不会变成通用代理。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
REFERER = "https://www.bilibili.com/"
ALLOWED_HOST_SUFFIXES = (
    ".bilivideo.com",
    ".bilivideo.cn",
    ".bilibili.com",
    ".akamaized.net",
    ".mountaintoys.cn",
)
TIMEOUT = 30.0
CHUNK = 64 * 1024


def _allowed(url: str) -> bool:
    try:
        parsed = urllib.parse.urlparse(url)
    except ValueError:
        return False
    if parsed.scheme != "https":
        return False
    host = (parsed.hostname or "").lower()
    return any(host.endswith(suffix) or host == suffix.lstrip(".") for suffix in ALLOWED_HOST_SUFFIXES)



# ------------------------------------------------------------------ 生命周期
#
# 服务是常驻进程，但绝不能一直留着：没有请求超过 --idle-timeout 秒、
# 或者活过 --max-lifetime 秒，就自己退出并清掉端口文件。

_IDLE_TIMEOUT = 600.0
_MAX_LIFETIME = 6 * 3600.0
_LAST_REQUEST = time.time()
_STARTED_AT = time.time()


def _touch() -> None:
    global _LAST_REQUEST
    _LAST_REQUEST = time.time()


def _watchdog(server: ThreadingHTTPServer) -> None:
    while True:
        time.sleep(2.0)
        now = time.time()
        idle = _IDLE_TIMEOUT > 0 and (now - _LAST_REQUEST) > _IDLE_TIMEOUT
        expired = _MAX_LIFETIME > 0 and (now - _STARTED_AT) > _MAX_LIFETIME
        if idle or expired:
            try:
                server.shutdown()
            except Exception:  # noqa: BLE001
                pass
            return

class Handler(BaseHTTPRequestHandler):
    server_version = "BiliTvProxy/1.0"

    def log_message(self, fmt: str, *args) -> None:  # noqa: A003 - 安静模式
        return

    def _cors(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Range")
        self.send_header("Access-Control-Expose-Headers", "Content-Range, Content-Length, Accept-Ranges")

    def do_OPTIONS(self) -> None:  # noqa: N802
        _touch()
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/health":
            body = json.dumps({"ok": True, "pid": os.getpid()}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self._cors()
            self.end_headers()
            self.wfile.write(body)
            return
        if parsed.path != "/stream":
            self.send_error(404, "not found")
            return
        query = urllib.parse.parse_qs(parsed.query)
        target = (query.get("u") or [""])[0]
        if not _allowed(target):
            self.send_error(403, "upstream not allowed")
            return

        headers = {
            "User-Agent": USER_AGENT,
            "Referer": REFERER,
            "Origin": "https://www.bilibili.com",
            "Accept": "*/*",
        }
        range_header = self.headers.get("Range")
        if range_header:
            headers["Range"] = range_header
        cookie = (query.get("cookie") or [""])[0]
        if cookie:
            headers["Cookie"] = cookie

        request = urllib.request.Request(target, headers=headers)
        try:
            upstream = urllib.request.urlopen(request, timeout=TIMEOUT)
        except urllib.error.HTTPError as exc:
            self.send_error(exc.code, f"upstream {exc.code}")
            return
        except Exception:  # noqa: BLE001 - 网络异常统一 502
            self.send_error(502, "upstream failed")
            return

        with upstream:
            status = upstream.status
            self.send_response(status)
            self._cors()
            for name in ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges", "Last-Modified", "ETag"):
                value = upstream.headers.get(name)
                if value:
                    self.send_header(name, value)
            if not upstream.headers.get("Accept-Ranges"):
                self.send_header("Accept-Ranges", "bytes")
            self.end_headers()
            try:
                while True:
                    chunk = upstream.read(CHUNK)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
            except (BrokenPipeError, ConnectionResetError, OSError):
                return


def main() -> int:
    global _IDLE_TIMEOUT, _MAX_LIFETIME, _SECRET
    parser = argparse.ArgumentParser(description="B 站电视本地播放代理")
    parser.add_argument("--port-file", required=True)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--idle-timeout", type=float, default=600.0)
    parser.add_argument("--max-lifetime", type=float, default=21600.0)
    args = parser.parse_args()
    _IDLE_TIMEOUT = float(args.idle_timeout)
    _MAX_LIFETIME = float(args.max_lifetime)

    server = ThreadingHTTPServer((args.host, args.port), Handler)
    server.daemon_threads = True
    port = server.server_address[1]
    port_file = Path(args.port_file)
    port_file.parent.mkdir(parents=True, exist_ok=True)
    port_file.write_text(json.dumps({"port": port, "pid": os.getpid()}), encoding="utf-8")
    threading.Thread(target=_watchdog, args=(server,), daemon=True).start()
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        try:
            port_file.unlink()
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
