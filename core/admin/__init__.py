from django.contrib import admin

admin.site.index_template = 'admin/monitoring_index.html'

from .equipment import EquipmentAdmin
from .forms import EquipmentAdminForm, NewsAdminForm, TextbookAdminForm
from .news import NewsAdmin
from .textbook import TextbookAdmin

__all__ = ["EquipmentAdmin", "EquipmentAdminForm", "NewsAdmin", "NewsAdminForm", "TextbookAdmin", "TextbookAdminForm"]
