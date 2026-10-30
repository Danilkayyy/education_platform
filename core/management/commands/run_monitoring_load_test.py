from uuid import UUID

from django.core.management.base import BaseCommand, CommandError

from core.monitoring_load_runner import run_monitoring_load_test


class Command(BaseCommand):
    help = 'Run the bounded superuser monitoring load test.'

    def add_arguments(self, parser):
        parser.add_argument('--run-id', required=True)

    def handle(self, *args, **options):
        try:
            run_id = str(UUID(options['run_id']))
        except (TypeError, ValueError, AttributeError) as exc:
            raise CommandError('Invalid monitoring load test identifier.') from exc
        run_monitoring_load_test(run_id)
