import importlib.util
from pathlib import Path

from django.test import SimpleTestCase


class NewsNginxRestrictionTests(SimpleTestCase):
    def test_only_attachment_location_is_replaced(self):
        path = Path(__file__).resolve().parents[1] / 'ops/nginx/restrict_news_attachments.py'
        spec = importlib.util.spec_from_file_location('restrict_news_attachments', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        source = '    location ^~ /media/news/files/ {\n        root /srv;\n    }\n    location /media/ {\n    }\n'
        result = module.restrict_attachment_location(source)
        self.assertIn('return 404;', result)
        self.assertIn('location /media/', result)
        self.assertEqual(module.restrict_attachment_location(result), result)
        with self.assertRaises(ValueError):
            module.restrict_attachment_location('unexpected config')
