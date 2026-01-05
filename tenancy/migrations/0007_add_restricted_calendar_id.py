from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('tenancy', '0006_add_timezone_to_tenant'),
    ]

    operations = [
        # Use SeparateDatabaseAndState to conditionally add column in DB but always update state
        migrations.SeparateDatabaseAndState(
            database_operations=[
                # Conditionally add column in database (idempotent)
                migrations.RunSQL(
                    sql="""
                        DO $$
                        BEGIN
                            IF NOT EXISTS (
                                SELECT 1 FROM information_schema.columns 
                                WHERE table_name='service_connections' 
                                AND column_name='restricted_calendar_id'
                            ) THEN
                                ALTER TABLE service_connections 
                                ADD COLUMN restricted_calendar_id VARCHAR(255);
                            END IF;
                        END $$;
                    """,
                    reverse_sql="""
                        ALTER TABLE service_connections 
                        DROP COLUMN IF EXISTS restricted_calendar_id;
                    """,
                ),
            ],
            state_operations=[
                # Always update Django's state
                migrations.AddField(
                    model_name='serviceconnection',
                    name='restricted_calendar_id',
                    field=models.CharField(blank=True, help_text='Calendar ID used for public bookings (if different from primary).', max_length=255),
                ),
            ],
        ),
    ]

