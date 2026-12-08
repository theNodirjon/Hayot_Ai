from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("brain", "0006_sharedfile"),
    ]

    operations = [
        migrations.CreateModel(
            name="UsageDay",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("day", models.DateField(db_index=True)),
                ("count", models.PositiveIntegerField(default=0)),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                           related_name="usage_days", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["-day"], "unique_together": {("user", "day")}},
        ),
        migrations.CreateModel(
            name="UserQuota",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("daily_limit", models.PositiveIntegerField(blank=True, null=True, verbose_name="Kunlik limit",
                                                            help_text="Bo'sh = umumiy limit. 0 = cheklanmagan emas, so'rov mumkin emas.")),
                ("blocked", models.BooleanField(default=False, verbose_name="Bloklangan")),
                ("note", models.CharField(blank=True, max_length=200, verbose_name="Izoh")),
                ("user", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE,
                                              related_name="quota", to=settings.AUTH_USER_MODEL)),
            ],
        ),
    ]
