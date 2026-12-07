import logging

from django.db import transaction
from django.db.models import Q
from rest_framework import serializers
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError

from credit_library.ocr_utils import ocr_id_card_front
from dvadmin.system.models import FileList

logger = logging.getLogger(__name__)
from dvadmin.utils.filters import CoreModelFilterBankend
from dvadmin.utils.json_response import DetailResponse, ErrorResponse, SuccessResponse
from dvadmin.utils.serializers import CustomModelSerializer
from dvadmin.utils.viewset import CustomModelViewSet

from .company import FileListSerializer
from ..models import Staff, StaffCertificate


class StaffCertificateSerializer(CustomModelSerializer):
    file_list = FileListSerializer(read_only=True)

    class Meta:
        model = StaffCertificate
        fields = "__all__"
        read_only_fields = ["id", "create_datetime", "update_datetime"]


class StaffCertificateWriteSerializer(CustomModelSerializer):
    class Meta:
        model = StaffCertificate
        fields = ("id", "file_list", "name", "certificate_type", "sort", "is_enabled")
        read_only_fields = ("id",)


class StaffSerializer(CustomModelSerializer):
    id_card_front = FileListSerializer(read_only=True)
    id_card_back = FileListSerializer(read_only=True)
    social_security_file = FileListSerializer(read_only=True)
    certificates = StaffCertificateSerializer(many=True, read_only=True)
    certificate_count = serializers.SerializerMethodField(read_only=True)

    def get_certificate_count(self, instance):
        return instance.certificates.count()

    class Meta:
        model = Staff
        fields = "__all__"
        read_only_fields = ["id", "create_datetime", "update_datetime"]


class StaffCreateUpdateSerializer(CustomModelSerializer):
    certificates = StaffCertificateWriteSerializer(many=True, required=False)

    class Meta:
        model = Staff
        fields = "__all__"
        read_only_fields = ("creator",)

    def validate(self, attrs):
        library_id = attrs.get("library") or getattr(self.instance, "library_id", None)
        bidder_identity = attrs.get("bidder_identity") or getattr(self.instance, "bidder_identity", None)

        if library_id and bidder_identity in ["2", "3"]:
            query = Q(library_id=library_id, bidder_identity=bidder_identity)
            if self.instance:
                existing_count = Staff.objects.filter(query).exclude(id=self.instance.id).count()
            else:
                existing_count = Staff.objects.filter(query).count()

            identity_label = "授权代表" if bidder_identity == "2" else "法人"
            if existing_count > 0:
                raise ValidationError({
                    "bidder_identity": f"该资信库下已存在{identity_label}，每个资信库只能有一个{identity_label}"
                })

        return attrs

    def create(self, validated_data):
        certificates = validated_data.pop("certificates", [])
        with transaction.atomic():
            staff = super().create(validated_data)
            self._replace_certificates(staff, certificates)
        return staff

    def update(self, instance, validated_data):
        certificates = validated_data.pop("certificates", serializers.empty)
        with transaction.atomic():
            staff = super().update(instance, validated_data)
            if certificates is not serializers.empty:
                self._replace_certificates(staff, certificates)
        return staff

    def _replace_certificates(self, staff, certificates):
        staff.certificates.all().delete()
        certificate_instances = []
        for index, certificate in enumerate(certificates):
            file_list = certificate.get("file_list")
            if not file_list:
                continue
            certificate_instances.append(StaffCertificate(
                staff=staff,
                file_list=file_list,
                name=certificate.get("name", "") or getattr(file_list, "name", "") or f"证书{index + 1}",
                certificate_type=certificate.get("certificate_type", "") or "",
                sort=certificate.get("sort", index),
                is_enabled=certificate.get("is_enabled", True),
            ))
        StaffCertificate.objects.bulk_create(certificate_instances)


