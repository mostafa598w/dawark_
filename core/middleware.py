"""Small, cache-backed limits for expensive public write endpoints."""
import hashlib
import logging
import re

from django.core.cache import cache
from django.http import HttpResponse

logger = logging.getLogger(__name__)


class PublicWriteRateLimitMiddleware:
    """Throttle login, registration, and booking POSTs by address/user."""
    BOOK_PATH = re.compile(r"^/business/\d+/book/$")
    RULES = {
        "/login/": (10, 15 * 60),
        "/register/": (5, 60 * 60),
    }

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method == "POST":
            rule = self.RULES.get(request.path)
            if not rule and self.BOOK_PATH.fullmatch(request.path):
                rule = (15, 60)
            if rule:
                limit, window = rule
                remote = request.META.get("REMOTE_ADDR", "unknown")
                identity = str(getattr(getattr(request, "user", None), "pk", "") or remote)
                digest = hashlib.sha256(f"{request.path}:{identity}".encode()).hexdigest()[:32]
                key = f"dawrak:rate:{digest}"
                try:
                    cache.add(key, 0, timeout=window)
                    count = cache.incr(key)
                    if count > limit:
                        return HttpResponse("تم تجاوز عدد المحاولات. حاول مرة أخرى لاحقاً.", status=429)
                except Exception:
                    # A cache outage must not take booking and login offline.
                    logger.exception("Rate limit cache unavailable")
        return self.get_response(request)
