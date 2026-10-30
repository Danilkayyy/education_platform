import shutil
import logging
import tempfile
import uuid

from django.db import models, transaction
from django.contrib.auth.models import User
from django.utils import timezone
import fitz
import os

from django.conf import settings
from pypdf import PdfReader, PdfWriter

logger = logging.getLogger(__name__)


class Textbook(models.Model):
    """Модель для управления учебниками"""
    title = models.CharField(
        max_length=200,
        verbose_name="Название",
        help_text="Например: Учебник 2024, Версия 2.0 и т.д."
    )
    file = models.FileField(
        upload_to='textbook/versions/',
        verbose_name="PDF файл",
        help_text="Загрузите PDF учебника"
    )
    uploaded_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name="Дата загрузки"
    )
    is_active = models.BooleanField(
        default=False,
        verbose_name="Активен",
        help_text="Использовать этот файл как основной учебник"
    )
    description = models.TextField(
        verbose_name="Описание",
        blank=True,
        null=True,
        help_text="Информация о версии, изменениях"
    )
    page_count = models.IntegerField(
        verbose_name="Количество страниц",
        blank=True,
        null=True,
        editable=False
    )
    file_size = models.CharField(
        max_length=20,
        verbose_name="Размер файла",
        blank=True,
        null=True,
        editable=False
    )

    class Meta:
        verbose_name = "Учебник"
        verbose_name_plural = "Учебники"
        ordering = ['-is_active', '-uploaded_at']

    def __str__(self):
        active = " (активен)" if self.is_active else ""
        return f"{self.title}{active} - {self.uploaded_at.strftime('%d.%m.%Y')}"

    def save(self, *args, **kwargs):
        previous = None
        if self.pk:
            previous = Textbook.objects.filter(pk=self.pk).values('is_active', 'file').first()

        file_changed = bool(self.file and (previous is None or previous['file'] != self.file.name))
        should_sync_pdf = bool(
            self.is_active and (previous is None or not previous['is_active'] or file_changed)
        )

        # If this textbook becomes active, deactivate the other versions.
        if self.is_active:
            Textbook.objects.filter(is_active=True).exclude(pk=self.pk).update(is_active=False)

        if self.file and file_changed:
            size_bytes = self.file.size
            if size_bytes < 1024 * 1024:
                self.file_size = f"{size_bytes / 1024:.1f} KB"
            else:
                self.file_size = f"{size_bytes / (1024 * 1024):.1f} MB"

            try:
                reader = PdfReader(self.file)
                self.page_count = len(reader.pages)
            except Exception:
                self.page_count = 0
            finally:
                if hasattr(self.file, 'seek'):
                    self.file.seek(0)

        super().save(*args, **kwargs)

        # Only copy when activating or replacing the active PDF, and replace it atomically.
        if should_sync_pdf and self.file:
            base_path = os.path.join(settings.MEDIA_ROOT, 'textbook', 'base.pdf')
            base_directory = os.path.dirname(base_path)
            os.makedirs(base_directory, exist_ok=True)
            descriptor, temporary_path = tempfile.mkstemp(prefix='.base-', suffix='.pdf', dir=base_directory)
            os.close(descriptor)
            try:
                shutil.copy2(self.file.path, temporary_path)
                os.replace(temporary_path, base_path)
            finally:
                if os.path.exists(temporary_path):
                    os.remove(temporary_path)

            def enqueue_textbook_prewarm():
                try:
                    from .tasks import prewarm_textbook_cache

                    prewarm_textbook_cache.delay()
                except Exception:
                    logger.exception('Could not queue textbook cache prewarming')

            transaction.on_commit(enqueue_textbook_prewarm)

    def get_download_url(self):
        """Возвращает URL для скачивания"""
        return self.file.url if self.file else '#'

    def get_filename(self):
        """Возвращает имя файла"""
        return os.path.basename(self.file.name) if self.file else ''
