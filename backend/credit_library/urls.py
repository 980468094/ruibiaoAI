from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views.library import CreditLibraryViewSet
from .views.company import CompanyInfoViewSet
from .views.qualification import QualificationViewSet
from .views.performance import PerformanceViewSet
from .views.finance import FinanceFileViewSet
from .views.staff import StaffViewSet
from .views.other import OtherMaterialViewSet
from .views.honor import HonorCertificateViewSet
from .views.patent import PatentViewSet
from .views.business_template import BusinessTemplateViewSet

router = DefaultRouter()
router.register(r"company_info", CompanyInfoViewSet, basename="company-info")
router.register(r"libraries", CreditLibraryViewSet, basename="credit-libraries")
router.register(r"qualifications", QualificationViewSet, basename="qualifications")
router.register(r"performances", PerformanceViewSet, basename="performances")
router.register(r"finances", FinanceFileViewSet, basename="finances")
router.register(r"staff", StaffViewSet, basename="staff")
router.register(r"honors", HonorCertificateViewSet, basename="honors")
router.register(r"patents", PatentViewSet, basename="patents")
router.register(r"others", OtherMaterialViewSet, basename="others")
router.register(r"business_template", BusinessTemplateViewSet, basename="business-template")


urlpatterns = [
    path("", include(router.urls)),
]

