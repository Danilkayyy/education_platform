from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from core.pdf_security import get_textbook_pdf_path
from core.rag_index import read_index_manifest, resolve_index
from core.textbook_embeddings import source_fingerprint


class Command(BaseCommand):
    help = 'Check whether the published RAG index matches the active textbook PDF.'

    def handle(self, *args, **options):
        root = Path(settings.BASE_DIR) / 'core' / 'chroma_db'
        try:
            directory, generation = resolve_index(root)
            manifest = read_index_manifest(directory)
            expected = (manifest.get('provenance') or {}).get('pdf_sha256')
            if not expected:
                raise CommandError('Index has no PDF fingerprint. Rebuild to record provenance.')
            actual = source_fingerprint(Path(get_textbook_pdf_path()))
        except (OSError, ValueError) as exc:
            raise CommandError(f'Cannot verify index: {exc}') from exc
        if actual != expected:
            raise CommandError(f'Index {generation} does not match the active textbook. Rebuild it.')
        self.stdout.write(self.style.SUCCESS(f'Index {generation} matches the active textbook.'))
