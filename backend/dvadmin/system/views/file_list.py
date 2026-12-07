import hashlib
import logging
import os
import uuid
from io import BytesIO

import django_filters
from django.core.files.uploadedfile import InMemoryUploadedFile
from django.http import HttpResponse, StreamingHttpResponse
from application.settings import MEDIA_ROOT
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated

from application import dispatch
from dvadmin.system.models import FileList
from dvadmin.utils.json_response import DetailResponse
from dvadmin.utils.serializers import CustomModelSerializer
from dvadmin.utils.url_util import append_file_proxy_sig, build_public_url
from dvadmin.utils.viewset import CustomModelViewSet
from application.util.doctodocx import doc_to_docx_libreoffice

logger = logging.getLogger(__name__)


class FileSerializer(CustomModelSerializer):
    file_url = serializers.SerializerMethodField(read_only=True)
    url = serializers.SerializerMethodField(read_only=True)
    proxy_url = serializers.SerializerMethodField(read_only=True)
    object_key = serializers.CharField(source='file_url', read_only=True)

    @staticmethod
    def _is_minio_engine():
        """产品全局配置的文件存储引擎是否为 MinIO"""
        return (dispatch.get_system_config_values("file_storage.file_engine") or 'local') == 'minio'

    def _get_file_url_by_engine(self, instance):
        """按产品全局引擎配置返回文件链接：MinIO 走预签名 URL，本地走 media 路径"""
        if self._is_minio_engine() and instance.file_url:
            from dvadmin.utils.minio_storage import minio_get_object_url
            return minio_get_object_url(instance.file_url)
        return instance.file_url

    def get_file_url(self, instance):
        return self._get_file_url_by_engine(instance)

    def get_url(self, instance):
        if self._is_minio_engine() and instance.file_url:
            from dvadmin.utils.minio_storage import minio_get_object_url
            return minio_get_object_url(instance.file_url)
        if self.request is not None and self.request.query_params.get('prefix'):
            if instance.file_url:
                return build_public_url(instance.file_url, self.request)
            return build_public_url(f"media/{instance.url}", self.request)
        return instance.file_url or (f'media/{str(instance.url)}')

    def get_proxy_url(self, instance):
        """带 HMAC 签名的代理 URL（编辑器插图/文件预览用；proxy 端点强制验签）"""
        return append_file_proxy_sig(f"/api/system/file/{instance.id}/proxy/")

    class Meta:
        model = FileList
        fields = "__all__"

    def create(self, validated_data):
        file = self.initial_data.get('file')
        file_engine = dispatch.get_system_config_values("file_storage.file_engine") or 'local'
        file_backup = dispatch.get_system_config_values("file_storage.file_backup")
        # 使用uuid生成文件名
        file_name = uuid.uuid4()
        # ✅ 检测 .doc 文件并转换
        if file.name.lower().endswith('.doc'):
            base_folder = os.path.join(MEDIA_ROOT, "doctodocx")
            os.makedirs(base_folder, exist_ok=True)
            # 唯一临时名：并发上传同名文件时直接用原文件名会互相覆盖/转换串文件
            tmp_doc_path = os.path.join(base_folder, f"{uuid.uuid4().hex}_{os.path.basename(file.name)}")
            tmp_docx_path = os.path.splitext(tmp_doc_path)[0] + '.docx'
            try:
                # 保存上传文件为临时 .doc
                with open(tmp_doc_path, 'wb+') as f:
                    for chunk in file.chunks():
                        f.write(chunk)

                # 调用 LibreOffice 转换
                docx_path = doc_to_docx_libreoffice(tmp_doc_path, tmp_docx_path)
                if docx_path is None:
                    raise ValueError("doc 转 docx 失败: LibreOffice 转换过程中出现错误")
                # ✅ 重新读取转换后的 .docx 文件
                with open(docx_path, 'rb') as f:
                    file_bytes = f.read()
            finally:
                # 临时 .doc 与转换产物用完即清，不在 media 里堆积
                for tmp in (tmp_doc_path, tmp_docx_path):
                    try:
                        if os.path.exists(tmp):
                            os.remove(tmp)
                    except OSError:
                        logger.debug("doc 转换临时文件清理失败: %s", tmp, exc_info=True)

            # ✅ 转为 Django 可读的 InMemoryUploadedFile
            file_stream = BytesIO(file_bytes)
            file = InMemoryUploadedFile(
                file_stream, None,
                os.path.basename(docx_path),  # 文件名
                'application/vnd.openxmlformats-officedocument.wordprocessingml.document',  # MIME
                len(file_bytes), None
            )
            # 获取文件扩展名
            docx_path = os.path.splitext(docx_path)[1]
            validated_data['name'] = str(file_name) + docx_path
        else:
            validated_data['name'] = str(file_name) + os.path.basename(str(file))
        # ✅ 文件依旧有效，可以正常读 chunk
        md5 = hashlib.md5()
        for chunk in file.chunks():
            md5.update(chunk)
        validated_data['md5sum'] = md5.hexdigest()
        validated_data['size'] = file.size
        validated_data['engine'] = file_engine
        validated_data['mime_type'] = file.content_type
        ft = {'image': 0, 'video': 1, 'audio': 2}.get(file.content_type.split('/')[0], None)
        validated_data['file_type'] = 3 if ft is None else ft
        if file_backup:
            validated_data['url'] = file
        # 不同存储引擎上传逻辑
        if file_engine == 'oss':
            from dvadmin.utils.aliyunoss import ali_oss_upload
            file_path = ali_oss_upload(file, file_name=validated_data['name'])
            if file_path:
                validated_data['file_url'] = file_path
            else:
                raise ValueError("上传失败")
        elif file_engine == 'cos':
            from dvadmin.utils.tencentcos import tencent_cos_upload
            file_path = tencent_cos_upload(file, file_name=validated_data['name'])
            if file_path:
                validated_data['file_url'] = file_path
            else:
                raise ValueError("上传失败")
        elif file_engine == 'minio':
            from dvadmin.utils.minio_storage import minio_upload
            file_path = minio_upload(file, file_name=validated_data['name'])
            if file_path:
                validated_data['file_url'] = file_path
            else:
                raise ValueError("上传失败")
        else:
            validated_data['url'] = file

        # 审计字段
        try:
            request_user = self.request.user
            validated_data['dept_belong_id'] = request_user.dept.id
            validated_data['creator'] = request_user.id
            validated_data['modifier'] = request_user.id
        except Exception:
            logger.debug("文件上传审计字段填充失败(匿名/无部门用户)", exc_info=True)

        return super().create(validated_data)