class News(models.Model):
    title = models.CharField(max_length=200, verbose_name="Заголовок")
    image = models.ImageField(upload_to='news/', verbose_name="Картинка", blank=True, null=True)
    content = models.TextField(verbose_name="Текст")
    external_link = models.URLField(verbose_name="Ссылка на внешний ресурс", blank=True, null=True)
    attachment = models.FileField(upload_to='news/files/', verbose_name="Приложенный файл", blank=True, null=True)
    created_at = models.DateTimeField(default=timezone.now, verbose_name="Дата публикации")
    is_published = models.BooleanField(default=True, verbose_name="Опубликовано")
    author = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="Автор")

    class Meta:
        verbose_name = "Новость"
        verbose_name_plural = "Новости"
        ordering = ['-created_at']

    def __str__(self):
        return self.title


class AIJob(models.Model):
    """Short-lived, user-owned AI request state shared with the worker."""

    class Status(models.TextChoices):
        QUEUED = 'queued', 'В очереди'
        RUNNING = 'running', 'Выполняется'
        SUCCEEDED = 'succeeded', 'Готово'
        FAILED = 'failed', 'Ошибка'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='ai_jobs')
    question = models.TextField(max_length=2000, blank=True)
    answer = models.TextField(blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.QUEUED)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [models.Index(fields=['user', '-created_at'], name='core_aijob_user_created')]


