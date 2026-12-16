"""Compare two fixed-query textbook retrieval reports with paired intervals."""

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from core.rag_report_comparison import compare_rag_reports
from core.rag_reports import write_report


class Command(BaseCommand):
    help = "Compare compatible uncached RAG reports using paired bootstrap intervals."

    def add_arguments(self, parser):
        parser.add_argument("reference")
        parser.add_argument("candidate")
        parser.add_argument("--samples", type=int, default=20_000)
        parser.add_argument("--confidence", type=float, default=0.95)
        parser.add_argument("--seed", type=int, default=0)
        parser.add_argument("--output", help="Optional path for a JSON result.")

    def handle(self, *args, **options):
        try:
            reference = json.loads(Path(options["reference"]).read_text(encoding="utf-8"))
            candidate = json.loads(Path(options["candidate"]).read_text(encoding="utf-8"))
            result = compare_rag_reports(
                reference,
                candidate,
                samples=options["samples"],
                confidence=options["confidence"],
                seed=options["seed"],
            )
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
            raise CommandError(str(exc)) from exc

        rendered = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
        if options["output"]:
            write_report(options["output"], rendered)
        self.stdout.write(rendered, ending="")
