import os

from django import forms
from django.core.exceptions import ValidationError
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from ..models import Equipment, News, Textbook


class TextbookAdminForm(forms.ModelForm):
    class Meta:
        model = Textbook
        fields = '__all__'

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('is_active') and 'is_active' in self.changed_data and 'file' not in self.changed_data:
            source = cleaned.get('file')
            if not source or not self.instance.page_count or not source.storage.exists(source.name):
                self.add_error('is_active', 'Файл учебника недоступен или не содержит страниц.')
        return cleaned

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
        try:
            file_obj.seek(0)
            reader = PdfReader(file_obj)
            if reader.is_encrypted or not len(reader.pages):
                raise ValidationError('Загрузите незашифрованный PDF с хотя бы одной страницей.')
        except (PdfReadError, OSError, ValueError, EOFError) as exc:
            raise ValidationError('Не удалось прочитать PDF-документ.') from exc
        finally:
            file_obj.seek(current_position)
        return uploaded_file

class _AttachmentPreview:
    def __init__(self, value, url):
        self.value = value
        self.url = url

    def __str__(self):
        return str(self.value)


class NewsAttachmentWidget(forms.ClearableFileInput):
    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        if value and self.preview_url:
            context['widget']['value'] = _AttachmentPreview(value, self.preview_url)
        return context

    preview_url = ''


class NewsAdminForm(forms.ModelForm):
    ALLOWED_ATTACHMENT_EXTENSIONS = {
        '.csv', '.doc', '.docx', '.odt', '.odp', '.ods', '.pdf', '.ppt', '.pptx',
        '.rtf', '.txt', '.xls', '.xlsx', '.zip', '.7z',
    }

    class Meta:
        model = News
        fields = '__all__'
        widgets = {'attachment': NewsAttachmentWidget}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk and self.instance.attachment:
            from django.urls import reverse
            self.fields['attachment'].widget.preview_url = reverse('news_attachment', args=[self.instance.pk])

    def clean_external_link(self):
        from ..resource_urls import safe_resource_url

        url = self.cleaned_data.get('external_link')
        if url and not safe_resource_url(url):
            raise ValidationError('Укажите ссылку HTTP или HTTPS.')
        if url and not url.lower().startswith(('http://', 'https://')):
            raise ValidationError('Укажите ссылку HTTP или HTTPS.')
        return url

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

    def clean_model_3d_file(self):
        model = self.cleaned_data.get('model_3d_file')
        if model and 'model_3d_file' in self.changed_data:
            if os.path.splitext(model.name)[1].lower() not in {'.glb', '.gltf', '.obj', '.fbx'}:
                raise ValidationError('Поддерживаются модели GLB, GLTF, OBJ и FBX.')
        return model

    def clean(self):
        from ..resource_urls import safe_resource_url

        cleaned = super().clean()
        for field in ('path_to_vr', 'path_to_trainer', 'path_to_3d'):
            value = cleaned.get(field)
            if value and not safe_resource_url(value):
                self.add_error(field, 'Укажите HTTP(S)-ссылку или путь от корня сайта.')

        if {'bookmark_name', 'bookmark_page'} & set(self.changed_data):
            name = cleaned.get('bookmark_name')
            page = cleaned.get('bookmark_page')
            if page is not None and page < 1:
                self.add_error('bookmark_page', 'Номер страницы должен быть положительным.')
            if name:
                if page is None:
                    self.add_error('bookmark_page', 'Укажите страницу для именованной закладки.')
                elif page > 0:
                    from ..pdf_security import get_pdf_page_count
                    page_count = get_pdf_page_count()
                    if page_count and page > page_count:
                        self.add_error('bookmark_page', f'В учебнике только {page_count} страниц.')
                existing = Equipment.objects.filter(bookmark_name=name)
                if self.instance.pk:
                    existing = existing.exclude(pk=self.instance.pk)
                if existing.exists():
                    self.add_error('bookmark_name', 'Такое имя закладки уже используется.')
        return cleaned

    def save(self, commit=True):
        instance = super().save(commit=False)
        for field in self.MULTIPLE_FIELDS:
            value = self.cleaned_data.get(field, [])
            setattr(instance, field, ','.join(value) if value else '')

        if commit:
            instance.save()
            self.save_m2m()

        return instance
