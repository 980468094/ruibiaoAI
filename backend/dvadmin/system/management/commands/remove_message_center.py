# -*- coding: utf-8 -*-

"""
清理「消息中心」模块遗留的数据库表与菜单数据。

背景
----
「消息中心」自上线以来从未产生过任何数据。依据 backend/logs/server.log
（2026-07-23 ~ 2026-09-18，156836 行）统计：

    POST/PUT/DELETE /api/system/message_center*   →  0 次（从未发过一条消息）
    GET  /api/system/message_center/              → 12 次（打开页面自动拉的空列表）
    GET  /api/system/message_center/get_self_receive/ → 7 次（同上）
    GET  /api/system/message_center/get_newest_msg/   → 0 次（头部铃铛接口，从未被调用）
    GET  /sse/                                    → 0 次（未读推送管线，前端从未订阅）

前端消费入口也已全部失效：头部未读铃铛（layout/navBars/breadcrumb/user.vue）整块被注释、
SSE 推送前端无订阅代码、App.vue 里 websocket 通知整段注释且 stores/messageCenter.ts 全项目零使用。

故本模块的**代码**（模型/序列化器/视图/SSE/前端页面/路由/菜单）已于 2026-09-18 整体删除。

为什么需要本命令
----------------
本项目生产环境**不执行 Django 迁移**：
    - backend/Dockerfile L89 明确注释「跳过 migrate，库表已存在」
    - backend/start.sh 只跑 collectstatic / init / 业务数据迁移，无 `manage.py migrate`
    - backend/.gitignore L91 用 `**/migrations/*.py` 屏蔽全部迁移文件（仅放行 __init__.py）

因此新增的 0004_delete_message_center.py 在生产永远不会被执行，
zd_message_center / zd_message_center_target_user 两张表会残留。
本命令用于在已部署环境手动清理，与代码删除保持同步。

用法
----
    python manage.py remove_message_center                # 只检查并打印计划
    python manage.py remove_message_center --apply        # 实际执行
    python manage.py remove_message_center --apply --undo # 回滚（重建表 + 菜单条目）

容器内执行：
    docker compose exec zd-backend python manage.py remove_message_center --apply

注意
----
1. 删表用 `DROP TABLE IF EXISTS`，两张表均为空表（从未写入数据），无数据风险。
2. 菜单条目按 `name='消息中心'` 定位；其 MenuButton 会随 Menu 级联删除。
   Menu 的 children 是自关联，本条目无子菜单，级联范围仅自身。
3. 本命令**不碰** MenuButton.value 为 `messageCenter:*` 之外的内容，
   也不影响其它菜单（已核实无其它菜单复用 /api/system/message_center 接口）。
"""

import logging

from django.core.management.base import BaseCommand
from django.db import connection, transaction

logger = logging.getLogger(__name__)

TABLE_NAMES = [
    'zd_message_center_target_user',
    'zd_message_center',
]

MENU_NAME = '消息中心'

# 回滚时重建菜单条目所需的原始字段（取自被删除前的 init_menu.json 内容）
MENU_RESTORE = {
    'name': '消息中心',
    'icon': 'iconfont icon-xiaoxizhongxin',
    'sort': 7,
    'is_link': False,
    'is_catalog': False,
    'web_path': '/messageCenter',
    'component': 'system/messageCenter/index',
    'component_name': 'messageCenter',
    'visible': True,
    'cache': False,
    'status': True,
}


