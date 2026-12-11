from django import forms
from django.contrib.auth.forms import UserCreationForm
from .models import User


class RegisterForm(UserCreationForm):
    ACCOUNT = [("customer", "عميل"), ("owner", "صاحب نشاط")]
    account_type = forms.ChoiceField(choices=ACCOUNT, initial="customer", label="نوع الحساب")

    class Meta:
        model = User
        fields = ("username", "first_name", "phone", "email")


from .models import Business, Service, BusinessStaff, BusinessStaffAvailability  # noqa: E402

DAYS = [("5", "السبت"), ("6", "الأحد"), ("0", "الاثنين"), ("1", "الثلاثاء"), ("2", "الأربعاء"),
        ("3", "الخميس"), ("4", "الجمعة")]


class BusinessSettingsForm(forms.ModelForm):
    days = forms.MultipleChoiceField(choices=DAYS, widget=forms.CheckboxSelectMultiple,
                                     label="أيام العمل", required=False)

    class Meta:
        model = Business
        fields = ["category", "custom_category", "name", "description", "logo", "address", "city", "latitude", "longitude", "phone", "opening_time", "closing_time",
                  "travel_buffer_min", "allow_multiple_active_tickets"]
        labels = {"category": "نوع النشاط", "custom_category": "حدد نوع النشاط", "name": "اسم النشاط", "description": "الوصف", "address": "العنوان", "city": "المدينة",
                  "phone": "الهاتف", "opening_time": "وقت الفتح", "closing_time": "وقت الإغلاق",
                  "travel_buffer_min": "وقت الوصول (بالدقائق) لتنبيه «اتحرك الآن»",
                  "allow_multiple_active_tickets": "السماح بأكثر من دور فعّال لنفس العميل"}
        widgets = {"description": forms.Textarea(attrs={"rows": 3}),
                   "opening_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
                   "closing_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
                   "custom_category": forms.TextInput(attrs={"placeholder": "اكتب نوع نشاطك...", "maxlength": "100"})}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        category_field = self.fields["category"]
        categories = list(Category.objects.filter(is_active=True).order_by("pk"))
        if self.instance.pk and self.instance.category_id and all(c.pk != self.instance.category_id for c in categories):
            current = Category.objects.filter(pk=self.instance.category_id).first()
            if current:
                categories.append(current)
        other = next((c for c in categories if c.is_other), None)
        predefined = [c for c in categories if not c.is_other]
        category_field.queryset = Category.objects.filter(pk__in=[c.pk for c in categories]).order_by("pk")
        category_field.empty_label = None if self.instance.pk else "اختار نوع النشاط…"
        category_field.choices = (
            ([] if self.instance.pk else [("", "اختار نوع النشاط…")])
            + [(c.pk, c.name) for c in predefined]
            + ([(other.pk, "أخرى")] if other else [])
        )
        if self.instance.pk:
            self.fields["days"].initial = self.instance.working_days.split(",")

    def clean(self):
        data = super().clean()
        category = data.get("category")
        custom = (data.get("custom_category") or "").strip()
        if category and category.is_other:
            if not custom:
                self.add_error("custom_category", "اكتب نوع النشاط عند اختيار أخرى.")
            else:
                data["custom_category"] = custom
        elif category:
            data["custom_category"] = ""
        opening, closing = data.get("opening_time"), data.get("closing_time")
        if bool(opening) != bool(closing):
            raise forms.ValidationError("أدخل وقت الفتح والإغلاق معاً")
        if opening and closing and opening >= closing:
            raise forms.ValidationError("وقت الإغلاق يجب أن يكون بعد وقت الفتح في اليوم نفسه")
        return data

    def save(self, commit=True):
        obj = super().save(commit=False)
        obj.working_days = ",".join(sorted(self.cleaned_data["days"])) or obj.working_days
        if commit:
            obj.save()
        return obj

    def clean_logo(self):
        logo = self.cleaned_data.get("logo")
        if logo and logo.size > 5 * 1024 * 1024:
            raise forms.ValidationError("حجم الشعار يجب ألا يتجاوز 5 ميجابايت")
        return logo


class ServiceForm(forms.ModelForm):
    class Meta:
        model = Service
        fields = ["name", "duration_min", "price"]
        labels = {"name": "اسم الخدمة", "duration_min": "المدة (دقيقة)", "price": "السعر (اختياري)"}


class StaffForm(forms.ModelForm):
    def __init__(self, *args, business=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["services"].queryset = Service.objects.filter(business=business) if business else Service.objects.none()

    class Meta:
        model = BusinessStaff
        fields = ["name", "job_title", "services"]
        labels = {"name": "الاسم", "job_title": "الوظيفة", "services": "الخدمات التي يقدمها"}


class StaffAvailabilityForm(forms.ModelForm):
    weekday = forms.TypedChoiceField(choices=DAYS, coerce=int, label="اليوم")

    class Meta:
        model = BusinessStaffAvailability
        fields = ["weekday", "start_time", "end_time"]
        labels = {"weekday": "اليوم", "start_time": "من", "end_time": "إلى"}
        widgets = {"start_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
                   "end_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M")}


class BusinessCreateForm(BusinessSettingsForm):
    """Owner onboarding: pick the business type and fill in its details."""
    first_service_name = forms.CharField(max_length=120, required=False, label="أول خدمة (اختياري)")
    first_service_duration = forms.IntegerField(min_value=1, max_value=600, required=False, initial=15,
                                                label="مدة الخدمة بالدقائق")

    class Meta(BusinessSettingsForm.Meta):
        fields = ["category", "custom_category", "name", "description", "address", "city", "phone",
                  "opening_time", "closing_time", "travel_buffer_min"]
        labels = {**BusinessSettingsForm.Meta.labels, "category": "نوع النشاط"}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["category"].queryset = Category.objects.filter(is_active=True).order_by("pk")
        self.fields["days"].initial = [d for d, _ in DAYS]
        self.fields["opening_time"].initial = "09:00"
        self.fields["closing_time"].initial = "17:00"
        self.fields["travel_buffer_min"].initial = 15


from .models import Category  # noqa: E402
