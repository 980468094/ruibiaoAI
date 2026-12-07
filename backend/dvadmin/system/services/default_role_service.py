"""业务默认角色：为手机号自动注册用户授予菜单权限（排除系统管理/常规配置）。"""
import logging

logger = logging.getLogger(__name__)

SYSTEM_CATALOG_NAMES = ("系统管理", "常规配置")


def ensure_business_role(role_key="phone_user", role_name="手机号用户", sort=4):
    """幂等创建业务角色并授权业务菜单，返回 Role。"""
    from dvadmin.system.models import (
        Menu,
        Role,
        RoleMenuButtonPermission,
        RoleMenuPermission,
    )

    role, _ = Role.objects.get_or_create(
        key=role_key,
        defaults={"name": role_name, "sort": sort, "status": True},
    )
    if RoleMenuPermission.objects.filter(role=role).exists():
        return role

    excluded_ids = set()
    stack = list(
        Menu.objects.filter(status=1, parent__isnull=True, name__in=SYSTEM_CATALOG_NAMES)
    )
    while stack:
        menu = stack.pop()
        excluded_ids.add(menu.id)
        stack.extend(Menu.objects.filter(parent_id=menu.id))

    menus = Menu.objects.filter(status=1).exclude(id__in=excluded_ids)
    count = 0
    for menu in menus:
        RoleMenuPermission.objects.get_or_create(role=role, menu=menu)
        for button in menu.menuPermission.all():
            RoleMenuButtonPermission.objects.get_or_create(role=role, menu_button=button)
        count += 1
    logger.info("业务角色 %s 已授权 %s 个菜单", role.key, count)
    return role


def assign_role(user, role):
    """绑定角色；没有当前角色时一并设置，保证前端拿到 role_info。"""
    if not user.role.filter(id=role.id).exists():
        user.role.add(role)
    update_fields = []
    if not user.current_role_id:
        user.current_role = role
        update_fields.append("current_role")
    if update_fields:
        user.save(update_fields=update_fields)
