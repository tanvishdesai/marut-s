from django.core.management.base import BaseCommand

from orders.services import release_expired_orders


class Command(BaseCommand):
    help = "Cancel unpaid orders past the hold time and put their stock back. Run every few minutes."

    def handle(self, *args, **options):
        self.stdout.write(f"Released {release_expired_orders()} order(s).")