class FileFilter(django_filters.FilterSet):
    name = django_filters.CharFilter(field_name="name", lookup_expr="icontains", help_text="文件名")
    mime_type = django_filters.CharFilter(field_name="mime_type", lookup_expr="icontains", help_text="文件类型")

    class Meta:
        model = FileList
        fields = ['name', 'mime_type', 'upload_method', 'file_type']


class FileViewSet(CustomModelViewSet):
    """
    文件管理接口
    list:查询
    create:新增
    update:修改
    retrieve:单例
    destroy:删除
    """
    queryset = FileList.objects.all()
    serializer_class = FileSerializer
    filter_class = FileFilter
    # 文件 CRUD/上传必须登录（2026-09 修复：此前为空列表，匿名可上传/删改文件）
    permission_classes = [IsAuthenticated]

    @action(methods=['GET'], detail=False)
    def get_all(self, request):
        data1 = self.get_serializer(self.get_queryset(), many=True).data
        data2 = []
        if dispatch.is_tenants_mode():
            from django_tenants.utils import schema_context
            with schema_context('public'):
                data2 = self.get_serializer(FileList.objects.all(), many=True).data
        return DetailResponse(data=data2 + data1)

    @action(methods=['GET'], detail=True, url_path='proxy', permission_classes=[])
    def proxy(self, request, pk=None):
        """
        文件代理接口：通过后端代理访问MinIO文件，解决浏览器无法直接访问内网MinIO的问题。
        用法: GET /api/system/file/{id}/proxy/?sig=<HMAC签名>
        签名由 FileSerializer.proxy_url / 图库接口生成（见 dvadmin/utils/url_util.py）。
        主键为自增 int，无签名请求一律 403，防止按 id 匿名枚举拖库（2026-09 P1）。
        """
        import logging
        logger = logging.getLogger(__name__)

        from dvadmin.utils.url_util import verify_file_proxy_signature
        if not verify_file_proxy_signature(pk, request.query_params.get('sig')):
            logger.warning(f"proxy: 无效签名请求 file_id={pk}, sig={request.query_params.get('sig')!r}, ip={request.META.get('REMOTE_ADDR')}")
            return HttpResponse("无效的文件访问签名", status=403)

        try:
            file_obj = FileList.objects.get(id=pk)
        except FileList.DoesNotExist:
            logger.error(f"proxy: 文件不存在 pk={pk}")
            return HttpResponse(f"文件不存在 (pk={pk})", status=404)
        except Exception as e:
            logger.error(f"proxy: 获取文件对象失败 pk={pk}, error={e}")
            return HttpResponse(f"获取文件失败: {str(e)}", status=500)

        logger.info(f"proxy: file_id={pk}, file_url={repr(file_obj.file_url)}, engine={repr(file_obj.engine)}")

        if not file_obj.file_url:
            return HttpResponse("文件地址为空", status=404)

        # 获取文件内容
        if file_obj.engine == 'minio':
            try:
                from dvadmin.utils.minio_storage import minio_open_object
                response = minio_open_object(file_obj.file_url)
                # 构建响应
                content_type = file_obj.mime_type or 'application/octet-stream'
                filename = file_obj.name or os.path.basename(file_obj.file_url)

                def generate():
                    try:
                        while True:
                            data = response.read(32 * 1024)
                            if not data:
                                break
                            yield data
                    finally:
                        response.close()
                        response.release_conn()

                django_response = StreamingHttpResponse(
                    generate(),
                    content_type=content_type
                )
                django_response['Content-Disposition'] = f'inline; filename="{filename}"'
                return django_response
            except Exception as e:
                return HttpResponse(f"获取文件失败: {str(e)}", status=500)
        else:
            # 本地文件
            file_path = file_obj.file_url
            # 统一路径分隔符
            file_path = file_path.replace('\\', '/')

            # 如果以 media/ 开头，去掉这个前缀再拼接 MEDIA_ROOT
            if file_path.startswith('media/'):
                file_path = file_path[6:]
            elif file_path.startswith('/media/'):
                file_path = file_path[7:]

            if not os.path.isabs(file_path):
                file_path = os.path.join(MEDIA_ROOT, file_path)

            # 规范化路径
            file_path = os.path.normpath(file_path)

            logger.info(f"proxy: final file_path={repr(file_path)}, exists={os.path.exists(file_path)}")

            if not os.path.exists(file_path):
                return HttpResponse(f"文件不存在: {file_path}", status=404)

            content_type = file_obj.mime_type or 'application/octet-stream'
            filename = file_obj.name or os.path.basename(file_path)

            def file_iterator(file_path, chunk_size=32768):
                with open(file_path, 'rb') as f:
                    while True:
                        chunk = f.read(chunk_size)
                        if not chunk:
                            break
                        yield chunk

            response = StreamingHttpResponse(
                file_iterator(file_path),
                content_type=content_type
            )
            response['Content-Disposition'] = f'inline; filename="{filename}"'
            return response

    def list(self, request, *args, **kwargs):
        if self.request.query_params.get('system', 'False') == 'True' and dispatch.is_tenants_mode():
            from django_tenants.utils import schema_context
            with schema_context('public'):
                return super().list(request, *args, **kwargs)
        return super().list(request, *args, **kwargs)