class Equipment(models.Model):
    # --- Основное ---
    name = models.CharField(max_length=300, verbose_name="Наименование")

    # ДВА РАЗНЫХ ОПИСАНИЯ:
    short_description = models.TextField(
        verbose_name="Назначение",
        blank=True,
        help_text="Отображается справа"
    )
    full_description = models.TextField(
        verbose_name="Краткое описание оборудования",
        blank=True,
        help_text="в самом низу отображается"
    )

    # Старое поле description оставляем для обратной совместимости
    description = models.TextField(verbose_name="Описание (устаревшее)", blank=True, help_text="под фото")

    # --- ЗАКЛАДКИ ДЛЯ УЧЕБНИКА (одна на оборудование) ---
    from pypdf import PdfReader, PdfWriter
    import os
    from django.conf import settings
    import shutil

    # --- ЗАКЛАДКИ ДЛЯ УЧЕБНИКА ---
    bookmark_name = models.CharField(
        max_length=200,
        verbose_name="Имя закладки в PDF",
        blank=True,
        null=True,
        help_text="Например: heat_exchanger_3 (только латиница, цифры и подчеркивание)"
    )

    bookmark_page = models.IntegerField(
        verbose_name="Номер страницы",
        blank=True,
        null=True,
        help_text="Номер страницы для этой закладки"
    )

    bookmark_display_name = models.CharField(
        max_length=200,
        verbose_name="Отображаемое название",
        blank=True,
        null=True,
        help_text="Например: Теплообменник с мешалкой"
    )

    def add_bookmark_to_pdf(self):
        """Rebuild all PDF bookmarks once from the saved equipment records."""
        if not self.pk:
            return False, "Сначала сохраните оборудование."

        return self.rebuild_pdf_bookmarks()

    @classmethod
    def rebuild_pdf_bookmarks(cls):
        """Rebuild the textbook PDF bookmarks from the database in one atomic write."""
        pdf_path = os.path.join(settings.MEDIA_ROOT, 'textbook', 'base.pdf')
        if not os.path.exists(pdf_path):
            return False, "PDF файл не найден"

        temporary_path = None
        try:
            reader = PdfReader(pdf_path)
            page_count = len(reader.pages)
            writer = PdfWriter()
            for page in reader.pages:
                writer.add_page(page)
            added_count = 0
            invalid_count = 0
            bookmarks = cls.objects.exclude(bookmark_name__isnull=True).exclude(bookmark_name='')
            for equipment in bookmarks.only('bookmark_name', 'bookmark_page').iterator():
                if equipment.bookmark_page and 1 <= equipment.bookmark_page <= page_count:
                    writer.add_named_destination(equipment.bookmark_name, equipment.bookmark_page - 1)
                    added_count += 1
                else:
                    invalid_count += 1

            descriptor, temporary_path = tempfile.mkstemp(
                prefix='.bookmarks-', suffix='.pdf', dir=os.path.dirname(pdf_path)
            )
            os.close(descriptor)
            with open(temporary_path, 'wb') as output_file:
                writer.write(output_file)
            os.replace(temporary_path, pdf_path)

            message = f"Обновлено закладок: {added_count}."
            if invalid_count:
                message += f" Пропущено записей с неверной страницей: {invalid_count}."
            return True, message
        except Exception as exc:
            logger.exception("Failed to rebuild textbook bookmarks (%s)", type(exc).__name__)
            return False, "Не удалось обновить закладки учебника. Проверьте журнал приложения."
        finally:
            if temporary_path and os.path.exists(temporary_path):
                os.remove(temporary_path)

    def remove_bookmark_from_pdf(self):
        """Удаление nameddest из PDF через pypdf (сложно реализовать)"""
        return False, "Удаление не поддерживается"

    # --- Изображения ---
    image = models.ImageField(upload_to='equipment/', verbose_name="Главное изображение", blank=True, null=True)
    image_2 = models.ImageField(upload_to='equipment/gallery/', verbose_name="Дополнительное фото 2", blank=True,
                                null=True)
    image_3 = models.ImageField(upload_to='equipment/gallery/', verbose_name="Дополнительное фото 3", blank=True,
                                null=True)
    image_4 = models.ImageField(upload_to='equipment/gallery/', verbose_name="Дополнительное фото 4", blank=True,
                                null=True)
    image_5 = models.ImageField(upload_to='equipment/gallery/', verbose_name="Дополнительное фото 5", blank=True,
                                null=True)

    # --- 3D модель ---
    model_3d_file = models.FileField(
        upload_to='equipment/3d_models/',
        verbose_name="3D модель (файл)",
        blank=True,
        null=True,
        help_text="Загрузите файл 3D модели"
    )

    path_to_3d = models.CharField(max_length=500, verbose_name="Путь к 3D модели (ссылка)", blank=True, null=True)
    path_to_vr = models.CharField(max_length=500, verbose_name="Путь к VR модели", blank=True, null=True)
    path_to_trainer = models.CharField(max_length=500, verbose_name="Путь к тренажеру", blank=True, null=True)

    # === 1-й УРОВЕНЬ (ОДИНОЧНЫЙ ВЫБОР) ===
    PROCESS_LEVEL1_CHOICES = [
        ('mechanical', 'оборудование для механических процессов'),
        ('hydromechanical', 'оборудование для гидромеханических процессов'),
        ('thermal', 'оборудование для тепловых процессов'),
        ('mass_transfer', 'оборудование для массообменных процессов'),
        ('chemical', 'оборудование для химических процессов'),
        ('polymer', 'оборудование переработки полимерных материалов'),
        ('auxiliary', 'вспомогательное оборудование и основные элементы машин и аппаратов'),
    ]
    process_level1 = models.CharField(
        max_length=50,
        choices=PROCESS_LEVEL1_CHOICES,
        verbose_name="1-й уровень - характер процессов",
        blank=True,
        null=True
    )

    # === 2-й УРОВЕНЬ (ОДИНОЧНЫЙ ВЫБОР) ===
    process_level2 = models.CharField(
        max_length=50,
        verbose_name="2-й уровень - по учебнику",
        blank=True,
        null=True
    )

    # === 3-й УРОВЕНЬ (ОДИНОЧНЫЙ ВЫБОР) ===
    FUNCTIONAL_CHOICES = [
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
        ('stirrer', 'аппараты с мешалкой'),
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
        ('extraction', 'экстракторы'),
        ('adsorber', 'адсорберы'),
        ('ion_exchange', 'ионообменные'),
        ('baromembrane', 'баромембранные'),
        ('diffusion', 'диффузионные'),
        ('dryer', 'сушилки'),
        ('leaching', 'растворения/выщелачивания'),
        ('detachable_seal', 'Подвижные разъемные герметичные соединения'),
        ('tanks', 'Резервуары'),
        ('shut_off_valves', 'запорная арматура'),
        ('react_for_chem', 'Реакторы для химических реакций в жидкой среде'),
        ('sep_liquid', 'Оборудование для разделения жидких неоднородных систем.'),
    ]
    functional_type = models.CharField(
        max_length=50,
        choices=FUNCTIONAL_CHOICES,
        verbose_name="3-й уровень - функциональное назначение",
        blank=True,
        null=True
    )

    # === ВСЕ ОСТАЛЬНЫЕ ПОЛЯ - МНОЖЕСТВЕННЫЙ ВЫБОР ===

    # ОТРАСЛИ (множественный выбор)
    INDUSTRY_CHOICES = [
        ('chemical', 'химическая'),
        ('biochemical', 'биохимическая'),
        ('oil_gas', 'нефтегазоперерабатывающая'),
        ('food', 'пищевая'),
        ('pharma', 'фармакологическая'),
        ('construction', 'строительных материалов'),
        ('metallurgy', 'металлургическая'),
        ('energy', 'энергетическая'),
        ('machine', 'машиностроение'),
        ('pulp', 'целлюлозно-бумажная'),
        ('mining', 'горнодобывающая'),
    ]
    industries = models.CharField(
        max_length=1000,
        verbose_name="Отрасли",
        blank=True,
        help_text="Можно выбрать несколько (в админке будет множественный выбор)"
    )

    # СТАДИИ ПРОЦЕССА (множественный выбор)
    STAGE_CHOICES = [
        ('preparation', 'подготовка сырья'),
        ('reaction', 'реакция'),
        ('separation', 'разделение'),
        ('purification', 'очистка'),
        ('mixing', 'смешивание'),
        ('disposal', 'утилизация'),
        ('dosing', 'дозирование'),
        ('transport', 'транспортировка'),
        ('storage', 'хранение'),
        ('heating', 'нагрев'),
        ('molding', 'формование'),
        ('cooling', 'охлаждение'),
    ]
    stages = models.CharField(
        max_length=1000,
        verbose_name="Стадии процесса",
        blank=True,
        help_text="Можно выбрать несколько"
    )

    # ФАЗОВОЕ СОСТОЯНИЕ (множественный выбор)
    PHASE_CHOICES = [
        ('gas', 'газ'),
        ('liquid', 'жидкость'),
        ('solid', 'твердое тело'),
        ('plasma', 'плазма'),
        ('mixed', 'смешанное'),
    ]
    phases = models.CharField(
        max_length=500,
        verbose_name="Фазовое состояние",
        blank=True,
        help_text="Можно выбрать несколько"
    )

    # ДИСПЕРСНАЯ СИСТЕМА (множественный выбор)
    DISPERSION_CHOICES = [
        ('emulsion', 'эмульсия'),
        ('aerosol', 'аэрозоль/туман'),
        ('foam', 'пена'),
        ('suspension', 'суспензия'),
        ('paste', 'паста'),
        ('powder', 'порошок'),
        ('granules', 'гранулы'),
        ('solution', 'раствор'),
    ]
    dispersions = models.CharField(
        max_length=500,
        verbose_name="Дисперсные системы",
        blank=True,
        help_text="Можно выбрать несколько"
    )

    # РЕЖИМ РАБОТЫ (множественный выбор)
    OPERATION_MODE_CHOICES = [
        ('batch', 'периодический'),
        ('continuous', 'непрерывный'),
        ('semi_continuous', 'полунепрерывный'),
        ('cyclic', 'циклический'),
    ]
    operation_modes = models.CharField(
        max_length=500,
        verbose_name="Режимы работы",
        blank=True,
        help_text="Можно выбрать несколько"
    )

    # УСЛОВИЯ (множественный выбор)
    CONDITION_CHOICES = [
        ('vacuum', 'вакуум'),
        ('high_pressure', 'высокое давление'),
        ('high_temp', 'высокая температура'),
        ('low_temp', 'низкая температура'),
        ('electromagnetic', 'электромагнитное поле'),
        ('centrifugal', 'центробежное поле'),
        ('aggressive', 'агрессивная среда'),
        ('sterile', 'стерильные условия'),
    ]
    conditions = models.CharField(
        max_length=500,
        verbose_name="Условия работы",
        blank=True,
        help_text="Можно выбрать несколько"
    )

    # МАТЕРИАЛЫ (множественный выбор)
    MATERIAL_CHOICES = [
        ('carbon_steel', 'углеродистая сталь'),
        ('stainless_steel', 'нержавеющая сталь'),
        ('titanium', 'титан'),
        ('nonferrous', 'цветные металлы'),
        ('polymer', 'полимерные материалы'),
        ('coated', 'с защитным покрытием'),
        ('lined', 'футеровка'),
        ('enameled', 'эмалированное'),
        ('rubberized', 'гуммированное'),
        ('ceramic', 'керамика'),
        ('ferroconcrete', 'железобетон'),
        ('glass', 'стекло'),
    ]
    materials = models.CharField(
        max_length=1000,
        verbose_name="Материалы исполнения",
        blank=True,
        help_text="Можно выбрать несколько"
    )

    # САНИТАРНЫЕ КЛАССЫ (множественный выбор)
    SANITARY_CHOICES = [
        ('class_i', 'Класс I'),
        ('class_ii', 'Класс II'),
        ('class_iii', 'Класс III'),
        ('class_iv', 'Класс IV'),
        ('class_v', 'Класс V'),
        ('food', 'пищевой'),
        ('pharma', 'фармакологический'),
        ('medical', 'медицинский'),
    ]
    sanitary_classes = models.CharField(
        max_length=500,
        verbose_name="Санитарные классы",
        blank=True,
        help_text="Можно выбрать несколько"
    )
    sanitary_classes_description = models.TextField(
        verbose_name="Описание санитарных классов",
        blank=True,
        null=True,
        help_text="Подробное описание санитарных классов и их применения"
    )
    # ВЗРЫВОЗАЩИТА (множественный выбор)
    EXPLOSION_CHOICES = [
        ('special', 'особо взрывобезопасное'),
        ('standard', 'взрывобезопасное'),
        ('increased', 'повышенной надёжности против взрыва'),
        ('explosion_proof', 'взрывозащищенное'),
        ('intrinsically_safe', 'искробезопасное'),
    ]
    explosion_classes = models.CharField(
        max_length=500,
        verbose_name="Классы взрывозащиты",
        blank=True,
        help_text="Можно выбрать несколько"
    )

    # МОНТАЖ (множественный выбор)
    MOUNTING_CHOICES = [
        ('floor', 'напольное'),
        ('frame', 'на раме'),
        ('container', 'в контейнере'),
        ('foundation', 'требуемый фундамент'),
        ('mobile', 'мобильное'),
        ('wall', 'настенное'),
        ('ceiling', 'потолочное'),
    ]
    mounting_types = models.CharField(
        max_length=500,
        verbose_name="Типы монтажа",
        blank=True,
        help_text="Можно выбрать несколько"
    )

    # СТАТУС (множественный выбор - редкий случай, но можно)
    STATUS_CHOICES = [
        ('serial', 'серийное'),
        ('prototype', 'опытное'),
        ('discontinued', 'снято с производства'),
        ('custom', 'заказное'),
        ('developing', 'в разработке'),
        ('testing', 'испытывается'),
    ]
    statuses = models.CharField(
        max_length=500,
        verbose_name="Статусы",
        blank=True,
        help_text="Можно выбрать несколько"
    )

    # ПРОИЗВОДИТЕЛЬНОСТЬ (множественный выбор)
    CAPACITY_CHOICES = [
        ('single', 'единичное производство'),
        ('medium', 'среднетоннажное'),
        ('large', 'крупнотоннажное'),
        ('pilot', 'пилотное'),
        ('laboratory', 'лабораторное'),
    ]
    capacities = models.CharField(
        max_length=500,
        verbose_name="Производительность",
        blank=True,
        help_text="Можно выбрать несколько"
    )

    # ЭНЕРГОПОТРЕБЛЕНИЕ (множественный выбор)
    ENERGY_CLASS_CHOICES = [
        ('A+++', 'A+++'),
        ('A++', 'A++'),
        ('A+', 'A+'),
        ('A', 'A'),
        ('B', 'B'),
        ('C', 'C'),
        ('D', 'D'),
        ('E', 'E'),
        ('F', 'F'),
        ('G', 'G'),
        ('none', 'без потребления энергии'),
    ]
    energy_classes = models.CharField(
        max_length=500,
        verbose_name="Классы энергопотребления",
        blank=True,
        help_text="Можно выбрать несколько"
    )

    # КОНСТРУКТИВНЫЕ ОСОБЕННОСТИ (множественный выбор)
    CONSTRUCTION_CHOICES = [
        ('stirrer', 'с мешалкой'),
        ('no_stirrer', 'без мешалки'),
        ('jacket', 'с рубашкой'),
        ('coil', 'со змеевиком'),
        ('internal_he', 'с внутренним теплообменником'),
        ('explosion_proof_design', 'взрывозащищенное исполнение'),
        ('corrosion_resistant', 'коррозионностойкое'),
        ('eljacket', 'с электрорубашкой'),
        ('no_jacket', 'без рубашки'),
    ]
    construction_features = models.CharField(
        max_length=500,
        verbose_name="Конструктивные особенности",
        blank=True,
        help_text="Можно выбрать несколько"
    )

    # --- Поля для обратной совместимости (можно будет удалить позже) ---
    industry = models.CharField(max_length=50, choices=INDUSTRY_CHOICES, blank=True, null=True,
                                verbose_name="Отрасль (устаревшее)")
    stage = models.CharField(max_length=50, choices=STAGE_CHOICES, blank=True, null=True,
                             verbose_name="Стадия (устаревшее)")
    phase = models.CharField(max_length=20, choices=PHASE_CHOICES, blank=True, null=True,
                             verbose_name="Фаза (устаревшее)")
    dispersion = models.CharField(max_length=30, choices=DISPERSION_CHOICES, blank=True, null=True,
                                  verbose_name="Дисперсность (устаревшее)")
    operation_mode = models.CharField(max_length=20, choices=OPERATION_MODE_CHOICES, blank=True, null=True,
                                      verbose_name="Режим (устаревшее)")
    material = models.CharField(max_length=30, choices=MATERIAL_CHOICES, blank=True, null=True,
                                verbose_name="Материал (устаревшее)")
    sanitary_class = models.CharField(max_length=20, choices=SANITARY_CHOICES, blank=True, null=True,
                                      verbose_name="Сан.класс (устаревшее)")
    explosion_proof = models.CharField(max_length=50, choices=EXPLOSION_CHOICES, blank=True, null=True,
                                       verbose_name="Взрывозащита (устаревшее)")
    mounting = models.CharField(max_length=20, choices=MOUNTING_CHOICES, blank=True, null=True,
                                verbose_name="Монтаж (устаревшее)")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, blank=True, null=True,
                              verbose_name="Статус (устаревшее)")
    capacity = models.CharField(max_length=20, choices=CAPACITY_CHOICES, blank=True, null=True,
                                verbose_name="Производительность (устаревшее)")
    energy_class = models.CharField(max_length=5, choices=ENERGY_CLASS_CHOICES, blank=True, null=True,
                                    verbose_name="Энергокласс (устаревшее)")
    has_stirrer = models.BooleanField(default=False, verbose_name="С мешалкой (устаревшее)")
    no_stirrer = models.BooleanField(default=False, verbose_name="Без мешалки (устаревшее)")
    has_jacket = models.BooleanField(default=False, verbose_name="С рубашкой (устаревшее)")
    has_coil = models.BooleanField(default=False, verbose_name="Со змеевиком (устаревшее)")
    has_internal_he = models.BooleanField(default=False, verbose_name="С теплообменником (устаревшее)")

    # --- Служебные ---
    is_active = models.BooleanField(default=True, verbose_name="Активно")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Оборудование"
        verbose_name_plural = "Оборудование"
        ordering = ['name']

    def __str__(self):
        return self.name

    def get_process_level2_display(self):
        choices = {
            'grinding': 'машины для измельчения твердых материалов',
            'mixing_dosing': 'машины для смешения и дозирования сыпучих и пастообразных материалов',
            'forming_pressing': 'машины для формообразования и прессования материалов',
            'classification': 'машины для классификации сыпучих материалов',
            'liquid_separation': 'оборудование для разделения жидких неоднородных систем',
            'gas_separation': 'оборудование для разделения газовых неоднородных систем',
            'recuperative_he': 'рекуперативные теплообменники',
            'evaporation_crystallization': 'выпарные и кристаллизационные аппараты',
            'column': 'колонные аппараты для массообменных процессов',
            'extraction': 'экстракционные аппараты',
            'adsorption_ion': 'аппараты для адсорбции и ионного обмена',
            'membrane_diffusion': 'оборудование для мембранных и диффузионных процессов',
            'drying': 'сушильное оборудование',
            'liquid_reaction': 'реакторы для химических реакций в жидкой среде',
            'gas_liquid_reaction': 'реакторы для систем «газ — жидкость»',
            'gas_phase_reaction': 'реакторы и печи для гомогенных реакций в газовой фазе',
            'gas_solid_noncat': 'реакторы для некаталитических реакций «газ — твердое тело»',
            'gas_solid_cat': 'реакторы для каталитических реакций «газ — твердое тело»',
            'preparatory': 'оборудование подготовительного производства',
            'press': 'прессовое оборудование для термореактивных полимеров',
            'extrusion': 'экструзионное оборудование',
            'injection': 'оборудование для литья под давлением',
            'blow': 'оборудование для раздувного формования',
            'rubber': 'оборудование для производства резинотехнических изделий',
            'tire': 'оборудование для производства шин',
            'auxiliary': 'вспомогательное оборудование',
            'pipelines': 'технологические трубопроводы',
            'fittings': 'трубопроводная арматура',
            'frames': 'станины, корпуса и рамы',
            'shells': 'обечайки',
            'bottoms': 'днища и крышки',
            'nozzles': 'штуцера, люки и крышки',
            'flanges': 'фланцевые соединения',
            'supports': 'опоры и устройства для строповки',
            'thick_wall': 'толстостенные сосуды и аппараты',
        }
        return choices.get(self.process_level2, self.process_level2)

    # Методы для получения списков выбранных значений
    def get_industries_list(self):
        return self.industries.split(',') if self.industries else []

    def get_stages_list(self):
        return self.stages.split(',') if self.stages else []

    def get_phases_list(self):
        return self.phases.split(',') if self.phases else []

    def get_dispersions_list(self):
        return self.dispersions.split(',') if self.dispersions else []

    def get_operation_modes_list(self):
        return self.operation_modes.split(',') if self.operation_modes else []

    def get_conditions_list(self):
        return self.conditions.split(',') if self.conditions else []

    def get_materials_list(self):
        return self.materials.split(',') if self.materials else []

    def get_sanitary_classes_list(self):
        return self.sanitary_classes.split(',') if self.sanitary_classes else []

    def get_explosion_classes_list(self):
        return self.explosion_classes.split(',') if self.explosion_classes else []

    def get_mounting_types_list(self):
        return self.mounting_types.split(',') if self.mounting_types else []

    def get_statuses_list(self):
        return self.statuses.split(',') if self.statuses else []

    def get_capacities_list(self):
        return self.capacities.split(',') if self.capacities else []

    def get_energy_classes_list(self):
        return self.energy_classes.split(',') if self.energy_classes else []

    def get_construction_features_list(self):
        return self.construction_features.split(',') if self.construction_features else []
    class Meta:
        verbose_name = "Оборудование"
        verbose_name_plural = "Оборудование"
        ordering = ['name']
