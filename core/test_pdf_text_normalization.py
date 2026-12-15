from django.test import SimpleTestCase

from .textbook_embeddings import _clean_text, _normalize_lookalikes


class TextNormalizationTests(SimpleTestCase):
    def test_repairs_mixed_script_russian_words(self):
        self.assertEqual(_normalize_lookalikes('Нacoc'), 'Насос')

    def test_preserves_latin_materials_units_and_formulas(self):
        text = 'AISI 316L, pH, CO2, H2SO4, DN100, ISO 9001'
        self.assertEqual(_clean_text(text), text)

    def test_keeps_mixed_text_readable(self):
        self.assertEqual(_clean_text('Нacoc AISI 316L'), 'Насос AISI 316L')
