"""Remove obsolete private PDF page caches and enforce a disk quota."""

import re
import shutil
import time
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from core.pdf_security import get_textbook_pdf_path, pdf_cache_version


VERSION_RE = re.compile(r"^[0-9a-f]{20}$")
PAGE_RE = re.compile(r"^page-\d{5}\.pdf$")
DEFAULT_MAX_BYTES = 5 * 1024**3


class Command(BaseCommand):
    help = "Remove old versioned PDF page caches and cap the active cache size."

    def add_arguments(self, parser):
        parser.add_argument("--max-bytes", type=int)
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        max_bytes = options["max_bytes"]
        if max_bytes is None:
            max_bytes = DEFAULT_MAX_BYTES
        if max_bytes <= 0:
            raise CommandError("--max-bytes must be positive")

        pdf_path = Path(get_textbook_pdf_path())
        if not pdf_path.is_file():
            raise CommandError("Active textbook PDF is missing; cache cleanup was skipped")

        cache_root = Path(settings.PRIVATE_CACHE_ROOT) / "textbook-pages"
        if cache_root.is_symlink():
            raise CommandError("Refusing to clean a symlinked textbook cache directory")
        if not cache_root.exists():
            self.stdout.write("Textbook page cache does not exist; nothing to clean.")
            return
        if not cache_root.is_dir():
            raise CommandError("Textbook page cache path is not a directory")

        active_version = pdf_cache_version(pdf_path)
        removed_dirs = 0
        removed_bytes = 0

        for version_dir in cache_root.iterdir():
            if version_dir.is_symlink() or not version_dir.is_dir():
                continue
            if not VERSION_RE.fullmatch(version_dir.name):
                continue
            if version_dir.name == active_version:
                continue
            # Do not remove a cache that became active while cleanup was running.
            try:
                if pdf_cache_version(pdf_path) != active_version:
                    raise CommandError('Active PDF changed during cleanup; retry later')
            except FileNotFoundError as exc:
                raise CommandError('Active PDF disappeared during cleanup') from exc

            size = self._directory_size(version_dir)
            if not options["dry_run"]:
                shutil.rmtree(version_dir)
            removed_dirs += 1
            removed_bytes += size

        active_dir = cache_root / active_version
        if active_dir.is_symlink():
            raise CommandError("Refusing to clean a symlinked active cache directory")
        if not options["dry_run"]:
            active_dir.mkdir(parents=True, exist_ok=True, mode=0o750)
        pages = []
        total_bytes = 0
        for page_file in active_dir.iterdir() if active_dir.exists() else ():
            if page_file.is_symlink() or not page_file.is_file() or not PAGE_RE.fullmatch(page_file.name):
                continue
            try:
                stat = page_file.stat(follow_symlinks=False)
            except FileNotFoundError:
                continue
            total_bytes += stat.st_size
            pages.append((stat.st_mtime, page_file, stat.st_size))

        pruned_pages = 0
        # Keep recently generated pages intact in case Nginx is still serving one.
        eligible = sorted((item for item in pages if item[0] < time.time() - 3600))
        for _, page_file, size in eligible:
            if total_bytes <= max_bytes:
                break
            if not options["dry_run"]:
                try:
                    page_file.unlink()
                except FileNotFoundError:
                    pass
            total_bytes -= size
            removed_bytes += size
            pruned_pages += 1

        mode = "Would remove" if options["dry_run"] else "Removed"
        self.stdout.write(
            f"{mode} {removed_dirs} obsolete cache directories and "
            f"{pruned_pages} active pages; reclaimed {removed_bytes} bytes. "
            f"Active cache: {total_bytes} / {max_bytes} bytes."
        )
        if total_bytes > max_bytes:
            self.stdout.write(self.style.WARNING(
                "The active cache still exceeds its limit because remaining pages "
                "were created within the last hour."
            ))

    @staticmethod
    def _directory_size(directory: Path) -> int:
        total = 0
        for item in directory.iterdir():
            if item.is_symlink() or not item.is_file():
                continue
            try:
                total += item.stat(follow_symlinks=False).st_size
            except FileNotFoundError:
                continue
        return total
