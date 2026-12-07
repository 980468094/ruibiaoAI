# -*- coding: utf-8 -*-

"""
@author: 猿小天
@contact: QQ:1638245306
@Created on: 2021/6/1 001 22:38
@Remark: 菜单模块
"""
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated

from dvadmin.system.models import Menu
from dvadmin.utils.json_response import SuccessResponse
from dvadmin.utils.permission import SuperuserPermission
from dvadmin.utils.sort_actions import move_sorted_object
from dvadmin.utils.serializers import CustomModelSerializer
from dvadmin.utils.viewset import CustomModelViewSet


class MenuSerializer(CustomModelSerializer):
    """
    菜单表的简单序列化器
    """
    menuPermission = serializers.SerializerMethodField(read_only=True)
    hasChild = serializers.SerializerMethodField()

    def get_menuPermission(self, instance):
        queryset = instance.menuPermission.order_by('-name').values('id', 'name', 'value')
        # MenuButtonSerializer(instance.menuPermission.all(), many=True)
        if queryset:
            return queryset
        else:
            return None

    def get_hasChild(self, instance):
        # 列表查询由 MenuViewSet.list 统一 annotate（避免每行一次子查询）
        annotated = getattr(instance, 'has_children_annotated', None)
        if annotated is not None:
            return annotated > 0
        hasChild = Menu.objects.filter(parent=instance.id)
        if hasChild:
            return True
        return False

    class Meta:
        model = Menu
        fields = "__all__"
        read_only_fields = ["id"]


class MenuCreateSerializer(CustomModelSerializer):
    """
    菜单表的创建序列化器
    """
    name = serializers.CharField(required=False)

    def create(self, validated_data):
        menu_obj = Menu.objects.filter(parent_id=validated_data.get('parent', None)).order_by('-sort').first()
        last_sort = menu_obj.sort if menu_obj else 0
        validated_data['sort'] = last_sort + 1
        return super().create(validated_data)

    class Meta:
        model = Menu
        fields = "__all__"
        read_only_fields = ["id"]


class MenuViewSet(CustomModelViewSet):
    """
    菜单管理接口
    list:查询
    create:新增
    update:修改
    retrieve:单例
    destroy:删除
    """
    queryset = Menu.objects.all()
    serializer_class = MenuSerializer
    create_serializer_class = MenuCreateSerializer
    update_serializer_class = MenuCreateSerializer
    search_fields = ['name', 'status']
    filter_fields = ['parent', 'name', 'status', 'is_link', 'visible', 'cache', 'is_catalog']

    def list(self, request):
        """懒加载"""
        from django.db.models import Count
        request.query_params._mutable = True
        params = request.query_params
        parent = params.get('parent', None)
        page = params.get('page', None)
        limit = params.get('limit', None)
        if page:
            del params['page']
        if limit:
            del params['limit']
        if params:
            if parent:
                queryset = self.queryset.filter(parent=parent)
            else:
                queryset = self.queryset.filter()
        else:
            queryset = self.queryset.filter(parent__isnull=True)
        queryset = self.filter_queryset(queryset)
        # 子节点计数一次聚合，供 MenuSerializer.get_hasChild 使用（N+1 修复，
        # 与原 get_hasChild 的 Menu.objects.filter(parent=...) 口径一致）
        queryset = queryset.annotate(has_children_annotated=Count('menu', distinct=True))
        serializer = MenuSerializer(queryset, many=True, request=request)
        data = serializer.data
        return SuccessResponse(data=data)

    # 2026-09 清理：web_router/get_all_menu 已删（前端路由静态化后无人调用，
    # 且此前 permission_classes=[] 匿名可访问）

    @action(methods=['POST'], detail=False, permission_classes=[IsAuthenticated, SuperuserPermission])
    def move_up(self, request):
        """菜单上移"""
        return move_sorted_object(request, Menu, 'menu_id', '菜单', up=True)

    @action(methods=['POST'], detail=False, permission_classes=[IsAuthenticated, SuperuserPermission])
    def move_down(self, request):
        """菜单下移"""
        return move_sorted_object(request, Menu, 'menu_id', '菜单', up=False)
