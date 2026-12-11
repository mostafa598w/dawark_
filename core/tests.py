from django.contrib.auth.models import Group
from django.core.cache import cache
from django.http import HttpResponse
from django.test import RequestFactory, TestCase
from django.urls import reverse
from .forms import BusinessCreateForm
from .models import *
from . import queue_service as qs


class Phase1Tests(TestCase):
    def setUp(self):
        for r in (ROLE_CUSTOMER, ROLE_OWNER, ROLE_ADMIN):
            Group.objects.get_or_create(name=r)
        self.cat = Category.objects.create(name="عيادات")

    def reg(self, username, kind):
        return self.client.post(reverse("register"), {
            "username": username, "first_name": username, "phone": "0100", "email": "a@b.com",
            "password1": "Str0ng!Pass123", "password2": "Str0ng!Pass123", "account_type": kind})

    def test_role_redirects_and_isolation(self):
        self.reg("cust", "customer")
        self.assertRedirects(self.client.get(reverse("home_redirect")), reverse("customer_dashboard"),
                             fetch_redirect_response=False)
        self.assertEqual(self.client.get(reverse("owner_dashboard")).status_code, 403)
        self.assertEqual(self.client.get(reverse("admin_dashboard")).status_code, 403)
        self.client.logout()
        self.reg("own", "owner")
        self.assertEqual(self.client.get(reverse("owner_dashboard")).status_code, 200)
        self.assertEqual(self.client.get(reverse("customer_dashboard")).status_code, 403)
        self.assertEqual(self.client.get(reverse("admin_dashboard")).status_code, 403)

    def test_admin_dashboard(self):
        u = User.objects.create_superuser("root", "r@r.com", "pw12345!!")
        self.client.force_login(u)
        self.assertEqual(self.client.get(reverse("admin_dashboard")).status_code, 200)

    def test_anonymous_redirected_to_login(self):
        self.assertEqual(self.client.get(reverse("owner_dashboard")).status_code, 302)

    def test_queue_logic(self):
        o = User.objects.create_user("o", password="x"); c1 = User.objects.create_user("c1", password="x")
        c2 = User.objects.create_user("c2", password="x")
        b1 = Business.objects.create(owner=o, category=self.cat, name="A", status=Business.Status.APPROVED)
        b2 = Business.objects.create(owner=o, category=self.cat, name="B", status=Business.Status.APPROVED)
        s1 = Service.objects.create(business=b1, name="كشف", duration_min=20)
        s2 = Service.objects.create(business=b2, name="قص", duration_min=10)
        t1 = qs.join_queue(c1, b1, s1); t2 = qs.join_queue(c2, b1, s1)
        self.assertEqual((t1.number, t2.number), (1, 2))
        self.assertEqual(qs.join_queue(c1, b2, s2).number, 1)       # independent queues
        with self.assertRaises(ValueError): qs.join_queue(c1, b1, s1)  # duplicate blocked
        self.assertEqual(qs.people_ahead(t2), 1)
        self.assertEqual(qs.estimated_wait_min(t2), 20)
        called = qs.call_next(b1); self.assertEqual(called.pk, t1.pk)
        with self.assertRaises(ValueError): qs.call_next(b1)        # no 2 called at once


from datetime import timedelta, time
from django.utils import timezone


