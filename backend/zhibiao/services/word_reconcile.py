"""标书收尾字数对账。

主写作链路全部完成后由独立线程调用：全书实际字数偏离目标超阈值时，
挑偏差最大的若干节改写，把总量拉回 ±10% 以内（spec §4.6）。

约束：

- 只动 ``status == 1``（机器生成、未被人工编辑）的节点；
  ``status == 2`` 是人工编辑，永不重写。
- **串行**改写：``run_copilot_rewrite_sync`` 走全局单例 ``CopilotLoop``
  （单个 CLI 子进程），并发会与主链路抢子进程。故本模块**不用**线程池、
  不用 ``asyncio.gather``，逐节顺序改写。
- 累计修正量达到缺口即停，避免过度修正。
- 任何异常都吞掉并置 ``reconcile_status=2``，绝不回滚已生成内容
  （「不可让结果变差」）。
"""
from __future__ import annotations

import logging

from zhibiao.services.word_budget import (
    RECONCILE_MAX_NODES,
    RECONCILE_THRESHOLD,
    count_words,
)

logger = logging.getLogger(__name__)


def pick_reconcile_targets(
    node_stats: list[dict],
    target_total: int,
    max_nodes: int = RECONCILE_MAX_NODES,
) -> dict:
    """挑选要改写的节点。

    ``node_stats``: ``[{'id': int, 'title': str, 'actual': int, 'target': int}, ...]``

    返回 ``{'drift': float, 'targets': [...]}``：``targets`` 按
    ``|实际 - 目标|`` **降序**，最多 ``max_nodes`` 个。偏离未超阈值
    （``|drift| <= RECONCILE_THRESHOLD``）时 ``targets`` 为空 —— 已达标的书
    一次改写都不发起。
    """
    if not node_stats or not target_total or target_total <= 0:
        return {"drift": 0.0, "targets": []}

    actual_total = sum(int(n.get("actual") or 0) for n in node_stats)
    drift = (actual_total - target_total) / target_total
    if abs(drift) <= RECONCILE_THRESHOLD:
        return {"drift": drift, "targets": []}

    ranked = sorted(
        node_stats,
        key=lambda n: abs(int(n.get("actual") or 0) - int(n.get("target") or 0)),
        reverse=True,
    )
    return {"drift": drift, "targets": ranked[:max_nodes]}


def _signed_progress(actual: int, new_actual: int, target: int) -> int:
    """本次改写朝目标推进了多少（可正可负）。

    必须是**带符号**的「到目标的距离缩减量」。若只按变化量
    ``abs(new_actual - actual)`` 计，**过度改写**也会被算成进展：一节目标 1600、
    原 100、改后 20000 —— 缺口看着被填满了，实际是把全书拉得更偏，于是循环
    提前 ``break``，剩下的偏差再没人管。越过目标即为负进度。
    """
    return abs(actual - target) - abs(new_actual - target)


def _claim(task_id: int) -> bool:
    """行锁抢占：只有把 reconcile_status 从 0 推到 1 的那次调用才继续。

    返回 ``False`` 表示已有调用在进行中/已完成，本次直接退出且**不改状态**。
    """
    from django.db import transaction

    from zhibiao.models import TaskBid

    with transaction.atomic():
        row = TaskBid.objects.select_for_update().filter(id=task_id).first()
        if not row or row.reconcile_status != 0:
            return False
        row.reconcile_status = 1
        row.save(update_fields=["reconcile_status"])
    return True


def _finish(task_id: int) -> None:
    from zhibiao.models import TaskBid

    TaskBid.objects.filter(id=task_id).update(reconcile_status=2)


def _save_node(node_id: int, text: str) -> None:
    """落库：归一 md→HTML，并**双写 content_json**。

    改写链路原来只写 ``content``，于是改写过的节点 ``content_format`` 与
    ``content_json`` 与正文脱节 —— 本函数闭合这一处不一致（与主写作链路
    在 ``write_full_content.py`` 中的「双写」保持一致）。
    """
    from zhibiao.models import TaskCatalogueFull

    try:
        from zhibiao.views.write_full_content import _normalize_content_to_html
        text = _normalize_content_to_html(text) or text
    except Exception:
        logger.warning("[word_reconcile] md→HTML 归一失败，按原样入库", exc_info=True)

    fields: dict = {"content": text}
    try:
        from zhibiao.Util.html_to_prosemirror import html_to_prosemirror_json
        content_json = html_to_prosemirror_json(text)
        if content_json:
            fields["content_json"] = content_json
            fields["content_format"] = "json"
    except Exception:
        logger.warning("[word_reconcile] content_json 生成失败，仅存 HTML", exc_info=True)

    # 条件落库：改写前虽然已二次确认过 status == 1，但 ``run_copilot_rewrite_sync``
    # 要跑几十秒，用户完全可能在窗口内手改该节点（status 被置 2）。把 status=1
    # 也放进 filter，手改过的内容就不会被这次 update 覆盖（AC5）。
    updated = TaskCatalogueFull.objects.filter(id=node_id, status=1).update(**fields)
    if not updated:
        logger.info(
            "[word_reconcile] 节点 %s 在对账期间被人工编辑，放弃本次落库", node_id)


