from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


def mark_existing_unlimited(apps, schema_editor):
    """Avval taklif kodi bilan kirgan hamma mavjud foydalanuvchilar cheklanmaydi."""
    User = apps.get_model(*settings.AUTH_USER_MODEL.split("."))
    Quota = apps.get_model("brain", "UserQuota")
    for u in User.objects.all():
        q, _ = Quota.objects.get_or_create(user=u)
        q.unlimited = True
        if not q.note:
            q.note = "avvalgi foydalanuvchi"
        q.save()


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("brain", "0007_usage_quota"),
    ]

    operations = [
        migrations.AddField(model_name="userquota", name="unlimited", field=models.BooleanField(default=False)),
        migrations.AddField(model_name="userquota", name="plus_until",
                            field=models.DateTimeField(blank=True, null=True)),
        migrations.CreateModel(
            name="PaymentRequest",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("days", models.PositiveIntegerField(default=30)),
                ("amount", models.PositiveIntegerField(default=0)),
                ("status", models.CharField(db_index=True, default="pending", max_length=10)),
                ("note", models.CharField(blank=True, max_length=200)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("decided_at", models.DateTimeField(blank=True, null=True)),
                ("receipt", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                              related_name="+", to="brain.sharedfile")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                           related_name="payment_requests", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.RunPython(mark_existing_unlimited, migrations.RunPython.noop),
    ]
