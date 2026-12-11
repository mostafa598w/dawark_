from django.db import migrations, models


def ensure_other_category(apps, schema_editor):
    Category = apps.get_model("core", "Category")
    db_alias = schema_editor.connection.alias
    other = Category.objects.using(db_alias).filter(is_other=True).first()
    if other:
        return
    Category.objects.using(db_alias).create(
        name="__dawrak_other__", icon="grid", is_active=True, is_other=True
    )


class Migration(migrations.Migration):
    dependencies = [("core", "0004_booking_booking_biz_created_idx_and_more")]

    operations = [
        migrations.AddField(
            model_name="category",
            name="is_other",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="business",
            name="custom_category",
            field=models.CharField(blank=True, default="", max_length=100),
        ),
        migrations.RunPython(ensure_other_category, migrations.RunPython.noop),
    ]
