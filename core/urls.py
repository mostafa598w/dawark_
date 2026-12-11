from django.contrib.auth import views as auth_views
from django.urls import path
from . import views, owner_views as ov, admin_views as av

urlpatterns = [
    path("", views.home, name="home"),
    path("search/", views.search, name="search"),
    path("business/<int:pk>/", views.business_detail, name="business_detail"),
    path("business/<int:pk>/book/", views.book, name="book"),
    path("business/<int:pk>/report/", views.report_business, name="report_business"),
    path("login/", auth_views.LoginView.as_view(), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("register/", views.register, name="register"),
    path("go/", views.home_redirect, name="home_redirect"),
    # customer
    path("me/", views.customer_dashboard, name="customer_dashboard"),
    path("booking/<int:pk>/", views.booking_detail, name="booking_detail"),
    path("booking/<int:pk>/status/", views.ticket_status, name="ticket_status"),
    path("booking/<int:pk>/cancel/", views.cancel_booking, name="cancel_booking"),
    path("booking/<int:pk>/review/", views.review, name="review"),
    # owner
    path("my-business/", ov.owner_dashboard, name="owner_dashboard"),
    path("my-business/queue-status/", ov.owner_queue_status, name="owner_queue_status"),
    path("my-business/new/", ov.create_business, name="create_business"),
    path("my-business/<int:bid>/queue/<str:action>/", ov.queue_action, name="queue_action"),
    path("my-business/ticket/<int:tid>/<str:action>/", ov.ticket_action, name="ticket_action"),
    path("my-business/<int:bid>/manage/", ov.manage, name="manage_business"),
    path("my-business/<int:bid>/bookings/", ov.owner_bookings, name="owner_bookings"),
    path("my-business/booking/<int:pk>/<str:status>/", ov.owner_booking_set, name="owner_booking_set"),
    path("my-business/service/<int:pk>/toggle/", ov.service_toggle, name="service_toggle"),
    path("my-business/service/<int:pk>/delete/", ov.service_delete, name="service_delete"),
    path("my-business/staff/<int:pk>/delete/", ov.staff_delete, name="staff_delete"),
    path("my-business/staff/<int:pk>/toggle/", ov.staff_toggle, name="staff_toggle"),
    path("my-business/staff/availability/<int:pk>/delete/", ov.staff_availability_delete, name="staff_availability_delete"),
    # admin
    path("platform/", av.admin_dashboard, name="admin_dashboard"),
    path("platform/businesses/", av.admin_businesses, name="admin_businesses"),
    path("platform/business/<int:pk>/<str:action>/", av.admin_business_action, name="admin_business_action"),
    path("platform/users/", av.admin_users, name="admin_users"),
    path("platform/user/<int:pk>/toggle/", av.admin_user_toggle, name="admin_user_toggle"),
    path("platform/categories/", av.admin_categories, name="admin_categories"),
    path("platform/category/<int:pk>/toggle/", av.admin_category_toggle, name="admin_category_toggle"),
    path("platform/bookings/", av.admin_bookings, name="admin_bookings"),
    path("platform/reports/", av.admin_reports, name="admin_reports"),
    path("platform/report/<int:pk>/resolve/", av.admin_report_resolve, name="admin_report_resolve"),
]
