import os
import re
import django

# Настраиваем Django для работы скрипта
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'astro_site.settings')
django.setup()

from django.conf import settings

def import_subject(subject_slug):
    print(f"\n--- Импорт предмета: {subject_slug} ---")
    try:
        models = __import__(f'subject.{subject_slug}.models', fromlist=['Collection', 'Task'])
    except ImportError:
        print(f"Ошибка: приложение subject.{subject_slug} не найдено")
        return

    Collection = models.Collection
    Task = models.Task

    # Путь к папке с коллекциями (работает и на Windows, и на Linux)
    base_dir = os.path.join(settings.BASE_DIR, 'subject', subject_slug, 'media', 'collections')
    
    if not os.path.exists(base_dir):
        print(f"Папка {base_dir} не существует, пропускаем.")
        return

    for folder_name in os.listdir(base_dir):
        folder_path = os.path.join(base_dir, folder_name)
        if not os.path.isdir(folder_path):
            continue

        # Парсим название папки (например: vseros_munic_teor_2023_2024_9)
        match = re.match(r'(\w+)_(\w+)_(\w+)_(\d+_\d+)_(\d+)', folder_name)
        if not match:
            print(f"Пропуск {folder_name}: неверный формат")
            continue

        olympiad, stage, type_, year_str, grade = match.groups()
        year = year_str.replace('_', '/')

        # Создаем или получаем сборник
        collection, created = Collection.objects.get_or_create(
            olympiad=olympiad,
            stage=stage,
            type=type_,
            year=year,
            grade=int(grade),
            defaults={'task_count': 0}
        )

        if created:
            print(f"Создан сборник: {folder_name}")
        else:
            print(f"Сборник уже существует: {folder_name}")

        # Считаем и создаем задачи
        tasks_count = 0
        for task_folder in os.listdir(folder_path):
            task_match = re.match(r'task_(\d+)', task_folder)
            if task_match:
                task_num = int(task_match.group(1))
                Task.objects.get_or_create(collection=collection, number=task_num)
                tasks_count += 1

        if tasks_count > 0:
            collection.task_count = tasks_count
            collection.save()
            print(f"  -> Добавлено задач: {tasks_count}")

if __name__ == '__main__':
    subjects = ['astronomy', 'biology', 'physics', 'geography']
    for subj in subjects:
        import_subject(subj)
    print("\nИмпорт успешно завершен!")