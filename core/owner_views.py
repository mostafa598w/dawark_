from django.contrib import messages
from datetime import datetime, time, timedelta
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Avg, Count, ProtectedError, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from . import queue_service as qs
from .audit import audit
from .forms import BusinessCreateForm, BusinessSettingsForm, ServiceForm, StaffAvailabilityForm, StaffForm
from .models import Booking, Business, BusinessStaff, BusinessStaffAvailability, QueueSession, QueueTicket, Service
from .permissions import owned_business_or_404, owner_required

T = QueueTicket.Status


@owner_required
def owner_dashboard(request):
    today = timezone.localdate()
    businesses = list(request.user.businesses.select_related("category").order_by("name"))
    selected_id = request.GET.get("business")
    if selected_id and selected_id.isdigit() and len(selected_id) <= 18:
        visible = [owned_business_or_404(request.user, int(selected_id))]
    else:
        visible = businesses
    ids = [b.pk for b in visible]
    start = timezone.make_aware(datetime.combine(today, time.min))
    end = start + timedelta(days=1)

    tickets_by_business = {bid: [] for bid in ids}
    ticket_stats = {row["session__business_id"]: row for row in QueueTicket.objects.filter(
        session__business_id__in=ids, session__date=today).values("session__business_id").annotate(
            total=Count("pk"),
            waiting=Count("pk", filter=Q(status=T.WAITING)),
            completed=Count("pk", filter=Q(status=T.COMPLETED)),
            demo=Count("pk", filter=Q(booking__is_demo=True)),
        )}
    queue_open = {row["business_id"]: row["is_open"] for row in QueueSession.objects.filter(
        business_id__in=ids, date=today).values("business_id", "is_open")}
    tickets = QueueTicket.objects.filter(session__business_id__in=ids, session__date=today,
                                         status__in=QueueTicket.ACTIVE).select_related(
        "session__business", "booking__customer", "booking__service").order_by("session__business_id", "number")
    for ticket in tickets:
        tickets_by_business[ticket.session.business_id].append(ticket)
    booking_stats = {row["business_id"]: row for row in Booking.objects.filter(
        business_id__in=ids, created_at__gte=start, created_at__lt=end
    ).values("business_id").annotate(
        bookings_today=Count("pk"),
    )}
    services = {row["business_id"]: row["n"] for row in Service.objects.filter(
        business_id__in=ids).values("business_id").annotate(n=Count("pk"))}
    ratings = {row["business_id"]: row["rating"] for row in Booking.objects.filter(
        business_id__in=ids, review__isnull=False).values("business_id").annotate(rating=Avg("review__rating"))}
    booking_totals = {row["business_id"]: row for row in Booking.objects.filter(
        business_id__in=ids).values("business_id").annotate(
            completed=Count("pk", filter=Q(status=Booking.Status.COMPLETED)),
            cancelled=Count("pk", filter=Q(status=Booking.Status.CANCELLED)),
        )}
    upcoming = Booking.objects.filter(business_id__in=ids, booking_type=Booking.Type.APPOINTMENT,
                                      status=Booking.Status.CONFIRMED, scheduled_for__gte=timezone.now()).select_related(
                                          "business", "customer", "service", "staff").order_by("scheduled_for")[:25]

    rows = []
    for business in visible:
        all_tickets = tickets_by_business[business.pk]
        queue = [t for t in all_tickets if t.status in QueueTicket.ACTIVE]
        running, estimates = 0, []
        for ticket in queue:
            if ticket.status == T.WAITING:
                estimates.append(running)
            running += ticket.booking.effective_service_duration_min
        stats = booking_stats.get(business.pk, {})
        todays_tickets = ticket_stats.get(business.pk, {})
        totals = booking_totals.get(business.pk, {})
        rows.append({
            "b": business, "total": todays_tickets.get("total", 0), "services": services.get(business.pk, 0),
            "queue": queue, "waiting": todays_tickets.get("waiting", 0),
            "done": totals.get("completed", 0),
            "completed_queue_today": todays_tickets.get("completed", 0),
            "bookings_today": stats.get("bookings_today", 0),
            "cancelled": totals.get("cancelled", 0),
            "demo_today": todays_tickets.get("demo", 0),
            "queue_open": queue_open.get(business.pk, True),
            "average_wait": round(sum(estimates) / len(estimates)) if estimates else 0,
            "rating": ratings.get(business.pk),
        })
    return render(request, "dashboards/owner.html", {
        "rows": rows, "businesses": businesses, "selected_id": str(selected_id or ""), "upcoming": upcoming,
    })


