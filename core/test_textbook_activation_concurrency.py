from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from django.db import close_old_connections, connection
from django.test import TransactionTestCase
from .models import Textbook


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL advisory locks")
class TextbookActivationConcurrencyTests(TransactionTestCase):
    def test_concurrent_activation_keeps_one_active_book(self):
        barrier = Barrier(2)

        def create_book(title):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                Textbook.objects.create(title=title, file="", is_active=True)
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(create_book, title) for title in ("Первый", "Второй")]
            for future in futures:
                future.result(timeout=15)
        self.assertEqual(Textbook.objects.filter(is_active=True).count(), 1)
