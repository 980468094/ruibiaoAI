# -*- coding: utf-8 -*-

"""
把「用户管理」菜单下的 user:* 按钮权限点改挂到「部门管理」菜单，并隐藏「用户管理」菜单。

背景
----
「用户管理」与「部门管理」右侧是同一张 fs-crud 用户表、同一套 /api/system/user/ 接口、
同一套 user:* 权限点；而「部门管理」额外提供部门增删改（唯一入口）、部门信息卡、
子部门人数统计与「显示子级」递归筛选。因此保留「部门管理」作为唯一入口。

为什么不能直接在「菜单管理」页面里操作
------------------------------------
1. MenuButton.value 是 UNIQUE，按钮无法跨菜单搬迁；手动删掉再新建会撞唯一约束，
   只能先删后建，而 MenuButton 与 system_role_menu_button_permission 是 CASCADE，
   删掉按钮会连带丢失所有角色的按钮授权。
2. 本命令只改 MenuButton.menu_id（角色授权表只引用 menu_button_id，不引用 menu_id），
   因此角色授权完整保留。

与 fixture 的关系
----------------
本命令对应的固化改动已同步进 dvadmin/system/fixtures/init_menu.json
（10 个 user:* 按钮移入「部门管理」条目；「用户管理」条目 visible=false）。
**必须先执行本命令、再跑 python manage.py init**：
若反序，MenuInitSerializer 会按 (menu, value) 找不到旧行而尝试新建同 value 的按钮，
撞上 MenuButton.value 的 UNIQUE 约束。

用法
----
    python manage.py merge_user_menu_into_dept           # 只检查并打印计划，不改数据
    python manage.py merge_user_menu_into_dept --apply   # 实际执行
    python manage.py merge_user_menu_into_dept --apply --undo   # 回滚

容器内执行：
    docker compose exec zd-backend python manage.py merge_user_menu_into_dept --apply
"""

import logging

from django.core.management.base import BaseCommand
from django.db import transaction

from dvadmin.system.models import Menu, MenuButton, RoleMenuButtonPermission

logger = logging.getLogger(__name__)

USER_MENU = {'web_path': '/user', 'component': 'system/user/index'}
DEPT_MENU = {'web_path': '/dept', 'component': 'system/dept/index'}
BUTTON_PREFIX = 'user:'


class Command(BaseCommand):
    help = '把 user:* 按钮权限点从「用户管理」改挂到「部门管理」，并隐藏「用户管理」菜单'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='实际写入数据库；不加该参数只做检查')
        parser.add_argument('--undo', action='store_true', help='回滚：把按钮移回「用户管理」并恢复显示')

    def _find_menu(self, spec):
        menu = Menu.objects.filter(**spec).first()
        if menu is None:
            menu = Menu.objects.filter(web_path=spec['web_path']).first()
        return menu

    def handle(self, *args, **options):
        do_apply = options['apply']
        undo = options['undo']

        user_menu = self._find_menu(USER_MENU)
        dept_menu = self._find_menu(DEPT_MENU)

        if user_menu is None:
            self.stdout.write(self.style.ERROR(
                '找不到「用户管理」菜单（web_path=/user），无需处理。'))
            return
        if dept_menu is None:
            self.stdout.write(self.style.ERROR(
                '找不到「部门管理」菜单（web_path=/dept），已中止：'
                '目标菜单缺失时不能搬迁按钮，否则权限点会失去归属。'))
            return

        self.stdout.write('用户管理菜单 id=%s name=%s visible=%s' % (
            user_menu.id, user_menu.name, user_menu.visible))
        self.stdout.write('部门管理菜单 id=%s name=%s visible=%s' % (
            dept_menu.id, dept_menu.name, dept_menu.visible))

        if undo:
            self._run_undo(user_menu, dept_menu, do_apply)
            return

        moving = MenuButton.objects.filter(menu=user_menu, value__startswith=BUTTON_PREFIX)
        staying = MenuButton.objects.filter(menu=user_menu).exclude(value__startswith=BUTTON_PREFIX)
        already = MenuButton.objects.filter(menu=dept_menu, value__startswith=BUTTON_PREFIX)

        self.stdout.write('待搬迁按钮 %d 个；已挂在部门管理下的同前缀按钮 %d 个' % (
            moving.count(), already.count()))
        for b in moving.order_by('value'):
            self.stdout.write('  迁移 %-30s api=%s method=%s' % (b.value, b.api, b.method))
        if staying.exists():
            self.stdout.write(self.style.WARNING(
                '注意：以下按钮不是 user: 前缀，保持原样（它们会随菜单一起被隐藏）：'))
            for b in staying.order_by('value'):
                self.stdout.write('  保留 %-30s api=%s' % (b.value, b.api))

        button_ids = list(moving.values_list('id', flat=True))
        grants = RoleMenuButtonPermission.objects.filter(menu_button_id__in=button_ids).count()
        self.stdout.write('涉及的角色按钮授权 %d 条（搬迁后应保持不变）' % grants)

        if not do_apply:
            self.stdout.write(self.style.WARNING(
                '\n以上为计划，未改动任何数据。确认无误后加 --apply 执行。'))
            return

        moved_count = moving.count()
        with transaction.atomic():
            moved_count = moving.update(menu=dept_menu)
            if user_menu.visible:
                user_menu.visible = False
                user_menu.save(update_fields=['visible'])

        after = RoleMenuButtonPermission.objects.filter(menu_button_id__in=button_ids).count()
        self.stdout.write(self.style.SUCCESS(
            '\n完成：搬迁 %d 个按钮，角色授权 %d -> %d 条，用户管理菜单 visible=%s' % (
                moved_count, grants, after, Menu.objects.get(pk=user_menu.pk).visible)))
        self.stdout.write('提醒：前端是菜单驱动的，重启后侧边栏不再出现「用户管理」。')

    def _run_undo(self, user_menu, dept_menu, do_apply):
        moving = MenuButton.objects.filter(menu=dept_menu, value__startswith=BUTTON_PREFIX)
        self.stdout.write('待回滚按钮 %d 个' % moving.count())
        if not do_apply:
            self.stdout.write(self.style.WARNING(
                '\n以上为计划，未改动任何数据。确认无误后加 --apply --undo 执行。'))
            return
        conflict = MenuButton.objects.filter(menu=user_menu, value__startswith=BUTTON_PREFIX).count()
        if conflict:
            self.stdout.write(self.style.ERROR(
                '「用户管理」下已存在同前缀按钮 %d 个，直接回滚会撞 UNIQUE 约束，已中止。' % conflict))
            return
        with transaction.atomic():
            count = moving.update(menu=user_menu)
            user_menu.visible = True
            user_menu.save(update_fields=['visible'])
        self.stdout.write(self.style.SUCCESS(
            '\n回滚完成：搬回 %d 个按钮，用户管理菜单 visible=True' % count))
