from django.contrib import admin
from django.contrib.auth.admin import UserAdmin, GroupAdmin
from django.contrib.auth.models import User, Group
from .models import Subject, Profile, SupportMessage

# ------------------------------------------------------------
# Перерегистрируем стандартные User и Group
# ------------------------------------------------------------
admin.site.unregister(User)
admin.site.unregister(Group)
class UserInline(admin.TabularInline):
    model = User.groups.through
    extra = 1
    
@admin.register(User)
class CustomUserAdmin(UserAdmin):
    pass

@admin.register(Group)
class CustomGroupAdmin(GroupAdmin):
    inlines = [UserInline]


# ------------------------------------------------------------
# Profile
# ------------------------------------------------------------
@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'get_full_name', 'school', 'city', 'grade', 'is_teacher', 'show_stats')
    list_filter = ('is_teacher', 'show_stats', 'grade', 'city')
    search_fields = ('user__username', 'user__first_name', 'user__last_name', 'school', 'city')

    def get_full_name(self, obj):
        return obj.user.get_full_name() or obj.user.username
    get_full_name.short_description = 'Имя'

    fieldsets = (
        ('Основное', {
            'fields': ('user', 'avatar', 'school', 'city', 'grade')
        }),
        ('Настройки', {
            'fields': ('favorite_subject', 'is_teacher', 'show_stats', 'timezone_offset')
        }),
        ('Данные', {
            'fields': ('weekly_olympiads', 'solved_tasks')
        }),
    )
    readonly_fields = ('weekly_olympiads', 'solved_tasks')


# ------------------------------------------------------------
# Subject (Предметы)
# ------------------------------------------------------------
@admin.register(Subject)
class SubjectAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'color')
    prepopulated_fields = {'slug': ('name',)}

@admin.register(SupportMessage)
class SupportMessageAdmin(admin.ModelAdmin):
    list_display = ('user_id', 'text_preview', 'is_from_user', 'timestamp', 'admin_replied')
    list_filter = ('is_from_user', 'admin_replied', 'timestamp')
    search_fields = ('user_id', 'text')
    ordering = ('-timestamp',)

    def text_preview(self, obj):
        return obj.text[:50] + '...' if len(obj.text) > 50 else obj.text
    text_preview.short_description = 'Текст'