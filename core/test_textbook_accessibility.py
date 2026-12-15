from django.template.loader import render_to_string
from django.test import SimpleTestCase
from html.parser import HTMLParser


class Elements(HTMLParser):
    def __init__(self):
        super().__init__()
        self.by_id = {}

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if 'id' in attributes:
            self.by_id[attributes['id']] = (tag, attributes)


class TextbookAccessibilityTests(SimpleTestCase):
    def test_viewer_controls_have_accessible_names(self):
        elements = Elements()
        elements.feed(render_to_string('core/partials/digital_textbook/viewer.html'))
        self.assertIn('aria-label', elements.by_id['pageInput'][1])
        self.assertEqual(elements.by_id['pdfErrorBanner'][1]['role'], 'alert')
        self.assertIn('aria-label', elements.by_id['pdf-canvas'][1])
