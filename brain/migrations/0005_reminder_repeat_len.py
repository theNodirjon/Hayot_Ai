from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("brain", "0004_reminder_repeat"),
    ]

    operations = [
        migrations.AlterField(
            model_name="reminder",
            name="repeat",
            field=models.CharField(blank=True, default="", max_length=60, verbose_name="Takrorlanishi"),
        ),
    ]
