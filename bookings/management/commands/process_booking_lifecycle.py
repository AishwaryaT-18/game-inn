from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from bookings.models import Booking


class Command(BaseCommand):
    help = "Expire unpaid bookings and advance eligible session statuses."

    def handle(self, *args, **options):
        now = timezone.now()
        changed = {"expired": 0, "in_progress": 0, "completed": 0}
        candidates = Booking.objects.filter(
            status__in=(
                "pending_payment",
                "pending",
                "confirmed",
                "in_progress",
                "checked_in",
            )
        ).select_related("game")

        for candidate in candidates.iterator():
            with transaction.atomic():
                booking = (
                    Booking.objects.select_for_update()
                    .select_related("game")
                    .get(pk=candidate.pk)
                )
                if booking.status in {"pending_payment", "pending"}:
                    if booking.payment_status in Booking.CAPACITY_PAYMENT_STATUSES:
                        continue
                    elif booking.start_datetime <= now:
                        booking.transition_to("expired")
                        changed["expired"] += 1
                        continue
                    else:
                        continue
                if booking.end_datetime <= now:
                    if booking.status != "completed":
                        booking.transition_to("completed")
                        changed["completed"] += 1
                elif (
                    booking.start_datetime <= now
                    and booking.status == "confirmed"
                ):
                    booking.transition_to("in_progress")
                    changed["in_progress"] += 1

        self.stdout.write(
            self.style.SUCCESS(
                "Lifecycle updates: "
                f"{changed['expired']} expired, "
                f"{changed['in_progress']} started, "
                f"{changed['completed']} completed."
            )
        )
