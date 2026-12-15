from django.test import TestCase
from django.urls import reverse
from django.core.files.uploadedfile import SimpleUploadedFile

from .admin.forms import EquipmentAdminForm
from .models import Equipment


class CatalogModelTests(TestCase):
    def test_feature_filter_includes_supported_3d_formats(self):
        obj = Equipment.objects.create(name='OBJ', model_3d_file='models/a.obj')
        fbx = Equipment.objects.create(name='FBX', model_3d_file='models/b.fbx')
        linked = Equipment.objects.create(name='GLB', path_to_3d='https://example.org/a.glb?v=1')
        Equipment.objects.create(name='Other', model_3d_file='models/a.txt')
        response = self.client.get(reverse('catalog'), {'feature': '3d'})
        self.assertSetEqual(set(response.context['page_obj'].object_list), {obj, fbx, linked})

    def test_admin_rejects_unsupported_model_upload(self):
        file = SimpleUploadedFile('model.exe', b'not a model')
        form = EquipmentAdminForm(data={'name': 'Аппарат'}, files={'model_3d_file': file})
        self.assertFalse(form.is_valid())
        self.assertIn('model_3d_file', form.errors)
