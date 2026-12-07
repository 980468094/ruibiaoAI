"""
后台常驻 asyncio 事件循环 + 共享 CopilotClient

问题: 每个商务标节点都调用 CopilotClient().start() 会反复启动 CLI 子进程（约1秒/次），
几十个节点浪费大量时间。

方案: 模块级单例，在后台线程持有一个常驻 asyncio 事件循环和一个 CopilotClient，
CLI 子进程只启动一次；每个节点通过 run() 提交协程，创建轻量 session 复用同一 client。
已验证: 单个 CopilotClient 可并发创建多个 session 并正常执行。
"""

import asyncio
import logging
import threading

from copilot import CopilotClient

logger = logging.getLogger(__name__)


class CopilotLoop:
    """后台常驻事件循环 + 共享 CopilotClient 单例"""

    _instance = None
    _init_lock = threading.Lock()

    def __init__(self) -> None:
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._client: CopilotClient | None = None
        self._ready = threading.Event()
        self._init_error: BaseException | None = None

    @classmethod
    def get_instance(cls) -> "CopilotLoop":
        with cls._init_lock:
            # 上次初始化失败（_init_error 非空）时重建实例重试，避免永久返回坏单例
            if cls._instance is None or cls._instance._init_error is not None:
                cls._instance = cls()
                cls._instance._start()
            return cls._instance

    # ── 生命周期 ──

    def _start(self) -> None:
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(
            target=self._run, name="copilot-loop", daemon=True
        )
        self._thread.start()
        if not self._ready.wait(timeout=90):
            raise RuntimeError("CopilotLoop 启动超时")
        if self._init_error is not None:
            # 把后台线程的真实初始化错误抛给调用方，而不是留一个假可用的单例
            raise RuntimeError(
                f"CopilotClient 初始化失败（CLI 子进程无法启动）: {self._init_error}"
            ) from self._init_error

    def _run(self) -> None:
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self._init_client())
        except Exception as e:
            logger.error(f"[copilot_loop] 初始化失败: {e}", exc_info=True)
            self._init_error = e
            self._ready.set()
            return
        self._ready.set()
        logger.info("[copilot_loop] 事件循环就绪，开始常驻运行")
        self._loop.run_forever()

    async def _init_client(self) -> None:
        self._client = CopilotClient()
        await self._client.start()
        logger.info("[copilot_loop] CopilotClient 已启动（CLI 子进程复用）")

    # ── 访问器 ──

    @property
    def client(self) -> CopilotClient:
        if self._client is None:
            if self._init_error is not None:
                raise RuntimeError(
                    f"CopilotClient 初始化失败（CLI 子进程无法启动）: {self._init_error}"
                ) from self._init_error
            raise RuntimeError("CopilotClient 未初始化")
        return self._client

    @property
    def loop(self) -> asyncio.AbstractEventLoop:
        if self._loop is None:
            raise RuntimeError("CopilotLoop 未启动")
        return self._loop

    def run(self, coro, timeout: float = 600):
        """线程安全地提交协程到后台事件循环并等待结果

        可在任意 worker 线程调用；协程在后台 loop 线程执行，
        结果通过 concurrent.futures.Future 返回。
        """
        fut = asyncio.run_coroutine_threadsafe(coro, self.loop)
        return fut.result(timeout=timeout)
