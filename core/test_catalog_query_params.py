from django.http import QueryDict
from django.test import SimpleTestCase

from .views import _catalog_query_params


class CatalogQueryParamsTests(SimpleTestCase):
    def test_preserves_known_filters_and_drops_unrelated_parameters(self):
        params = QueryDict('q=pump&phase=gas&phase=liquid&page=2&tracking=x')
        result = _catalog_query_params(params)
        self.assertEqual(result.getlist('phase'), ['gas', 'liquid'])
        self.assertEqual(result['q'], 'pump')
        self.assertNotIn('page', result)
        self.assertNotIn('tracking', result)

    def test_limits_repeated_and_long_values(self):
        params = QueryDict(mutable=True)
        params.setlist('q', ['x' * 300] * 30)
        self.assertEqual(_catalog_query_params(params).getlist('q'), ['x' * 200])
