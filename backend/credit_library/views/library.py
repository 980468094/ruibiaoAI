import logging

from credit_library.models import (
    CreditLibrary, CompanyInfo,
)
from dvadmin.system.models import Users
from dvadmin.utils.filters import CoreModelFilterBankend
from dvadmin.utils.json_response import DetailResponse, ErrorResponse, SuccessResponse

from dvadmin.utils.serializers import CustomModelSerializer
from dvadmin.utils.viewset import CustomModelViewSet
from rest_framework.decorators import action

logger = logging.getLogger(__name__)


class CreditLibrarySerializer(CustomModelSerializer):
    """
    资信库主表序列化器
    """

    class Meta:
        model = CreditLibrary
        fields = '__all__'
        read_only_fields = ['id', 'create_datetime', 'update_datetime']


class CreditLibraryCreateUpdateSerializer(CustomModelSerializer):
    """
    资信库主表创建/更新序列化器
    """

    class Meta:
        model = CreditLibrary
        fields = '__all__'
        read_only_fields = ('creator',)


class CreditLibraryViewSet(CustomModelViewSet):
    """
    /api/credit/libraries/  资信库主表
    另含嵌套路由：/libraries/{id}/(qualifications|performances|finances|staff|honors|patents|others) GET/POST
    """
    queryset = CreditLibrary.objects.all()
    serializer_class = CreditLibrarySerializer
    create_serializer_class = CreditLibraryCreateUpdateSerializer
    update_serializer_class = CreditLibraryCreateUpdateSerializer
    extra_filter_class = [CoreModelFilterBankend]  # 当前模块设置所有用户都可访问数据

    @action(detail=True, methods=['post'], url_path='auto_fill_company_info')
    def auto_fill_company_info(self, request, pk=None):
        """
        根据资信库名称（视为企业名称）自动查询工商信息并创建 CompanyInfo。

        请求体（可选）：{"company_name": "xxx"}
        若未传 company_name，则使用资信库的 name 字段。
        """
        from credit_library.services.company_search import search_company_info

        library = self.get_object()
        company_name = request.data.get('company_name', '').strip() or library.name

        if not company_name:
            return ErrorResponse(msg="请输入企业名称")

        # 如果该资信库已有 CompanyInfo，不覆盖
        if CompanyInfo.objects.filter(library=library).exists():
            return ErrorResponse(msg="该资信库已存在企业信息，无需重复获取")

        # 调用 LLM 查询工商信息
        info = search_company_info(company_name)
        if not info or not info.get("company_name"):
            return DetailResponse(
                data={"found": False, "msg": "未能查询到该企业的工商信息，请手动填写"},
                msg="查询完成",
            )

        # 必填字段校验：CompanyInfo 要求 company_name, legal_person, established_at,
        # unified_social_credit_code, enterprise_type 必须有值才能创建
        required_fields = ('company_name', 'unified_social_credit_code', 'legal_person', 'established_at', 'enterprise_type')
        missing = [f for f in required_fields if not info.get(f)]

        # 对于缺失的必填字段，填入合理的默认值以确保记录可创建
        if not info.get("company_name"):
            info["company_name"] = company_name
        if not info.get("legal_person"):
            info["legal_person"] = ""
        if not info.get("established_at"):
            info["established_at"] = "2000-01-01"
        if not info.get("unified_social_credit_code"):
            info["unified_social_credit_code"] = ""
        if not info.get("enterprise_type"):
            info["enterprise_type"] = "2"  # 默认有限责任公司

        # 解析日期字符串为 date 对象
        from datetime import datetime, date as date_cls
        try:
            est_date = datetime.strptime(info["established_at"], "%Y-%m-%d").date()
            if est_date > date_cls.today():
                est_date = date_cls.today()
        except (ValueError, TypeError):
            est_date = date_cls(2000, 1, 1)

        # 创建 CompanyInfo 记录
        try:
            company = CompanyInfo.objects.create(
                library=library,
                company_name=info.get("company_name", company_name),
                legal_person=info.get("legal_person", ""),
                established_at=est_date,
                unified_social_credit_code=info.get("unified_social_credit_code", ""),
                enterprise_type=info.get("enterprise_type", "2"),
                registered_capital_10k=info.get("registered_capital_10k") or None,
                company_address=info.get("company_address", ""),
                registration_authority=info.get("registration_authority", ""),
                business_scope=info.get("business_scope", ""),
            )
        except Exception as e:
            logger.exception("自动创建企业信息失败: %s", e)
            return ErrorResponse(msg=f"创建企业信息失败: {str(e)}")

        return DetailResponse(
            data={
                "found": True,
                "company_info_id": company.id,
                "fields_filled": {k: v for k, v in info.items() if v},
                "missing_fields": missing,
            },
            msg="企业信息已自动填充",
        )

