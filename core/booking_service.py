"""Transactional booking rules shared by customer booking endpoints."""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from .models import Booking, Business, BusinessStaff, Service


def appointment_error(business, service, when):
    if when <= timezone.now():
        return "اختار وقت في المستقبل"
    local = timezone.localtime(when)
    if str(local.weekday()) not in business.working_days.split(","):
        return "النشاط مغلق في اليوم ده"
    if business.opening_time and business.closing_time:
        finish = (local + timedelta(minutes=service.duration_min)).time()
        if not (business.opening_time <= local.time() < business.closing_time
                and finish <= business.closing_time):
            return "الوقت خارج مواعيد العمل"


@transaction.atomic
def create_appointment(customer, business, service, when):
    """Reserve one non-overlapping staff slot while serializing by business."""
    # Every appointment writer takes this lock first. It serializes capacity
    # checks for the same business on SQL Server and other row-locking engines.
    business = Business.objects.select_for_update().get(pk=business.pk)
    service = Service.objects.get(pk=service.pk, business=business, is_active=True)
    if business.status != Business.Status.APPROVED:
        raise ValueError("النشاط غير متاح للحجز حالياً")
    error = appointment_error(business, service, when)
    if error:
        raise ValueError(error)

    duration = timedelta(minutes=service.duration_min)
    end = when + duration
    local = timezone.localtime(when)
    # Service durations are capped at 10 hours by the form/model validator;
    # this bounded query avoids scanning the business's full booking history.
    existing = Booking.objects.filter(
        business=business, booking_type=Booking.Type.APPOINTMENT,
        status=Booking.Status.CONFIRMED,
        scheduled_for__gte=when - timedelta(hours=10), scheduled_for__lt=end,
    ).select_related("service", "staff")
    staff_pool = list(BusinessStaff.objects.select_for_update().filter(
        business=business, is_active=True).prefetch_related("services", "availability").order_by("pk"))
    local_end = local + duration
    suitable = []
    for member in staff_pool:
        assigned = list(member.services.all())
        if assigned and service.pk not in {item.pk for item in assigned}:
            continue
        availability = list(member.availability.all())
        if availability:
            day_slots = [slot for slot in availability if slot.weekday == local.weekday()]
            if not any(slot.start_time <= local.time() and slot.end_time >= local_end.time() for slot in day_slots):
                continue
        suitable.append(member)
    # With no employee records, preserve the existing single-capacity booking
    # behavior. Once employees are configured, only compatible staff count.
    if staff_pool and not suitable:
        raise ValueError("لا يوجد موظف متاح لهذه الخدمة في الموعد المختار")
    active_staff = suitable
    active_ids = {staff.pk for staff in staff_pool}
    busy_ids, unassigned = set(), 0
    for booking in existing:
        booking_start = booking.scheduled_for
        booking_end = booking_start + timedelta(minutes=booking.effective_service_duration_min)
        if booking_start < end and booking_end > when:
            if booking.staff_id in active_ids:
                busy_ids.add(booking.staff_id)
            else:
                # Legacy or unassigned bookings consume one available slot.
                unassigned += 1

    free_staff = [staff for staff in active_staff if staff.pk not in busy_ids]
    if active_staff:
        if len(free_staff) <= unassigned:
            raise ValueError("الموعد ده متداخل مع حجز آخر، اختار وقت تاني")
        staff = free_staff[0]
    else:
        # Without employee records the business has one virtual capacity slot.
        if unassigned:
            raise ValueError("الموعد ده محجوز، اختار وقت تاني")
        staff = None

    return Booking.objects.create(
        customer=customer, business=business, service=service, staff=staff,
        booking_type=Booking.Type.APPOINTMENT, scheduled_for=when,
        service_duration_min=service.duration_min,
    )
