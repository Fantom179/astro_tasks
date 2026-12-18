from django.db import models
from django.conf import settings
from django.utils.text import slugify
from mptt.models import MPTTModel, TreeForeignKey
import os
import re
import shutil
from django.db.models.signals import pre_delete
from django.dispatch import receiver

class Collection(models.Model):
    OLYMPIAD_CHOICES = [
        ('vseros', 'ВсОШ'),
        ('mao', 'МАО'),
        ('spbao', 'СПбАО'),
        ('iao', 'IAO'),
        ('rozsha', 'РОЗШАО'),
        ('owao', 'OWAO'),
    ]
    STAGE_CHOICES = [
        ('munic', 'Муниципальный'),
        ('reg', 'Региональный'),
        ('final', 'Заключительный'),
    ]
    TYPE_CHOICES = [
        ('teor', 'Теоретический'),
        ('prac', 'Практический'),
        ('blitz', 'Блиц'),
        ('obs', 'Наблюдательный'),
    ]
    current_year = 2026
    YEAR_CHOICES = [(f"{y}/{y+1}", f"{y}/{y+1}") for y in range(current_year-1, 1999, -1)]
    GRADE_CHOICES = [(9, '9'), (10, '10'), (11, '11')]

    olympiad = models.CharField(max_length=20, choices=OLYMPIAD_CHOICES, verbose_name='Олимпиада')
    stage = models.CharField(max_length=20, choices=STAGE_CHOICES, verbose_name='Этап (уровень)')
    type = models.CharField(max_length=10, choices=TYPE_CHOICES, default='teor', verbose_name='Тип этапа (вид тура)')
    year = models.CharField(max_length=9, choices=YEAR_CHOICES, verbose_name='Год')
    grade = models.IntegerField(choices=GRADE_CHOICES, verbose_name='Класс')
    task_count = models.PositiveSmallIntegerField(verbose_name='Количество задач')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Дата создания')
    created_by_id = models.IntegerField(null=True, blank=True, verbose_name='ID создателя')
    created_by_username = models.CharField(max_length=150, blank=True, verbose_name='Создатель')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='Дата создания')    

    class Meta:
        verbose_name = 'Сборник'
        verbose_name_plural = '1. Сборники'
        ordering = ['-created_at']

    def __str__(self):
        return self.folder_name

    @property
    def folder_name(self):
        return f"{self.olympiad}_{self.stage}_{self.type}_{self.year.replace('/', '_')}_{self.grade}"

    def get_folder_path(self):
        return os.path.join(settings.BASE_DIR, 'subject', 'biology', 'media', 'collections', self.folder_name)

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        collection_path = self.get_folder_path()
        if not os.path.exists(collection_path):
            os.makedirs(collection_path)
        for i in range(1, self.task_count + 1):
            task_folder = os.path.join(collection_path, f'task_{i}')
            if not os.path.exists(task_folder):
                os.makedirs(task_folder)
            Task.objects.get_or_create(collection=self, number=i)


class Topic(MPTTModel):
    name = models.CharField(max_length=200, verbose_name='Название темы')
    slug = models.SlugField(max_length=200, unique=True, blank=True)
    parent = TreeForeignKey(
        'self',
        on_delete=models.CASCADE,
        null=True, blank=True,
        related_name='children',
        verbose_name='Родительская тема'
    )
    order = models.PositiveIntegerField(null=True, blank=True, verbose_name='Порядок внутри родителя')

    class MPTTMeta:
        order_insertion_by = ['order']

    class Meta:
        verbose_name = 'Тема'
        verbose_name_plural = '3. Темы'
        ordering = ['parent__id', 'order']

    def __str__(self):
        return self.name

    def get_full_code(self):
        if self.parent:
            return f"{self.parent.get_full_code()}.{self.order}"
        return str(self.order)

    def save(self, *args, **kwargs):
        match = re.match(r'^(\d+(\.\d+)?)\s+(.*)$', self.name)
        if match:
            number = match.group(1)
            parts = number.split('.')
            if len(parts) == 1:
                self.parent = None
                self.order = int(parts[0])
            else:
                parent_number = parts[0]
                child_order = int(parts[1])
                try:
                    parent_topic = Topic.objects.get(parent__isnull=True, order=int(parent_number))
                except Topic.DoesNotExist:
                    raise ValueError(f"Родительская тема с номером {parent_number} не найдена.")
                self.parent = parent_topic
                self.order = child_order

        if not self.slug:
            base_slug = slugify(self.name)
            slug = base_slug
            counter = 1
            while Topic.objects.filter(slug=slug).exists():
                slug = f"{base_slug}-{counter}"
                counter += 1
            self.slug = slug

        super().save(*args, **kwargs)


class Task(models.Model):
    collection = models.ForeignKey(Collection, on_delete=models.CASCADE, related_name='tasks')
    number = models.PositiveSmallIntegerField(verbose_name='Номер задачи')
    topics = models.ManyToManyField(Topic, blank=True, verbose_name='Темы')

    class Meta:
        verbose_name = 'Задача'
        verbose_name_plural = 'Задачи'
        unique_together = ('collection', 'number')

    def __str__(self):
        return f"{self.collection.folder_name} задача {self.number}"

def get_image_upload_path(instance, filename):
    app_label = instance._meta.app_label 
    return f'../subject/{app_label}/media/images/{filename}'

# Сигнал для удаления папки сборника при удалении записи
@receiver(pre_delete, sender=Collection)
def delete_collection_folder(sender, instance, **kwargs):
    folder_path = instance.get_folder_path()
    if os.path.exists(folder_path):
        shutil.rmtree(folder_path)