"""
前端静态文件服务器 + API 反向代理（零依赖，纯 Python 标准库）

用法: python serve.py [端口] [dist目录] [后端地址]

默认: python serve.py 8040 dist http://127.0.0.1:8041

功能:
  1. 托管前端静态文件（dist/）
  2. 同时兼容直连 /zd/* 与 Nginx rewrite 剥离 /zd/ 后的 /* 请求
  3. SPA fallback — 仅无扩展名页面路由在文件不存在时返回 index.html
  4. API 反向代理 — /zd-api/* 剥前缀转发，并兼容既有直接 API 路径
"""
import http.server
import mimetypes
import os
import sys
import urllib.error
import urllib.request
from urllib.parse import urlsplit, urlunsplit


BACKEND_URL = "http://127.0.0.1:8041"

# 需要代理到后端的既有路径前缀；/zd-api/ 作为部署子路径单独处理。
PROXY_PREFIXES = ["/api/", "/ws/", "/admin/", "/static/", "/media/", "/bid/"]
ZD_API_PREFIX = "/zd-api"
ZD_PUBLIC_PREFIX = "/zd"


def request_path(target):
    """提取请求 URL 的路径部分，避免 query 参与路由和文件判断。"""
    return urlsplit(target).path


def should_proxy(target):
    """判断请求是否应该代理到后端。"""
    path = request_path(target)
    if path == ZD_API_PREFIX or path.startswith(f"{ZD_API_PREFIX}/"):
        return True
    return any(path.startswith(prefix) for prefix in PROXY_PREFIXES)


def backend_path(target):
    """生成后端请求路径；仅剥离公开的 /zd-api 前缀，并保留 query。"""
    parsed = urlsplit(target)
    path = parsed.path
    if path == ZD_API_PREFIX:
        path = "/"
    elif path.startswith(f"{ZD_API_PREFIX}/"):
        path = path[len(ZD_API_PREFIX):]
    return urlunsplit(("", "", path, parsed.query, ""))


def proxy_request(method, path, headers, body):
    """将请求转发到后端。

    成功时返回 (status, response_headers, http_response_object)。
    失败时返回 (status, response_headers, error_body_bytes)。
    通过判断第三个返回值的类型区分：bytes 为错误 body，http.client.HTTPResponse 为成功流。
    """
    url = BACKEND_URL.rstrip("/") + backend_path(path)
    req = urllib.request.Request(url, data=body, method=method)

    # 转发客户端 headers（排除 hop-by-hop 头）
    skip_headers = {"host", "connection", "proxy-connection", "keep-alive", "transfer-encoding", "te", "upgrade"}
    for key, value in headers.items():
        if key.lower() not in skip_headers:
            req.add_header(key, value)

    try:
        resp = urllib.request.urlopen(req, timeout=300)
        # 成功：返回响应对象，由调用方逐块流式读取（SSE 等长流不能用 resp.read() 整体缓冲）
        resp_headers = [
            (key, value)
            for key, value in resp.getheaders()
            if key.lower() not in skip_headers
        ]
        return resp.status, resp_headers, resp
    except urllib.error.HTTPError as error:
        body_bytes = error.read() if error.fp else b""
        resp_headers = [
            (key, value)
            for key, value in error.headers.items()
            if key.lower() not in skip_headers
        ]
        return error.code, resp_headers, body_bytes
    except Exception:
        error_body = b'{"error": "Backend unreachable"}'
        return 502, [("Content-Type", "application/json")], error_body


