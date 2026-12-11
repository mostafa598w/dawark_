import random
from datetime import time, timedelta
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from core.models import *

PW = "Demo@12345"
CATS = {"عيادات": "medical", "حلاقة وصالونات": "scissors", "بنوك": "bank", "مراكز خدمات حكومية": "building", "مطاعم": "utensils"}
BIZ = [
    ("عيادة النور للأسنان", "عيادات", "مصر الجديدة", "القاهرة", [("كشف", 20, 300), ("حشو", 40, 600), ("تنظيف", 30, 400)], (9, 21)),
    ("عيادة الشفاء للأطفال", "عيادات", "المعادي", "القاهرة", [("كشف أطفال", 15, 250), ("متابعة", 10, 150)], (10, 22)),
    ("عيادة الأمل للعيون", "عيادات", "الشيخ زايد", "الجيزة", [("كشف نظر", 20, 350), ("قياس ضغط العين", 10, 200)], (10, 20)),
    ("صالون الأناقة للرجال", "حلاقة وصالونات", "مدينة نصر", "القاهرة", [("قص شعر", 20, 100), ("حلاقة ذقن", 10, 50), ("قص وذقن", 30, 140)], (10, 23)),
    ("صالون لمسة للسيدات", "حلاقة وصالونات", "الدقي", "الجيزة", [("قص وتصفيف", 45, 300), ("صبغة", 90, 700)], (11, 22)),
    ("بنك المستقبل - فرع التحرير", "بنوك", "وسط البلد", "القاهرة", [("فتح حساب", 25, None), ("خدمة عملاء", 10, None), ("قروض", 30, None)], (8, 15)),
    ("مكتب الشهر العقاري - الجيزة", "مراكز خدمات حكومية", "الجيزة", "الجيزة", [("توثيق", 20, None), ("توكيل", 15, 150)], (8, 14)),
    ("مطعم الأصيل", "مطاعم", "الزمالك", "القاهرة", [("طاولة لشخصين", 45, None), ("طاولة عائلية", 75, None)], (12, 23)),
]
NAMES = ["أحمد", "محمد", "سارة", "منى", "يوسف", "نورا", "كريم", "هبة"]
COMMENTS = ["خدمة ممتازة والدور كان منظم", "استنيت وقت قليل جدًا", "تعامل راقي وسرعة في الإنجاز",
            "تجربة كويسة بس الزحمة كانت كبيرة", "أنصح بيه بشدة", "المكان نضيف والتنظيم رائع"]


class Command(BaseCommand):
    help = "Create demo data (users, businesses, queues, reviews). Use --reset to rebuild."

    def add_arguments(self, p):
        p.add_argument("--reset", action="store_true")

    @transaction.atomic
    def handle(self, *a, **o):
        random.seed(7)
        for r in (ROLE_CUSTOMER, ROLE_OWNER, ROLE_ADMIN):
            Group.objects.get_or_create(name=r)
        if o["reset"]:
            for m in (Review, QueueTicket, QueueSession, Booking, Notification, Report):
                m.objects.all().delete()
            Business.objects.all().delete()
            User.objects.filter(username__regex=r"^(owner|customer)\d+$").delete()
        elif User.objects.filter(username="customer1").exists():
            return self.stdout.write("الداتا التجريبية موجودة بالفعل (استخدم --reset لإعادة البناء)")

        cats = {n: Category.objects.update_or_create(name=n, defaults={"icon": i})[0] for n, i in CATS.items()}
        grp = {r: Group.objects.get(name=r) for r in (ROLE_CUSTOMER, ROLE_OWNER)}
        owners, customers = [], []
        for i in range(1, 4):
            u = User.objects.create_user(f"owner{i}", f"owner{i}@dawrak.local", PW, first_name=f"صاحب نشاط {i}", phone=f"0100000010{i}")
            u.groups.add(grp[ROLE_OWNER]); owners.append(u)
        for i, n in enumerate(NAMES, 1):
            u = User.objects.create_user(f"customer{i}", f"customer{i}@dawrak.local", PW, first_name=n, phone=f"0111000000{i}")
            u.groups.add(grp[ROLE_CUSTOMER]); customers.append(u)

        today, now = timezone.localdate(), timezone.now()
        businesses = []
        for idx, (name, cat, area, city, services, hrs) in enumerate(BIZ):
            b = Business.objects.create(
                owner=owners[idx % 3], category=cats[cat], name=name, city=city, address=f"{area}، {city}",
                description=f"{name} — خدمة سريعة وحجز دور بدون انتظار طويل.", phone=f"0220000{idx:04d}",
                opening_time=time(hrs[0]), closing_time=time(hrs[1] % 24), status=Business.Status.APPROVED,
                travel_buffer_min=random.choice([10, 15, 20]))
            svcs = [Service.objects.create(business=b, name=n, duration_min=d, price=p) for n, d, p in services]
            for sn, jt in (("د. " + random.choice(NAMES), "مختص"), ("أ. " + random.choice(NAMES), "موظف استقبال")):
                BusinessStaff.objects.create(business=b, name=sn, job_title=jt)
            businesses.append((b, svcs))
            # history + reviews
            for c in random.sample(customers, 5):
                svc = random.choice(svcs)
                bk = Booking.objects.create(customer=c, business=b, service=svc,
                                            service_duration_min=svc.duration_min,
                                            booking_type=Booking.Type.APPOINTMENT, status=Booking.Status.COMPLETED,
                                            scheduled_for=now - timedelta(days=random.randint(1, 30)))
                Review.objects.create(booking=bk, business=b, customer=c, rating=random.choice([3, 4, 4, 5, 5]),
                                      comment=random.choice(COMMENTS))
            # today's queue
            sess = QueueSession.objects.create(business=b, date=today)
            people = random.sample(customers, random.randint(4, 7))
            if idx < 2 and customers[0] not in people[2:]:
                people[-1] = customers[0]  # customer1 waits in the first two businesses
            done, serving = random.randint(1, 2), 1
            for n, c in enumerate(people, 1):
                st = (QueueTicket.Status.COMPLETED if n <= done else
                      QueueTicket.Status.IN_SERVICE if n == done + 1 else QueueTicket.Status.WAITING)
                svc = random.choice(svcs)
                bk = Booking.objects.create(customer=c, business=b, service=svc,
                                            service_duration_min=svc.duration_min, booking_type=Booking.Type.QUEUE,
                                            status=Booking.Status.COMPLETED if st == "COMPLETED" else Booking.Status.CONFIRMED)
                QueueTicket.objects.create(session=sess, booking=bk, number=n, status=st)
            sess.last_number = len(people); sess.save(update_fields=["last_number"])

        pend = Business.objects.create(owner=owners[0], category=cats["عيادات"], name="مركز الصفا الطبي", city="القاهرة",
                                       address="العباسية، القاهرة", status=Business.Status.PENDING)
        Service.objects.create(business=pend, name="كشف عام", duration_min=15, price=200)
        Notification.objects.create(user=customers[0], title="وقت التحرك قرب", body="دورك قرب، جهّز نفسك للتحرك.", kind="MOVE_NOW")
        self.stdout.write(f"تم إنشاء الداتا التجريبية. كلمة السر لكل الحسابات: {PW}")
        self.stdout.write("حسابات: customer1..8 | owner1..3")
