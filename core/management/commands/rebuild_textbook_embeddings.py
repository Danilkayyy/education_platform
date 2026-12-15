from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core.index_build_lock import IndexBuildBusy, index_build_lock
from core.textbook_embeddings import build_textbook_embeddings, validate_chunk_settings


class Command(BaseCommand):
    help = "Rebuild Chroma embeddings from the active textbook PDF."

    def add_arguments(self, parser):
        parser.add_argument("--pdf", dest="pdf", help="Path to the source PDF file.")
        parser.add_argument("--chunk-size", dest="chunk_size", type=int, default=1200)
        parser.add_argument("--chunk-overlap", dest="chunk_overlap", type=int, default=200)

    def handle(self, *args, **options):
        try:
            validate_chunk_settings(options["chunk_size"], options["chunk_overlap"])
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        pdf = Path(options["pdf"]).resolve() if options.get("pdf") else None
        if pdf and not pdf.exists():
            raise CommandError(f"PDF file not found: {pdf}")

        try:
            with index_build_lock():
                result = build_textbook_embeddings(
                    pdf_path=pdf,
                    chunk_size=options["chunk_size"],
                    chunk_overlap=options["chunk_overlap"],
                )
        except IndexBuildBusy as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write(self.style.SUCCESS("Embeddings rebuilt successfully."))
        for key, value in result.items():
            self.stdout.write(f"{key}: {value}")
