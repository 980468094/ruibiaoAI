"""backend URL Configuration

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/3.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.conf.urls.static import static
from django.urls import path, include, re_path
from django.contrib import admin
from django.views.static import serve
from drf_yasg import openapi
from drf_yasg.views import get_schema_view
from rest_framework import permissions
from rest_framework_simplejwt.views import (
    TokenRefreshView,
)

from application import dispatch
from application import settings
from dvadmin.system.views.dictionary import InitDictionaryViewSet
from dvadmin.system.views.login import (
    LoginView,
    CaptchaView,
    ApiLogin,
    LogoutView,
)
from dvadmin.system.views.sms_login import (
    SendSmsCodeView,
    SmsConfigView,
    SmsLoginView,
)
from dvadmin.system.views.system_config import InitSettingsViewSet
from dvadmin.utils.swagger import CustomOpenAPISchemaGenerator

# Django admin 站点品牌（默认显示 "Django administration"）
admin.site.site_header = "睿标AI 管理后台"
admin.site.site_title = "睿标AI"
admin.site.index_title = "后台管理"

# =========== 初始化系统配置 =================
dispatch.init_system_config()
dispatch.init_dictionary()


permission_classes = [permissions.AllowAny, ] if settings.DEBUG else [permissions.IsAuthenticated, ]
schema_view = get_schema_view(
    openapi.Info(
        title="睿标AI API",
        default_version="v1",
        description="睿标AI 投标文件写作平台接口文档",
        license=openapi.License(name="Proprietary"),
    ),
    public=True,
    permission_classes=permission_classes,
    generator_class=CustomOpenAPISchemaGenerator,
)
# 前端页面映射
from django.http import Http404, HttpResponse
from django.shortcuts import render
import mimetypes
import os


def web_view(request):
    return render(request, 'web/index.html')


def serve_web_files(request, filename):
    # 设定文件路径
    filepath = os.path.join(settings.BASE_DIR, 'templates', 'web', filename)

    # 检查文件是否存在
    if not os.path.exists(filepath):
        raise Http404("File does not exist")

    # 根据文件扩展名，确定 MIME 类型
    mime_type, _ = mimetypes.guess_type(filepath)

    # 打开文件并读取内容
    with open(filepath, 'rb') as f:
        response = HttpResponse(f.read(), content_type=mime_type)
        return response


urlpatterns = (
        [
            path("admin/", admin.site.urls),
            re_path(
                r"^swagger(?P<format>\.json|\.yaml)$",
                schema_view.without_ui(cache_timeout=0),
                name="schema-json",
            ),
            path(
                "",
                schema_view.with_ui("swagger", cache_timeout=0),
                name="schema-swagger-ui",
            ),
            path(
                r"redoc/",
                schema_view.with_ui("redoc", cache_timeout=0),
                name="schema-redoc",
            ),
            path("api/system/", include("dvadmin.system.urls")),
            path("api/login/", LoginView.as_view(), name="token_obtain_pair"),
            path("api/logout/", LogoutView.as_view(), name="token_obtain_pair"),
            path("token/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
            re_path(
                r"^api-auth/", include("rest_framework.urls", namespace="rest_framework")
            ),
            path("api/captcha/", CaptchaView.as_view()),
            # 手机号短信验证码登录（手机号不存在时自动注册）
            path("api/auth/sms/send/", SendSmsCodeView.as_view(), name="sms-code-send"),
            path("api/auth/sms/config/", SmsConfigView.as_view(), name="sms-config"),
            path("api/auth/sms/login/", SmsLoginView.as_view(), name="sms-login"),
            # 计费：商品/额度/订单/支付宝回调
            path("api/billing/", include("billing.urls")),
            path("api/init/dictionary/", InitDictionaryViewSet.as_view()),
            path("api/init/settings/", InitSettingsViewSet.as_view()),
            path("apiLogin/", ApiLogin.as_view()),

            # 前端页面映射
            path('web/', web_view, name='web_view'),
            path('web/<path:filename>', serve_web_files, name='serve_web_files'),
        ]
        # media 文件: 显式注册路由, 无论 DEBUG 都通过 Django 提供 media 文件 (与 deploy/nginx.conf 的 location ^~ /media/ 配合)。
        # 产品配 MinIO 时文件走预签名 URL, 此路由主要为本地存储模式兜底, 故不再使用 DEBUG 受限的 static()。
        + [re_path(r'^media/(?P<path>.*)$', serve, {'document_root': settings.MEDIA_ROOT})]
        + static(settings.STATIC_URL, document_root=settings.STATIC_URL)
        + [re_path(ele.get('re_path'), include(ele.get('include'))) for ele in settings.PLUGINS_URL_PATTERNS]
)

# 业务应用路由单独声明，与系统路由区分
My_Urls = (
    [  # 这里的zhibiao是指django创建的应用名称zhibiao
        path('api/', include('zhibiao.urls')),
        # 知识库路由
        path("api/knowledge/", include("knowledge_base.urls")),
        # 资信库路由
        path("api/credit/", include("credit_library.urls")),
        # 图库路由
        path("api/gallery/", include("media_gallery.urls")),
    ]

)

# 这里把自己的路径单独出来，后面再追加在一起
urlpatterns += My_Urls
