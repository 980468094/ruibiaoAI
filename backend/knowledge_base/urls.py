from django.urls import path, include
from rest_framework.routers import DefaultRouter
from knowledge_base.views.knowledge import KnowledgeBaseViewSet
from knowledge_base.views.documents import DocumentViewSet


router = DefaultRouter()
router.register(r'knowledgebase', KnowledgeBaseViewSet, basename="knowledgebase")
router.register(r'documents', DocumentViewSet, basename="documents")

urlpatterns = [
    path('', include(router.urls)),
]
