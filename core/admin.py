from django.contrib import admin
from django import forms
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.utils.html import format_html
from django.views.decorators.http import require_http_methods

from .models import News, Equipment, Textbook
import os
from django.conf import settings
from django.urls import path, reverse

admin.site.index_template = 'admin/monitoring_index.html'


class TextbookAdminForm(forms.ModelForm):
    class Meta:
        model = Textbook
        fields = '__all__'

    def clean_file(self):
        uploaded_file = self.cleaned_data.get('file')
        if not uploaded_file or 'file' not in self.changed_data:
            return uploaded_file

        if uploaded_file.size > 500 * 1024 * 1024:
            raise ValidationError('Размер PDF не должен превышать 500 МБ.')
        if not uploaded_file.name.lower().endswith('.pdf'):
            raise ValidationError('Загрузите файл с расширением .pdf.')

        file_obj = uploaded_file.file
        current_position = file_obj.tell()
        try:
            file_obj.seek(0)
            header = file_obj.read(1024)
        finally:
            file_obj.seek(current_position)
        if b'%PDF-' not in header:
            raise ValidationError('Файл не похож на PDF-документ.')
        return uploaded_file

class NewsAdminForm(forms.ModelForm):
    ALLOWED_ATTACHMENT_EXTENSIONS = {
        '.csv', '.doc', '.docx', '.odt', '.odp', '.ods', '.pdf', '.ppt', '.pptx',
        '.rtf', '.txt', '.xls', '.xlsx', '.zip', '.7z',
    }

    class Meta:
        model = News
        fields = '__all__'

    def clean_attachment(self):
        uploaded_file = self.cleaned_data.get('attachment')
        if not uploaded_file or 'attachment' not in self.changed_data:
            return uploaded_file
        if uploaded_file.size > 25 * 1024 * 1024:
            raise ValidationError('Размер прикреплённого файла не должен превышать 25 МБ.')
        extension = os.path.splitext(uploaded_file.name)[1].lower()
        if extension not in self.ALLOWED_ATTACHMENT_EXTENSIONS:
            raise ValidationError('Этот тип файла нельзя прикрепить к новости.')
        return uploaded_file


# ========== НОВОСТИ ==========
@admin.register(News)
class NewsAdmin(admin.ModelAdmin):
    form = NewsAdminForm
    list_display = ('title', 'created_at', 'is_published', 'author')
    list_filter = ('is_published', 'created_at')
    search_fields = ('title', 'content')
    list_editable = ('is_published',)

    def save_model(self, request, obj, form, change):
        if not obj.author:
            obj.author = request.user
        super().save_model(request, obj, form, change)


