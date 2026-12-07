# -*- coding: utf-8 -*-

"""
删除数据库中残留的「地方规定」系统配置分类（key=rer）。

背景
----
2026-09-18 清理「登录页配置」时，对生产库（zd_bid_doc）做结构核对，
发现一个 **fixture 中不存在的顶层节点**：

    id=33  key=rer  title=地方规定
      ├── id=?  key=ok   value=None
      └── id=?  key=yu   value=None

该节点不在 `dvadmin/system/fixtures/init_systemconfig.json` 里，前端也没有任何代码读取
`rer.*` —— 属开发期手工在后台新增后遗留的测试数据（子项值均为 None，从未被填写过）。
用户确认「一并清掉」。

处理方式
--------
删除该顶层节点。SystemConfig.parent 是 on_delete=CASCADE，删父节点会连带删掉其全部子项。

本命令**按 key 精确定位**（key='rer' AND parent IS NULL），不使用 id，
避免不同环境 id 不一致时误删。若库中不存在该节点则直接返回。

用法
----
    python manage.py remove_rer_system_config                  # 只检查并打印计划
    python manage.py remove_rer_system_config --apply          # 实际执行
    python manage.py remove_rer_system_config --apply --undo   # 回滚（重建分类与子项）

容器内执行：
    docker compose exec zd-backend python manage.py remove_rer_system_config --apply

注意
----
与 remove_unused_system_config 同样：生产环境不执行 Django 迁移，且配置缓存
（dispatch_db_type 恒为 'memory'，进程内字典）不会因 QuerySet 批量删除而刷新，
执行后需 `docker compose restart zd-backend zd-celery` 并刷新浏览器。
"""

import logging

from django.core.management.base import BaseCommand
from django.db import transaction

from dvadmin.system.models import SystemConfig

logger = logging.getLogger(__name__)

PARENT_KEY = 'rer'

# 父节点自身属性（用于 --undo 重建）
PARENT_DEFAULT = {
    'title': '地方规定',
    'sort': 99,
    'form_item_type': 0,
}

# 子节点默认值（按库中实测结构，用于 --undo 重建）
CHILD_DEFAULTS = [
    {
        'key': 'ok',
        'title': 'ok',
        'value': None,
        'sort': 1,
        'placeholder': None,
        'form_item_type': 0,
    },
    {
        'key': 'yu',
        'title': 'yu',
        'value': None,
        'sort': 2,
        'placeholder': None,
        'form_item_type': 0,
    },
]


class Command(BaseCommand):
    help = '删除数据库中残留的「地方规定」系统配置分类（key=rer，含全部子项）'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true',
                            help='实际写入数据库；不加该参数只做检查')
        parser.add_argument('--undo', action='store_true',
                            help='回滚：重建「地方规定」分类及其子项')

    def handle(self, *args, **options):
        do_apply = options['apply']
        undo = options['undo']

        parent = SystemConfig.objects.filter(key=PARENT_KEY, parent_id__isnull=True).first()

        if undo:
            self._run_undo(parent, do_apply)
            return

        if parent is None:
            # 父节点已不存在，兜底检查是否有游离的子项残留
            orphans = SystemConfig.objects.filter(key__in=[c['key'] for c in CHILD_DEFAULTS])
            if not orphans.exists():
                self.stdout.write(self.style.SUCCESS(
                    '数据库中已无「地方规定」（key=rer）分类及其子项，无需处理。'))
                return
            self.stdout.write(self.style.WARNING(
                '父节点不存在，但发现 %d 个同名残留配置项（可能挂在其它父级下）：' % orphans.count()))
            for cfg in orphans.order_by('key'):
                self.stdout.write('  [%s] %s (id=%s parent_id=%s)' % (
                    cfg.key, cfg.title, cfg.id, cfg.parent_id))
            self.stdout.write(self.style.WARNING(
                '\n这些项不在预期结构内，本命令不会擅自删除，请人工确认后处理。'))
            return

        children = SystemConfig.objects.filter(parent=parent)
        self.stdout.write('父节点「%s」id=%s，其下子项 %d 个：' % (
            parent.title, parent.id, children.count()))
        for cfg in children.order_by('sort', 'key'):
            self.stdout.write('  [%s] %s = %r (id=%s)' % (
                cfg.key, cfg.title, cfg.value, cfg.id))

        if not do_apply:
            self.stdout.write(self.style.WARNING(
                '\n以上为计划：将删除父节点及其全部子项（parent 为 CASCADE），未改动任何数据。'
                '\n确认无误后加 --apply 执行。'))
            return

        parent_id = parent.id
        child_count = children.count()
        with transaction.atomic():
            deleted = SystemConfig.objects.filter(id=parent_id).delete()

        self.stdout.write(self.style.SUCCESS(
            '\n完成：删除「地方规定」分类及其 %d 个子项，影响行数 %s。' % (
                child_count, deleted[0])))
        self.stdout.write(
            '提醒：该节点从未被前端引用，删除不影响任何功能；'
            '但配置缓存是进程内字典，仍需重启后端容器才彻底生效。')

    def _run_undo(self, parent, do_apply):
        if parent is not None:
            self.stdout.write(self.style.SUCCESS(
                '「地方规定」（key=rer）父节点已存在（id=%s），无需回滚。' % parent.id))
            return

        self.stdout.write('待重建：「地方规定」分类 + %d 个子项' % len(CHILD_DEFAULTS))
        for c in CHILD_DEFAULTS:
            self.stdout.write('  [%s] %s = %r' % (c['key'], c['title'], c['value']))

        if not do_apply:
            self.stdout.write(self.style.WARNING(
                '\n以上为计划，未改动任何数据。确认无误后加 --apply --undo 执行。'))
            return

        with transaction.atomic():
            parent = SystemConfig.objects.create(
                parent=None,
                key=PARENT_KEY,
                title=PARENT_DEFAULT['title'],
                value=None,
                sort=PARENT_DEFAULT['sort'],
                status=True,
                form_item_type=PARENT_DEFAULT['form_item_type'],
                rule=None,
            )
            for c in CHILD_DEFAULTS:
                SystemConfig.objects.create(
                    parent=parent,
                    key=c['key'],
                    title=c['title'],
                    value=c['value'],
                    sort=c['sort'],
                    status=True,
                    placeholder=c['placeholder'],
                    form_item_type=c['form_item_type'],
                    rule=[],
                )

        self.stdout.write(self.style.SUCCESS(
            '\n回滚完成：重建分类及 %d 个子项。' % len(CHILD_DEFAULTS)))
        self.stdout.write(
            '提醒：该节点本就不在 fixtures/init_systemconfig.json 中，'
            '重建后它只存在于数据库，新环境不会自动带上。')
