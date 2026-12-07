"""
SSE 同步生成器 → 异步生成器桥接工具。

uvicorn ASGI 下，StreamingHttpResponse 使用同步生成器会被缓冲，导致 SSE
无法实时推送（所有事件攒到最后一起发）。本工具通过 asyncio.Queue 将同步
生成器桥接为异步生成器，使 Django ASGI handler 能逐块实时推送。

用法::

    # views.py
    from zhibiao.Util.async_sse import async_bridge_from_sync

    class MyView(View):
        async def get(self, request):
            sync_gen = self.my_sync_generator(...)
            response = StreamingHttpResponse(
                async_bridge_from_sync(sync_gen),
                content_type='text/event-stream',
            )
            response['Cache-Control'] = 'no-cache'
            response['X-Accel-Buffering'] = 'no'
            return response
"""

import asyncio
import logging
import threading

logger = logging.getLogger(__name__)


async def async_bridge_from_sync(sync_gen):
    """将同步生成器桥接为异步生成器（后台线程运行，通过 asyncio.Queue 产出）。

    Args:
        sync_gen: 同步生成器（或任何可迭代对象），产出 str 类型的 SSE 事件文本。

    Yields:
        str: 同步生成器产出的每个事件文本，实时推送。
    """
    loop = asyncio.get_running_loop()
    q = asyncio.Queue()
    sentinel = object()

    def _run():
        try:
            for item in sync_gen:
                if item:
                    asyncio.run_coroutine_threadsafe(q.put(item), loop).result()
        except Exception as e:
            logger.error(f"[async_sse] 同步流异常: {e}", exc_info=True)
            asyncio.run_coroutine_threadsafe(
                q.put(f"event: error\ndata: {__import__('json').dumps({'message': f'流式处理失败: {str(e)}'})}\n\n"),
                loop,
            ).result()
        finally:
            asyncio.run_coroutine_threadsafe(q.put(sentinel), loop).result()

    thread = threading.Thread(target=_run, daemon=True)
    thread.start()

    while True:
        item = await q.get()
        if item is sentinel:
            break
        yield item
