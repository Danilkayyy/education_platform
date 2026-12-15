import json
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from core.index_build_lock import IndexBuildBusy, index_build_lock
from core.rag_index import generation_path, publish_index, read_index_manifest, resolve_index


class Command(BaseCommand):
    help = "Inspect the textbook RAG index or atomically switch to a validated generation."

    def add_arguments(self, parser):
        parser.add_argument('--root', help='Index root directory.')
        parser.add_argument('--activate', metavar='GENERATION', help='Generation to inspect or activate.')
        parser.add_argument('--apply', action='store_true', help='Publish the selected generation.')

    def handle(self, *args, **options):
        root = Path(options.get('root') or (Path(settings.BASE_DIR) / 'core' / 'chroma_db'))
        target = options.get('activate')
        if options['apply'] and not target:
            raise CommandError('--apply requires --activate')
        try:
            if target:
                directory = generation_path(root, target)
            else:
                directory, target = resolve_index(root)
            manifest = read_index_manifest(directory)
            if options['apply']:
                with index_build_lock():
                    manifest = read_index_manifest(directory)
                    publish_index(root, target)
        except (OSError, ValueError, IndexBuildBusy) as exc:
            raise CommandError(f'Cannot inspect or activate index: {exc}') from exc
        self.stdout.write(json.dumps({
            'generation': target, 'applied': bool(options['apply']), 'manifest': manifest,
        }, ensure_ascii=False, indent=2))
