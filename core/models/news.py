from django.conf import settings
from django.db import models
from django.utils import timezone


class News(models.Model):
    title = models.CharField(max_length=200, verbose_name="Заголовок")
    image = models.ImageField(upload_to='news/', verbose_name="Картинка", blank=True, null=True)
    content = models.TextField(verbose_name="Текст")
    external_link = models.URLField(verbose_name="Ссылка на внешний ресурс", blank=True, null=True)
    attachment = models.FileField(upload_to='news/files/', verbose_name="Приложенный файл", blank=True, null=True)
    created_at = models.DateTimeField(default=timezone.now, verbose_name="Дата публикации")
    is_published = models.BooleanField(default=True, verbose_name="Опубликовано")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="Автор")

    class Meta:
        verbose_name = "Новость"
        verbose_name_plural = "Новости"
        ordering = ['-created_at']
        indexes = [models.Index(fields=['is_published', '-created_at'], name='news_pub_created_idx')]

    @property
    def safe_external_url(self):
        from ..resource_urls import safe_resource_url
        url = safe_resource_url(self.external_link)
        return url if url.lower().startswith(('https://', 'http://')) else ''

    def __str__(self):
        return self.title
