from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("bookings", "0002_booking_booking_duration_at_least_one_hour_and_more"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="booking",
            name="booking_duration_at_least_one_hour",
        ),
        migrations.AlterField(
            model_name="booking",
            name="duration_hours",
            field=models.DecimalField(decimal_places=1, default=1, max_digits=4),
        ),
        migrations.AddConstraint(
            model_name="booking",
            constraint=models.CheckConstraint(condition=models.Q(("duration_hours__gte", 0.5)), name="booking_duration_at_least_half_hour"),
        ),
    ]