@owner_required
def owner_queue_status(request):
    """Compact polling response; query only the caller's businesses."""
    today = timezone.localdate()
    start = timezone.make_aware(datetime.combine(today, time.min))
    end = start + timedelta(days=1)
    grouped = {bid: {"tickets": [], "waiting": 0, "completed_queue": 0, "demo": 0, "total": 0}
               for bid in request.user.businesses.values_list("pk", flat=True)}
    stats = QueueTicket.objects.filter(session__business__owner=request.user, session__date=today).values(
        "session__business_id").annotate(
            total=Count("pk"), waiting=Count("pk", filter=Q(status=T.WAITING)),
            completed_queue=Count("pk", filter=Q(status=T.COMPLETED)),
            demo=Count("pk", filter=Q(booking__is_demo=True)),
        )
    for row in stats:
        grouped[row["session__business_id"]].update({
            "total": row["total"], "waiting": row["waiting"],
            "completed_queue": row["completed_queue"], "demo": row["demo"],
        })
    active = QueueTicket.objects.filter(session__business__owner=request.user, session__date=today,
                                         status__in=QueueTicket.ACTIVE).values(
        "pk", "session__business_id", "number", "status").order_by("session__business_id", "number")
    for row in active:
        grouped[row["session__business_id"]]["tickets"].append([row["pk"], row["status"]])
    bookings = Booking.objects.filter(
        business__owner=request.user, created_at__gte=start, created_at__lt=end
    ).values("business_id").annotate(count=Count("pk"))
    for row in bookings:
        grouped.setdefault(row["business_id"], {"tickets": [], "waiting": 0, "completed_queue": 0,
                                                 "demo": 0, "total": 0})["bookings_today"] = row["count"]
    return JsonResponse({"businesses": grouped})


@owner_required
@require_POST
def queue_action(request, bid, action):
    b = owned_business_or_404(request.user, bid)
    try:
        if action == "call-next":
            t = qs.call_next(b, actor=request.user)
            messages.success(request, f"تم نداء الرقم {t.number}") if t else messages.info(request, "مفيش حد في الانتظار")
        elif action == "toggle":
            session = qs.toggle_queue(b, actor=request.user)
            messages.success(request, "تم فتح الطابور" if session.is_open else "تم إغلاق الطابور")
        elif action == "add-demo":
            t = qs.add_demo(b, actor=request.user)
            messages.success(request, f"تمت إضافة عميل تجريبي برقم {t.number}")
        else:
            return redirect("owner_dashboard")
    except ValueError as e:
        messages.error(request, str(e))
    return redirect("owner_dashboard")


@owner_required
@require_POST
def ticket_action(request, tid, action):
    t = get_object_or_404(QueueTicket, pk=tid, session__business__owner=request.user)  # ownership check
    if action not in ("start", "complete", "no_show"):
        return redirect("owner_dashboard")
    try:
        qs.transition(t.pk, action, actor=request.user)
    except ValueError as e:
        messages.error(request, str(e))
    return redirect("owner_dashboard")


@owner_required
def manage(request, bid):
    b = owned_business_or_404(request.user, bid)
    selected_service = b.services.filter(pk=request.GET.get("service")).first() if request.GET.get("service", "").isdigit() else None
    selected_staff = b.staff.filter(pk=request.GET.get("staff")).first() if request.GET.get("staff", "").isdigit() else None
    sf, svf = BusinessSettingsForm(instance=b), ServiceForm()
    evf = ServiceForm(instance=selected_service)
    new_staff_form = StaffForm(business=b)
    edit_staff_form = StaffForm(instance=selected_staff, business=b)
    availability_form = StaffAvailabilityForm()
    if request.method == "POST":
        which = request.POST.get("form")
        if which == "settings":
            sf = BusinessSettingsForm(request.POST, request.FILES, instance=b)
            ok = sf.is_valid() and sf.save()
        elif which == "service":
            svf = ServiceForm(request.POST); ok = svf.is_valid()
            if ok:
                s = svf.save(commit=False); s.business = b; s.save()
        elif which == "service_edit":
            editing = get_object_or_404(b.services, pk=request.POST.get("service_id"))
            evf = ServiceForm(request.POST, instance=editing); ok = evf.is_valid()
            if ok:
                s = evf.save()
        elif which == "staff":
            new_staff_form = StaffForm(request.POST, business=b); ok = new_staff_form.is_valid()
            if ok:
                s = new_staff_form.save(commit=False); s.business = b; s.save(); new_staff_form.save_m2m()
        elif which == "staff_edit":
            editing = get_object_or_404(b.staff, pk=request.POST.get("staff_id"))
            edit_staff_form = StaffForm(request.POST, instance=editing, business=b); ok = edit_staff_form.is_valid()
            if ok:
                edit_staff_form.save()
        elif which == "availability":
            member = get_object_or_404(b.staff, pk=request.POST.get("staff_id"))
            availability_form = StaffAvailabilityForm(
                request.POST, instance=BusinessStaffAvailability(staff=member))
            ok = availability_form.is_valid()
            if ok:
                availability = availability_form.save(commit=False); availability.staff = member; availability.save()
        else:
            ok = False
        if ok:
            audit(request.user, f"update_{which}", b)
            messages.success(request, "تم الحفظ")
            return redirect("manage_business", bid=b.pk)
    return render(request, "owner/manage.html", {"b": b, "sf": sf, "svf": svf,
                                                 "new_staff_form": new_staff_form, "edit_staff_form": edit_staff_form,
                                                 "evf": evf, "editing_service": selected_service,
                                                 "editing_staff": selected_staff, "availability_form": availability_form,
                                                 "services": b.services.all(), "staff": b.staff.prefetch_related("services", "availability")})