class StaffViewSet(CustomModelViewSet):
    queryset = Staff.objects.prefetch_related("certificates", "certificates__file_list").all()
    serializer_class = StaffSerializer
    create_serializer_class = StaffCreateUpdateSerializer
    update_serializer_class = StaffCreateUpdateSerializer
    search_fields = ('name', 'id_number')
    extra_filter_class = [CoreModelFilterBankend]

    def get_file_list(self, request):
        data = {}
        for field in ["id_card_front", "id_card_back", "social_security_file"]:
            file_id = request.data.get(field)
            if file_id:
                file_info = FileList.objects.filter(id=file_id).first()
                data[field] = FileListSerializer(file_info).data if file_info else None
            else:
                data[field] = None
        return data

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        instance = serializer.instance
        data = StaffSerializer(instance, request=request).data
        return DetailResponse(data=data, msg="新增成功")

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop("partial", False)
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, request=request, partial=partial)
        serializer.is_valid(raise_exception=True)
        self.perform_update(serializer)

        instance.refresh_from_db()
        if getattr(instance, "_prefetched_objects_cache", None):
            instance._prefetched_objects_cache = {}

        data = StaffSerializer(instance, request=request).data
        return DetailResponse(data=data, msg="更新成功")

    @action(detail=False, methods=["get"], url_path="check_identity")
    def check_identity(self, request):
        library_id = request.query_params.get("library_id")

        if not library_id:
            return ErrorResponse(msg="请传入资信库ID")

        try:
            library_id = int(library_id)
        except (ValueError, TypeError):
            return ErrorResponse(msg="资信库ID格式不正确")

        authorized_representative = Staff.objects.filter(library_id=library_id, bidder_identity="2").first()
        legal_representative = Staff.objects.filter(library_id=library_id, bidder_identity="3").first()

        result = {
            "has_authorized_representative": authorized_representative is not None,
            "has_legal_representative": legal_representative is not None,
            "authorized_representative_name": authorized_representative.name if authorized_representative else None,
            "legal_representative_name": legal_representative.name if legal_representative else None,
        }

        messages = []
        if not authorized_representative and not legal_representative:
            messages.append("该资信库暂无授权代表和法人，建议先添加授权代表和法人再编写投标文件")
        elif not authorized_representative:
            messages.append("该资信库暂无授权代表，建议先添加授权代表再编写投标文件")
        elif not legal_representative:
            messages.append("该资信库暂无法人，建议先添加法人再编写投标文件")

        if messages:
            return SuccessResponse(data=result, msg="; ".join(messages))

        return SuccessResponse(data=result, msg="该资信库已包含授权代表和法人")

    @action(detail=False, methods=["post"], url_path="extract_id_card_info")
    def extract_id_card_info(self, request):
        """
        身份证正面 OCR 识别接口。
        接收文件ID，下载文件并进行 OCR 识别，返回结构化数据。
        """
        import os
        import shutil
        import time
        import uuid
        from application.settings import MEDIA_ROOT
        from credit_library.tasks import download_file

        file_id = request.data.get("file_id")
        if not file_id:
            return ErrorResponse(msg="请传入文件ID")

        file_obj = FileList.objects.filter(id=file_id).first()
        if not file_obj:
            return ErrorResponse(msg="文件不存在")

        object_key = file_obj.file_url
        if not object_key:
            return ErrorResponse(msg="文件地址为空")

        tmp_dir = os.path.join(MEDIA_ROOT, "tmp_ocr", str(uuid.uuid4()))
        os.makedirs(tmp_dir, exist_ok=True)

        t0 = time.time()
        try:
            save_path = download_file(object_key, save_path=tmp_dir)
            logger.info("[身份证OCR] 下载耗时 %.2fs, file_id=%s, object_key=%s", time.time() - t0, file_id, object_key)
            if not save_path:
                return ErrorResponse(msg="文件下载失败")

            t1 = time.time()
            result = ocr_id_card_front(save_path)
            logger.info("[身份证OCR] 识别耗时 %.2fs, 总耗时 %.2fs", time.time() - t1, time.time() - t0)
            return SuccessResponse(data=result, msg="识别成功")
        except Exception as e:
            logger.error("[身份证OCR] 识别失败 (%.2fs): %s", time.time() - t0, str(e), exc_info=True)
            return ErrorResponse(msg=f"识别失败: {str(e)}")
        finally:
            try:
                if os.path.exists(tmp_dir):
                    shutil.rmtree(tmp_dir)
            except Exception:
                logger.debug("OCR 临时目录清理失败: %s", tmp_dir, exc_info=True)
