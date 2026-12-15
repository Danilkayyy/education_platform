from django.test import SimpleTestCase
from .rag_summary import extract_summary


class ExtractSummaryTests(SimpleTestCase):
    def summarize(self, question, results):
        return extract_summary(question, results, lambda result: f"стр. {result['page']}" if result.get("page") else "")

    def test_selects_relevant_complete_sentences_not_captions(self):
        results = [
            {"page": 255, "title": "Барабанные мельницы", "text": "Схема процесса измельчения материала в барабанной мельнице показана на рис."},
            {"page": 254, "title": "Барабанные мельницы", "text": "Барабанные мельницы относятся к машинам ударно-истирающего действия и применяются для измельчения материалов."},
        ]
        answer = self.summarize("принцип работы барабанной мельницы", results)
        self.assertIn("применяются для измельчения", answer)
        self.assertIn("стр. 254", answer)
        self.assertNotIn("стр. 255", answer)

    def test_no_evidence_does_not_invent_an_answer(self):
        self.assertEqual(self.summarize("что такое адсорбер", [
            {"page": 1, "text": "Насос предназначен для перемещения рабочей жидкости."}
        ]), "")

    def test_removes_heading_and_limits_summary(self):
        answer = self.summarize("что такое адсорбер", [{
            "page": 657, "title": "Адсорберы",
            "text": "657 Адсорберы Адсорбер представляет собой аппарат для разделения смеси методом адсорбции. Адсорбер содержит слой твёрдого поглотителя. " + "Далее " * 100,
        }])
        self.assertTrue(answer.startswith("Адсорбер представляет"))
        self.assertIn("стр. 657", answer)
        self.assertLess(len(answer), 450)
