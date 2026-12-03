from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("brain", "0003_conversation_message"),
    ]

    operations = [
        migrations.AddField(
            model_name="reminder",
            name="repeat",
            field=models.CharField(blank=True, default="", max_length=10, verbose_name="Takrorlanishi"),
        ),
    ]