# ========== ОБОРУДОВАНИЕ ==========
class EquipmentAdminForm(forms.ModelForm):
    MULTIPLE_FIELDS = (
        'industries', 'stages', 'phases', 'dispersions', 'operation_modes',
        'conditions', 'materials', 'sanitary_classes', 'explosion_classes',
        'mounting_types', 'statuses', 'capacities', 'energy_classes',
        'construction_features',
    )

    # Поля для множественного выбора (новые)
    industries = forms.MultipleChoiceField(
        choices=Equipment.INDUSTRY_CHOICES,
        widget=forms.CheckboxSelectMultiple,
        required=False,
        label="Отрасли"
    )
    stages = forms.MultipleChoiceField(
        choices=Equipment.STAGE_CHOICES,
        widget=forms.CheckboxSelectMultiple,
        required=False,
        label="Стадии процесса"
    )
    phases = forms.MultipleChoiceField(
        choices=Equipment.PHASE_CHOICES,
        widget=forms.CheckboxSelectMultiple,
        required=False,
        label="Фазовое состояние"
    )
    dispersions = forms.MultipleChoiceField(
        choices=Equipment.DISPERSION_CHOICES,
        widget=forms.CheckboxSelectMultiple,
        required=False,
        label="Дисперсные системы"
    )
    operation_modes = forms.MultipleChoiceField(
        choices=Equipment.OPERATION_MODE_CHOICES,
        widget=forms.CheckboxSelectMultiple,
        required=False,
        label="Режимы работы"
    )
    conditions = forms.MultipleChoiceField(
        choices=Equipment.CONDITION_CHOICES,
        widget=forms.CheckboxSelectMultiple,
        required=False,
        label="Условия работы"
    )
    materials = forms.MultipleChoiceField(
        choices=Equipment.MATERIAL_CHOICES,
        widget=forms.CheckboxSelectMultiple,
        required=False,
        label="Материалы"
    )
    sanitary_classes = forms.MultipleChoiceField(
        choices=Equipment.SANITARY_CHOICES,
        widget=forms.CheckboxSelectMultiple,
        required=False,
        label="Санитарные классы"
    )
    explosion_classes = forms.MultipleChoiceField(
        choices=Equipment.EXPLOSION_CHOICES,
        widget=forms.CheckboxSelectMultiple,
        required=False,
        label="Классы взрывозащиты"
    )
    mounting_types = forms.MultipleChoiceField(
        choices=Equipment.MOUNTING_CHOICES,
        widget=forms.CheckboxSelectMultiple,
        required=False,
        label="Типы монтажа"
    )
    statuses = forms.MultipleChoiceField(
        choices=Equipment.STATUS_CHOICES,
        widget=forms.CheckboxSelectMultiple,
        required=False,
        label="Статусы"
    )
    capacities = forms.MultipleChoiceField(
        choices=Equipment.CAPACITY_CHOICES,
        widget=forms.CheckboxSelectMultiple,
        required=False,
        label="Производительность"
    )
    energy_classes = forms.MultipleChoiceField(
        choices=Equipment.ENERGY_CLASS_CHOICES,
        widget=forms.CheckboxSelectMultiple,
        required=False,
        label="Классы энергопотребления"
    )
    construction_features = forms.MultipleChoiceField(
        choices=Equipment.CONSTRUCTION_CHOICES,
        widget=forms.CheckboxSelectMultiple,
        required=False,
        label="Конструктивные особенности"
    )

    def clean_model_3d_file(self):
        uploaded_file = self.cleaned_data.get('model_3d_file')
        if not uploaded_file or 'model_3d_file' not in self.changed_data:
            return uploaded_file
        if uploaded_file.size > 500 * 1024 * 1024:
            raise ValidationError('Размер 3D-модели не должен превышать 500 МБ.')
        extension = os.path.splitext(uploaded_file.name)[1].lower()
        if extension not in {'.easm', '.fbx', '.glb', '.gltf', '.obj'}:
            raise ValidationError('Поддерживаются файлы GLB, GLTF, OBJ, FBX и EASM.')
        return uploaded_file

    class Meta:
        model = Equipment
        fields = '__all__'
        widgets = {
            # Текстовые поля с большим размером
            'short_description': forms.Textarea(attrs={'rows': 3, 'cols': 80}),
            'full_description': forms.Textarea(attrs={'rows': 5, 'cols': 80}),
            'description': forms.Textarea(attrs={'rows': 3, 'cols': 80}),

            # 2-й уровень - все варианты сразу
            'process_level2': forms.Select(choices=[
                ('', '---------'),
                ('grinding', 'машины для измельчения твердых материалов'),
                ('mixing_dosing', 'машины для смешения и дозирования сыпучих и пастообразных материалов'),
                ('forming_pressing', 'машины для формообразования и прессования материалов'),
                ('classification', 'машины для классификации сыпучих материалов'),
                ('liquid_separation', 'оборудование для разделения жидких неоднородных систем'),
                ('gas_separation', 'оборудование для разделения газовых неоднородных систем'),
                ('recuperative_he', 'рекуперативные теплообменники'),
                ('evaporation_crystallization', 'выпарные и кристаллизационные аппараты'),
                ('column', 'колонные аппараты для массообменных процессов в системах «газ (пар)-жидкость»'),
                ('extraction', 'экстракционные аппараты'),
                ('adsorption_ion', 'аппараты для процессов адсорбции и ионного обмена'),
                ('membrane_diffusion', 'оборудование для мембранных и диффузионных процессов'),
                ('drying', 'сушильное оборудование'),
                ('liquid_reaction', 'реакторы для химических реакций в жидкой среде'),
                ('gas_liquid_reaction', 'реакторы для химических реакций в системах «газ — жидкость»'),
                ('gas_phase_reaction', 'химические реакторы и печи для гомогенных реакций в газовой фазе'),
                ('gas_solid_noncat',
                 'реакторы и печи для проведения некаталитических реакций в системе «газ — твердое тело»'),
                ('gas_solid_cat', 'реакторы для проведения каталитических реакций в системе «газ — твердое тело»'),
                ('preparatory', 'оборудование подготовительного производства'),
                ('press', 'прессовое оборудование для производства изделий из термореактивных полимерных материалов'),
                ('extrusion', 'экструзионное оборудование'),
                ('injection', 'оборудование для литья под давлением'),
                ('blow', 'оборудование для раздувного формования'),
                ('rubber', 'оборудование для производства резинотехнических изделий'),
                ('tire', 'оборудование для производства шин'),
                ('auxiliary', 'вспомогательное оборудование'),
                ('pipelines', 'технологические трубопроводы'),
                ('fittings', 'трубопроводная арматура'),
                ('frames', 'станины, корпуса и рамы'),
                ('shells', 'обечайки'),
                ('bottoms', 'днища и крышки'),
                ('nozzles', 'штуцера, люки и крышки'),
                ('flanges', 'фланцевые соединения'),
                ('supports', 'опоры и устройства для строповки'),
                ('thick_wall', 'толстостенные сосуды и аппараты'),
            ]),

            # 3-й уровень - все варианты сразу
            'functional_type': forms.Select(choices=[
                ('', '---------'),
                ('grizzly', 'грохоты'),
                ('classifier', 'классификаторы'),
                ('crusher', 'дробилки'),
                ('mill', 'мельницы'),
                ('mixer', 'смесители'),
                ('feeder', 'питатели'),
                ('dosator', 'дозаторы'),
                ('settler', 'отстойники'),
                ('centrifuge', 'центрифуги'),
                ('separator', 'сепараторы'),
                ('hydrocyclone', 'гидроциклоны'),
                ('cyclone', 'циклоны'),
                ('scrubber', 'скрубберы'),
                ('filter', 'фильтры'),
                ('electrofilter', 'электрофильтры'),
                ('stirrer', 'аппараты для механического и циркуляционного перемешивания жидких сред'),
                ('recuperative', 'рекуперативные теплообменники'),
                ('regenerative', 'регенеративные теплообменники'),
                ('contact', 'контактные теплообменники'),
                ('heat_pipe', 'тепловые трубы'),
                ('furnace', 'тепловые печи'),
                ('plasma', 'плазматроны'),
                ('evaporator', 'выпарные аппараты'),
                ('crystallizer', 'кристаллизационные аппараты'),
                ('absorption', 'абсорбционные колонны'),
                ('rectification', 'ректификационные колонны'),
                ('extraction', 'экстракционные аппараты'),
                ('adsorber', 'адсорберы'),
                ('ion_exchange', 'ионообменные аппараты'),
                ('baromembrane', 'аппараты для баромембранных процессов'),
                ('diffusion', 'аппараты для диффузионных процессов'),
                ('dryer', 'сушилки'),
                ('leaching', 'аппараты для растворения и выщелачивания'),
            ]),

            # Поля для закладок
            'bookmark_name': forms.TextInput(attrs={
                'placeholder': 'например: heat_exchanger_3',
                'style': 'width: 300px;'
            }),
            'bookmark_display_name': forms.TextInput(attrs={
                'placeholder': 'например: Теплообменник с мешалкой',
                'style': 'width: 300px;'
            }),
            'bookmark_page': forms.NumberInput(attrs={
                'placeholder': '123',
                'style': 'width: 100px;'
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        if self.instance and self.instance.pk:
            for field_name in self.MULTIPLE_FIELDS:
                value = getattr(self.instance, field_name)
                if value:
                    selected = [v.strip() for v in value.split(',') if v.strip()]
                else:
                    selected = []

                available_values = {choice for choice, _label in self.fields[field_name].choices}
                legacy_values = [value for value in selected if value not in available_values]
                if legacy_values:
                    self.fields[field_name].choices = list(self.fields[field_name].choices) + [
                        (value, f'{value} (сохранено ранее)') for value in legacy_values
                    ]

                # ModelForm puts the stored comma-separated string into
                # ``self.initial``. It takes precedence over field.initial,
                # so replace it with the values expected by CheckboxSelectMultiple.
                self.initial[field_name] = selected

    def save(self, commit=True):
        instance = super().save(commit=False)
        for field in self.MULTIPLE_FIELDS:
            value = self.cleaned_data.get(field, [])
            setattr(instance, field, ','.join(value) if value else '')

        if commit:
            instance.save()
            self.save_m2m()

        return instance


@admin.register(Textbook)
class TextbookAdmin(admin.ModelAdmin):
    form = TextbookAdminForm
    list_display = (
    'title', 'uploaded_at', 'is_active', 'page_count', 'file_size', 'download_button', 'activate_button')
    list_filter = ('is_active', 'uploaded_at')
    search_fields = ('title', 'description')
    readonly_fields = ('uploaded_at', 'page_count', 'file_size', 'file_preview')

    fieldsets = (
        ('📚 Информация об учебнике', {
            'fields': ('title', 'description', 'file')
        }),
        ('📊 Характеристики', {
            'fields': ('page_count', 'file_size', 'uploaded_at'),
            'classes': ('wide',)
        }),
        ('⚙️ Статус', {
            'fields': ('is_active',),
            'description': 'При активации этого учебника, он будет скопирован как base.pdf и станет основным'
        }),
        ('👁️ Предпросмотр', {
            'fields': ('file_preview',),
            'classes': ('wide',)
        }),
    )

    def download_button(self, obj):
        if obj.file:
            return format_html(
                '<a class="button" href="{}" download style="background: #27ae60; color: white;">📥 Скачать</a>',
                reverse('admin:textbook-download', args=(obj.pk,))
            )
        return "-"

    download_button.short_description = "Скачать"
    download_button.allow_tags = True

    def activate_button(self, obj):
        if not obj.is_active:
            return format_html(
                '<a class="button" href="{}" style="background: #f39c12; color: white;">🔵 Активировать</a>',
                reverse('admin:textbook-activate', args=(obj.pk,))
            )
        return format_html('<span style="color: #27ae60;">✅ Активен</span>')

    activate_button.short_description = "Статус"
    activate_button.allow_tags = True

    def file_preview(self, obj):
        if obj.file:
            return format_html(
                '<iframe src="{}" width="100%" height="600px" style="border: 1px solid #ddd;"></iframe>',
                reverse('admin:textbook-preview', args=(obj.pk,))
            )
        return "Нет файла"

    file_preview.short_description = "Предпросмотр"

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path('<int:pk>/activate/', self.admin_site.admin_view(self.activate_textbook), name='textbook-activate'),
            path('<int:pk>/preview/', self.admin_site.admin_view(self.preview_textbook), name='textbook-preview'),
            path('<int:pk>/download/', self.admin_site.admin_view(self.download_textbook), name='textbook-download'),
        ]
        return custom_urls + urls

    def _get_authorized_textbook(self, request, pk):
        textbook = get_object_or_404(Textbook, pk=pk)
        if not (self.has_view_permission(request, textbook) or self.has_change_permission(request, textbook)):
            raise PermissionDenied
        return textbook

    def preview_textbook(self, request, pk):
        textbook = self._get_authorized_textbook(request, pk)
        if not textbook.file:
            raise Http404
        response = FileResponse(textbook.file.open('rb'), content_type='application/pdf')
        response['X-Frame-Options'] = 'SAMEORIGIN'
        response['X-Content-Type-Options'] = 'nosniff'
        response['Cache-Control'] = 'private, no-store'
        return response

    def download_textbook(self, request, pk):
        textbook = self._get_authorized_textbook(request, pk)
        if not textbook.file:
            raise Http404
        response = FileResponse(
            textbook.file.open('rb'),
            as_attachment=True,
            filename=textbook.get_filename(),
            content_type='application/pdf',
        )
        response['X-Content-Type-Options'] = 'nosniff'
        response['Cache-Control'] = 'private, no-store'
        return response

    @require_http_methods(['GET', 'POST'])
    def activate_textbook(self, request, pk):
        textbook = get_object_or_404(Textbook, pk=pk)
        if not self.has_change_permission(request, textbook):
            raise PermissionDenied

        if request.method == 'POST':
            with transaction.atomic():
                Textbook.objects.exclude(pk=textbook.pk).update(is_active=False)
                textbook.is_active = True
                textbook.save(update_fields=['is_active'])
            self.message_user(request, f"Учебник «{textbook.title}» активирован.", level=messages.SUCCESS)
            return redirect('admin:core_textbook_changelist')

        return TemplateResponse(request, 'admin/core/textbook/confirm_activation.html', {
            **self.admin_site.each_context(request),
            'opts': self.model._meta,
            'title': 'Подтверждение активации учебника',
            'textbook': textbook,
        })

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if obj.is_active:
            self.message_user(request,
                              f"✅ Учебник '{obj.title}' активирован и скопирован как base.pdf. "
                              f"Страниц: {obj.page_count}, Размер: {obj.file_size}"
                              )

    actions = ['activate_selected']

    def activate_selected(self, request, queryset):
        if queryset.count() > 1:
            self.message_user(request, "Выберите только один учебник для активации", level='ERROR')
            return

        textbook = queryset.first()
        with transaction.atomic():
            Textbook.objects.exclude(pk=textbook.pk).update(is_active=False)
            textbook.is_active = True
            textbook.save(update_fields=['is_active'])
        self.message_user(request, f"✅ Учебник '{textbook.title}' активирован")

    activate_selected.short_description = "Активировать выбранный учебник"
    activate_selected.allowed_permissions = ('change',)
@admin.register(Equipment)
class EquipmentAdmin(admin.ModelAdmin):
    form = EquipmentAdminForm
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
            success, message = obj.add_bookmark_to_pdf()
            self.message_user(
                request,
                message,
                level=messages.SUCCESS if success else messages.ERROR,
            )

    def get_bookmark_info(self, obj):
        if obj.bookmark_display_name:
            return f"{obj.bookmark_display_name} (стр.{obj.bookmark_page})"
        return "-"

    get_bookmark_info.short_description = "Закладка"

    def make_active(self, request, queryset):
        queryset.update(is_active=True)
        self.message_user(request, f"Активировано {queryset.count()} оборудований")

    make_active.short_description = "Активировать выбранное оборудование"

    def make_inactive(self, request, queryset):
        queryset.update(is_active=False)
        self.message_user(request, f"Деактивировано {queryset.count()} оборудований")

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
