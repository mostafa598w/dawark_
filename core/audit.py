from .models import AuditLog

def audit(user, action, obj=None):
    AuditLog.objects.create(user=user, action=action, object_type=type(obj).__name__ if obj else "",
                            object_id=str(obj.pk) if obj is not None else "")
