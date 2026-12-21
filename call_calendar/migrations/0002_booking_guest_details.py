from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("call_calendar", "0001_initial")]

    operations = [
        migrations.AddField(
            model_name="booking",
            name="guest_name",
            field=models.CharField(default="", max_length=150),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name="booking",
            name="guest_email",
            field=models.EmailField(default="", max_length=254),
            preserve_default=False,
        ),
    ]
