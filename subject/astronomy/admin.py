from django.contrib import admin
from django.contrib.admin import AdminSite
from django.urls import reverse
from django.utils.html import format_html
from django.shortcuts import render, redirect   # добавлен redirect
from mptt.admin import MPTTModelAdmin
from .models import Collection, Topic
import os
from django.conf import settings

# ------------------------------------------------------------
# Кастомный AdminSite для астрономии
# ------------------------------------------------------------
class AstronomyAdminSite(AdminSite):
    site_header = 'Астрономия — администрирование'
    site_title = 'Астрономия'
    index_title = 'Управление'

    def has_permission(self, request):
        return (request.user.is_active and request.user.is_staff and
                (request.user.is_superuser or
                 request.user.groups.filter(name='Астрономия (admin)').exists() or
                 request.user.groups.filter(name='Астрономия (creator)').exists()))

    def each_context(self, request):
        context = super().each_context(request)
        context['subject_slug'] = 'astronomy'
        return context

    def index(self, request, extra_context=None):
        sections = [
            {'name': 'Сборники', 'url': '/admin/astronomy/astronomy/collection/'},
            {'name': 'Изображения', 'url': '/manage_images/astronomy/'},
            {'name': 'Темы', 'url': '/admin/astronomy/astronomy/topic/'},
        ]
        context = {
            'sections': sections,
            'title': self.index_title,
            'site_header': self.site_header,
            **(extra_context or {})
        }
        return render(request, 'admin/subject_index.html', context)

    def app_index(self, request, app_label, extra_context=None):
        return redirect(reverse('astronomy:index'))

admin_site_astronomy = AstronomyAdminSite(name='astronomy')


# ------------------------------------------------------------
# CollectionAdmin
# ------------------------------------------------------------
@admin.register(Collection, site=admin_site_astronomy)
class CollectionAdmin(admin.ModelAdmin):
    list_display = (
        'folder_name', 'detail_link', 'olympiad', 'stage', 'type', 'year',
        'grade', 'task_count', 'created_by_username', 'created_at'
    )
    list_filter = ('olympiad', 'stage', 'type', 'year', 'grade')
    search_fields = ('folder_name',)
    readonly_fields = ('created_at',)
    exclude = ('created_by_id', 'created_by_username', 'created_at')
    actions = ['delete_selected']

    def changelist_view(self, request, extra_context=None):
        app_label = self.model._meta.app_label
        subject_slug = app_label.split('.')[-1]

        images_dir = os.path.join(settings.BASE_DIR, 'subject', subject_slug, 'media', 'images')
        images_list = []
        if os.path.exists(images_dir):
            files = [f for f in os.listdir(images_dir) if os.path.isfile(os.path.join(images_dir, f))]
            files.sort(key=lambda f: os.path.getmtime(os.path.join(images_dir, f)), reverse=True)
            images_list = files[:10]

        if extra_context is None:
            extra_context = {}
        extra_context['subject_slug'] = subject_slug
        extra_context['images_list'] = images_list
        extra_context['has_sidebar'] = True

        return super().changelist_view(request, extra_context=extra_context)

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by_id = request.user.id
            obj.created_by_username = request.user.username
        super().save_model(request, obj, form, change)

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if request.user.is_superuser:
            return qs
        if request.user.groups.filter(name='Астрономия (admin)').exists():
            return qs
        if request.user.groups.filter(name='Астрономия (creator)').exists():
            return qs.filter(created_by_id=request.user.id)
        return qs.none()

    def has_change_permission(self, request, obj=None):
        if request.user.is_superuser:
            return True
        if request.user.groups.filter(name='Астрономия (admin)').exists():
            return True
        if obj is not None and request.user.groups.filter(name='Астрономия (creator)').exists():
            return obj.created_by_id == request.user.id
        return False

    def has_delete_permission(self, request, obj=None):
        if request.user.is_superuser:
            return True
        if request.user.groups.filter(name='Астрономия (admin)').exists():
            return True
        if obj is not None and request.user.groups.filter(name='Астрономия (creator)').exists():
            return obj.created_by_id == request.user.id
        return False

    def detail_link(self, obj):
        url = reverse('collection_detail', args=['astronomy', obj.pk])
        return format_html('<a href="{}">📄 Детали</a>', url)
    detail_link.short_description = 'Подробнее'


# ------------------------------------------------------------
# TopicAdmin
# ------------------------------------------------------------
@admin.register(Topic, site=admin_site_astronomy)
class TopicAdmin(MPTTModelAdmin):
    list_display = ('name', 'slug')
    prepopulated_fields = {'slug': ('name',)}
    fields = ('name', 'slug', 'parent', 'order')

    def changelist_view(self, request, extra_context=None):
        app_label = self.model._meta.app_label
        subject_slug = app_label.split('.')[-1]

        images_dir = os.path.join(settings.BASE_DIR, 'subject', subject_slug, 'media', 'images')
        images_list = []
        if os.path.exists(images_dir):
            files = [f for f in os.listdir(images_dir) if os.path.isfile(os.path.join(images_dir, f))]
            files.sort(key=lambda f: os.path.getmtime(os.path.join(images_dir, f)), reverse=True)
            images_list = files[:10]

        if extra_context is None:
            extra_context = {}
        extra_context['subject_slug'] = subject_slug
        extra_context['images_list'] = images_list
        extra_context['has_sidebar'] = True

        return super().changelist_view(request, extra_context=extra_context)