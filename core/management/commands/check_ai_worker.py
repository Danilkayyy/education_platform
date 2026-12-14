from time import monotonic, sleep

from django.core.cache import cache
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Wait for the textbook AI worker and its search index to be ready."

    def add_arguments(self, parser):
        parser.add_argument("--timeout", type=int, default=45, help="Seconds to wait. Use 0 for a single check.")

    def handle(self, *args, **options):
        timeout = options["timeout"]
        if timeout < 0:
            raise CommandError("--timeout must be zero or a positive number")

        deadline = monotonic() + timeout
        while True:
            status = cache.get("ai_worker_model_status_v1") or {}
            vectors = status.get("vectors", 0)
            if (
                status.get("ready")
                and status.get("provider_configured")
                and vectors > 0
                and cache.get("ai_worker_heartbeat_v1")
            ):
                self.stdout.write(self.style.SUCCESS(f"AI worker ready, {vectors} indexed fragments."))
                return

            remaining = deadline - monotonic()
            if remaining <= 0:
                raise CommandError("The AI worker, Qwen API key, or textbook index is unavailable.")
            sleep(min(1, remaining))
