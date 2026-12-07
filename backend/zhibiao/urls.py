from django.urls import path, include
from django.views.decorators.csrf import csrf_exempt
from rest_framework.routers import DefaultRouter

from zhibiao.views.export_bid import ExportBid
from zhibiao.views.taskbid import TaskBidViewSet
from zhibiao.views.analy_bid import AnalyBidModels
from zhibiao.views.analy_bid import TaskBidAnalyViewSet
from zhibiao.views.write_catalogue import WriteCatalogueSummary
from zhibiao.views.write_catalogue_detail import WriteCatalogueSummaryDetail
from zhibiao.views.write_full_catalogue import TaskCatalogueFullViewSet, WriteCatalogueFull, WriteCatalogueFullJson
from zhibiao.views.write_full_content import WriteContent, RewriteContent, PauseWrite
from zhibiao.views.cataloguestr import TaskCatalogueStrViewSet, CatalogueSavedView
from zhibiao.views.write_full_content import TaskContentViewSet
from zhibiao.views.chapterstep4 import GetCataInfo





# 创建路由器并注册视图集
router = DefaultRouter()
router.register(r'task_bid', TaskBidViewSet, basename='task-bid')
router.register(r'taskbidanaly', TaskBidAnalyViewSet, basename='taskbidanaly')
router.register(r'writecataloguefull1', TaskCatalogueFullViewSet, basename='taskcataloguefull')
router.register(r'writecataloguestr', TaskCatalogueStrViewSet, basename='writecataloguestr')
router.register(r'writecontentf', TaskContentViewSet, basename='writecontent')



urlpatterns = [
    path('', include(router.urls)),
    path('analybid/', AnalyBidModels.as_view(), name='analyBid'),
    path('writecatalogue/', WriteCatalogueSummary.as_view(), name='writeCatalogue'),
    path('writecatalougedetail/', WriteCatalogueSummaryDetail.as_view(), name='writeCatalogueDetail'),
    path('writecataloguefulljson/', WriteCatalogueFullJson.as_view(), name='writeCatalogueFullJson'),
    path('writecataloguefull/', WriteCatalogueFull.as_view(), name='writeCatalogueFull'),
    path('catalogue_saved/', CatalogueSavedView.as_view(), name='catalogueSaved'),
    path('writecontent/', csrf_exempt(WriteContent.as_view()), name='writeContent'),
    path('writecontent/pause/', csrf_exempt(PauseWrite.as_view()), name='writeContentPause'),
    path('rewritecontent/', csrf_exempt(RewriteContent.as_view()), name='rewriteContent'),
    path('writecontentf/get_catalogue_content/', TaskContentViewSet.as_view({'get': 'get_catalogue_content'}), name='get_catalogue_content'),
    path('writecontentf/save_content/', TaskContentViewSet.as_view({'put': 'save_content'}), name='save_content'),
    path('getcatainfo/', GetCataInfo.as_view(), name='GetCataInfo'),
    path('exportbid/', ExportBid.as_view(), name='exportbid'),
]