class Phase23Tests(TestCase):
    def setUp(self):
        for r in (ROLE_CUSTOMER, ROLE_OWNER, ROLE_ADMIN):
            Group.objects.get_or_create(name=r)
        self.cat = Category.objects.create(name="x")
        mk = lambda n, role: (lambda u: (u.groups.add(Group.objects.get(name=role)), u)[1])(User.objects.create_user(n, password="pw12345!!"))
        self.c1, self.c2 = mk("c1", ROLE_CUSTOMER), mk("c2", ROLE_CUSTOMER)
        self.o1, self.o2 = mk("o1", ROLE_OWNER), mk("o2", ROLE_OWNER)
        self.b1 = Business.objects.create(owner=self.o1, category=self.cat, name="B1", status="APPROVED",
                                          opening_time=time(0, 0), closing_time=time(23, 59), working_days="0,1,2,3,4,5,6")
        self.b2 = Business.objects.create(owner=self.o2, category=self.cat, name="B2", status="APPROVED")
        self.s1 = Service.objects.create(business=self.b1, name="s", duration_min=10)
        self.s2 = Service.objects.create(business=self.b2, name="s", duration_min=10)

    def login(self, u):
        self.client.force_login(u)

    def test_book_view_cancel_and_idor(self):
        self.login(self.c1)
        r = self.client.post(reverse("book", args=[self.b1.pk]), {"service": self.s1.pk, "mode": "now"})
        bk = Booking.objects.get(customer=self.c1)
        self.assertRedirects(r, reverse("booking_detail", args=[bk.pk]))
        self.assertEqual(self.client.get(reverse("booking_detail", args=[bk.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("ticket_status", args=[bk.pk])).json()["ahead"], 0)
        # other customer cannot see or cancel it
        self.login(self.c2)
        self.assertEqual(self.client.get(reverse("booking_detail", args=[bk.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("cancel_booking", args=[bk.pk])).status_code, 404)
        self.login(self.c1)
        self.client.post(reverse("cancel_booking", args=[bk.pk]))
        bk.refresh_from_db(); self.assertEqual(bk.status, "CANCELLED")

    def test_appointment_and_service_of_other_business_rejected(self):
        self.login(self.c1)
        when = (timezone.localtime() + timedelta(days=2)).replace(hour=12, minute=0, second=0, microsecond=0)
        self.client.post(reverse("book", args=[self.b1.pk]), {"service": self.s1.pk, "mode": "later", "when": when.strftime("%Y-%m-%dT%H:%M")})
        self.assertEqual(Booking.objects.filter(booking_type="APPOINTMENT").count(), 1)
        r = self.client.post(reverse("book", args=[self.b1.pk]), {"service": self.s2.pk, "mode": "now"})
        self.assertEqual(r.status_code, 404)  # service from another business

    def test_owner_flow_and_isolation(self):
        t = qs.join_queue(self.c1, self.b1, self.s1)
        self.login(self.o2)  # other owner: 404 on everything of b1
        self.assertEqual(self.client.post(reverse("queue_action", args=[self.b1.pk, "call-next"])).status_code, 404)
        self.assertEqual(self.client.post(reverse("ticket_action", args=[t.pk, "complete"])).status_code, 404)
        self.assertEqual(self.client.get(reverse("manage_business", args=[self.b1.pk])).status_code, 404)
        self.login(self.o1)
        self.client.post(reverse("queue_action", args=[self.b1.pk, "call-next"]))
        t.refresh_from_db(); self.assertEqual(t.status, "CALLED")
        self.client.post(reverse("ticket_action", args=[t.pk, "complete"]))
        t.refresh_from_db(); self.assertEqual(t.status, "COMPLETED"); self.assertEqual(t.booking.status, "COMPLETED")
        self.client.post(reverse("queue_action", args=[self.b1.pk, "add-demo"]))
        self.assertTrue(QueueTicket.objects.filter(booking__is_demo=True).exists())
        self.login(self.c1)
        self.client.post(reverse("review", args=[t.booking_id]), {"rating": "5", "comment": "ok"})
        self.assertEqual(Review.objects.count(), 1)

    def test_admin_endpoints(self):
        self.b2.status = "PENDING"; self.b2.save()
        for u in (self.c1, self.o1):
            self.login(u)
            self.assertEqual(self.client.get(reverse("admin_businesses")).status_code, 403)
            self.assertEqual(self.client.post(reverse("admin_business_action", args=[self.b2.pk, "approve"])).status_code, 403)
        adm = User.objects.create_superuser("adm", "a@a.com", "pw12345!!"); self.login(adm)
        for n in ("admin_businesses", "admin_users", "admin_categories", "admin_bookings", "admin_reports"):
            self.assertEqual(self.client.get(reverse(n)).status_code, 200)
        self.client.post(reverse("admin_business_action", args=[self.b2.pk, "approve"]))
        self.b2.refresh_from_db(); self.assertEqual(self.b2.status, "APPROVED")


class OwnerOnboardingTests(TestCase):
    def setUp(self):
        for r in (ROLE_CUSTOMER, ROLE_OWNER, ROLE_ADMIN):
            Group.objects.get_or_create(name=r)
        self.cat = Category.objects.create(name="عيادات")

    def test_owner_registers_then_creates_business(self):
        self.client.post(reverse("register"), {"username": "newown", "first_name": "x", "phone": "1", "email": "a@b.com",
                         "password1": "Str0ng!Pass123", "password2": "Str0ng!Pass123", "account_type": "owner"})
        self.assertRedirects(self.client.get(reverse("home_redirect")), reverse("create_business"), fetch_redirect_response=False)
        r = self.client.post(reverse("create_business"), {
            "category": self.cat.pk, "name": "عيادتي", "description": "", "address": "القاهرة", "city": "القاهرة",
            "phone": "", "opening_time": "09:00", "closing_time": "17:00", "travel_buffer_min": 15,
            "days": ["5", "6", "0"], "first_service_name": "كشف", "first_service_duration": 20})
        b = Business.objects.get(name="عيادتي")
        self.assertRedirects(r, reverse("manage_business", args=[b.pk]), fetch_redirect_response=False)
        self.assertEqual((b.status, b.owner.username, b.working_days), ("PENDING", "newown", "0,5,6"))
        self.assertEqual(b.services.count(), 1)
        self.assertTrue(QueueSession.objects.filter(business=b, date=timezone.localdate()).exists())
        self.assertRedirects(self.client.get(reverse("home_redirect")), reverse("owner_dashboard"), fetch_redirect_response=False)
        self.assertNotContains(self.client.get(reverse("search")), "عيادتي")  # hidden until approved

    def test_customer_cannot_create_business(self):
        u = User.objects.create_user("cc", password="x"); u.groups.add(Group.objects.get(name=ROLE_CUSTOMER))
        self.client.force_login(u)
        self.assertEqual(self.client.get(reverse("create_business")).status_code, 403)

    def test_custom_category_is_required_saved_and_displayed(self):
        owner = User.objects.create_user("other-owner", password="pw")
        owner.groups.add(Group.objects.get(name=ROLE_OWNER))
        self.client.force_login(owner)
        other = Category.objects.get(is_other=True)
        choices = list(BusinessCreateForm().fields["category"].choices)
        self.assertEqual(choices[-1][1], "أخرى")
        self.assertEqual([label for _, label in choices[1:-1]], [self.cat.name])

        payload = {
            "category": other.pk, "custom_category": "غسيل سيارات", "name": "مركز اللمعة",
            "description": "", "address": "القاهرة", "city": "القاهرة", "phone": "",
            "opening_time": "09:00", "closing_time": "17:00", "travel_buffer_min": 15,
            "days": ["5", "6", "0"],
        }
        invalid = self.client.post(reverse("create_business"), {**payload, "custom_category": "   "})
        self.assertEqual(invalid.status_code, 200)
        self.assertFalse(Business.objects.filter(name="مركز اللمعة").exists())

        response = self.client.post(reverse("create_business"), payload)
        business = Business.objects.get(name="مركز اللمعة")
        self.assertRedirects(response, reverse("manage_business", args=[business.pk]), fetch_redirect_response=False)
        self.assertTrue(business.category.is_other)
        self.assertEqual(business.custom_category, "غسيل سيارات")
        owner_dashboard = self.client.get(reverse("owner_dashboard"))
        self.assertEqual(owner_dashboard.context["rows"][0]["b"].display_category_name, "غسيل سيارات")
        owner_html = owner_dashboard.content.decode()
        business_section = owner_html[owner_html.find('class="owner-business"'):]
        self.assertIn("غسيل سيارات", business_section[:800], business_section[:800])
        self.assertContains(self.client.get(reverse("manage_business", args=[business.pk])), "value=\"غسيل سيارات\"")

        update = self.client.post(reverse("manage_business", args=[business.pk]), {
            "form": "settings", "category": other.pk, "custom_category": "غسيل سيارات متنقل",
            "name": business.name, "description": "", "address": "القاهرة", "city": "القاهرة",
            "phone": "", "opening_time": "09:00", "closing_time": "17:00",
            "travel_buffer_min": 15, "days": ["0", "1", "2", "3", "4", "5", "6"],
        })
        self.assertEqual(update.status_code, 302)
        business.refresh_from_db()
        self.assertEqual(business.custom_category, "غسيل سيارات متنقل")

        admin = User.objects.create_superuser("other-admin", "admin@example.test", "Strong-pass-123")
        self.client.force_login(admin)
        self.assertContains(self.client.get(reverse("admin_dashboard")), "غسيل سيارات متنقل")
        self.assertContains(self.client.get(reverse("admin_businesses")), "غسيل سيارات متنقل")

        business.status = Business.Status.APPROVED
        business.save(update_fields=["status"])
        self.client.force_login(owner)
        self.assertContains(self.client.get(reverse("business_detail", args=[business.pk])), "غسيل سيارات")
        self.assertContains(self.client.get(reverse("search"), {"q": "غسيل سيارات متنقل"}), "غسيل سيارات متنقل")

    def test_predefined_category_keeps_existing_flow(self):
        owner = User.objects.create_user("standard-owner", password="pw")
        owner.groups.add(Group.objects.get(name=ROLE_OWNER))
        self.client.force_login(owner)
        response = self.client.post(reverse("create_business"), {
            "category": self.cat.pk, "custom_category": "", "name": "عيادتي",
            "description": "", "address": "القاهرة", "city": "القاهرة", "phone": "",
            "opening_time": "09:00", "closing_time": "17:00", "travel_buffer_min": 15,
            "days": ["5", "6", "0"],
        })
        business = Business.objects.get(name="عيادتي")
        self.assertRedirects(response, reverse("manage_business", args=[business.pk]), fetch_redirect_response=False)
        self.assertEqual(business.category, self.cat)
        self.assertEqual(business.custom_category, "")


class EnhancementTests(TestCase):
    def setUp(self):
        for role in (ROLE_CUSTOMER, ROLE_OWNER, ROLE_ADMIN):
            Group.objects.get_or_create(name=role)
        self.category = Category.objects.create(name="enhancement")
        self.owner = User.objects.create_user("enhanced-owner", password="pw")
        self.owner.groups.add(Group.objects.get(name=ROLE_OWNER))
        self.customer = User.objects.create_user("enhanced-customer", password="pw")
        self.customer.groups.add(Group.objects.get(name=ROLE_CUSTOMER))
        self.business = Business.objects.create(
            owner=self.owner, category=self.category, name="Enhanced business", status="APPROVED",
            opening_time=time(0, 0), closing_time=time(23, 59), working_days="0,1,2,3,4,5,6")
        self.service = Service.objects.create(business=self.business, name="Consultation", duration_min=60)

    def future_local_time(self, hour=10, minute=0):
        local = timezone.localtime() + timedelta(days=2)
        return local.replace(hour=hour, minute=minute, second=0, microsecond=0)

    def test_multi_business_switcher_scopes_business_data(self):
        other = Business.objects.create(owner=self.owner, category=self.category, name="Second business")
        QueueSession.objects.create(business=self.business, date=timezone.localdate())
        QueueSession.objects.create(business=other, date=timezone.localdate())
        self.client.force_login(self.owner)
        response = self.client.get(reverse("owner_dashboard"))
        self.assertContains(response, "Second business")
        selected = self.client.get(reverse("owner_dashboard"), {"business": other.pk})
        self.assertEqual([row["b"].pk for row in selected.context["rows"]], [other.pk])
        outsider = User.objects.create_user("other-owner", password="pw")
        outsider.groups.add(Group.objects.get(name=ROLE_OWNER))
        self.client.force_login(outsider)
        self.assertEqual(self.client.get(reverse("owner_dashboard"), {"business": other.pk}).status_code, 404)

    def test_dashboard_uses_live_business_records(self):
        Booking.objects.create(customer=self.customer, business=self.business, service=self.service,
                               booking_type=Booking.Type.APPOINTMENT, status=Booking.Status.COMPLETED)
        Booking.objects.create(customer=self.customer, business=self.business, service=self.service,
                               booking_type=Booking.Type.APPOINTMENT, status=Booking.Status.CANCELLED)
        self.client.force_login(self.owner)
        response = self.client.get(reverse("owner_dashboard"))
        row = response.context["rows"][0]
        self.assertEqual(row["done"], 1)
        self.assertEqual(row["cancelled"], 1)
        self.assertEqual(row["services"], 1)
        self.assertEqual(self.client.get(reverse("manage_business", args=[self.business.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("owner_bookings", args=[self.business.pk])).status_code, 200)

    def test_owner_queue_status_endpoint_only_returns_owned_records(self):
        ticket = qs.join_queue(self.customer, self.business, self.service)
        self.client.force_login(self.owner)
        response = self.client.get(reverse("owner_queue_status"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["businesses"][str(self.business.pk)]["tickets"], [[ticket.pk, "WAITING"]])
        second_owner = User.objects.create_user("queue-status-other", password="pw")
        second_owner.groups.add(Group.objects.get(name=ROLE_OWNER))
        self.client.force_login(second_owner)
        self.assertEqual(self.client.get(reverse("owner_queue_status")).json()["businesses"], {})

    def test_login_and_nearby_discovery(self):
        response = self.client.post(reverse("login"), {"username": self.customer.username, "password": "pw"})
        self.assertEqual(response.status_code, 302)
        self.business.latitude = "30.044400"
        self.business.longitude = "31.235700"
        self.business.save(update_fields=["latitude", "longitude"])
        nearby = self.client.get(reverse("search"), {"lat": "30.0444", "lng": "31.2357"})
        self.assertEqual(nearby.status_code, 200)
        self.assertTrue(nearby.context["nearby"])
        self.assertEqual([b.pk for b in nearby.context["results"].object_list], [self.business.pk])

    def test_appointment_overlaps_respect_duration_and_staff_capacity(self):
        first = BusinessStaff.objects.create(business=self.business, name="Staff one")
        second = BusinessStaff.objects.create(business=self.business, name="Staff two")
        first.services.add(self.service)
        second.services.add(self.service)
        when = self.future_local_time()
        from .booking_service import create_appointment
        first_booking = create_appointment(self.customer, self.business, self.service, when)
        self.assertEqual(first_booking.service_duration_min, 60)
        self.service.duration_min = 120
        self.service.save(update_fields=["duration_min"])
        second_booking = create_appointment(self.customer, self.business, self.service, when + timedelta(minutes=30))
        self.assertNotEqual(first_booking.staff_id, second_booking.staff_id)
        with self.assertRaises(ValueError):
            create_appointment(self.customer, self.business, self.service, when + timedelta(minutes=45))

    def test_staff_availability_and_service_assignment_are_enforced(self):
        staff = BusinessStaff.objects.create(business=self.business, name="Available specialist")
        staff.services.add(self.service)
        when = self.future_local_time()
        BusinessStaffAvailability.objects.create(staff=staff, weekday=when.weekday(),
                                                  start_time=time(11), end_time=time(12))
        from .booking_service import create_appointment
        with self.assertRaises(ValueError):
            create_appointment(self.customer, self.business, self.service, when)

    def test_owner_can_close_and_reopen_queue(self):
        session = qs.toggle_queue(self.business, actor=self.owner)
        self.assertFalse(session.is_open)
        with self.assertRaises(ValueError):
            qs.join_queue(self.customer, self.business, self.service)
        session = qs.toggle_queue(self.business, actor=self.owner)
        self.assertTrue(session.is_open)
        self.assertEqual(AuditLog.objects.filter(user=self.owner, action__in=["queue_open", "queue_close"]).count(), 2)

    def test_login_rate_limit_blocks_after_configured_threshold(self):
        from .middleware import PublicWriteRateLimitMiddleware
        cache.clear()
        middleware = PublicWriteRateLimitMiddleware(lambda request: HttpResponse("ok"))
        factory = RequestFactory()
        statuses = []
        for _ in range(11):
            statuses.append(middleware(factory.post("/login/", REMOTE_ADDR="192.0.2.20")).status_code)
        self.assertEqual(statuses[:10], [200] * 10)
        self.assertEqual(statuses[10], 429)
        cache.clear()
