from datetime import timedelta
from django.conf import settings
from django.contrib import messages
from django.http import JsonResponse
from django.utils.dateparse import parse_datetime
from django.views.decorators.http import require_POST
from .models import Notification, Report, Service
from .permissions import own_booking_or_404
from .audit import audit
from .templatetags.dawrak import AR
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import Group
from django.core.paginator import Paginator
from django.db.models import Avg, Count, Q
from django.db.models import ExpressionWrapper, F, FloatField, Value
from django.db.models.functions import Cast
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from math import cos, radians
from . import queue_service as qs
from .booking_service import create_appointment
from .forms import RegisterForm
from .models import (Booking, Business, Category, QueueTicket, Review, User,
                     ROLE_ADMIN, ROLE_CUSTOMER, ROLE_OWNER)
from .permissions import admin_required, customer_required, owner_required

T = QueueTicket.Status


def _approved():
    return (Business.objects.filter(status=Business.Status.APPROVED)
            .select_related("category").annotate(rating=Avg("reviews__rating")))


def _decorate(businesses):
    today = timezone.localdate()
    out = list(businesses)
    ids = [b.pk for b in out]
    waiting = QueueTicket.objects.filter(session__business_id__in=ids, session__date=today,
                                         status=T.WAITING).values("session__business_id").annotate(n=Count("pk"))
    counts = {row["session__business_id"]: row["n"] for row in waiting}
    for b in out:
        b.waiting = counts.get(b.pk, 0)
    return out


def _categories():
    return Category.objects.filter(is_active=True).annotate(
        n=Count("businesses", filter=Q(businesses__status=Business.Status.APPROVED)))


def home(request):
    return render(request, "home.html", {
        "categories": _categories(),
        "featured": _decorate(_approved().order_by("-rating")[:6])})


def search(request):
    q, cat = request.GET.get("q", "").strip(), request.GET.get("cat", "")
    results = _approved()
    if q:
        ids = Business.objects.filter(Q(name__icontains=q) | Q(services__name__icontains=q)
                                      | Q(city__icontains=q) | Q(address__icontains=q)
                                      | Q(custom_category__icontains=q)
                                      | Q(category__name__icontains=q)).values("pk")
        results = results.filter(pk__in=ids)
    if cat.isdigit():
        results = results.filter(category_id=int(cat))
    lat, lng = request.GET.get("lat", ""), request.GET.get("lng", "")
    nearby = False
    if lat and lng:
        try:
            lat, lng = float(lat), float(lng)
            if not (-90 <= lat <= 90 and -180 <= lng <= 180):
                raise ValueError
            # Use a local equirectangular distance for a bounded 25 km search
            # and nearest-first ranking; this is appropriate for the platform's
            # local city searches without requiring a GIS database extension.
            lat_delta = 25 / 111.32
            lng_delta = min(180, 25 / max(111 * abs(cos(radians(lat))), 0.01))
            lat_field = Cast(F("latitude"), FloatField())
            lng_field = Cast(F("longitude"), FloatField())
            dy, dx = lat_field - Value(lat), (lng_field - Value(lng)) * Value(cos(radians(lat)))
            score = ExpressionWrapper(dy * dy + dx * dx, output_field=FloatField())
            results = results.filter(latitude__gte=lat-lat_delta, latitude__lte=lat+lat_delta,
                                     longitude__gte=lng-lng_delta, longitude__lte=lng+lng_delta,
                                     latitude__isnull=False, longitude__isnull=False).annotate(distance_score=score)
            results = results.filter(distance_score__lte=lat_delta * lat_delta)
            nearby = True
        except (TypeError, ValueError):
            lat, lng = "", ""
    ordering = ("distance_score", "-rating", "name") if nearby else ("-rating", "name")
    page = Paginator(results.order_by(*ordering), 12).get_page(request.GET.get("page"))
    page.object_list = _decorate(page.object_list)
    return render(request, "search.html", {
        "results": page, "q": q, "lat": lat, "lng": lng, "nearby": nearby,
        "cat": cat, "categories": Category.objects.filter(is_active=True)})


def business_detail(request, pk):
    b = get_object_or_404(_approved(), pk=pk)
    active = QueueTicket.objects.filter(session__business=b, session__date=timezone.localdate(),
                                        status__in=QueueTicket.ACTIVE).select_related("booking__service")
    u = request.user
    return render(request, "business_detail.html", {
        "can_book": u.is_authenticated and u.primary_role == ROLE_CUSTOMER,
        "b": b, "services": b.services.filter(is_active=True),
        "waiting": active.filter(status=T.WAITING).count(),
        "wait_min": sum(t.booking.effective_service_duration_min for t in active),
        "reviews": b.reviews.select_related("customer").order_by("-created_at")[:5]})


def register(request):
    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        role = ROLE_OWNER if form.cleaned_data["account_type"] == "owner" else ROLE_CUSTOMER
        user.groups.add(Group.objects.get(name=role))  # Admin can never be self-assigned
        login(request, user)
        return redirect("home_redirect")
    return render(request, "registration/register.html", {"form": form})


@login_required
def home_redirect(request):
    if request.user.primary_role == ROLE_OWNER and not request.user.businesses.exists():
        return redirect("create_business")  # onboarding: owner registers their business first
    return redirect({ROLE_ADMIN: "admin_dashboard", ROLE_OWNER: "owner_dashboard"}
                    .get(request.user.primary_role, "customer_dashboard"))



