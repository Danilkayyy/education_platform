from django.contrib import admin
from django.urls import path, re_path
from django.contrib.auth import views as auth_views
from django.http import HttpResponseForbidden
from core import views
from django.conf import settings
from django.conf.urls.static import static
from core.monitoring import (
    monitoring_dashboard,
    monitoring_csrf_token,
    monitoring_journal,
    monitoring_metrics,
    start_monitoring_load_test,
    stop_monitoring_load_test,
)


def block_textbook_media(request, filename):
    return HttpResponseForbidden('Прямой доступ к учебнику запрещён. Используйте защищённый просмотр.')

urlpatterns = [
    # Админка
    path(
        'admin/monitoring/',
        admin.site.admin_view(monitoring_dashboard),
        name='admin_monitoring',
    ),
    path(
        'admin/monitoring/data/',
        admin.site.admin_view(monitoring_metrics),
        name='admin_monitoring_data',
    ),
    path(
        'admin/monitoring/csrf-token/',
        admin.site.admin_view(monitoring_csrf_token),
        name='admin_monitoring_csrf_token',
    ),
    path(
        'admin/monitoring/journal/',
        admin.site.admin_view(monitoring_journal),
        name='admin_monitoring_journal',
    ),
    path(
        'admin/monitoring/load-test/start/',
        admin.site.admin_view(start_monitoring_load_test),
        name='admin_monitoring_load_start',
    ),
    path(
        'admin/monitoring/load-test/stop/',
        admin.site.admin_view(stop_monitoring_load_test),
        name='admin_monitoring_load_stop',
    ),
    path('admin/', admin.site.urls),

    path('health/ready/', views.readiness, name='readiness'),

    # Авторизация
    path('login/', views.RateLimitedLoginView.as_view(template_name='core/login.html'), name='login'),
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),
    path('register/', views.register, name='register'),

    # Главная
    path('', views.home, name='home'),

    # Новости
    path('news/', views.news_list, name='news_list'),
    path('news/<int:news_id>/', views.news_detail, name='news_detail'),
    path('news/<int:news_id>/attachment/', views.news_attachment, name='news_attachment'),

    # Каталог оборудования
    path('catalog/', views.catalog, name='catalog'),
    path('catalog/<int:equipment_id>/', views.equipment_detail, name='equipment_detail'),

    # Цифровой учебник с AI чатом
    path('digital-textbook/', views.digital_textbook, name='digital_textbook'),

    # AI Chat API endpoints
    path('ai/ask/', views.ai_ask, name='ai_ask'),
    path('ai/status/', views.ai_status, name='ai_status'),
    path('ai/jobs/<uuid:job_id>/', views.ai_job_status, name='ai_job_status'),

    # Защищённые PDF endpoints
    path('api/pdf/page/', views.serve_protected_pdf_page, name='serve_protected_pdf_page'),
]

# Блокировка прямого доступа к PDF учебника
urlpatterns += [
    re_path(
        r'^media/textbook/(?P<filename>.+)$',
        block_textbook_media,
        name='block_textbook_media',
    ),
]

# Для остальных медиа-файлов в разработке
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
