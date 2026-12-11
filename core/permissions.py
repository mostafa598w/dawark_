from functools import wraps
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404
from .models import Business, Booking, ROLE_ADMIN, ROLE_OWNER, ROLE_CUSTOMER


def role_required(role):
    def deco(view):
        @wraps(view)
        def wrapper(request, *a, **kw):
            u = request.user
            if not u.is_authenticated:
                from django.contrib.auth.views import redirect_to_login
                return redirect_to_login(request.get_full_path())
            if u.is_suspended or u.primary_role != role and not (role == ROLE_CUSTOMER and u.has_role(ROLE_CUSTOMER)):
                raise PermissionDenied
            return view(request, *a, **kw)
        return wrapper
    return deco

admin_required = role_required(ROLE_ADMIN)
owner_required = role_required(ROLE_OWNER)
customer_required = role_required(ROLE_CUSTOMER)


def owned_business_or_404(user, business_id):
    """IDOR guard: owner can only load their own business (404 otherwise)."""
    return get_object_or_404(Business, pk=business_id, owner=user)


def own_booking_or_404(user, booking_id):
    return get_object_or_404(Booking, pk=booking_id, customer=user)
