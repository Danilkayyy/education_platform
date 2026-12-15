from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html
from django.views.decorators.http import require_http_methods

from ..models import Textbook
from .forms import TextbookAdminForm


@admin.register(Textbook)
class TextbookAdmin(admin.ModelAdmin):
    form = TextbookAdminForm
    show_full_result_count = False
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

    @staticmethod
    def _can_activate(textbook):
        return bool(textbook.file and textbook.page_count and textbook.page_count > 0
                    and textbook.file.storage.exists(textbook.file.name))

    def _warn_index_rebuild(self, request):
        self.message_user(request, 'После смены PDF проверьте и при необходимости перестройте индекс AI.',
                          level=messages.WARNING)

    @require_http_methods(['GET', 'POST'])
    def activate_textbook(self, request, pk):
        textbook = get_object_or_404(Textbook, pk=pk)
        if not self.has_change_permission(request, textbook):
            raise PermissionDenied

        if textbook.is_active:
            self.message_user(request, 'Учебник уже активен.', level=messages.INFO)
            return redirect('admin:core_textbook_changelist')

        if request.method == 'POST':
            if not self._can_activate(textbook):
                self.message_user(request, 'Файл учебника недоступен или не содержит страниц.', level=messages.ERROR)
                return redirect('admin:core_textbook_changelist')
            with transaction.atomic():
                textbook.is_active = True
                textbook.save(update_fields=['is_active'])
            self.message_user(request, f"Учебник «{textbook.title}» активирован.", level=messages.SUCCESS)
            self._warn_index_rebuild(request)
            return redirect('admin:core_textbook_changelist')

        return TemplateResponse(request, 'admin/core/textbook/confirm_activation.html', {
            **self.admin_site.each_context(request),
            'opts': self.model._meta,
            'title': 'Подтверждение активации учебника',
            'textbook': textbook,
        })

    def has_delete_permission(self, request, obj=None):
        if obj is not None and obj.is_active:
            return False
        return super().has_delete_permission(request, obj)

    def get_deleted_objects(self, objs, request):
        deleted, counts, permissions, protected = super().get_deleted_objects(objs, request)
        active = [book for book in objs if book.is_active]
        if active:
            protected = list(protected) + [str(book) for book in active]
        return deleted, counts, permissions, protected

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if obj.is_active and {'is_active', 'file'} & set(form.changed_data):
            self.message_user(request, f'Учебник «{obj.title}» активирован.', level=messages.SUCCESS)
            self._warn_index_rebuild(request)

    actions = ['activate_selected']

    def activate_selected(self, request, queryset):
        selected = list(queryset[:2])
        if len(selected) != 1:
            self.message_user(request, "Выберите только один учебник для активации", level=messages.ERROR)
            return

        textbook = selected[0]
        if textbook.is_active:
            self.message_user(request, 'Учебник уже активен.', level=messages.INFO)
            return
        if not self._can_activate(textbook):
            self.message_user(request, 'Файл учебника недоступен или не содержит страниц.', level=messages.ERROR)
            return
        with transaction.atomic():
            textbook.is_active = True
            textbook.save(update_fields=['is_active'])
        self.message_user(request, f"✅ Учебник '{textbook.title}' активирован")
        self._warn_index_rebuild(request)

    activate_selected.short_description = "Активировать выбранный учебник"
    activate_selected.allowed_permissions = ('change',)