class Command(BaseCommand):
    help = '清理已删除的「消息中心」模块遗留的数据库表与菜单条目'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true',
                            help='实际写入数据库；不加该参数只做检查')
        parser.add_argument('--undo', action='store_true',
                            help='回滚：重建两张表并把菜单条目加回')

    def handle(self, *args, **options):
        do_apply = options['apply']
        undo = options['undo']

        if undo:
            self._run_undo(do_apply)
            return

        self._run_cleanup(do_apply)

    # ------------------------------------------------------------------ 清理

    def _run_cleanup(self, do_apply):
        existing_tables = self._list_existing_tables()
        menu = self._find_menu()

        if not existing_tables and menu is None:
            self.stdout.write(self.style.SUCCESS(
                '数据库中没有消息中心遗留内容，无需处理。'))
            return

        if existing_tables:
            self.stdout.write('待删除的表 %d 张：' % len(existing_tables))
            for t in existing_tables:
                cnt = self._row_count(t)
                self.stdout.write('  %s （当前 %s 行）' % (t, cnt))
        else:
            self.stdout.write('两张表均已不存在。')

        if menu is not None:
            from dvadmin.system.models import MenuButton
            btn_cnt = MenuButton.objects.filter(menu=menu).count()
            self.stdout.write('待删除的菜单条目：id=%s name=%r web_path=%r '
                              '（连带 %d 个按钮）'
                              % (menu.id, menu.name, menu.web_path, btn_cnt))
        else:
            self.stdout.write('菜单条目「%s」已不存在。' % MENU_NAME)

        if not do_apply:
            self.stdout.write(self.style.WARNING(
                '\n以上为计划，未改动任何数据。确认无误后加 --apply 执行。'))
            return

        with transaction.atomic():
            for t in existing_tables:
                with connection.cursor() as cursor:
                    cursor.execute('DROP TABLE IF EXISTS `%s`' % t)
                self.stdout.write('  已删除表 %s' % t)

            if menu is not None:
                name = menu.name
                menu.delete()
                self.stdout.write('  已删除菜单条目 %r' % name)

        self.stdout.write(self.style.SUCCESS('\n清理完成。'))

    # ------------------------------------------------------------------ 回滚

    def _run_undo(self, do_apply):
        self.stdout.write(self.style.WARNING(
            '回滚将重建两张表与菜单条目。注意：表的字段定义需与已删除的模型一致，'
            '此处仅按 0001/0003 迁移的最终结构重建；菜单按钮不会自动恢复。'))

        if not do_apply:
            self.stdout.write(self.style.WARNING(
                '\n以上为说明，未改动任何数据。确认无误后加 --apply --undo 执行。'))
            return

        from dvadmin.system.models import Menu

        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS `zd_message_center` (
                      `id` bigint NOT NULL AUTO_INCREMENT,
                      `title` varchar(100) NOT NULL COMMENT '标题',
                      `content` longtext NOT NULL COMMENT '内容',
                      `target_type` int NOT NULL DEFAULT 0 COMMENT '目标类型',
                      `description` varchar(255) DEFAULT NULL,
                      `create_datetime` datetime(6) DEFAULT NULL,
                      `update_datetime` datetime(6) DEFAULT NULL,
                      `creator_id` bigint DEFAULT NULL,
                      `updater_id` bigint DEFAULT NULL,
                      `dept_belong_id` varchar(255) DEFAULT NULL,
                      PRIMARY KEY (`id`)
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='消息中心'
                """)
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS `zd_message_center_target_user` (
                      `id` bigint NOT NULL AUTO_INCREMENT,
                      `is_read` tinyint(1) DEFAULT 0,
                      `create_datetime` datetime(6) DEFAULT NULL,
                      `update_datetime` datetime(6) DEFAULT NULL,
                      `creator_id` bigint DEFAULT NULL,
                      `updater_id` bigint DEFAULT NULL,
                      `dept_belong_id` varchar(255) DEFAULT NULL,
                      `messagecenter_id` bigint NOT NULL,
                      `users_id` bigint NOT NULL,
                      PRIMARY KEY (`id`)
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='消息中心目标用户表'
                """)
            self.stdout.write('  已重建两张表')

            if Menu.objects.filter(name=MENU_NAME).exists():
                self.stdout.write('  菜单条目已存在，跳过')
            else:
                data = dict(MENU_RESTORE)
                parent = Menu.objects.filter(name='系统管理').first()
                if parent is not None:
                    data['parent'] = parent
                Menu.objects.create(**data)
                self.stdout.write('  已重建菜单条目 %r' % MENU_NAME)

        self.stdout.write(self.style.SUCCESS('\n回滚完成。'))
        self.stdout.write('提示：菜单按钮（messageCenter:*）与角色授权需另行恢复，'
                          '或直接从 init_menu.json 的 git 历史中取回。')

    # ------------------------------------------------------------------ 工具

    def _list_existing_tables(self):
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = DATABASE() AND table_name IN (%s)"
                % ','.join(['%s'] * len(TABLE_NAMES)),
                TABLE_NAMES,
            )
            found = {row[0] for row in cursor.fetchall()}
        return [t for t in TABLE_NAMES if t in found]

    def _row_count(self, table):
        try:
            with connection.cursor() as cursor:
                cursor.execute('SELECT COUNT(*) FROM `%s`' % table)
                return cursor.fetchone()[0]
        except Exception as exc:  # noqa: BLE001
            return '读取失败(%s)' % exc

    def _find_menu(self):
        from dvadmin.system.models import Menu
        return Menu.objects.filter(name=MENU_NAME).first()
