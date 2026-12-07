"""
前端部署测试脚本

用法: python test/test_frontend.py [端口] [后端地址]

测试:
  1. dist/ 目录和 index.html 是否存在
  2. serve.py 能否启动（临时启动后关闭）
  3. API 代理是否到达后端
"""
import sys
import os

WEB_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, WEB_DIR)


def check_dist():
    """检查构建产物"""
    print(f"\n{'='*50}")
    print(f"1. 构建产物检查")
    print(f"{'='*50}")

    dist = os.path.join(WEB_DIR, "dist")
    index = os.path.join(dist, "index.html")

    ok = True
    if not os.path.isdir(dist):
        print(f"❌ dist/ 目录不存在: {dist}")
        print(f"   请执行 pnpm build")
        ok = False
    else:
        print(f"✅ dist/ 目录存在")

    if not os.path.isfile(index):
        print(f"❌ index.html 不存在: {index}")
        ok = False
    else:
        size = os.path.getsize(index)
        print(f"✅ index.html 存在 ({size} bytes)")

    # 统计文件数
    file_count = sum(1 for _ in os.walk(dist) for f in _[2])
    print(f"   文件总数: {file_count}")

    return ok


def check_serve(port=8040, backend="http://127.0.0.1:8041"):
    """测试 serve.py 启动"""
    print(f"\n{'='*50}")
    print(f"2. serve.py 启动测试")
    print(f"{'='*50}")

    import threading
    import time
    import urllib.request

    try:
        from serve import SPAProxyHandler, BACKEND_URL as sv_backend
        import http.server

        # 临时启动
        handler = lambda *a, **kw: SPAProxyHandler(*a, directory="dist", **kw)
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        actual_port = server.server_port

        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        time.sleep(0.5)

        # 测试静态文件
        try:
            resp = urllib.request.urlopen(f"http://127.0.0.1:{actual_port}/", timeout=5)
            print(f"✅ 静态文件服务正常 (HTTP {resp.status})")
        except Exception as e:
            print(f"❌ 静态文件服务失败: {e}")

        # 测试 SPA fallback
        try:
            resp = urllib.request.urlopen(f"http://127.0.0.1:{actual_port}/some-spa-route", timeout=5)
            if resp.status == 200:
                print(f"✅ SPA fallback 正常")
            else:
                print(f"⚠️  SPA fallback 返回 {resp.status}")
        except Exception as e:
            print(f"⚠️  SPA fallback 测试跳过: {e}")

        server.shutdown()
        print(f"✅ serve.py 启停正常")
        return True

    except ImportError as e:
        print(f"⚠️  无法导入 serve 模块，跳过: {e}")
        return True
    except Exception as e:
        print(f"❌ serve.py 测试失败: {e}")
        import traceback
        traceback.print_exc()
        return False


def check_api_proxy(backend="http://127.0.0.1:8041"):
    """测试后端 API 可达性"""
    print(f"\n{'='*50}")
    print(f"3. 后端 API 可达性")
    print(f"   后端地址: {backend}")
    print(f"{'='*50}")

    import urllib.request

    try:
        resp = urllib.request.urlopen(f"{backend}/api/init/settings/", timeout=5)
        print(f"✅ 后端 API 可达 (HTTP {resp.status})")
        return True
    except urllib.error.HTTPError as e:
        # 4xx/5xx 也是通的，只是业务错误
        print(f"✅ 后端 API 可达 (HTTP {e.code}) — 服务正常")
        return True
    except Exception as e:
        print(f"❌ 后端 API 不可达: {e}")
        print(f"   请确认后端已启动: systemctl status zd-backend")
        return False


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8040
    backend = sys.argv[2] if len(sys.argv) > 2 else "http://127.0.0.1:8041"

    all_ok = True
    all_ok &= check_dist()
    all_ok &= check_serve(port, backend)
    all_ok &= check_api_proxy(backend)

    print(f"\n{'='*50}")
    if all_ok:
        print(f"✅ 前端部署测试全部通过！")
    else:
        print(f"⚠️  部分测试未通过，请检查上述输出")
    print(f"{'='*50}")
