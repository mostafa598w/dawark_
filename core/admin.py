from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from . import models

admin.site.register(models.User, UserAdmin)
for m in (models.Category, models.Business, models.BusinessStaff, models.Service, models.Booking,
          models.QueueSession, models.QueueTicket, models.Notification, models.Review,
          models.Report, models.AuditLog):
    admin.site.register(m)
