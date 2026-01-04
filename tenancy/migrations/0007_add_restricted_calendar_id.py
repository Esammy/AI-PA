from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('tenancy', '0006_add_timezone_to_tenant'),
    ]

    operations = [
        migrations.AddField(
            model_name='serviceconnection',
            name='restricted_calendar_id',
            field=models.CharField(blank=True, help_text='Calendar ID used for public bookings (if different from primary).', max_length=255),
        ),
    ]

