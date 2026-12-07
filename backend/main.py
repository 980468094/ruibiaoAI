import multiprocessing
import os
import sys

root_path = os.getcwd()
sys.path.append(root_path)
import uvicorn
from application.settings import LOGGING

if __name__ == '__main__':
    multiprocessing.freeze_support()
    # 多 worker 并发：每个 worker 是独立进程，可同时处理多个 SSE 长连接
    # 建议值 = CPU 核数，可根据实际并发用户数调整（20 并发建议 4-8）
    workers = int(os.environ.get("UVICORN_WORKERS", multiprocessing.cpu_count()))
    # Windows 下多进程支持有限，但仍可设置 >1（依赖 multiprocessing.freeze_support）
    # 若遇到不稳定，可通过环境变量 UVICORN_WORKERS=1 回退到单 worker
    uvicorn.run("application.asgi:application", reload=False, host="0.0.0.0", port=8041,
                log_config=LOGGING)
