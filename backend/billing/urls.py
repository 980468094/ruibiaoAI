from django.urls import path

from billing import views

urlpatterns = [
    path("products/", views.ProductListView.as_view(), name="billing-products"),
    path("quota/", views.QuotaView.as_view(), name="billing-quota"),
    path("orders/", views.OrderListCreateView.as_view(), name="billing-orders"),
    path("orders/<str:order_no>/", views.OrderDetailView.as_view(), name="billing-order-detail"),
    path(
        "orders/<str:order_no>/sync/",
        views.OrderSyncView.as_view(),
        name="billing-order-sync",
    ),
    path("transactions/", views.TransactionListView.as_view(), name="billing-transactions"),
    path(
        "payments/alipay/notify/",
        views.AlipayNotifyView.as_view(),
        name="billing-alipay-notify",
    ),
    path("admin/grants/", views.AdminGrantView.as_view(), name="billing-admin-grant"),
    path(
        "admin/orders/<str:order_no>/refund/",
        views.AdminRefundView.as_view(),
        name="billing-admin-refund",
    ),
]
