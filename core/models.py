from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

# Roles are Django Groups (Roles/UserRoles tables = auth_group / user_groups).
ROLE_CUSTOMER, ROLE_OWNER, ROLE_ADMIN = "Customer", "BusinessOwner", "Admin"

from django.contrib.auth.models import AbstractUser


class User(AbstractUser):
    phone = models.CharField(max_length=20, blank=True)
    is_suspended = models.BooleanField(default=False)

    def has_role(self, role):
        return self.groups.filter(name=role).exists()

    @property
    def primary_role(self):
        if self.is_superuser or self.has_role(ROLE_ADMIN):
            return ROLE_ADMIN
        if self.has_role(ROLE_OWNER):
            return ROLE_OWNER
        return ROLE_CUSTOMER


class Category(models.Model):
    name = models.CharField(max_length=100, unique=True)
    icon = models.CharField(max_length=50, blank=True)
    is_active = models.BooleanField(default=True)
    is_other = models.BooleanField(default=False)

    class Meta:
        verbose_name_plural = "categories"

    def __str__(self):
        return self.display_name

    @property
    def display_name(self):
        return "أخرى" if self.is_other else self.name


class Business(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "قيد المراجعة"
        APPROVED = "APPROVED", "معتمد"
        SUSPENDED = "SUSPENDED", "موقوف"
        REJECTED = "REJECTED", "مرفوض"

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                              related_name="businesses")  # owner may have many businesses
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="businesses")
    custom_category = models.CharField(max_length=100, blank=True, default="")
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    address = models.CharField(max_length=255, blank=True)
    city = models.CharField(max_length=100, blank=True, db_index=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    logo = models.ImageField(upload_to="business_logos/", blank=True)
    opening_time = models.TimeField(null=True, blank=True)
    closing_time = models.TimeField(null=True, blank=True)
    working_days = models.CharField(max_length=20, default="0,1,2,3,4,5,6",
                                    help_text="Comma-separated weekdays, 0=Mon")
    travel_buffer_min = models.PositiveIntegerField(default=10)
    allow_multiple_active_tickets = models.BooleanField(default=False)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def display_category_name(self):
        if self.category.is_other and self.custom_category.strip():
            return self.custom_category.strip()
        return self.category.name

    def clean(self):
        from django.core.exceptions import ValidationError

        super().clean()
        if self.category_id and self.category.is_other:
            if not self.custom_category or not self.custom_category.strip():
                raise ValidationError({"custom_category": "حدد نوع النشاط عند اختيار أخرى."})
            self.custom_category = self.custom_category.strip()
        else:
            self.custom_category = ""

    def __str__(self):
        return self.name


class BusinessStaff(models.Model):
    business = models.ForeignKey(Business, on_delete=models.CASCADE, related_name="staff")
    name = models.CharField(max_length=100)
    job_title = models.CharField(max_length=100, blank=True)
    is_active = models.BooleanField(default=True)
    services = models.ManyToManyField("Service", blank=True, related_name="staff_members")


class BusinessStaffAvailability(models.Model):
    WEEKDAYS = [(0, "الاثنين"), (1, "الثلاثاء"), (2, "الأربعاء"), (3, "الخميس"),
                (4, "الجمعة"), (5, "السبت"), (6, "الأحد")]
    staff = models.ForeignKey(BusinessStaff, on_delete=models.CASCADE, related_name="availability")
    weekday = models.PositiveSmallIntegerField(choices=WEEKDAYS, validators=[MinValueValidator(0), MaxValueValidator(6)])
    start_time = models.TimeField()
    end_time = models.TimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["staff", "weekday"], name="uniq_staff_availability_day"),
            models.CheckConstraint(condition=models.Q(start_time__lt=models.F("end_time")),
                                   name="staff_availability_start_before_end"),
        ]


class Service(models.Model):
    business = models.ForeignKey(Business, on_delete=models.CASCADE, related_name="services")
    name = models.CharField(max_length=120)
    duration_min = models.PositiveIntegerField(default=15, validators=[MinValueValidator(1), MaxValueValidator(600)])
    price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.name} ({self.business})"


class Booking(models.Model):
    class Type(models.TextChoices):
        QUEUE = "QUEUE", "طابور الآن"
        APPOINTMENT = "APPOINTMENT", "موعد"

    class Status(models.TextChoices):
        CONFIRMED = "CONFIRMED", "مؤكد"
        CANCELLED = "CANCELLED", "ملغي"
        COMPLETED = "COMPLETED", "مكتمل"
        NO_SHOW = "NO_SHOW", "لم يحضر"

    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="bookings")
    business = models.ForeignKey(Business, on_delete=models.PROTECT, related_name="bookings")
    service = models.ForeignKey(Service, on_delete=models.PROTECT, related_name="bookings")
    service_duration_min = models.PositiveIntegerField(null=True, blank=True,
                                                      help_text="Duration captured when the booking was created")
    staff = models.ForeignKey(BusinessStaff, null=True, blank=True, on_delete=models.SET_NULL)
    booking_type = models.CharField(max_length=12, choices=Type.choices)
    scheduled_for = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.CONFIRMED, db_index=True)
    is_demo = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["business", "status", "scheduled_for"]),
            models.Index(fields=["business", "-created_at"], name="booking_biz_created_idx"),
            models.Index(fields=["customer", "-created_at"], name="booking_cust_created_idx"),
        ]

    @property
    def effective_service_duration_min(self):
        return self.service_duration_min or self.service.duration_min


class QueueSession(models.Model):
    """One queue per business per day."""
    business = models.ForeignKey(Business, on_delete=models.CASCADE, related_name="queue_sessions")
    date = models.DateField()
    last_number = models.PositiveIntegerField(default=0)
    is_open = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["business", "date"], name="uniq_session_per_day")]


class QueueTicket(models.Model):
    class Status(models.TextChoices):
        WAITING = "WAITING"
        CALLED = "CALLED"
        IN_SERVICE = "IN_SERVICE"
        COMPLETED = "COMPLETED"
        CANCELLED = "CANCELLED"
        NO_SHOW = "NO_SHOW"

    ACTIVE = ("WAITING", "CALLED", "IN_SERVICE")

    session = models.ForeignKey(QueueSession, on_delete=models.CASCADE, related_name="tickets")
    booking = models.OneToOneField(Booking, on_delete=models.CASCADE, related_name="ticket")
    number = models.PositiveIntegerField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.WAITING, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    called_at = models.DateTimeField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["number"]
        constraints = [models.UniqueConstraint(fields=["session", "number"], name="uniq_ticket_number")]
        indexes = [models.Index(fields=["session", "status", "number"])]


class Notification(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    title = models.CharField(max_length=150)
    body = models.CharField(max_length=300, blank=True)
    kind = models.CharField(max_length=20, default="INFO")  # INFO, MOVE_NOW, CALLED
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "is_read", "-created_at"], name="notif_user_read_date_idx")]


class Review(models.Model):
    booking = models.OneToOneField(Booking, on_delete=models.CASCADE, related_name="review")
    business = models.ForeignKey(Business, on_delete=models.CASCADE, related_name="reviews")
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    rating = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    comment = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(rating__gte=1, rating__lte=5),
                                              name="rating_1_to_5")]


class Report(models.Model):
    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    business = models.ForeignKey(Business, null=True, blank=True, on_delete=models.SET_NULL)
    message = models.TextField()
    is_resolved = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["is_resolved", "-created_at"], name="report_state_created_idx")]


class AuditLog(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    action = models.CharField(max_length=100)
    object_type = models.CharField(max_length=50, blank=True)
    object_id = models.CharField(max_length=50, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
