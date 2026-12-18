from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static

# Импорты кастомных AdminSite для предметов
from subject.astronomy.admin import admin_site_astronomy
from subject.biology.admin import admin_site_biology
from subject.physics.admin import admin_site_physics
from subject.geography.admin import admin_site_geography

urlpatterns = [
    # Основные URL приложения tasks
    path('', include('tasks.urls')),
    path('accounts/', include('django.contrib.auth.urls')),

    # Админки предметов (должны быть до общей админки, чтобы не перехватывались)
    path('admin/astronomy/', admin_site_astronomy.urls),
    path('admin/biology/', admin_site_biology.urls),
    path('admin/physics/', admin_site_physics.urls),
    path('admin/geography/', admin_site_geography.urls),

    # Общая админка Django (должна быть последней)
    path('admin/', admin.site.urls),
]

# Обслуживание медиафайлов в режиме DEBUG
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)