def _rewrite_nodes(task_id: int) -> None:
    """选出偏差最大的节点并**逐个串行**改写。异常向上抛给 ``run_reconcile``。"""
    from zhibiao.models import TaskCatalogueFull

    # 只取本次生成、有目标字数、未被人工编辑过的节点（status=1）。
    # word_count > 0 同时用于区分叶子与父节点（父节点持久化为 0）。
    nodes = list(TaskCatalogueFull.objects.filter(
        task_id=task_id, status=1, word_count__gt=0))

    node_stats = [
        {
            "id": n.id,
            "title": n.catalogue_title,
            "actual": count_words(n.content or ""),
            "target": int(n.word_count or 0),
        }
        for n in nodes
    ]
    target_total = sum(x["target"] for x in node_stats)
    plan = pick_reconcile_targets(node_stats, target_total)
    if not plan["targets"]:
        logger.info(
            "[word_reconcile] 任务 %s 偏离 %.2f%% 未超阈值，跳过对账",
            task_id, plan["drift"] * 100)
        return

    logger.info(
        "[word_reconcile] 任务 %s 偏离 %.2f%%，改写 %s 节",
        task_id, plan["drift"] * 100, len(plan["targets"]))

    from zhibiao.copilot_rewrite_writer import run_copilot_rewrite_sync

    actual_total = sum(x["actual"] for x in node_stats)
    remaining = abs(actual_total - target_total)

    for item in plan["targets"]:
        if remaining <= 0:
            break
        node = TaskCatalogueFull.objects.filter(id=item["id"]).first()
        # 二次确认：期间被用户改过（status=2）或已被删除就跳过。
        # 这只是第一道闸；真正的保证是落库时 ``_save_node`` 同样带 status=1 条件
        # —— 用户可能在下面几十秒的 LLM 调用期间才手改，二者合起来才覆盖 AC5。
        if not node or node.status != 1:
            continue

        action = "expand" if item["actual"] < item["target"] else "shorten"
        try:
            new_text = run_copilot_rewrite_sync(
                task_id=task_id,
                content=node.content or "",
                action=action,
                word_count=item["target"],
                catalogue_title=node.catalogue_title,
            )
        except Exception as e:
            logger.warning("[word_reconcile] 节点 %s 改写失败，跳过: %s", node.id, e)
            continue
        if not (new_text or "").strip():
            continue

        try:
            _save_node(node.id, new_text)
        except Exception:
            logger.warning("[word_reconcile] 节点 %s 落库失败，跳过", node.id, exc_info=True)
            continue

        new_actual = count_words(new_text)
        # 带符号进度：改过头（越过目标）算**负**进度，remaining 反而变大，
        # 循环继续 —— 否则「改偏了」会被误判成「缺口填上了」而提前收工。
        remaining -= _signed_progress(item["actual"], new_actual, item["target"])


def run_reconcile(task_id: int) -> None:
    """对账主流程。

    幂等：``_claim`` 抢不到（``reconcile_status != 0``）时**立即返回且不改状态**
    —— 所以抢占必须发生在 ``try`` 之外，否则 ``finally`` 会把别人正在跑的
    ``1`` 覆盖成 ``2``。

    已抢到的调用：任何异常都被吞掉只记日志，``reconcile_status`` 一律在
    ``finally`` 里置 ``2``（即使改写中途炸了，下一次调用也不会重复跑）。

    本函数**不做**线程级连接清理 —— 那是调用方（``maybe_start_reconcile``
    的线程壳）的职责。理由：`close_old_connections()` 在 `TestCase` 里会掐断
    测试事务所在连接（`get_autocommit()` 与设置的 AUTOCOMMIT 不一致 → 直接
    close），把连接管理塞进被测函数等于让测试建不出数据。
    """
    if not _claim(task_id):
        return

    try:
        _rewrite_nodes(task_id)
    except Exception:
        logger.exception("[word_reconcile] 任务 %s 对账异常", task_id)
    finally:
        try:
            _finish(task_id)
        except Exception:
            logger.exception("[word_reconcile] 任务 %s 写 reconcile_status 失败", task_id)


def maybe_start_reconcile(task_id: int) -> None:
    """起后台守护线程跑对账，不阻塞 SSE 关闭（AC6）。

    线程壳负责连接生命周期：新线程自带独立连接，跑完即还，避免
    `CONN_MAX_AGE` 下把连接长期挂在已死线程上。
    """
    import threading

    def _target() -> None:
        from django.db import close_old_connections

        close_old_connections()
        try:
            run_reconcile(task_id)
        finally:
            close_old_connections()

    t = threading.Thread(
        target=_target, args=(), daemon=True,
        name=f"word-reconcile-{task_id}")
    t.start()
