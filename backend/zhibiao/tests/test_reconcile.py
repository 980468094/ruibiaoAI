"""收尾对账相关测试。

本文件在 Task 3 只覆盖数据模型，Task 10 追加对账算法测试。
"""
import threading
import time
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase, TransactionTestCase

from zhibiao.models import TaskBid, TaskCatalogueFull
from zhibiao.services.word_reconcile import (
    maybe_start_reconcile,
    pick_reconcile_targets,
    run_reconcile,
)
from zhibiao.views.write_full_content import WriteContent


class TestReconcileStatusField(TestCase):
    def test_taskbid_has_reconcile_status_default_zero(self):
        field = TaskBid._meta.get_field("reconcile_status")
        self.assertEqual(field.default, 0)

    def test_catalogue_status_two_is_manual_edit(self):
        choices = dict(TaskCatalogueFull._meta.get_field("status").choices)
        self.assertIn(2, choices)


class TestManualEditMarksStatus(TestCase):
    """人工编辑保存后 status 必须是 2，否则对账会覆盖用户改过的内容。"""

    def test_save_content_sets_status_two(self):
        from dvadmin.system.models import Users
        from rest_framework.test import APIClient
        user, _ = Users.objects.get_or_create(username="t_manual")
        task = TaskBid.objects.create(bid_name="t", creator=user, dept_belong_id=None)
        node = TaskCatalogueFull.objects.create(
            task=task, catalogue_title="1.1 节", level=2, parent_id=None,
            sort_order=0, content="<p>原文</p>", word_count=1600, status=1,
            index=1, creator=user, dept_belong_id=None)

        client = APIClient()
        client.force_authenticate(user=user)
        resp = client.put(
            "/api/writecontentf/save_content/",
            {"id": node.id, "content": "<p>人工改过的内容</p>"},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        node.refresh_from_db()
        self.assertEqual(node.status, 2)

    def test_save_content_without_id_does_not_stamp_status_two(self):
        """新建(无 id)不能被打上 status=2。

        `if instance_id:` 是「机器生成」与「人工编辑」之间的唯一边界：
        一旦新建也打标，刚生成的节点就会被 Task 10 的对账当成人工改过的内容
        永久跳过（并且续写也会漏掉它）。
        """
        from dvadmin.system.models import Users
        from rest_framework.test import APIClient
        user, _ = Users.objects.get_or_create(username="t_manual_create")
        task = TaskBid.objects.create(bid_name="t", creator=user, dept_belong_id=None)

        client = APIClient()
        client.force_authenticate(user=user)
        resp = client.put(
            "/api/writecontentf/save_content/",
            {"task": task.id, "catalogue_title": "1.2 节", "level": 2,
             "sort_order": 0, "word_count": 1600, "index": 1,
             "content": "<p>机器新生成的内容</p>"},
            format="json",
        )
        self.assertEqual(resp.status_code, 200, msg=getattr(resp, "data", None))
        node = TaskCatalogueFull.objects.get(task=task, catalogue_title="1.2 节")
        node.refresh_from_db()
        self.assertNotEqual(node.status, 2)


class TestRemainingNodeIds(TestCase):
    """续写目标集合 `_remaining_node_ids` 只含「未处理」(status == 0) 的节点。

    回归：旧实现是 `exclude(status=1)`，而 Task 3 让手动保存打 status=2，
    于是 status=2 的节点被重新纳入续写集合 —— 下一次「续写」会重写并覆盖
    用户手工修改的内容，正是 status=2 要防止的事。
    """

    def test_only_status_zero_nodes_are_remaining(self):
        from dvadmin.system.models import Users
        from zhibiao.views.write_full_content import _remaining_node_ids

        user, _ = Users.objects.get_or_create(username="t_remaining")
        task = TaskBid.objects.create(bid_name="t", creator=user, dept_belong_id=None)
        by_status = {}
        for st in (0, 1, 2):
            by_status[st] = TaskCatalogueFull.objects.create(
                task=task, catalogue_title=f"1.{st} 节", level=2, parent_id=None,
                sort_order=st, content="<p>x</p>", word_count=100, status=st,
                index=1, creator=user, dept_belong_id=None)

        remaining = _remaining_node_ids(task.id)
        self.assertEqual(remaining, {by_status[0].id})
        self.assertNotIn(by_status[1].id, remaining)
        # status=2 是人工编辑，绝不能被重写 —— 旧 exclude(status=1) 会把它算进来
        self.assertNotIn(by_status[2].id, remaining)


class TestPickReconcileTargets(SimpleTestCase):
    def _stats(self, pairs):
        return [{"id": i, "title": f"n{i}", "actual": a, "target": t}
                for i, (a, t) in enumerate(pairs, 1)]

    def test_within_threshold_returns_empty(self):
        # 目标 10000，实际 10500 → drift 5% ≤ 10%
        stats = self._stats([(5250, 5000), (5250, 5000)])
        plan = pick_reconcile_targets(stats, 10000)
        self.assertEqual(plan["targets"], [])
        self.assertAlmostEqual(plan["drift"], 0.05)

    def test_over_threshold_picks_worst(self):
        # 目标 10000，实际 2500 → drift -75%
        stats = self._stats([(100, 100), (2000, 100), (400, 7000)])
        plan = pick_reconcile_targets(stats, 10000)
        self.assertLess(plan["drift"], -0.1)
        # 偏差最大的是 target=7000/actual=400（差 6600）
        self.assertEqual(plan["targets"][0]["id"], 3)

    def test_caps_at_max_nodes(self):
        stats = self._stats([(0, 1000)] * 10)
        plan = pick_reconcile_targets(stats, 10000)
        self.assertEqual(len(plan["targets"]), 5)

    def test_respects_custom_max_nodes(self):
        stats = self._stats([(0, 1000)] * 10)
        plan = pick_reconcile_targets(stats, 10000, max_nodes=2)
        self.assertEqual(len(plan["targets"]), 2)

    def test_empty_stats(self):
        self.assertEqual(pick_reconcile_targets([], 10000)["targets"], [])

    def test_zero_target(self):
        self.assertEqual(pick_reconcile_targets(self._stats([(1, 1)]), 0)["targets"], [])


class TestRunReconcile(TestCase):
    def _make(self, status=1, word_count=1600, content="<p>短</p>"):
        from dvadmin.system.models import Users
        user, _ = Users.objects.get_or_create(username="t_recon")
        task = TaskBid.objects.create(bid_name="t", creator=user, dept_belong_id=None)
        return TaskCatalogueFull.objects.create(
            task=task, catalogue_title="节", level=2, parent_id=None, sort_order=0,
            content=content, word_count=word_count, status=status, index=1,
            creator=user, dept_belong_id=None)

    def test_status_two_nodes_are_skipped(self):
        node = self._make(status=2)
        self.assertEqual(
            TaskCatalogueFull.objects.filter(
                task=node.task, status=1, word_count__gt=0).count(), 0)

    def test_within_threshold_does_not_call_rewrite(self):
        node = self._make(word_count=1600, content="<p>" + "字" * 1600 + "</p>")
        with patch("zhibiao.copilot_rewrite_writer.run_copilot_rewrite_sync") as m:
            run_reconcile(node.task_id)
        m.assert_not_called()

    def test_reconcile_is_idempotent(self):
        node = self._make(word_count=1600, content="<p>" + "字" * 100 + "</p>")
        task = node.task
        task.reconcile_status = 1
        task.save(update_fields=["reconcile_status"])
        with patch("zhibiao.copilot_rewrite_writer.run_copilot_rewrite_sync") as m:
            run_reconcile(task.id)
        m.assert_not_called()
        task.refresh_from_db()
        self.assertEqual(task.reconcile_status, 1)   # 未被本次调用改写

    def test_rewrite_failure_does_not_raise(self):
        node = self._make(word_count=1600, content="<p>" + "字" * 100 + "</p>")
        with patch("zhibiao.copilot_rewrite_writer.run_copilot_rewrite_sync",
                   side_effect=RuntimeError("boom")):
            run_reconcile(node.task_id)   # 不应抛异常
        node.task.refresh_from_db()
        self.assertEqual(node.task.reconcile_status, 2)

    def test_expand_action_when_under_written(self):
        node = self._make(word_count=1600, content="<p>" + "字" * 100 + "</p>")
        with patch("zhibiao.copilot_rewrite_writer.run_copilot_rewrite_sync",
                   return_value="<p>" + "字" * 1600 + "</p>") as m:
            run_reconcile(node.task_id)
        self.assertTrue(m.called)
        self.assertEqual(m.call_args.kwargs["action"], "expand")

    def test_shorten_action_when_over_written(self):
        node = self._make(word_count=800, content="<p>" + "字" * 5000 + "</p>")
        with patch("zhibiao.copilot_rewrite_writer.run_copilot_rewrite_sync",
                   return_value="<p>" + "字" * 800 + "</p>") as m:
            run_reconcile(node.task_id)
        self.assertTrue(m.called)
        self.assertEqual(m.call_args.kwargs["action"], "shorten")

    def test_writes_content_json_too(self):
        node = self._make(word_count=1600, content="<p>" + "字" * 100 + "</p>")
        with patch("zhibiao.copilot_rewrite_writer.run_copilot_rewrite_sync",
                   return_value="<p>" + "字" * 1600 + "</p>"):
            run_reconcile(node.task_id)
        node.refresh_from_db()
        self.assertTrue(node.content_json)
        self.assertEqual(node.content_format, "json")


class TestReconcileSkipsManuallyEditedNodes(TestCase):
    """AC5：收尾对账只改写 ``status == 1``（机器生成）的节点。

    三条节点共存于同一任务，且 ``status != 1`` 的两条偏离量都比 ``status == 1``
    那条更大。只要生产过滤条件不是严格的 ``status == 1``（退化成
    ``exclude(status=2)``、或干脆只按 ``word_count__gt=0`` 取），偏差最大的一定
    先被挑中，断言立刻失败 —— 这正是旧 ``test_status_two_nodes_are_skipped``
    （在测试里重打一遍 filter 字面量）抓不到的。
    """

    def _seed(self, task, user, title, status, word_count, content):
        return TaskCatalogueFull.objects.create(
            task=task, catalogue_title=title, level=2, parent_id=None,
            sort_order=status, content=content, word_count=word_count,
            status=status, index=1, creator=user, dept_belong_id=None)

    def test_only_status_one_node_is_rewritten(self):
        from dvadmin.system.models import Users
        user, _ = Users.objects.get_or_create(username="t_recon_mixed")
        task = TaskBid.objects.create(bid_name="t", creator=user, dept_belong_id=None)

        untouched = "<p>用户手工改过的正文</p>"
        original = "<p>" + "字" * 100 + "</p>"
        # 这两条偏离最大 —— 过滤条件一旦松掉就会被改写
        self._seed(task, user, "9.1 未处理节", 0, 20000, "<p>字</p>")
        manual = self._seed(task, user, "9.2 人工节", 2, 16000, untouched)
        machine = self._seed(task, user, "9.3 机器节", 1, 1600, original)

        with patch("zhibiao.copilot_rewrite_writer.run_copilot_rewrite_sync",
                   return_value="<p>" + "字" * 1600 + "</p>") as m:
            run_reconcile(task.id)

        self.assertEqual(m.call_count, 1)
        self.assertEqual(m.call_args.kwargs["catalogue_title"], "9.3 机器节")

        machine.refresh_from_db()
        self.assertNotEqual(machine.content, original)

        manual.refresh_from_db()
        self.assertEqual(manual.status, 2)
        self.assertEqual(manual.content, untouched)


class TestReconcileWriteGuard(TestCase):
    """AC5 的第二道闸：手改发生在 LLM 调用窗口内也不能被覆盖。

    改写循环前那句 ``if not node or node.status != 1: continue`` 只挡住「进入
    循环前」就已手改的节点；``run_copilot_rewrite_sync`` 要跑几十秒，用户完全
    可能在这个窗口里手改（``save_content`` 会把 status 置 2）。所以 ``_save_node``
    的 ``update`` 必须自带 ``status=1`` 条件 —— 本测试把 status 翻转放在 mock 的
    LLM 调用内部，正是复现那个窗口。
    """

    def test_node_edited_during_llm_call_is_not_overwritten(self):
        from dvadmin.system.models import Users
        user, _ = Users.objects.get_or_create(username="t_recon_race")
        task = TaskBid.objects.create(bid_name="t", creator=user, dept_belong_id=None)
        node = TaskCatalogueFull.objects.create(
            task=task, catalogue_title="1.1 节", level=2, parent_id=None,
            sort_order=0, content="<p>" + "字" * 100 + "</p>", word_count=1600,
            status=1, index=1, creator=user, dept_belong_id=None)

        hand_edited = "<p>用户在改写窗口内手工写的内容</p>"

        def _fake(**kwargs):
            # 模拟用户在对账改写期间手改该节点：save_content 会把 status 置 2
            TaskCatalogueFull.objects.filter(id=node.id).update(
                status=2, content=hand_edited)
            return "<p>" + "字" * 1600 + "</p>"

        with patch("zhibiao.copilot_rewrite_writer.run_copilot_rewrite_sync",
                   side_effect=_fake) as m:
            run_reconcile(task.id)

        self.assertEqual(m.call_count, 1)
        node.refresh_from_db()
        self.assertEqual(node.status, 2)
        self.assertEqual(node.content, hand_edited)


class TestReconcileIsSerial(TestCase):
    """改写必须严格串行。

    ``run_copilot_rewrite_sync`` 走全局单例 ``CopilotLoop``（单个 CLI 子进程），
    并发改写会与主写作链路抢子进程。若有人把改写循环改成 ThreadPoolExecutor /
    asyncio.gather，本测试会因 in-flight 峰值 > 1 而失败。
    """

    def test_rewrites_never_overlap(self):
        from dvadmin.system.models import Users
        user, _ = Users.objects.get_or_create(username="t_serial")
        task = TaskBid.objects.create(bid_name="t", creator=user, dept_belong_id=None)
        for i in range(3):
            TaskCatalogueFull.objects.create(
                task=task, catalogue_title=f"1.{i} 节", level=2, parent_id=None,
                sort_order=i, content="<p>" + "字" * 100 + "</p>", word_count=1600,
                status=1, index=1, creator=user, dept_belong_id=None)

        in_flight = 0
        max_in_flight = 0

        def _fake(**kwargs):
            nonlocal in_flight, max_in_flight
            in_flight += 1
            max_in_flight = max(max_in_flight, in_flight)
            time.sleep(0.05)          # 拉长窗口，真并发必然被观测到
            in_flight -= 1
            return "<p>" + "字" * 1600 + "</p>"

        with patch("zhibiao.copilot_rewrite_writer.run_copilot_rewrite_sync",
                   side_effect=_fake) as m:
            run_reconcile(task.id)

        self.assertEqual(m.call_count, 3)      # 三节都改了
        self.assertEqual(max_in_flight, 1)     # 但从未同时有两个在飞


class TestSignedProgress(TestCase):
    """改写进度必须**带符号**：改过头不算把缺口填上。

    ``remaining -= abs(new_actual - actual)`` 把任何变化都算成进展 —— 一节
    目标 1600、原 100、改后 5000（越过目标 3400），缺口看着被填满，循环提前
    ``break``，剩下的偏差再没人管。改为「到目标的距离缩减量」后，越过目标
    即负进度。下面两条断言在旧实现下均为红。
    """

    def test_overshoot_counts_as_negative_progress(self):
        from zhibiao.services.word_reconcile import _signed_progress
        # 原 100 → 改到 1600（正中目标）：净进度 = 1500 - 0
        self.assertEqual(_signed_progress(100, 1600, 1600), 1500)
        # 原 100 → 改到 5000（越过目标 3400）：净进度 = 1500 - 3400，是负的
        self.assertEqual(_signed_progress(100, 5000, 1600), -1900)
        # 一字未改：0（旧实现却是「加了 |变化量| 的进度」）
        self.assertEqual(_signed_progress(100, 100, 1600), 0)

    def test_overshooting_rewrite_does_not_stop_the_loop(self):
        """A 节改过头之后，循环必须继续改 B 节（旧实现会把 B 节漏掉）。"""
        from dvadmin.system.models import Users
        user, _ = Users.objects.get_or_create(username="t_recon_overshoot")
        task = TaskBid.objects.create(bid_name="t", creator=user, dept_belong_id=None)
        # |100 - 1600| = 1500 > |200 - 1600| = 1400 → A 先被挑中
        for i, (actual, target) in enumerate([(100, 1600), (200, 1600)]):
            TaskCatalogueFull.objects.create(
                task=task, catalogue_title=f"1.{i} 节", level=2, parent_id=None,
                sort_order=i, content="<p>" + "字" * actual + "</p>", word_count=target,
                status=1, index=1, creator=user, dept_belong_id=None)

        overshoot = "<p>" + "字" * 5000 + "</p>"     # A：越过目标
        on_target = "<p>" + "字" * 1600 + "</p>"     # B：正中目标

        with patch("zhibiao.copilot_rewrite_writer.run_copilot_rewrite_sync",
                   side_effect=[overshoot, on_target]) as m:
            run_reconcile(task.id)

        # 旧实现：A 改到 5000 → remaining(2900) -= |5000-100| → 负数 → break
        # → 只改 1 节；B 节的偏差被留在原地。
        self.assertEqual(m.call_count, 2,
                         "改过头应记为负进度，循环不得提前 break")


class TestReconcileNotStartedWhenNothingWritten(TransactionTestCase):
    """全书一条正文都没写出来时不得启动对账。

    ``len(finished_set) >= total_questions`` 对「所有 worker 都报错」同样成立
    （``error`` 分支也会 ``finished_set.add``），旧实现在这种整本失败的任务上
    也会起对账线程，并把 ``reconcile_status`` 标成 2（「已对账」）——
    既空转又谎报状态。候选集为空就不起线程、也不动状态。
    """

    def _drive(self, cata_info, task_id):
        with patch("zhibiao.services.word_reconcile.maybe_start_reconcile") as m:
            gen = WriteContent().event_stream_concurrent(cata_info, task_id, "常规")
            try:
                while True:
                    next(gen)
            except StopIteration:
                pass
        return m

    @staticmethod
    def _cata_info(node_ids):
        return [{"catalogue_title": "施工方案", "chapter_cata": "", "chapter_summary": "",
                 "type": "技术标",
                 "node_data": [{"content_id": nid, "catalogue_title": f"1.{i} 节点",
                                "level": 2, "sort_order": i, "parent_id": None,
                                "word_count": 1600}
                               for i, nid in enumerate(node_ids)]}]

    def test_all_failed_run_does_not_start_reconcile(self):
        task = TaskBid.objects.create(bid_name="整本失败", task_status=0)
        cata_info = self._cata_info([1, 2])   # 节点不存在 → worker 必然报错

        with patch("zhibiao.views.write_full_content.run_copilot_tech_writer_sync",
                   side_effect=RuntimeError("boom")):
            m = self._drive(cata_info, task.id)

        m.assert_not_called()
        task.refresh_from_db()
        self.assertEqual(task.reconcile_status, 0)   # 状态也不能被标成「已对账」

    def test_written_run_still_starts_reconcile(self):
        """对照：确实写出正文时对账照旧启动（守卫不能把正常路径一起挡掉）。"""
        task = TaskBid.objects.create(bid_name="正常写成", task_status=0)
        node = TaskCatalogueFull.objects.create(
            task=task, catalogue_title="1.0 节点", level=2, parent_id=None,
            sort_order=0, content="", word_count=1600, status=0, index=1)

        def _fake(**kwargs):
            kwargs["central_queue"].put(
                {"type": "done", "id": kwargs["qid"],
                 "chunk": "<p>" + "字" * 1600 + "</p>"})

        with patch("zhibiao.views.write_full_content.run_copilot_tech_writer_sync",
                   side_effect=_fake):
            m = self._drive(self._cata_info([node.id]), task.id)

        node.refresh_from_db()
        self.assertEqual(node.status, 1, "前提：正文必须真的落库了")
        m.assert_called_once_with(task.id)


class TestMaybeStartReconcile(TestCase):
    """对账必须在守护线程里跑：不能阻塞 SSE 关闭（AC6）。"""

    def test_runs_in_daemon_thread_and_returns_immediately(self):
        done = threading.Event()
        seen = {}

        def _fake(task_id):
            seen["thread"] = threading.current_thread()
            done.set()

        with patch("zhibiao.services.word_reconcile.run_reconcile", side_effect=_fake):
            maybe_start_reconcile(1)
            self.assertTrue(done.wait(5), "对账线程未在 5s 内启动")

        self.assertIsNot(seen["thread"], threading.main_thread())
        self.assertTrue(seen["thread"].daemon)