@owner_required
@require_POST
def service_toggle(request, pk):
    s = get_object_or_404(Service, pk=pk, business__owner=request.user)
    s.is_active = not s.is_active; s.save(update_fields=["is_active"])
    audit(request.user, "service_toggle", s)
    return redirect("manage_business", bid=s.business_id)


@owner_required
@require_POST
def service_delete(request, pk):
    s = get_object_or_404(Service, pk=pk, business__owner=request.user)
    try:
        s.delete()
    except ProtectedError:
        s.is_active = False; s.save(update_fields=["is_active"])
        messages.info(request, "الخدمة عليها حجوزات سابقة فتم إيقافها بدل حذفها")
    else:
        audit(request.user, "service_delete", s)
    return redirect("manage_business", bid=s.business_id)


@owner_required
@require_POST
def staff_delete(request, pk):
    s = get_object_or_404(BusinessStaff, pk=pk, business__owner=request.user)
    s.delete()
    audit(request.user, "staff_delete", s)
    return redirect("manage_business", bid=s.business_id)


@owner_required
@require_POST
def staff_toggle(request, pk):
    member = get_object_or_404(BusinessStaff, pk=pk, business__owner=request.user)
    member.is_active = not member.is_active
    member.save(update_fields=["is_active"])
    audit(request.user, "staff_toggle", member)
    return redirect("manage_business", bid=member.business_id)


@owner_required
@require_POST
def staff_availability_delete(request, pk):
    slot = get_object_or_404(BusinessStaffAvailability, pk=pk, staff__business__owner=request.user)
    bid = slot.staff.business_id
    slot.delete()
    return redirect("manage_business", bid=bid)


@owner_required
def owner_bookings(request, bid):
    b = owned_business_or_404(request.user, bid)
    qs_bookings = b.bookings.select_related("customer", "service", "staff").order_by("-created_at")
    state = request.GET.get("status", "")
    if state in Booking.Status.values:
        qs_bookings = qs_bookings.filter(status=state)
    bookings = Paginator(qs_bookings, 25).get_page(request.GET.get("page"))
    return render(request, "owner/bookings.html", {"b": b, "bookings": bookings, "state": state})


@owner_required
@require_POST
def owner_booking_set(request, pk, status):
    bk = get_object_or_404(Booking, pk=pk, business__owner=request.user, booking_type="APPOINTMENT")
    if status in ("COMPLETED", "NO_SHOW", "CANCELLED") and bk.status == "CONFIRMED":
        bk.status = status; bk.save(update_fields=["status"])
        audit(request.user, f"appointment_{status.lower()}", bk)
    return redirect("owner_bookings", bid=bk.business_id)


@owner_required
def create_business(request):
    form = BusinessCreateForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            b = form.save(commit=False)
            b.owner, b.status = request.user, Business.Status.PENDING  # needs admin approval
            b.save()
            # Queue records are business-scoped and initialized automatically;
            # an owner can open the dashboard immediately after onboarding.
            QueueSession.objects.get_or_create(business=b, date=timezone.localdate())
            name = form.cleaned_data.get("first_service_name")
            if name:
                Service.objects.create(business=b, name=name,
                                       duration_min=form.cleaned_data.get("first_service_duration") or 15)
            audit(request.user, "business_create", b)
        messages.success(request, "تم تسجيل نشاطك. هيظهر للعملاء بعد اعتماد الإدارة. كمّل إضافة الخدمات والموظفين.")
        return redirect("manage_business", bid=b.pk)
    return render(request, "owner/create.html", {"form": form, "first": not request.user.businesses.exists()})
