from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils import timezone
from django.views.decorators.http import require_POST
from .audit import audit
from .models import (Booking, Business, Category, QueueTicket, Report, Review, User,
                     ROLE_CUSTOMER, ROLE_OWNER)
from .permissions import admin_required


@admin_required
def admin_dashboard(request):
    today = timezone.localdate()
    stats = [("users-round", "العملاء", User.objects.filter(groups__name=ROLE_CUSTOMER).count()),
             ("store", "أصحاب الأنشطة", User.objects.filter(groups__name=ROLE_OWNER).count()),
             ("check-circle", "أنشطة معتمدة", Business.objects.filter(status="APPROVED").count()),
             ("ticket", "تذاكر اليوم", QueueTicket.objects.filter(session__date=today).count()),
             ("star", "التقييمات", Review.objects.count()),
             ("flag", "بلاغات مفتوحة", Report.objects.filter(is_resolved=False).count())]
    return render(request, "dashboards/admin.html", {
        "stats": stats,
        "pending": Business.objects.filter(status="PENDING").select_related("owner", "category"),
        "latest": Booking.objects.select_related("customer", "business", "service").order_by("-created_at")[:10]})


@admin_required
def admin_businesses(request):
    st = request.GET.get("status", "")
    qset = Business.objects.select_related("owner", "category").order_by("-created_at")
    if st:
        qset = qset.filter(status=st)
    return render(request, "admin/businesses.html", {"items": Paginator(qset, 25).get_page(request.GET.get("page")), "st": st})


@admin_required
@require_POST
def admin_business_action(request, pk, action):
    new = {"approve": "APPROVED", "reject": "REJECTED", "suspend": "SUSPENDED"}.get(action)
    b = get_object_or_404(Business, pk=pk)
    if new:
        b.status = new; b.save(update_fields=["status"])
        audit(request.user, f"business_{action}", b)
        messages.success(request, f"تم تحديث حالة «{b.name}»")
    next_url = request.POST.get("next", "")
    if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return redirect(next_url)
    return redirect("admin_businesses")


@admin_required
def admin_users(request):
    items = User.objects.prefetch_related("groups").order_by("-date_joined")
    return render(request, "admin/users.html", {"items": Paginator(items, 50).get_page(request.GET.get("page"))})


@admin_required
@require_POST
def admin_user_toggle(request, pk):
    u = get_object_or_404(User, pk=pk)
    if u == request.user or u.is_superuser:
        messages.error(request, "لا يمكن إيقاف هذا الحساب")
    else:
        u.is_active = not u.is_active; u.is_suspended = not u.is_active
        u.save(update_fields=["is_active", "is_suspended"])
        audit(request.user, "user_toggle", u)
    return redirect("admin_users")


@admin_required
def admin_categories(request):
    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        if name and not Category.objects.filter(name=name).exists():
            icon_key = request.POST.get("icon", "grid")[:24]
            if icon_key not in {"grid", "medical", "scissors", "bank", "building", "utensils"}:
                icon_key = "grid"
            c = Category.objects.create(name=name, icon=icon_key)
            audit(request.user, "category_create", c)
        return redirect("admin_categories")
    items = Category.objects.filter(is_other=False).annotate(n=Count("businesses"))
    return render(request, "admin/categories.html", {"items": items})


@admin_required
@require_POST
def admin_category_toggle(request, pk):
    c = get_object_or_404(Category, pk=pk, is_other=False)
    c.is_active = not c.is_active; c.save(update_fields=["is_active"])
    audit(request.user, "category_toggle", c)
    return redirect("admin_categories")


@admin_required
def admin_bookings(request):
    st = request.GET.get("status", "")
    qset = Booking.objects.select_related("customer", "business", "service").order_by("-created_at")
    if st:
        qset = qset.filter(status=st)
    return render(request, "admin/bookings.html", {"items": Paginator(qset, 50).get_page(request.GET.get("page")), "st": st})


@admin_required
def admin_reports(request):
    items = Report.objects.select_related("reporter", "business").order_by("is_resolved", "-created_at")
    return render(request, "admin/reports.html", {"items": Paginator(items, 25).get_page(request.GET.get("page"))})


@admin_required
@require_POST
def admin_report_resolve(request, pk):
    report = get_object_or_404(Report, pk=pk)
    if not report.is_resolved:
        report.is_resolved = True
        report.save(update_fields=["is_resolved"])
        audit(request.user, "report_resolve", report)
    return redirect("admin_reports")
