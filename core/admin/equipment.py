from django.contrib import admin, messages
from django.db import transaction

from ..models import Equipment
from .forms import EquipmentAdminForm


@admin.register(Equipment)
class EquipmentAdmin(admin.ModelAdmin):
    form = EquipmentAdminForm
    show_full_result_count = False
    list_display = ('name', 'process_level1', 'functional_type', 'get_bookmark_info', 'is_active')
    list_filter = (
        'is_active',
        'process_level1',
    )
    search_fields = ('name', 'short_description', 'full_description', 'description', 'bookmark_display_name')
    list_editable = ('is_active',)
    list_per_page = 20

    fieldsets = (
        # Основная информация
        ('📋 ОСНОВНАЯ ИНФОРМАЦИЯ', {
            'fields': ('name', 'is_active'),
            'classes': ('wide',)
        }),

        # Описания
        ('📝 ОПИСАНИЯ', {
            'fields': ('short_description', 'full_description', 'description'),
            'description': 'short_description - назначение (справа), full_description - полное описание (внизу)',
            'classes': ('wide',)
        }),

        # Изображения
        ('🖼️ ИЗОБРАЖЕНИЯ', {
            'fields': ('image', 'image_2', 'image_3', 'image_4', 'image_5'),
            'description': 'Главное изображение и дополнительные фото для галереи (до 5 шт)',
            'classes': ('wide',)
        }),

        # 3D модель и ссылки
        ('🎮 3D МОДЕЛЬ И ССЫЛКИ', {
            'fields': ('model_3d_file', 'path_to_3d', 'path_to_vr', 'path_to_trainer'),
            'description': 'Загрузите файл 3D модели или укажите ссылки на внешние ресурсы',
            'classes': ('wide',)
        }),

        # Классификация (одиночный выбор)
        ('📊 КЛАССИФИКАЦИЯ', {
            'fields': ('process_level1', 'process_level2', 'functional_type'),
            'description': 'Выберите классификацию оборудования',
            'classes': ('wide',)
        }),

        # 📚 УЧЕБНИК - ЗАКЛАДКА
        ('📚 ЗАКЛАДКА В УЧЕБНИКЕ', {
            'fields': ('bookmark_display_name', 'bookmark_name', 'bookmark_page'),
            'description': 'Добавьте закладку в PDF учебник (одна закладка на оборудование)',
            'classes': ('wide',)
        }),

        # === НОВЫЕ ПОЛЯ С МНОЖЕСТВЕННЫМ ВЫБОРОМ ===
        ('🏭 ОТРАСЛИ', {
            'fields': ('industries',),
            'classes': ('wide',),
        }),

        ('📋 СТАДИИ ПРОЦЕССА', {
            'fields': ('stages',),
            'classes': ('wide',),
        }),

        ('💧 ФАЗОВОЕ СОСТОЯНИЕ', {
            'fields': ('phases',),
            'classes': ('wide',),
        }),

        ('🧪 ДИСПЕРСНЫЕ СИСТЕМЫ', {
            'fields': ('dispersions',),
            'classes': ('wide',),
        }),

        ('⚙️ РЕЖИМЫ РАБОТЫ', {
            'fields': ('operation_modes',),
            'classes': ('wide',),
        }),

        ('🌡️ УСЛОВИЯ РАБОТЫ', {
            'fields': ('conditions',),
            'classes': ('wide',),
        }),

        ('🧱 МАТЕРИАЛЫ', {
            'fields': ('materials',),
            'classes': ('wide',),
        }),

        ('🧼 САНИТАРНЫЕ КЛАССЫ', {
            'fields': ('sanitary_classes', 'sanitary_classes_description'),
            'classes': ('wide',),
            'description': 'Выберите санитарные классы и добавьте описание'
        }),

        ('💥 КЛАССЫ ВЗРЫВОЗАЩИТЫ', {
            'fields': ('explosion_classes',),
            'classes': ('wide',),
        }),

        ('🔧 ТИПЫ МОНТАЖА', {
            'fields': ('mounting_types',),
            'classes': ('wide',),
        }),

        ('📊 СТАТУСЫ', {
            'fields': ('statuses',),
            'classes': ('wide',),
        }),

        ('⚡ ПРОИЗВОДИТЕЛЬНОСТЬ', {
            'fields': ('capacities',),
            'classes': ('wide',),
        }),

        ('🔋 ЭНЕРГОПОТРЕБЛЕНИЕ', {
            'fields': ('energy_classes',),
            'classes': ('wide',),
        }),

        ('🔩 КОНСТРУКТИВНЫЕ ОСОБЕННОСТИ', {
            'fields': ('construction_features',),
            'classes': ('wide',),
        }),

        # Старые поля (устаревшие) - скрыты, но сохраняются для совместимости
        ('🗑️ УСТАРЕВШИЕ ПОЛЯ', {
            'fields': ('industry', 'stage', 'phase', 'dispersion', 'operation_mode',
                       'material', 'sanitary_class', 'explosion_proof', 'mounting',
                       'status', 'capacity', 'energy_class', 'has_stirrer', 'no_stirrer',
                       'has_jacket', 'has_coil', 'has_internal_he'),
            'classes': ('collapse',),
        }),

        # Служебная информация
        ('📅 СЛУЖЕБНАЯ ИНФОРМАЦИЯ', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',)
        }),
    )

    # Поля только для чтения
    readonly_fields = ('created_at', 'updated_at')

    # Действия над списком объектов
    actions = ['make_active', 'make_inactive', 'add_bookmarks_to_pdf']

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if {'bookmark_name', 'bookmark_page'} & set(form.changed_data):
            def refresh():
                success, message = obj.add_bookmark_to_pdf()
                self.message_user(request, message, level=messages.SUCCESS if success else messages.ERROR)

            transaction.on_commit(refresh)

    def _refresh_bookmarks_after_delete(self, request):
        def refresh():
            success, message = Equipment.rebuild_pdf_bookmarks()
            self.message_user(request, message, level=messages.SUCCESS if success else messages.ERROR)

        transaction.on_commit(refresh)

    def delete_model(self, request, obj):
        has_bookmark = bool(obj.bookmark_name)
        super().delete_model(request, obj)
        if has_bookmark:
            self._refresh_bookmarks_after_delete(request)

    def delete_queryset(self, request, queryset):
        has_bookmarks = queryset.exclude(bookmark_name__isnull=True).exclude(bookmark_name='').exists()
        super().delete_queryset(request, queryset)
        if has_bookmarks:
            self._refresh_bookmarks_after_delete(request)

    def get_bookmark_info(self, obj):
        if obj.bookmark_display_name:
            return f"{obj.bookmark_display_name} (стр.{obj.bookmark_page})"
        return "-"

    get_bookmark_info.short_description = "Закладка"

    def make_active(self, request, queryset):
        count = queryset.count()
        queryset.update(is_active=True)
        self.message_user(request, f"Активировано {count} оборудований")

    make_active.short_description = "Активировать выбранное оборудование"

    def make_inactive(self, request, queryset):
        count = queryset.count()
        queryset.update(is_active=False)
        self.message_user(request, f"Деактивировано {count} оборудований")

    make_inactive.short_description = "Деактивировать выбранное оборудование"

    def add_bookmarks_to_pdf(self, request, queryset):
        selected_with_bookmarks = queryset.exclude(bookmark_name__isnull=True).exclude(
            bookmark_name=''
        ).exclude(bookmark_page__isnull=True).count()
        if not selected_with_bookmarks:
            self.message_user(request, "В выбранных записях нет данных для закладок.", level=messages.ERROR)
            return

        success, message = Equipment.rebuild_pdf_bookmarks()
        self.message_user(request, message, level=messages.SUCCESS if success else messages.ERROR)

    add_bookmarks_to_pdf.short_description = "Добавить именованные ссылки в PDF"
    add_bookmarks_to_pdf.allowed_permissions = ('change',)
