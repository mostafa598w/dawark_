"""Queue logic. All mutations run in transactions with row locks (SQL Server: UPDLOCK)."""
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone
from .audit import audit
from .models import Booking, Business, Notification, QueueSession, QueueTicket, User

T = QueueTicket.Status


@transaction.atomic
def join_queue(customer, business, service, is_demo=False):
    if is_demo:
        if business.status in (Business.Status.SUSPENDED, Business.Status.REJECTED):
            raise ValueError("لا يمكن إضافة عميل تجريبي لنشاط موقوف")
    elif business.status != Business.Status.APPROVED:
        raise ValueError("النشاط غير متاح للحجز حالياً")
    if service.business_id != business.pk or not service.is_active:
        raise ValueError("الخدمة غير متاحة في هذا النشاط")
    if not business.allow_multiple_active_tickets and QueueTicket.objects.filter(
        booking__customer=customer, session__business=business, status__in=QueueTicket.ACTIVE
    ).exists():
        raise ValueError("لديك دور فعّال بالفعل في هذا المكان")
    today = timezone.localdate()
    QueueSession.objects.get_or_create(business=business, date=today)
    session = QueueSession.objects.select_for_update().get(business=business, date=today)
    if not session.is_open:
        raise ValueError("الطابور مغلق حالياً")
    # Recheck while holding the per-business session lock. This closes the race
    # where the same customer submits two joins at nearly the same time.
    if not business.allow_multiple_active_tickets and QueueTicket.objects.filter(
        booking__customer=customer, session=session, status__in=QueueTicket.ACTIVE
    ).exists():
        raise ValueError("لديك دور فعّال بالفعل في هذا المكان")
    session.last_number += 1
    session.save(update_fields=["last_number"])
    booking = Booking.objects.create(customer=customer, business=business, service=service,
                                     service_duration_min=service.duration_min,
                                     booking_type=Booking.Type.QUEUE, is_demo=is_demo)
    return QueueTicket.objects.create(session=session, booking=booking, number=session.last_number)


@transaction.atomic
def call_next(business, actor=None):
    """Lock the session row first so two staff clicks cannot call two customers."""
    if business.status != Business.Status.APPROVED:
        raise ValueError("النشاط غير معتمد أو موقوف")
    session = QueueSession.objects.select_for_update().filter(
        business=business, date=timezone.localdate()).first()
    if not session:
        return None
    if not session.is_open:
        raise ValueError("الطابور مغلق حالياً")
    if session.tickets.filter(status__in=[T.CALLED, T.IN_SERVICE]).exists():
        raise ValueError("أنهِ العميل الحالي أولاً")
    ticket = session.tickets.filter(status=T.WAITING).order_by("number").first()
    if ticket:
        ticket.status, ticket.called_at = T.CALLED, timezone.now()
        ticket.save(update_fields=["status", "called_at"])
        Notification.objects.create(user=ticket.booking.customer, kind="CALLED", title="جه دورك!",
                                    body=f"اتفضل على {business.name} — رقمك {ticket.number}")
        if actor:
            audit(actor, "queue_call_next", ticket)
    return ticket


@transaction.atomic
def toggle_queue(business, actor=None):
    today = timezone.localdate()
    QueueSession.objects.get_or_create(business=business, date=today)
    session = QueueSession.objects.select_for_update().get(business=business, date=today)
    session.is_open = not session.is_open
    session.save(update_fields=["is_open"])
    if actor:
        audit(actor, "queue_open" if session.is_open else "queue_close", session)
    return session


def people_ahead(ticket):
    return _queue_position(ticket)[0]


def estimated_wait_min(ticket):
    """Approximate: sum of service durations of tickets ahead. Never present as exact."""
    return _queue_position(ticket)[1]


def _queue_position(ticket):
    active = [T.WAITING, T.CALLED, T.IN_SERVICE]
    row = ticket.session.tickets.aggregate(
        ahead=Count("pk", filter=Q(status__in=active, number__lt=ticket.number)),
        wait=Sum(Coalesce("booking__service_duration_min", "booking__service__duration_min"),
                 filter=Q(status__in=active, number__lt=ticket.number)),
    )
    return row["ahead"] or 0, row["wait"] or 0


def queue_metrics(ticket):
    """Return the people-ahead count and approximate wait in one query."""
    return _queue_position(ticket)


def should_move_now(ticket):
    return estimated_wait_min(ticket) <= ticket.session.business.travel_buffer_min


ACTIONS = {"start": ({"CALLED"}, "IN_SERVICE"),
           "complete": ({"CALLED", "IN_SERVICE"}, "COMPLETED"),
           "no_show": ({"CALLED", "WAITING"}, "NO_SHOW"),
           "cancel": ({"WAITING"}, "CANCELLED")}
BOOKING_STATUS = {"COMPLETED": "COMPLETED", "NO_SHOW": "NO_SHOW", "CANCELLED": "CANCELLED"}


@transaction.atomic
def transition(ticket_id, action, actor=None):
    if action not in ACTIONS:
        raise ValueError("الإجراء غير معروف")
    allowed, new = ACTIONS[action]
    t = QueueTicket.objects.select_for_update().get(pk=ticket_id)  # row lock
    if t.status not in allowed:
        raise ValueError("لا يمكن تنفيذ هذا الإجراء في الحالة الحالية")
    now, t.status = timezone.now(), new
    if new == "IN_SERVICE":
        t.started_at = now
    if new in BOOKING_STATUS:
        t.started_at = t.started_at or now
        t.finished_at = now
        Booking.objects.filter(pk=t.booking_id).update(status=BOOKING_STATUS[new])
    t.save()
    if actor:
        audit(actor, f"queue_{action}", t)
    return t


@transaction.atomic
def add_demo(business, actor=None):
    if business.status in (Business.Status.SUSPENDED, Business.Status.REJECTED):
        raise ValueError("لا يمكن إضافة عميل تجريبي لنشاط موقوف")
    svc = business.services.filter(is_active=True).first()
    if not svc:
        raise ValueError("أضف خدمة أولاً")
    # A random suffix avoids collisions when two owners add demo customers at
    # once, while the booking's is_demo field keeps them identifiable.
    import uuid
    n = QueueTicket.objects.filter(session__business=business, booking__is_demo=True).count() + 1
    u = User.objects.create_user(f"demo{business.pk}_{uuid.uuid4().hex[:12]}",
                                 first_name=f"عميل تجريبي {n}")
    ticket = join_queue(u, business, svc, is_demo=True)
    if actor:
        audit(actor, "demo_customer_add", ticket)
    return ticket
