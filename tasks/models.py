from django.db.models.signals import m2m_changed
from django.db import models
from django.contrib.auth.models import User, Group
from django.db.models.signals import post_save
from django.dispatch import receiver

class Subject(models.Model):
    name = models.CharField(max_length=100, verbose_name='Название предмета')
    slug = models.SlugField(max_length=100, unique=True)
    description = models.TextField(blank=True, verbose_name='Описание')
    color = models.CharField(max_length=20, default='#007bff', verbose_name='Цвет кнопки')

    class Meta:
        verbose_name = 'Предмет'
        verbose_name_plural = 'Предметы'

    def __str__(self):
        return self.name


class Profile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    weekly_olympiads = models.JSONField(default=dict, blank=True, verbose_name='Олимпиады по дням')
    solved_tasks = models.JSONField(default=dict, blank=True, verbose_name='Решённые задачи')

    # Новые поля для профиля
    avatar = models.ImageField(upload_to='avatars/', blank=True, null=True, verbose_name='Аватар')
    school = models.CharField(max_length=200, blank=True, verbose_name='Школа')
    city = models.CharField(max_length=100, blank=True, verbose_name='Город')
    grade = models.PositiveSmallIntegerField(blank=True, null=True, verbose_name='Класс')
    favorite_subject = models.CharField(max_length=50, blank=True, verbose_name='Любимый предмет')
    is_teacher = models.BooleanField(default=False, verbose_name='Учитель')
    show_stats = models.BooleanField(default=True, verbose_name='Показывать статистику другим')
    timezone_offset = models.SmallIntegerField(
        default=0,
        choices=[(i, f"{i:+d} ч от МСК") for i in range(-5, 10)],
        verbose_name='Смещение от МСК'
    )


# Сигналы для автоматического создания/сохранения профиля
@receiver(post_save, sender=User)
def create_user_profile(sender, instance, created, **kwargs):
    if created:
        Profile.objects.create(user=instance)

@receiver(post_save, sender=User)
def save_user_profile(sender, instance, **kwargs):
    instance.profile.save()

@receiver(m2m_changed, sender=User.groups.through)
def set_user_staff_on_group_add(sender, instance, action, reverse, model, pk_set, **kwargs):
    if action == 'post_add':
        groups = instance.groups.all()
        for group in groups:
            if any(suffix in group.name for suffix in ('(admin)', '(creator)', '(staff)')):
                if not instance.is_staff:
                    instance.is_staff = True
                    instance.save(update_fields=['is_staff'])
                break

class SupportMessage(models.Model):
    user_id = models.BigIntegerField(verbose_name='ID пользователя Telegram')
    text = models.TextField(verbose_name='Текст сообщения')
    is_from_user = models.BooleanField(default=True, verbose_name='От пользователя')
    timestamp = models.DateTimeField(auto_now_add=True, verbose_name='Время отправки')
    admin_replied = models.BooleanField(default=False, verbose_name='Администратор ответил')

    class Meta:
        ordering = ['-timestamp']
        verbose_name = 'Сообщение поддержки'
        verbose_name_plural = 'Сообщения поддержки'

    def __str__(self):
        return f'Сообщение от {self.user_id} в {self.timestamp.strftime("%Y-%m-%d %H:%M")}'


class TelegramUser(models.Model):
    user_id = models.BigIntegerField(unique=True, verbose_name='ID пользователя Telegram')
    username = models.CharField(max_length=255, blank=True, null=True, verbose_name='Username')
    first_name = models.CharField(max_length=255, blank=True, null=True, verbose_name='Имя')
    last_name = models.CharField(max_length=255, blank=True, null=True, verbose_name='Фамилия')
    first_seen = models.DateTimeField(auto_now_add=True, verbose_name='Первое обращение')
    last_seen = models.DateTimeField(auto_now=True, verbose_name='Последнее обращение')

    class Meta:
        verbose_name = 'Пользователь Telegram'
        verbose_name_plural = 'Пользователи Telegram'
        ordering = ['-last_seen']

    def __str__(self):
        if self.username:
            return f'@{self.username} ({self.user_id})'
        name = f'{self.first_name or ""} {self.last_name or ""}'.strip()
        return f'{name or "Unknown"} ({self.user_id})'

    def get_display_name(self):
        if self.username:
            return f'@{self.username}'
        name = f'{self.first_name or ""} {self.last_name or ""}'.strip()
        return name or str(self.user_id)