class SPAProxyHandler(http.server.SimpleHTTPRequestHandler):
    """托管 SPA 静态文件，兼容直连 /zd/* 与 Nginx 已剥前缀的 /* 请求。"""

    def __init__(self, *args, **kwargs):
        serve_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), kwargs.pop("directory", "dist"))
        super().__init__(*args, directory=serve_dir, **kwargs)

    # ---- 处理所有 HTTP 方法 ----

    def do_GET(self):
        if should_proxy(self.path):
            self._handle_proxy("GET")
        else:
            self._handle_static("GET")

    def do_HEAD(self):
        if should_proxy(self.path):
            self._handle_proxy("HEAD")
        else:
            self._handle_static("HEAD")

    def do_POST(self):
        if should_proxy(self.path):
            self._handle_proxy("POST")
        else:
            self.send_error(404)

    def do_PUT(self):
        if should_proxy(self.path):
            self._handle_proxy("PUT")
        else:
            self.send_error(404)

    def do_DELETE(self):
        if should_proxy(self.path):
            self._handle_proxy("DELETE")
        else:
            self.send_error(404)

    def do_PATCH(self):
        if should_proxy(self.path):
            self._handle_proxy("PATCH")
        else:
            self.send_error(404)

    def do_OPTIONS(self):
        if should_proxy(self.path):
            self._handle_proxy("OPTIONS")
        else:
            self.send_error(404)

    # ---- 代理 ----

    def _handle_proxy(self, method):
        content_length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(content_length) if content_length > 0 else None

        status, headers, data = proxy_request(method, self.path, self.headers, body)

        self.send_response(status)
        # 流式转发时不能发 Content-Length（长度未知），由 wfile 分块写出
        is_stream = not isinstance(data, bytes)
        for key, value in headers:
            if key.lower() == "content-length":
                continue
            self.send_header(key, value)
        self.end_headers()
        if method == "HEAD":
            return

        if is_stream:
            # SSE 等长流：逐块读取并立即 flush 给客户端，避免整体缓冲导致前端收不到实时进度
            try:
                while True:
                    chunk = data.read(8192)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass  # 客户端断开，静默忽略
            finally:
                data.close()
        else:
            # 错误响应：bytes，直接写出
            self.wfile.write(data)

    # ---- 静态文件 ----

    def _redirect_to_prefixed_root(self):
        """仅将缺少尾斜杠的 /zd 规范化为 /zd/。"""
        self.send_response(302)
        self.send_header("Location", f"{ZD_PUBLIC_PREFIX}/")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _handle_static(self, method):
        parsed = urlsplit(self.path)
        path = parsed.path

        if path == ZD_PUBLIC_PREFIX:
            self._redirect_to_prefixed_root()
            return

        # 直连时 /zd/assets/a.js 映射到 dist/assets/a.js；经 Nginx rewrite 后的
        # /assets/a.js 已无 /zd 前缀，直接按 dist 根路径处理。根 / 必须直接返回
        # index.html，不能跳转到 /zd/，否则会与现有 Nginx rewrite 形成循环。
        if path.startswith(f"{ZD_PUBLIC_PREFIX}/"):
            mapped_path = path[len(ZD_PUBLIC_PREFIX):] or "/"
        else:
            mapped_path = path or "/"

        if mapped_path == "/":
            mapped_path = "/index.html"

        target_path = self.translate_path(mapped_path)
        has_extension = bool(os.path.splitext(path.rstrip("/"))[1])
        if not os.path.exists(target_path) and not has_extension:
            mapped_path = "/index.html"

        # 带扩展名的缺失 js/css/font/image 保持原路径交给标准处理器返回 404，
        # 只有无扩展名且不存在的 SPA 页面路由才 fallback 到 index.html。
        self.path = urlunsplit(("", "", mapped_path, parsed.query, ""))
        if method == "HEAD":
            return super().do_HEAD()
        return super().do_GET()

    def end_headers(self):
        # 静态 HTML（index.html / SPA fallback）禁用强缓存：重建后哈希 chunk 名变化，
        # 若 index.html 被浏览器缓存会引用已删除的旧 chunk 导致 404（登录表单等加载失败）。
        # no-cache 要求每次协商验证，保证拿到最新 index；带哈希的构建资源可长期缓存。
        # 代理响应保留后端自身的缓存头，不干预。
        if not should_proxy(self.path):
            if self.path.endswith(".html"):
                self.send_header("Cache-Control", "no-cache")
            elif self.path.startswith("/assets/"):
                self.send_header("Cache-Control", "public, max-age=31536000, immutable")
        super().end_headers()

    def log_message(self, format, *args):
        msg = "[%s] %s %s -> %s\n" % (
            self.client_address[0], self.command, self.path,
            "proxy" if should_proxy(self.path) else "static",
        )
        sys.stdout.write(msg)
        sys.stdout.flush()


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8040
    dist_dir = sys.argv[2] if len(sys.argv) > 2 else "dist"
    global BACKEND_URL
    BACKEND_URL = sys.argv[3] if len(sys.argv) > 3 else "http://127.0.0.1:8041"

    abs_dist = os.path.join(os.path.dirname(os.path.abspath(__file__)), dist_dir)
    if not os.path.isdir(abs_dist):
        print(f"错误: 目录不存在 — {abs_dist}")
        print("请先执行 pnpm build 构建前端")
        sys.exit(1)
    if not os.path.isfile(os.path.join(abs_dist, "index.html")):
        print(f"错误: dist/ 中没有 index.html，请先执行 pnpm build")
        sys.exit(1)

    # 补充 MIME 类型
    for ext, mime in [
        (".js", "application/javascript"), (".mjs", "application/javascript"),
        (".css", "text/css"), (".svg", "image/svg+xml"), (".woff2", "font/woff2"),
        (".woff", "font/woff"), (".ttf", "font/ttf"), (".json", "application/json"),
        (".ico", "image/x-icon"), (".png", "image/png"), (".jpg", "image/jpeg"),
    ]:
        mimetypes.add_type(mime, ext)

    handler = lambda *a, **kw: SPAProxyHandler(*a, directory=dist_dir, **kw)
    server = http.server.ThreadingHTTPServer(("0.0.0.0", port), handler)

    print(f"前端服务已启动: http://0.0.0.0:{port}")
    print(f"静态文件目录: {abs_dist}")
    print(f"后端代理地址: {BACKEND_URL}")
    print(f"代理路径前缀: {', '.join(PROXY_PREFIXES)}")
    print(f"按 Ctrl+C 停止服务\n")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n服务已停止")
        server.server_close()


if __name__ == "__main__":
    main()
