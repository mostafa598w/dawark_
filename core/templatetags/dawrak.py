import re

from django import template
from django.utils.safestring import mark_safe

register = template.Library()

AR = {
    "WAITING": "في الانتظار", "CALLED": "تم النداء", "IN_SERVICE": "جاري الخدمة",
    "COMPLETED": "مكتمل", "CANCELLED": "ملغي", "NO_SHOW": "لم يحضر",
    "CONFIRMED": "مؤكد", "PENDING": "قيد المراجعة", "APPROVED": "معتمد",
    "SUSPENDED": "موقوف", "REJECTED": "مرفوض",
}

_EMOJI = re.compile(
    "[\\U0001F000-\\U0001FAFF\\U0001FC00-\\U0001FFFF"
    "\\u2300-\\u23FF\\u2600-\\u27BF\\u2B00-\\u2BFF"
    "\\uFE0E\\uFE0F\\u200D\\u20E3]"
)

_PATHS = {
    "grid": '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
    "search": '<circle cx="10.8" cy="10.8" r="6.8"/><path d="m16 16 4.5 4.5"/>',
    "pin": '<path d="M20 10c0 5-8 11-8 11S4 15 4 10a8 8 0 1 1 16 0Z"/><circle cx="12" cy="10" r="2.4"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.5 2"/>',
    "users": '<path d="M16 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="10" cy="7" r="4"/><path d="M20 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75"/>',
    "star": '<path d="m12 3 2.8 5.7 6.2.9-4.5 4.4 1.1 6.2-5.6-3-5.6 3 1.1-6.2L3 9.6l6.2-.9L12 3Z"/>',
    "calendar": '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 10h18"/>',
    "bolt": '<path d="m13 2-3 8h7l-6 12 2-9H6l7-11Z"/>',
    "bell": '<path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="m19.4 15 .1.1 1.4 1.1-1.4 2.4-1.8-.6a8 8 0 0 1-1.5.9l-.4 1.9h-2.8l-.4-1.9a8 8 0 0 1-1.5-.9l-1.8.6-1.4-2.4 1.4-1.1A8 8 0 0 1 7 13.3l-1.9-.4v-2.8L7 9.7a8 8 0 0 1 .9-1.5L6.5 6.4 7.9 4l1.8.6a8 8 0 0 1 1.5-.9l.4-1.9h2.8l.4 1.9a8 8 0 0 1 1.5.9l1.8-.6 1.4 2.4-1.4 1.1a8 8 0 0 1 .9 1.5l1.9.4v2.8l-1.9.4a8 8 0 0 1-.9 1.4Z"/>',
    "store": '<path d="M3 10v11h18V10M2 10l2-7h16l2 7M2 10a3 3 0 0 0 6 0 3 3 0 0 0 6 0 3 3 0 0 0 6 0 3 3 0 0 0 4 0M9 21v-6h6v6"/>',
    "users-round": '<circle cx="9" cy="8" r="3.5"/><path d="M3 20v-1.5A4.5 4.5 0 0 1 7.5 14h3a4.5 4.5 0 0 1 4.5 4.5V20M16 5a3.5 3.5 0 0 1 0 6.8M18 14a4 4 0 0 1 3 3.9V20"/>',
    "ticket": '<path d="M3 7V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v2a3 3 0 0 0 0 6v2a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-2a3 3 0 0 0 0-6Z"/><path d="M13 5v2m0 4v2m0 4v2"/>',
    "check": '<path d="m5 12 4 4L19 6"/>',
    "flag": '<path d="M5 21V4m0 0c5-4 9 4 14 0v11c-5 4-9-4-14 0"/>',
    "medical": '<path d="M12 4v16M4 12h16"/>',
    "scissors": '<circle cx="6" cy="6" r="2.5"/><circle cx="6" cy="18" r="2.5"/><path d="m8 8 12 12M8 16l6-6m3-3 3-3"/>',
    "bank": '<path d="m3 10 9-7 9 7M4 10h16M5 20h14M7 10v7m5-7v7m5-7v7M3 20h18"/>',
    "building": '<rect x="4" y="3" width="16" height="18" rx="1"/><path d="M9 21V7h6v14M8 11h2m4 0h2M8 15h2m4 0h2"/>',
    "utensils": '<path d="M7 3v7m-3-7v4a3 3 0 0 0 6 0V3M7 10v11m10-18v18m0-18a4 4 0 0 0-4 4v5h4"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "megaphone": '<path d="m3 11 18-5v12L3 13v-2Zm0 2v5a2 2 0 0 0 2 2h2l2-5M21 10v4"/>',
    "check-circle": '<circle cx="12" cy="12" r="9"/><path d="m8 12 2.5 2.5L16 9"/>',
    "shield": '<path d="M12 22s8-4 8-11V5l-8-3-8 3v6c0 7 8 11 8 11Z"/><path d="m9 12 2 2 4-4"/>',
    "alert": '<path d="m12 3 10 18H2L12 3Z"/><path d="M12 9v4m0 3h.01"/>',
}


@register.filter
def ar_status(value):
    return AR.get(str(value), value)


@register.filter
def without_emoji(value):
    """Strip pictographs from user/data-sourced strings at render time only."""
    cleaned = _EMOJI.sub("", str(value or ""))
    return re.sub(r"\s{2,}", " ", cleaned).strip()


@register.simple_tag
def icon(name, extra_class=""):
    path = _PATHS.get(str(name), _PATHS["grid"])
    css_class = f' class="{extra_class}"' if extra_class else ""
    return mark_safe(
        f'<svg{css_class} aria-hidden="true" focusable="false" viewBox="0 0 24 24" '
        f'fill="none" stroke="currentColor" stroke-width="1.75" '
        f'stroke-linecap="round" stroke-linejoin="round">{path}</svg>'
    )


@register.simple_tag
def category_icon(name, stored_key=""):
    text = str(name or "")
    known = {"grid", "medical", "scissors", "bank", "building", "utensils"}
    if str(stored_key) in known:
        key = str(stored_key)
    elif any(part in text for part in ("عياد", "طبي", "أسنان", "صحة")):
        key = "medical"
    elif any(part in text for part in ("حلاق", "صالون", "تجميل")):
        key = "scissors"
    elif "بنوك" in text or "بنك" in text:
        key = "bank"
    elif any(part in text for part in ("حكومي", "حكوم", "خدمات")):
        key = "building"
    elif any(part in text for part in ("مطاعم", "مطعم", "أكل")):
        key = "utensils"
    else:
        key = "grid"
    return icon(key, "category-mark")
