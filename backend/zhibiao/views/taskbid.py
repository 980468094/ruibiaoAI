from dvadmin.utils.serializers import CustomModelSerializer
from dvadmin.utils.viewset import CustomModelViewSet
from ..models import TaskBid


class TaskBidSerializer(CustomModelSerializer):
    """
    任务标书序列化器
    """
    class Meta:
        model = TaskBid
        fields = '__all__'
        read_only_fields = ('id', 'create_datetime', 'update_datetime')


#这里是创建/更新时的列化器
class TaskBidCreateUpdateSerializer(CustomModelSerializer):
    """
    任务标书创建/更新序列化器
    """

    class Meta:
        model = TaskBid
        fields = '__all__'
        read_only_fields = ('creator',)


class TaskBidViewSet(CustomModelViewSet):
    """
    任务标书视图集
    """
    queryset = TaskBid.objects.all()
    serializer_class = TaskBidSerializer
    create_serializer_class = TaskBidCreateUpdateSerializer
    update_serializer_class = TaskBidCreateUpdateSerializer




