from django.core.management.base import BaseCommand
from django.contrib.auth.models import Group
from core.models import Category, ROLE_ADMIN, ROLE_CUSTOMER, ROLE_OWNER


class Command(BaseCommand):
    help = "Create roles (groups) and starter categories"

    def handle(self, *a, **kw):
        for r in (ROLE_CUSTOMER, ROLE_OWNER, ROLE_ADMIN):
            Group.objects.get_or_create(name=r)
        for c in ("عيادات", "حلاقة وصالونات", "بنوك", "مراكز خدمات حكومية", "مطاعم"):
            Category.objects.get_or_create(name=c)
        self.stdout.write("تم إنشاء الأدوار والفئات")
