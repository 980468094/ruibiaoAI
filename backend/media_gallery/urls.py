
from django.urls import path, include
from rest_framework.routers import DefaultRouter
from media_gallery.views.gallery_main import GalleryViewSet
from media_gallery.views.gallery_per_images import GalleryImageViewSet
from media_gallery.views.gallery_search import GallerySearchView

router = DefaultRouter()
router.register(r"galleries", GalleryViewSet, basename="gallery")
router.register(r"images", GalleryImageViewSet, basename="gallery-image")

urlpatterns = [
    *router.urls,
    # 图库图片检索（方案B：占位符 + 人工检索插入正文）
    path("search/", GallerySearchView.as_view(), name="gallery-search"),
]