def _ticket_info(t):
    ahead, wait = qs.queue_metrics(t)
    active = t.status in QueueTicket.ACTIVE
    return {"ahead": ahead, "wait": wait, "active": active,
            "progress": 100 if t.status in ("CALLED", "IN_SERVICE") or ahead == 0 else max(8, 100 - ahead * 18),
            "move_now": t.status == "WAITING" and wait <= t.session.business.travel_buffer_min}


@customer_required
def customer_dashboard(request):
    active = list(QueueTicket.objects.filter(booking__customer=request.user, status__in=QueueTicket.ACTIVE)
                  .select_related("session__business", "booking__service"))
    for t in active:
        for k, v in _ticket_info(t).items():
            setattr(t, k, v)
    notes = list(request.user.notifications.filter(is_read=False)[:5])
    request.user.notifications.filter(pk__in=[n.pk for n in notes]).update(is_read=True)
    upcoming = Booking.objects.filter(customer=request.user, booking_type="APPOINTMENT", status="CONFIRMED",
                                      scheduled_for__gte=timezone.now()).select_related("business", "service")
    history = (Booking.objects.filter(customer=request.user)
               .exclude(ticket__status__in=QueueTicket.ACTIVE).exclude(pk__in=upcoming.values("pk"))
               .select_related("business", "service", "review").order_by("-created_at")[:10])
    return render(request, "dashboards/customer.html", {"active": active, "upcoming": upcoming,
                                                        "history": history, "notes": notes})


@customer_required
@require_POST
def book(request, pk):
    b = get_object_or_404(_approved(), pk=pk)
    svc = get_object_or_404(Service, pk=request.POST.get("service") or 0, business=b, is_active=True)
    try:
        if request.POST.get("mode") == "later":
            when = parse_datetime(request.POST.get("when", ""))
            if not when:
                raise ValueError("اختار تاريخ ووقت الموعد")
            when = timezone.make_aware(when) if timezone.is_naive(when) else when
            bk = create_appointment(request.user, b, svc, when)
        else:
            bk = qs.join_queue(request.user, b, svc).booking
    except ValueError as e:
        messages.error(request, str(e))
        return redirect("business_detail", pk=b.pk)
    messages.success(request, "تم تأكيد حجزك")
    return redirect("booking_detail", pk=bk.pk)


@customer_required
def booking_detail(request, pk):
    bk = own_booking_or_404(request.user, pk)
    t = getattr(bk, "ticket", None)
    ctx = {"bk": bk, "t": t, "poll": settings.QUEUE_POLL_SECONDS,
           "reviewed": hasattr(bk, "review"),
           "can_cancel": (t.status == "WAITING") if t else
           (bk.status == "CONFIRMED" and bool(bk.scheduled_for) and bk.scheduled_for > timezone.now() + timedelta(hours=1))}
    if t:
        ctx.update(_ticket_info(t))
    return render(request, "booking_detail.html", ctx)


@customer_required
def ticket_status(request, pk):
    bk = own_booking_or_404(request.user, pk)
    t = get_object_or_404(QueueTicket, booking=bk)
    info = _ticket_info(t)
    if info["move_now"]:
        body = f"دورك رقم {t.number} في {bk.business.name} قرب — ابدأ التحرك ({timezone.localdate()})"
        Notification.objects.get_or_create(user=request.user, kind="MOVE_NOW", body=body,
                                           defaults={"title": "وقت التحرك!"})
    return JsonResponse({"status": t.status, "label": AR[t.status], "ahead": info["ahead"],
                         "wait": info["wait"], "progress": info["progress"], "move_now": info["move_now"]})


@customer_required
@require_POST
def cancel_booking(request, pk):
    bk = own_booking_or_404(request.user, pk)
    t = getattr(bk, "ticket", None)
    try:
        if t:
            qs.transition(t.pk, "cancel", actor=request.user)
        elif bk.status == "CONFIRMED" and bk.scheduled_for and bk.scheduled_for > timezone.now() + timedelta(hours=1):
            with transaction.atomic():
                bk.status = Booking.Status.CANCELLED
                bk.save(update_fields=["status"])
                audit(request.user, "appointment_cancel", bk)
        else:
            raise ValueError("لا يمكن إلغاء هذا الحجز الآن")
        messages.success(request, "تم إلغاء الحجز")
    except ValueError as e:
        messages.error(request, str(e))
    return redirect("customer_dashboard")


@customer_required
@require_POST
def review(request, pk):
    bk = own_booking_or_404(request.user, pk)
    rating = request.POST.get("rating", "")
    if bk.status != "COMPLETED" or hasattr(bk, "review") or rating not in "12345" or not rating:
        messages.error(request, "لا يمكن إضافة تقييم")
    else:
        Review.objects.create(booking=bk, business=bk.business, customer=request.user, rating=int(rating),
                              comment=request.POST.get("comment", "")[:500])
        messages.success(request, "شكرًا على تقييمك")
    return redirect("customer_dashboard")


@customer_required
@require_POST
def report_business(request, pk):
    b = get_object_or_404(Business, pk=pk)
    msg = request.POST.get("message", "").strip()[:1000]
    if msg:
        Report.objects.create(reporter=request.user, business=b, message=msg)
        messages.success(request, "تم إرسال البلاغ للإدارة")
    return redirect("business_detail", pk=pk)
