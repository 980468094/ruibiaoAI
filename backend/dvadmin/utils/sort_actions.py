from dvadmin.utils.json_response import ErrorResponse, SuccessResponse


def move_sorted_object(request, model, id_key: str, name: str, up: bool):
    """
    菜单/部门等按 sort 排序的同层对象上移/下移公共实现。
    menu.py 与 dept.py 此前各自维护一份逐行相同的拷贝。

    :param request: 请求（body 中带 {id_key}: 目标对象 id）
    :param model:   有 sort/parent 字段的模型
    :param id_key:  请求参数名（'menu_id' / 'dept_id'）
    :param name:    错误提示中的对象名（'菜单' / '部门'）
    :param up:      True 上移 / False 下移
    """
    obj_id = request.data.get(id_key)
    try:
        obj = model.objects.get(id=obj_id)
    except model.DoesNotExist:
        return ErrorResponse(msg=f"{name}不存在")
    if up:
        sibling = model.objects.filter(sort__lt=obj.sort, parent=obj.parent).order_by('-sort').first()
    else:
        sibling = model.objects.filter(sort__gt=obj.sort, parent=obj.parent).order_by('sort').first()
    if sibling:
        sibling.sort, obj.sort = obj.sort, sibling.sort
        sibling.save()
        obj.save()
    return SuccessResponse(data=[], msg=f"{'上移' if up else '下移'}成功")
