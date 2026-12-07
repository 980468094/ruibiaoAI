# -*- coding: utf-8 -*-

"""
删除已废弃的「登录页配置」系统配置分类。

背景
----
原版 dvadmin 的「登录页配置」（key=login）用于驱动一个可配置的品牌登录页：
站名、logo、背景图、版权、备案号、帮助/隐私/条款链接。本项目登录页已改版，
这些落点在视觉上基本消失，相关配置项填了也不会在界面上有任何变化。

处理方式：**整个分类删除**，登录页文案改为硬编码在页面里（用户确认方案）。

历史上本分类下的 8 个字段及处置：
    site_title       网站标题        前端零引用（登录页读的是 base.web_title）
    site_name        网站名称        引用点所在模板块已整体注释
    site_logo        登录网站logo    仅被未挂载到模板的 siteLogo computed 读取
    copyright        版权信息        引用点所在模板块已整体注释
    keep_record      备案信息        同上
    help_url         帮友情链接      同上
    privacy_url      隐私链接        同上
    login_background 登录页背景图    **曾生效**，但与本项目 SCSS 硬编码背景冲突
                                     （fixed inset-0 全屏覆盖），已随分类一并移除

**保留的、与品牌标题真正相关的配置在「基础配置」下，不在本分类**：
    base.web_title    驱动浏览器标签页标题、登录页品牌标题、/homepage 官网首页
    base.web_favicon  驱动浏览器标签页图标

该分类已从 dvadmin/system/fixtures/init_systemconfig.json 中整体移除，但**配置界面读的是
数据库、不是 fixture**，所以已部署过的环境里那些记录仍然存在，仍需本命令清理。

用法
----
    python manage.py remove_unused_system_config                    # 只检查并打印计划
    python manage.py remove_unused_system_config --apply            # 实际执行
    python manage.py remove_unused_system_config --apply --undo     # 回滚（重建分类与子项）

容器内执行：
    docker compose exec zd-backend python manage.py remove_unused_system_config --apply

注意
----
SystemConfig 的 parent 是 on_delete=CASCADE，删除父节点会连带删掉其全部子节点，
所以父节点一旦删除，子项无需单独处理。本命令先列出全部将被删除的内容再执行。
"""

import logging

from django.core.management.base import BaseCommand
from django.db import transaction

from dvadmin.system.models import SystemConfig

logger = logging.getLogger(__name__)

PARENT_KEY = 'login'

# 父节点自身属性（用于 --undo 重建）
PARENT_DEFAULT = {
    'title': '登录页配置',
    'sort': 1,
    'form_item_type': 0,
}

# 子节点默认值（与原 fixture 一致，用于 --undo 重建）
CHILD_DEFAULTS = [
    {
        'key': 'site_title',
        'title': '网站标题',
        'value': 'RuiBiaoAI',
        'sort': 1,
        'placeholder': '请输入网站标题',
        'form_item_type': 0,
    },
    {
        'key': 'site_name',
        'title': '网站名称',
        'value': '睿标AI',
        'sort': 1,
        'placeholder': '请输入网站名称',
        'form_item_type': 0,
    },
    {
        'key': 'site_logo',
        'title': '登录网站logo',
        'value': None,
        'sort': 2,
        'placeholder': '请上传网站logo',
        'form_item_type': 7,
    },
    {
        'key': 'login_background',
        'title': '登录页背景图',
        'value': None,
        'sort': 3,
        'placeholder': '请上传登录背景页',
        'form_item_type': 7,
    },
    {
        'key': 'copyright',
        'title': '版权信息',
        'value': '© 2025 睿标AI 版权所有',
        'sort': 4,
        'placeholder': '请输入版权信息',
        'form_item_type': 0,
    },
    {
        'key': 'keep_record',
        'title': '备案信息',
        'value': '',
        'sort': 5,
        'placeholder': '请输入备案信息',
        'form_item_type': 0,
    },
    {
        'key': 'help_url',
        'title': '帮友情链接',
        'value': '',
        'sort': 6,
        'placeholder': '',
        'form_item_type': 0,
    },
    {
        'key': 'privacy_url',
        'title': '隐私链接',
        'value': '',
        'sort': 7,
        'placeholder': '请填写隐私链接',
        'form_item_type': 0,
    },
]


class Command(BaseCommand):
    help = '删除已废弃的「登录页配置」系统配置分类（含全部子项）'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true',
                            help='实际写入数据库；不加该参数只做检查')
        parser.add_argument('--undo', action='store_true',
                            help='回滚：重建「登录页配置」分类及其子项')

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
                    '数据库中已无「登录页配置」分类及其子项，无需处理。'))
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
            '\n完成：删除「登录页配置」分类及其 %d 个子项，影响行数 %s。' % (
                child_count, deleted[0])))
        self.stdout.write(
            '提醒：SystemConfig.save()/delete() 会自动刷新配置缓存，'
            '前端刷新页面即可（Pinia 持久化缓存会重新拉取 /api/init/settings/）。')

    def _run_undo(self, parent, do_apply):
        if parent is not None:
            self.stdout.write(self.style.SUCCESS(
                '「登录页配置」父节点已存在（id=%s），无需回滚。' % parent.id))
            return

        self.stdout.write('待重建：「登录页配置」分类 + %d 个子项' % len(CHILD_DEFAULTS))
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
            '提醒：这些条目已从 fixtures/init_systemconfig.json 移除，'
            '若要新环境也带上，需把对应结构加回该 fixture。'
            '另注意：前端已不再读取 login.* 配置，回滚只恢复后台的可见性。')
