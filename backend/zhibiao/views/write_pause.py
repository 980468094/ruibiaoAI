"""一键正文编写暂停注册表(进程内)。

写正文 SSE 主循环(_event_stream_concurrent)每轮检查对应 task_id 的 Event;
暂停端点(PauseWrite)置位。进程内注册表,单进程 uvicorn 够用。
"""
import threading
from typing import Dict

_PAUSE_EVENTS: Dict[int, threading.Event] = {}
_PAUSE_LOCK = threading.Lock()


def _pause_event(task_id: int) -> threading.Event:
    """获取/创建 task_id 对应的暂停 Event。"""
    with _PAUSE_LOCK:
        ev = _PAUSE_EVENTS.get(task_id)
        if ev is None:
            ev = threading.Event()
            _PAUSE_EVENTS[task_id] = ev
        return ev


def _mark_pause(task_id: int) -> None:
    """标记 task_id 暂停。"""
    _pause_event(task_id).set()


def _clear_pause(task_id: int) -> None:
    """清理 task_id 的暂停标记,避免 task_id 泄漏。"""
    with _PAUSE_LOCK:
        _PAUSE_EVENTS.pop(task_id, None)


def _is_paused(task_id: int) -> bool:
    """检查 task_id 是否已标记暂停(未知 task_id 返回 False)。"""
    with _PAUSE_LOCK:
        ev = _PAUSE_EVENTS.get(task_id)
    return ev.is_set() if ev else False
