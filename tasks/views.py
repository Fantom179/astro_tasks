import json
import os
import random
import subprocess
import tempfile
import traceback
import zipfile
import shutil
import re
import uuid
import time
import logging
from datetime import datetime, timedelta
from io import BytesIO
from django.views.decorators.clickjacking import xframe_options_exempt

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.http import HttpResponse, JsonResponse, Http404, FileResponse, HttpResponseRedirect
from django.views.decorators.http import require_POST, require_GET
from django.utils import timezone
from django.conf import settings
from django.urls import reverse
from django.contrib.admin.views.decorators import staff_member_required, user_passes_test
from .forms import CustomRegistrationForm, ProfileForm

from .models import Subject, Profile
from django.contrib.auth.models import User
from django.contrib import messages

from .utils import get_anonymous_number
from subject.astronomy.models import Collection as AstroCollection
from subject.biology.models import Collection as BioCollection
from subject.physics.models import Collection as PhysCollection
from subject.geography.models import Collection as GeoCollection
from django.db.models import Min, Max


def task_has_files(task):
    """Проверяет, существуют ли файлы problem.tex или problem.pdf для задачи."""
    collection = task.collection
    app_label = collection._meta.app_label
    subject_part = app_label.split('.')[-1]
    task_folder = os.path.join(
        settings.BASE_DIR, 'subject', subject_part, 'media', 'collections',
        collection.folder_name, f'task_{task.number}'
    )
    tex_path = os.path.join(task_folder, 'problem.tex')
    pdf_path = os.path.join(task_folder, 'problem.pdf')
    return os.path.exists(tex_path) or os.path.exists(pdf_path)
    
def user_can_add_collections(user):
    """Проверяет, может ли пользователь добавлять сборники (админ или создатель хотя бы одного предмета)."""
    if user.is_superuser:
        return True
    if user.is_staff:
        for group in user.groups.all():
            if '(admin)' in group.name or '(creator)' in group.name:
                return True
    return False


def get_subject_models(slug):
    try:
        module_name = f'subject.{slug}'
        module = __import__(module_name, fromlist=['models'])
        return {
            'Collection': module.models.Collection,
            'Task': module.models.Task,
            'Topic': module.models.Topic,
        }
    except ImportError:
        return None

def get_current_subject_models(request):
    slug = request.session.get('current_subject_slug')
    if not slug:
        return None
    return get_subject_models(slug)

def index(request):
    subjects = Subject.objects.all()
    return render(request, 'tasks/index.html', {'subjects': subjects})

def choose_subject(request):
    if request.method == 'POST':
        subject_id = request.POST.get('subject_id')
        if subject_id:
            subject = get_object_or_404(Subject, pk=subject_id)
            request.session['current_subject_id'] = subject.pk
            request.session['current_subject_name'] = subject.name
            request.session['current_subject_slug'] = subject.slug
        return redirect('index')
    # Если GET — просто редирект на главную
    return redirect('index')

def exit_subject(request):
    for key in ['current_subject_id', 'current_subject_name', 'current_subject_slug']:
        request.session.pop(key, None)
    return redirect('index')


logger = logging.getLogger(__name__)
def register(request):
    if request.method == 'POST':
        form = CustomRegistrationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            next_url = request.POST.get('next') or request.GET.get('next') or 'profile'
            return redirect(next_url)
    else:
        form = CustomRegistrationForm()

    return render(request, 'registration/register.html', {'form': form})

def check_email(request):
    email = request.GET.get('email', '')
    exists = User.objects.filter(email=email).exists()
    return JsonResponse({'exists': exists})

@login_required
def profile_view(request):
    profile = request.user.profile
    tab = request.GET.get('tab', 'main')
    subject_slug = request.session.get('current_subject_slug')
    now = timezone.now()
    start_of_week = now - timedelta(days=now.weekday())
    start_of_week = start_of_week.replace(hour=0, minute=0, second=0, microsecond=0)
    user = request.user

    # --- Обработка POST для формы профиля (вкладка settings) ---
    if request.method == 'POST' and 'update_profile' in request.POST:
        form = ProfileForm(request.POST, instance=profile)
        if form.is_valid():
            form.save()
            if request.headers.get('x-requested-with') == 'XMLHttpRequest':
                return JsonResponse({'status': 'ok'})
            messages.success(request, 'Данные профиля обновлены.')
            return redirect('profile')
        else:
            if request.headers.get('x-requested-with') == 'XMLHttpRequest':
                return JsonResponse({'status': 'error', 'errors': form.errors}, status=400)
            messages.error(request, 'Исправьте ошибки в форме.')
    else:
        form = ProfileForm(instance=profile)

    # --- Подготовка данных для вкладки "Мои достижения" ---
    total_solved = 0
    weekly_solved = 0
    total_added_collections = 0
    weekly_added_collections = 0

    if subject_slug:
        solved_by_subject = profile.solved_tasks if isinstance(profile.solved_tasks, dict) else {}
        raw_tasks = solved_by_subject.get(subject_slug, [])
        # Только задачи из олимпиады (from_olympiad == True)
        olympiad_tasks = [t for t in raw_tasks if t.get('from_olympiad') is True]
        total_solved = len(olympiad_tasks)
        # За неделю (последние 7 дней)
        now = timezone.now()
        start_of_week = now - timedelta(days=now.weekday())  # 0 = понедельник
        start_of_week = start_of_week.replace(hour=0, minute=0, second=0, microsecond=0)
        weekly_solved = 0
        for t in olympiad_tasks:
            solved_at = t.get('solved_at')
            if solved_at:
                try:
                    dt = datetime.fromisoformat(solved_at)
                    if dt >= start_of_week:
                        weekly_solved += 1
                except (ValueError, TypeError):
                    pass

    # Сборники, добавленные пользователем (для суперпользователя)
    if user.is_superuser:
        total_added_collections = (
            AstroCollection.objects.filter(created_by_id=user.id).count() +
            BioCollection.objects.filter(created_by_id=user.id).count() +
            PhysCollection.objects.filter(created_by_id=user.id).count() +
            GeoCollection.objects.filter(created_by_id=user.id).count()
        )
        weekly_added_collections = (
            AstroCollection.objects.filter(created_by_id=user.id, created_at__gte=start_of_week).count() +
            BioCollection.objects.filter(created_by_id=user.id, created_at__gte=start_of_week).count() +
            PhysCollection.objects.filter(created_by_id=user.id, created_at__gte=start_of_week).count() +
            GeoCollection.objects.filter(created_by_id=user.id, created_at__gte=start_of_week).count()
        )

    # --- Таблица всех пользователей (рейтинг) ---
    all_users = User.objects.all()
    users_stats = []
    for u in all_users:
        p = u.profile
        solved_by_subject = p.solved_tasks if isinstance(p.solved_tasks, dict) else {}
        raw_tasks = solved_by_subject.get(subject_slug, [])
        olympiad_tasks = [t for t in raw_tasks if t.get('from_olympiad') is True]
        total_solved_user = len(olympiad_tasks)
        week_ago = timezone.now() - timedelta(days=7)
        weekly_solved_user = 0
        for t in olympiad_tasks:
            solved_at = t.get('solved_at')
            if solved_at:
                try:
                    dt = datetime.fromisoformat(solved_at)
                    if dt >= week_ago:
                        weekly_solved_user += 1
                except (ValueError, TypeError):
                    pass

        can_add = user_can_add_collections(u)
        total_collections = None
        weekly_collections = None
        if can_add:
            total_collections = (
                AstroCollection.objects.filter(created_by_id=u.id).count() +
                BioCollection.objects.filter(created_by_id=u.id).count() +
                PhysCollection.objects.filter(created_by_id=u.id).count() +
                GeoCollection.objects.filter(created_by_id=u.id).count()
            )
            week_ago = timezone.now() - timedelta(days=7)
            weekly_collections = (
                AstroCollection.objects.filter(created_by_id=u.id, created_at__gte=week_ago).count() +
                BioCollection.objects.filter(created_by_id=u.id, created_at__gte=week_ago).count() +
                PhysCollection.objects.filter(created_by_id=u.id, created_at__gte=week_ago).count() +
                GeoCollection.objects.filter(created_by_id=u.id, created_at__gte=week_ago).count()
            )
        show_stats_user = p.show_stats
        if p.show_stats:
            display_name = u.get_full_name() or u.username
        else:
            display_name = get_anonymous_number(u.id)
            show_stats_user = p.show_stats
            total_solved_user = 0
            weekly_solved_user = 0
            total_collections = None
            weekly_collections = None
            can_add = False

        users_stats.append({
            'display_name': display_name,
            'total_solved': total_solved_user,
            'weekly_solved': weekly_solved_user,
            'total_collections': total_collections,
            'weekly_collections': weekly_collections,
            'can_add_collections': can_add,
            'is_superuser': u.is_superuser,
            'show_stats': show_stats_user, 
        })

    users_stats.sort(key=lambda x: x['total_solved'], reverse=True)

    can_add_current = user_can_add_collections(user)

    # --- Данные для вкладки "Настройки олимпиады" (tab=olympiad) ---
    olympiad_data = {}
    if tab == 'olympiad':
        day_choices = [
            ('mon', 'Понедельник'), ('tue', 'Вторник'), ('wed', 'Среда'),
            ('thu', 'Четверг'), ('fri', 'Пятница'), ('sat', 'Суббота'), ('sun', 'Воскресенье')
        ]
        hour_choices = [(f"{h:02d}", f"{h:02d}") for h in range(0, 24)]
        minute_choices = [('00', '00'), ('30', '30')]

        subject_models = get_current_subject_models(request)
        if subject_models:
            Collection = subject_models['Collection']
            Topic = subject_models['Topic']
            olympiad_choices = Collection.OLYMPIAD_CHOICES
            stage_choices = Collection.STAGE_CHOICES
            type_choices = Collection.TYPE_CHOICES
            grade_choices = Collection.GRADE_CHOICES
            topics_tree = Topic.objects.filter(parent__isnull=True).prefetch_related('children')
        else:
            olympiad_choices = []
            stage_choices = []
            type_choices = []
            grade_choices = []
            topics_tree = []

        weekly_by_subject = profile.weekly_olympiads if isinstance(profile.weekly_olympiads, dict) else {}
        weekly_data = weekly_by_subject.get(subject_slug, {})

        solved_by_subject = profile.solved_tasks if isinstance(profile.solved_tasks, dict) else {}
        raw_tasks = solved_by_subject.get(subject_slug, [])
        tasks_for_js = []
        for task in raw_tasks:
            if isinstance(task, dict):
                tasks_for_js.append({'collection_id': task.get('collection_id'), 'number': task.get('number')})
        solved_tasks_json = json.dumps(tasks_for_js)

        if subject_models:
            Collection = subject_models['Collection']
            Task = subject_models['Task']
            collections = Collection.objects.all().order_by('olympiad', 'stage', 'type', 'year', 'grade')
            collections_list = [{'id': c.id, 'name': c.folder_name} for c in collections]
            tasks_by_collection = {}
            max_task_count = 0
            for coll in collections:
                task_numbers = list(Task.objects.filter(collection=coll).values_list('number', flat=True))
                tasks_by_collection[coll.id] = task_numbers
                if task_numbers and max(task_numbers) > max_task_count:
                    max_task_count = max(task_numbers)
            collections_json = json.dumps(collections_list)
            tasks_by_collection_json = json.dumps(tasks_by_collection)
        else:
            collections_json = '[]'
            tasks_by_collection_json = '{}'
            max_task_count = 0

        topics_tree_data = []
        for root in topics_tree:
            topics_tree_data.append({
                'root': root,
                'children': root.children.all()
            })

        olympiad_data = {
            'day_choices': day_choices,
            'hour_choices': hour_choices,
            'minute_choices': minute_choices,
            'olympiad_choices': olympiad_choices,
            'stage_choices': stage_choices,
            'type_choices': type_choices,
            'grade_choices': grade_choices,
            'topics_tree': topics_tree_data,
            'weekly_data': weekly_data,
            'collections_json': collections_json,
            'tasks_by_collection_json': tasks_by_collection_json,
            'max_task_count': max_task_count,
            'solved_tasks_json': solved_tasks_json,
        }

    # --- Формируем контекст ---
    context = {
        'profile': profile,
        'user': user,
        'subject_slug': subject_slug,
        'tab': tab,
        'form': form,
        'total_solved': total_solved,
        'weekly_solved': weekly_solved,
        'total_added_collections': total_added_collections,
        'weekly_added_collections': weekly_added_collections,
        'users_stats': users_stats,
        'show_stats': profile.show_stats,
        'date_joined': user.date_joined,
        'last_login': user.last_login,
        'can_add_collections': can_add_current,
    }

    if tab == 'olympiad':
        context.update(olympiad_data)

    # --- Проверка доступа к админке предмета ---
    admin_url = None
    if user.is_superuser:
        admin_url = f'/admin/{subject_slug}/' if subject_slug else '/admin/'
    elif user.is_staff and subject_slug:
        subject_name = request.session.get('current_subject_name')
        if subject_name:
            group_names = [f'{subject_name} (admin)', f'{subject_name} (creator)', f'{subject_name} (staff)']
            if user.groups.filter(name__in=group_names).exists():
                admin_url = f'/admin/{subject_slug}/'

    context['admin_url'] = admin_url

    return render(request, 'tasks/profile.html', context)


# tasks/views.py

# ... остальные импорты ...

@login_required
def profile_edit(request):
    profile = request.user.profile
    subject_slug = request.session.get('current_subject_slug')
    if not subject_slug:
        return redirect('choose_subject')

    DAY_CHOICES = [
        ('mon', 'Понедельник'), ('tue', 'Вторник'), ('wed', 'Среда'),
        ('thu', 'Четверг'), ('fri', 'Пятница'), ('sat', 'Суббота'), ('sun', 'Воскресенье')
    ]
    hour_choices = [(f"{h:02d}", f"{h:02d}") for h in range(0, 24)]
    minute_choices = [('00', '00'), ('30', '30')]
    DURATION_CHOICES = [(f"{i/2:.1f}", f"{i/2} ч") for i in range(1, 9)]

    # --- Обработка POST (сохранение настроек) ---
    if request.method == 'POST':
        weekly_by_subject = profile.weekly_olympiads if isinstance(profile.weekly_olympiads, dict) else {}
        new_weekly = {}
        for day_code, _ in DAY_CHOICES:
            enabled = request.POST.get(f'day_{day_code}_enabled')
            if enabled:
                olympiads = request.POST.getlist(f'day_{day_code}_olympiads')
                stages = request.POST.getlist(f'day_{day_code}_stages')
                types = request.POST.getlist(f'day_{day_code}_types')
                grades = request.POST.getlist(f'day_{day_code}_grades')
                topics = request.POST.getlist(f'day_{day_code}_topics')
                tasks_count = request.POST.get(f'day_{day_code}_tasks_count', '5')
                hour = request.POST.get(f'day_{day_code}_hour', '12')
                minute = request.POST.get(f'day_{day_code}_minute', '00')
                time = f"{hour}:{minute}"
                hours = request.POST.get(f'day_{day_code}_duration_hours', '3')
                minutes = request.POST.get(f'day_{day_code}_duration_minutes', '0')
                duration = float(hours) + float(minutes) / 60
                exclude_solved = request.POST.get(f'day_{day_code}_exclude_solved') == 'on'
                new_weekly[day_code] = {
                    'olympiads': olympiads,
                    'stages': stages,
                    'types': types,
                    'grades': [int(g) for g in grades],
                    'topics': [int(t) for t in topics],
                    'tasks_count': tasks_count if tasks_count != 'all' else 'all',
                    'time': time,
                    'duration': float(duration),
                    'exclude_solved': exclude_solved,
                }
        weekly_by_subject[subject_slug] = new_weekly
        profile.weekly_olympiads = weekly_by_subject

        # --- Сохранение решённых задач (без изменений) ---
        solved_json = request.POST.get('solved_tasks', '[]')
        try:
            incoming_tasks = json.loads(solved_json)
            incoming_ids = {
                (item['collection_id'], item['number'])
                for item in incoming_tasks
                if isinstance(item, dict) and 'collection_id' in item and 'number' in item
            }
            solved_by_subject = profile.solved_tasks if isinstance(profile.solved_tasks, dict) else {}
            current_tasks = solved_by_subject.get(subject_slug, [])
            now_str = timezone.now().isoformat()
            updated_tasks = []
            for task in current_tasks:
                key = (task.get('collection_id'), task.get('number'))
                if key in incoming_ids:
                    task['solved_at'] = now_str
                    if 'from_olympiad' not in task:
                        task['from_olympiad'] = False
                    updated_tasks.append(task)
            existing_ids = {(t.get('collection_id'), t.get('number')) for t in updated_tasks}
            for item in incoming_tasks:
                if not isinstance(item, dict):
                    continue
                key = (item['collection_id'], item['number'])
                if key not in existing_ids:
                    updated_tasks.append({
                        'collection_id': item['collection_id'],
                        'number': item['number'],
                        'solved_at': now_str,
                        'from_olympiad': False
                    })
            solved_by_subject[subject_slug] = updated_tasks
            profile.solved_tasks = solved_by_subject
        except json.JSONDecodeError:
            pass

        profile.save()

        if request.headers.get('x-requested-with') == 'XMLHttpRequest':
            return JsonResponse({'status': 'ok'})

        next_url = request.POST.get('next') or request.GET.get('next') or 'profile'
        return redirect(next_url)

    # --- GET: полный контекст для шаблона ---
    subject_models = get_current_subject_models(request)
    if subject_models:
        Collection = subject_models['Collection']
        Topic = subject_models['Topic']
        Task = subject_models['Task']
        olympiad_choices = Collection.OLYMPIAD_CHOICES
        stage_choices = Collection.STAGE_CHOICES
        type_choices = Collection.TYPE_CHOICES
        grade_choices = Collection.GRADE_CHOICES
        topics_tree = Topic.objects.filter(parent__isnull=True).prefetch_related('children')
        collections = Collection.objects.all().order_by('olympiad', 'stage', 'type', 'year', 'grade')
        collections_list = [{'id': c.id, 'name': c.folder_name} for c in collections]
        tasks_by_collection = {}
        max_task_count = 0
        for coll in collections:
            task_numbers = list(Task.objects.filter(collection=coll).values_list('number', flat=True))
            tasks_by_collection[coll.id] = task_numbers
            if task_numbers and max(task_numbers) > max_task_count:
                max_task_count = max(task_numbers)
        collections_json = json.dumps(collections_list)
        tasks_by_collection_json = json.dumps(tasks_by_collection)

        solved_by_subject = profile.solved_tasks if isinstance(profile.solved_tasks, dict) else {}
        raw_tasks = solved_by_subject.get(subject_slug, [])
        tasks_for_js = []
        for task in raw_tasks:
            if isinstance(task, dict):
                tasks_for_js.append({'collection_id': task.get('collection_id'), 'number': task.get('number')})
        solved_tasks_json = json.dumps(tasks_for_js)

        weekly_by_subject = profile.weekly_olympiads if isinstance(profile.weekly_olympiads, dict) else {}
        weekly_data = weekly_by_subject.get(subject_slug, {})
    else:
        olympiad_choices = []
        stage_choices = []
        type_choices = []
        grade_choices = []
        topics_tree = []
        collections_json = '[]'
        tasks_by_collection_json = '{}'
        max_task_count = 0
        solved_tasks_json = '[]'
        weekly_data = {}

    topics_tree_data = []
    for root in topics_tree:
        topics_tree_data.append({
            'root': root,
            'children': root.children.all()
        })

    context = {
        'day_choices': DAY_CHOICES,
        'hour_choices': hour_choices,
        'minute_choices': minute_choices,
        'duration_choices': DURATION_CHOICES,
        'weekly_data': weekly_data,
        'olympiad_choices': olympiad_choices,
        'stage_choices': stage_choices,
        'type_choices': type_choices,
        'grade_choices': grade_choices,
        'topics_tree': topics_tree_data,
        'collections_json': collections_json,
        'tasks_by_collection_json': tasks_by_collection_json,
        'max_task_count': max_task_count,
        'solved_tasks_json': solved_tasks_json,
        'subject_slug': subject_slug,
    }
    return render(request, 'tasks/profile_edit_content.html', context)

@login_required
def profile_settings(request):
    user = request.user
    if request.method == 'POST':
        if 'save_name' in request.POST:
            user.first_name = request.POST.get('first_name', user.first_name)
            user.save()
            return redirect('profile')
        elif 'change_password' in request.POST:
            from django.contrib.auth.forms import PasswordChangeForm
            form = PasswordChangeForm(user, request.POST)
            if form.is_valid():
                form.save()
                return redirect('profile')
    return render(request, 'tasks/profile_settings.html', {'user': user})

@login_required
@require_POST
def delete_account(request):
    user = request.user
    user.delete()
    logout(request)
    return redirect('index')

def search_tasks(request):
    subject_models = get_current_subject_models(request)
    if not subject_models:
        return HttpResponse("Выберите предмет", status=400)
    Collection = subject_models['Collection']
    Task = subject_models['Task']
    Topic = subject_models['Topic']
    subject_slug = request.session.get('current_subject_slug', '')

    show_table = request.GET.get('table') == '1'

    # Таблица доступна только для астрономии
    if show_table and subject_slug != 'astronomy':
        return redirect('search_tasks')

    if show_table:
        # --- Построение олимпиадной таблицы ---
        olympiad_codes = ['vseros', 'mao', 'spbao']
        grades = [9, 10, 11]
        stages = ['reg', 'final']
        types = ['teor', 'prac']

        collections = Collection.objects.all()
        data = {}
        for coll in collections:
            olympiad = coll.olympiad
            grade = coll.grade
            stage = coll.stage
            type_ = coll.type
            year = coll.year
            if olympiad not in data:
                data[olympiad] = {}
            if grade not in data[olympiad]:
                data[olympiad][grade] = {}
            if stage not in data[olympiad][grade]:
                data[olympiad][grade][stage] = {'types': set(), 'years_by_type': {}}
            data[olympiad][grade][stage]['types'].add(type_)
            if type_ not in data[olympiad][grade][stage]['years_by_type']:
                data[olympiad][grade][stage]['years_by_type'][type_] = []
            data[olympiad][grade][stage]['years_by_type'][type_].append(year)

        # Заполняем пропуски и вычисляем диапазоны лет для каждого типа
        for olympiad in olympiad_codes:
            for grade in grades:
                for stage in stages:
                    if olympiad not in data:
                        data[olympiad] = {}
                    if grade not in data[olympiad]:
                        data[olympiad][grade] = {}
                    if stage not in data[olympiad][grade]:
                        data[olympiad][grade][stage] = {'types': set(), 'years_by_type': {}}
                    cell = data[olympiad][grade][stage]
                    for type_ in types:
                        years = cell['years_by_type'].get(type_, [])
                        if years:
                            sorted_years = sorted(years, key=lambda y: int(y.split('/')[0]))
                            first_year = sorted_years[0].split('/')[0]
                            last_year = sorted_years[-1].split('/')[0]
                            cell['years_by_type'][type_] = {
                                'years': sorted_years,
                                'first_year': first_year,
                                'last_year': last_year
                            }
                        else:
                            cell['years_by_type'][type_] = {
                                'years': [],
                                'first_year': None,
                                'last_year': None
                            }

        # --- ОБЪЕДИНЯЕМ ЭТАПЫ ДЛЯ МАО И СПбАО ---
        for olympiad in ['mao', 'spbao']:
            if olympiad in data:
                for grade in grades:
                    combined_types = set()
                    combined_years_by_type = {}  # type -> list of years
                    for stage in stages:
                        cell = data[olympiad][grade].get(stage, {'types': set(), 'years_by_type': {}})
                        for type_ in cell.get('types', []):
                            combined_types.add(type_)
                            year_data = cell.get('years_by_type', {}).get(type_, [])
                            # year_data может быть списком (исходные данные) или словарем (если уже обработано)
                            if isinstance(year_data, dict):
                                years = year_data.get('years', [])
                            else:
                                years = year_data
                            if type_ not in combined_years_by_type:
                                combined_years_by_type[type_] = []
                            combined_years_by_type[type_].extend(years)
                    # Создаём новый словарь для этапа 'final'
                    new_years_by_type = {}
                    for type_, years in combined_years_by_type.items():
                        if years:
                            sorted_years = sorted(years, key=lambda y: int(y.split('/')[0]))
                            first_year = sorted_years[0].split('/')[0]
                            last_year = sorted_years[-1].split('/')[0]
                            new_years_by_type[type_] = {
                                'years': sorted_years,
                                'first_year': first_year,
                                'last_year': last_year
                            }
                        else:
                            new_years_by_type[type_] = {
                                'years': [],
                                'first_year': None,
                                'last_year': None
                            }
                    new_cell = {'types': combined_types, 'years_by_type': new_years_by_type}
                    # Заменяем данные для этого класса только этапом 'final'
                    data[olympiad][grade] = {'final': new_cell}

        # Определяем этапы для каждой олимпиады
        olympiad_stages = {}
        for olympiad in olympiad_codes:
            stages_present = set()
            for grade in grades:
                if olympiad in data:
                    for stage in data[olympiad][grade].keys():
                        cell = data[olympiad][grade][stage]
                        if cell.get('types'):
                            stages_present.add(stage)
            if olympiad in ['mao', 'spbao']:
                olympiad_stages[olympiad] = ['final']  # всегда один столбец
            else:
                olympiad_stages[olympiad] = sorted(stages_present) if stages_present else stages

        # Принудительно порядок для ВсОШ
        if 'vseros' in olympiad_stages:
            olympiad_stages['vseros'] = ['reg', 'final']

        olympiad_names = dict(Collection.OLYMPIAD_CHOICES)
        stage_names = dict(Collection.STAGE_CHOICES)
        type_names = dict(Collection.TYPE_CHOICES)

        context = {
            'show_table': True,
            'olympiad_codes': olympiad_codes,
            'grades': grades,
            'olympiad_stages': olympiad_stages,
            'types': types,
            'data': data,
            'olympiad_names': olympiad_names,
            'stage_names': stage_names,
            'type_names': type_names,
            'subject_slug': subject_slug,
        }
        return render(request, 'tasks/search.html', context)

    # --- Обычный поиск (show_table = False) ---
    selected_olympiad = request.GET.get('olympiad', '')
    selected_stage = request.GET.get('stage', '')
    selected_type = request.GET.get('type', '')
    selected_year = request.GET.get('year', '')
    selected_grade = request.GET.get('grade', '')
    selected_topics = request.GET.getlist('topics')
    is_ajax = request.GET.get('ajax') == '1'
    offset = int(request.GET.get('offset', 0))
    limit = 100

    # Базовый queryset с фильтрацией
    qs = Task.objects.select_related('collection').all()
    if selected_olympiad:
        qs = qs.filter(collection__olympiad=selected_olympiad)
    if selected_stage:
        qs = qs.filter(collection__stage=selected_stage)
    if selected_type:
        qs = qs.filter(collection__type=selected_type)
    if selected_year:
        qs = qs.filter(collection__year=selected_year)
    if selected_grade:
        qs = qs.filter(collection__grade=selected_grade)
    if selected_topics:
        qs = qs.filter(topics__id__in=selected_topics).distinct()

    total_count = qs.count()
    tasks = qs[offset:offset + limit]

    # Формируем результаты
    results = []
    for task in tasks:
        collection = task.collection
        folder_name = collection.folder_name
        number = task.number
        app_label = collection._meta.app_label
        subject_part = app_label.split('.')[-1]
        task_folder = os.path.join(settings.BASE_DIR, 'subject', subject_part, 'media', 'collections', folder_name, f'task_{number}')
        tex_exists = os.path.exists(os.path.join(task_folder, 'problem.tex'))
        pdf_exists = os.path.exists(os.path.join(task_folder, 'problem.pdf'))
        tex_url = reverse('download_collection_file', args=[subject_part, folder_name, number, 'problem.tex']) if tex_exists else None
        pdf_url = reverse('download_collection_file', args=[subject_part, folder_name, number, 'problem.pdf']) if pdf_exists else None
        results.append({
            'collection_name': collection.folder_name,
            'task_number': number,
            'topics': list(task.topics.all()),
            'problem_tex_url': tex_url,
            'problem_pdf_url': pdf_url,
        })

    # Если AJAX-запрос – возвращаем JSON с HTML-фрагментом и флагом has_more
    if is_ajax:
        from django.template.loader import render_to_string
        html = render_to_string('tasks/_task_rows.html', {'tasks': results})
        return JsonResponse({
            'html': html,
            'has_more': offset + limit < total_count,
            'next_offset': offset + limit,
        })

    # Обычный запрос – рендерим полную страницу
    collections_qs = Collection.objects.all()
    olympiads_set = set(collections_qs.values_list('olympiad', flat=True))
    stages_set = set(collections_qs.values_list('stage', flat=True))
    types_set = set(collections_qs.values_list('type', flat=True))
    years_set = set(collections_qs.values_list('year', flat=True))
    grades_set = set(collections_qs.values_list('grade', flat=True))

    olympiad_choices = [(c, dict(Collection.OLYMPIAD_CHOICES).get(c, c)) for c in olympiads_set]
    stage_choices = [(c, dict(Collection.STAGE_CHOICES).get(c, c)) for c in stages_set]
    type_choices = [(c, dict(Collection.TYPE_CHOICES).get(c, c)) for c in types_set]
    year_choices = [(c, c) for c in years_set]
    grade_choices = [(c, f"{c} класс") for c in grades_set]

    root_topics = Topic.objects.filter(parent__isnull=True)
    topics_tree = [{'root': t, 'children': t.children.all()} for t in root_topics]

    # Передаём в контекст начальный offset и limit
    context = {
        'tasks': results,
        'olympiads': olympiad_choices,
        'stages': stage_choices,
        'types': type_choices,
        'years': year_choices,
        'grades': grade_choices,
        'selected_olympiad': selected_olympiad,
        'selected_stage': selected_stage,
        'selected_type': selected_type,
        'selected_year': selected_year,
        'selected_grade': selected_grade,
        'selected_topics': [int(t) for t in selected_topics],
        'topics_tree': topics_tree,
        'subject_slug': subject_slug,
        'show_table': False,
        'total_count': total_count,
        'current_offset': offset,
        'limit': limit,
        'has_more': offset + limit < total_count,
    }
    return render(request, 'tasks/search.html', context)

def generate_tasks_pdf(tasks, subject_slug):
    """
    Генерирует PDF из списка задач для указанного предмета.
    """
    import re
    import os
    import tempfile
    import subprocess
    import shutil
    from django.conf import settings

    if os.name == 'nt':  # Если это Windows
        os.makedirs('C:\\temp', exist_ok=True)
        tmpdir_context = tempfile.TemporaryDirectory(dir='C:\\temp')
    else:
        tmpdir_context = tempfile.TemporaryDirectory()

    with tmpdir_context as tmpdir:
        # 1. Копируем константные файлы (preamble.tex, title.tex)
        constants_dir = os.path.join(settings.BASE_DIR, 'subject', subject_slug, 'media', 'constants')
        for fname in ['preamble.tex', 'title.tex']:
            src = os.path.join(constants_dir, fname)
            if os.path.exists(src):
                shutil.copy(src, tmpdir)
            else:
                # Создаём заглушку, если файл отсутствует
                with open(os.path.join(tmpdir, fname), 'w', encoding='utf-8') as f:
                    f.write(f'% {fname} (auto-generated)\n')

        # 2. Копируем все изображения из папки предмета в корень временной папки
        images_src = os.path.join(settings.BASE_DIR, 'subject', subject_slug, 'media', 'images')
        if os.path.exists(images_src):
            for root, dirs, files in os.walk(images_src):
                for file in files:
                    src = os.path.join(root, file)
                    dst = os.path.join(tmpdir, file)
                    shutil.copy2(src, dst)

        # 3. Читаем preamble и title
        preamble_path = os.path.join(tmpdir, 'preamble.tex')
        title_path = os.path.join(tmpdir, 'title.tex')
        preamble_content = ''
        title_content = ''
        if os.path.exists(preamble_path):
            with open(preamble_path, 'r', encoding='utf-8') as f:
                preamble_content = f.read()
        if os.path.exists(title_path):
            with open(title_path, 'r', encoding='utf-8') as f:
                title_content = f.read()

        # 4. Собираем тела задач
        task_bodies = []
        for task in tasks:
            collection = task.collection
            app_label = collection._meta.app_label
            subject_part = app_label.split('.')[-1]
            tex_path = os.path.join(
                settings.BASE_DIR,
                'subject', subject_part,
                'media', 'collections',
                collection.folder_name,
                f'task_{task.number}',
                'problem.tex'
            )
            if not os.path.exists(tex_path):
                task_bodies.append(f'% Задача {task.number} отсутствует\n')
                continue

            with open(tex_path, 'r', encoding='utf-8') as f:
                content = f.read()

            # Удаляем \input{preamble.tex} и \input{title.tex}
            content = re.sub(r'\\input\{preamble\.tex\}', '', content)
            content = re.sub(r'\\input\{title\.tex\}', '', content)

            # Удаляем \begin{document} и \end{document}
            content = re.sub(r'\\begin\{document\}', '', content)
            content = re.sub(r'\\end\{document\}', '', content)

            # Извлекаем тело (если есть)
            body_match = re.search(r'\\begin\{document\}(.*?)\\end\{document\}', content, re.DOTALL)
            if body_match:
                content = body_match.group(1)
            content = content.strip()

            if content:
                # Убираем пути к изображениям (оставляем только имя файла)
                content = re.sub(r'\\includegraphics\{[^}]*images/', r'\\includegraphics{', content)
                content = re.sub(r'\\includegraphics\{/media/images/', r'\\includegraphics{', content)
                task_bodies.append(content)

        # Если нет тел задач, добавляем заглушку
        if not task_bodies:
            task_bodies = ['% Нет задач для отображения']

        # 5. Формируем итоговый TeX с отступом между задачами
        body_tex = '\n\n\\vspace{2mm}\n\n'.join(task_bodies)

        tex_content = (
            preamble_content + '\n' +
            r'\begin{document}' + '\n' +
            r'\graphicspath{{./}}' + '\n' +
            title_content + '\n' +
            body_tex + '\n' +
            r'\end{document}'
        )

        tex_file = os.path.join(tmpdir, 'tasks.tex')
        with open(tex_file, 'w', encoding='utf-8') as f:
            f.write(tex_content)

        # 6. Компиляция PDF (два прохода)
        try:
            # Один проход (если нет перекрёстных ссылок, этого достаточно)
            result = subprocess.run(
                ['xelatex', '-interaction=nonstopmode', 'tasks.tex'],
                capture_output=True, timeout=120, cwd=tmpdir
            )

            # Проверяем, создался ли PDF
            pdf_file = os.path.join(tmpdir, 'tasks.pdf')
            if not os.path.exists(pdf_file):
                # Читаем лог-файл LaTeX, где хранятся все ошибки
                log_file = os.path.join(tmpdir, 'tasks.log')
                if os.path.exists(log_file):
                    with open(log_file, 'r', encoding='utf-8', errors='replace') as f:
                        error_msg = f.read()
                else:
                    error_msg = result.stdout.decode('utf-8', errors='replace')
                raise Exception(f"LaTeX ошибка:\n{error_msg[-3000:]}")

        except subprocess.TimeoutExpired:
            raise Exception("Компиляция LaTeX не завершилась за 60 секунд.")
        except FileNotFoundError:
            raise Exception("xelatex не найден. Установите MiKTeX и добавьте в PATH.")
        except Exception as e:
            # Перехватываем любую другую ошибку
            raise e

        # 7. Возвращаем PDF
        with open(pdf_file, 'rb') as f:
            return f.read()

def random_tasks(request):
    import traceback
    from datetime import datetime, timedelta
    import time
    from django.utils import timezone

    try:
        subject_models = get_current_subject_models(request)
        if not subject_models:
            return HttpResponse("Выберите предмет", status=400)
        Task = subject_models['Task']
        subject_slug = request.session.get('current_subject_slug', '')

        # ---------- Вспомогательная функция поиска ближайшей олимпиады ----------
        def find_next_olympiad(weekly_data, user_offset=0):
            if not weekly_data:
                return None
            weekday_map = {'mon': 0, 'tue': 1, 'wed': 2, 'thu': 3, 'fri': 4, 'sat': 5, 'sun': 6}
            now = timezone.now()
            today_weekday = now.weekday()
            best = None
            best_seconds = None
            best_settings = None

            for day_code, settings in weekly_data.items():
                day_num = weekday_map.get(day_code)
                if day_num is None:
                    continue
                time_str = settings.get('time', '12:00')
                try:
                    hour, minute = map(int, time_str.split(':'))
                except:
                    hour, minute = 12, 0

                # Корректируем время с учётом смещения пользователя
                hour_msk = hour - user_offset
                if hour_msk < 0:
                    hour_msk += 24
                elif hour_msk >= 24:
                    hour_msk -= 24

                days_ahead = (day_num - today_weekday) % 7
                target = timezone.make_aware(datetime(now.year, now.month, now.day, hour_msk, minute))

                if days_ahead == 0:
                    if target <= now - timedelta(minutes=10):
                        target = target + timedelta(days=7)
                else:
                    target = target + timedelta(days=days_ahead)

                seconds_until = int((target - now).total_seconds())
                if best is None or seconds_until < best_seconds:
                    best = target
                    best_seconds = seconds_until
                    best_settings = settings

            if best is None:
                return None
            return {
                'target_time': best,
                'day_settings': best_settings,
                'seconds_until': best_seconds,
            }

        # ---------- POST (генерация PDF) ----------
        if request.method == 'POST':
            print("ACTION:", request.POST.get('action'))
            action = request.POST.get('action', 'olympiad')
            user_offset = request.user.profile.timezone_offset if request.user.is_authenticated else 0

            # ----- Режим "Проверка олимпиады" (3 случайные задачи) -----
            if action == 'practice':
                all_tasks = list(Task.objects.all())
                available_tasks = [t for t in all_tasks if task_has_files(t)]
                if not available_tasks:
                    return HttpResponse("Нет доступных задач с файлами.", status=404)
                tasks = random.sample(available_tasks, min(3, len(available_tasks)))
                pdf_data = generate_tasks_pdf(tasks, subject_slug)
                response = HttpResponse(pdf_data, content_type='application/pdf')
                response['Content-Disposition'] = 'attachment; filename="practice_tasks.pdf"'
                return response

            # ----- Режим "Начать олимпиаду" (с учётом настроек дня) -----
            else:  # action == 'olympiad'
                count_raw = 5
                selected_olympiads = []
                selected_stages = []
                selected_types = []
                selected_grades = []
                selected_topics = set()
                exclude_solved = False
                solved_set = set()
                duration_seconds = 10800  # по умолчанию 3 часа

                if request.user.is_authenticated:
                    weekly_by_subject = request.user.profile.weekly_olympiads if isinstance(request.user.profile.weekly_olympiads, dict) else {}
                    weekly_data = weekly_by_subject.get(subject_slug, {})
                    next_olympiad = find_next_olympiad(weekly_data, user_offset)
                    if next_olympiad:
                        day_settings = next_olympiad['day_settings']
                        count_raw = day_settings.get('tasks_count', 5)
                        selected_olympiads = day_settings.get('olympiads', [])
                        selected_stages = day_settings.get('stages', [])
                        selected_types = day_settings.get('types', [])
                        selected_grades = [str(g) for g in day_settings.get('grades', [])]
                        raw_topics = day_settings.get('topics', [])
                        selected_topics = {int(tid) for tid in raw_topics if str(tid).isdigit()}
                        exclude_solved = day_settings.get('exclude_solved', False)
                        if exclude_solved:
                            solved_by_subject = request.user.profile.solved_tasks if isinstance(request.user.profile.solved_tasks, dict) else {}
                            solved_list = solved_by_subject.get(subject_slug, [])
                            solved_set = {(item['collection_id'], item['number']) for item in solved_list}
                        # Длительность
                        duration_hours = day_settings.get('duration', 3.0)
                        duration_seconds = int(duration_hours * 3600)
                        # Проверка опоздания
                        now = timezone.now()
                        late_threshold = next_olympiad['target_time'] + timedelta(minutes=10)
                        if now > late_threshold:
                            return HttpResponse("Вы опоздали на олимпиаду.", status=403)

                # Сбор всех задач с учётом фильтров
                tasks_info = []
                all_tasks = Task.objects.select_related('collection').all()
                for task in all_tasks:
                    collection = task.collection
                    if selected_olympiads and collection.olympiad not in selected_olympiads:
                        continue
                    if selected_stages and collection.stage not in selected_stages:
                        continue
                    if selected_types and collection.type not in selected_types:
                        continue
                    if selected_grades and str(collection.grade) not in selected_grades:
                        continue
                    if selected_topics:
                        task_topics = set(task.topics.values_list('id', flat=True))
                        if not task_topics.intersection(selected_topics):
                            continue
                    if exclude_solved and (collection.id, task.number) in solved_set:
                        continue
                    if not task_has_files(task):
                        continue
                    tasks_info.append((task, collection.id, task.number))

                if not tasks_info:
                    return HttpResponse("Нет задач по выбранным критериям.", status=404)

                # Случайный выбор задач
                if count_raw == 'all':
                    selected_tasks = tasks_info[:]
                    random.shuffle(selected_tasks)
                else:
                    count = int(count_raw)
                    if count > len(tasks_info):
                        count = len(tasks_info)
                    selected_tasks = random.sample(tasks_info, count)
                selected_task_objects = [t[0] for t in selected_tasks]

                # Сохраняем список задач в сессию
                request.session['last_olympiad_tasks'] = [
                    {'collection_id': t[1], 'number': t[2]} for t in selected_tasks
                ]
                request.session.modified = True

                # Генерация PDF и сохранение на сервер
                pdf_data = generate_tasks_pdf(selected_task_objects, subject_slug)
                filename = f"olimpiad_{request.user.id}_{int(time.time())}.pdf"
                file_path = os.path.join(settings.TEMP_PDF_ROOT, filename)
                os.makedirs(settings.TEMP_PDF_ROOT, exist_ok=True)
                with open(file_path, 'wb') as f:
                    f.write(pdf_data)

                # Сохраняем данные в сессию
                request.session['olympiad_filename'] = filename
                request.session['olympiad_start_time'] = timezone.now().isoformat()
                request.session['olympiad_duration_seconds'] = duration_seconds

                return redirect('pdf_viewer', filename=filename)

        # ---------- GET (отображение страницы с таймером) ----------
        target_timestamp = None
        olympiad_time = None
        olympiad_duration = None
        button_type = 'practice'
        no_schedule = False
        active_olympiad = None

        if request.user.is_authenticated:
            user_offset = request.user.profile.timezone_offset if request.user.is_authenticated else 0
            weekly_by_subject = request.user.profile.weekly_olympiads if isinstance(request.user.profile.weekly_olympiads, dict) else {}
            weekly_data = weekly_by_subject.get(subject_slug, {})
            next_olympiad = find_next_olympiad(weekly_data, user_offset)
            if next_olympiad:
                target_timestamp = int(next_olympiad['target_time'].timestamp())
                day_settings = next_olympiad['day_settings']
                olympiad_time = day_settings.get('time')
                olympiad_duration = day_settings.get('duration')
                time_diff = next_olympiad['seconds_until']
                if time_diff > 20 * 60:
                    button_type = 'practice'
                elif time_diff > -10 * 60:
                    button_type = 'start'
                else:
                    button_type = 'practice'
            else:
                no_schedule = True

        # Проверка активной олимпиады (из сессии)
        filename = request.session.get('olympiad_filename')
        if filename:
            start_time_str = request.session.get('olympiad_start_time')
            duration_seconds = request.session.get('olympiad_duration_seconds', 0)
            if start_time_str:
                try:
                    start_time = datetime.fromisoformat(start_time_str)
                    now = timezone.now()
                    elapsed = (now - start_time).total_seconds()
                    remaining = max(0, duration_seconds - elapsed)  # всегда >= 0
                    active_olympiad = {
                        'filename': filename,
                        'remaining': int(remaining)
                    }
                except ValueError:
                    pass

        # Вычисляем can_start (для кнопки "Начать олимпиаду")
        can_start = False
        if target_timestamp is not None:
            now_ts = int(timezone.now().timestamp())
            diff = target_timestamp - now_ts
            if diff <= 1200 and diff >= -600:  # 20 минут до и 10 минут после
                can_start = True

        context = {
            'target_timestamp': target_timestamp,
            'olympiad_time': olympiad_time,
            'olympiad_duration': olympiad_duration,
            'button_type': button_type,
            'current_subject_slug': subject_slug,
            'no_schedule': no_schedule,
            'active_olympiad': active_olympiad,
            'can_start': can_start,
        }
        return render(request, 'tasks/random_form.html', context)

    except Exception as e:
        return HttpResponse(f"<pre>{traceback.format_exc()}</pre>", status=500, content_type='text/plain')

@login_required
@require_POST
def save_solved(request):
    subject_slug = request.session.get('current_subject_slug')
    if not subject_slug:
        return JsonResponse({'status': 'error', 'message': 'Предмет не выбран'}, status=400)

    try:
        data = json.loads(request.body)  # список {collection_id, number}
        profile = request.user.profile
        solved_by_subject = profile.solved_tasks if isinstance(profile.solved_tasks, dict) else {}
        current_solved = solved_by_subject.get(subject_slug, [])
        now = timezone.now().isoformat()
        for item in data:
            exists = False
            for s in current_solved:
                if s.get('collection_id') == item.get('collection_id') and s.get('number') == item.get('number'):
                    exists = True
                    break
            if not exists:
                current_solved.append({
                    'collection_id': item['collection_id'],
                    'number': item['number'],
                    'solved_at': now,
                    'from_olympiad': True
                })
        solved_by_subject[subject_slug] = current_solved
        profile.solved_tasks = solved_by_subject
        profile.save()
        return JsonResponse({'status': 'ok'})
    except Exception as e:
        return JsonResponse({'status': 'error', 'message': str(e)}, status=400)

def last_tasks(request):
    if not request.user.is_authenticated:
        return JsonResponse([], safe=False)
    subject_slug = request.session.get('current_subject_slug')
    if not subject_slug:
        return JsonResponse([], safe=False)
    profile = request.user.profile
    solved_by_subject = profile.solved_tasks if isinstance(profile.solved_tasks, dict) else {}
    last_solved = solved_by_subject.get(subject_slug, [])[-10:] if solved_by_subject.get(subject_slug) else []
    return JsonResponse(last_solved, safe=False)

def notes(request):
    subject_name = request.session.get('current_subject_name', 'предмета')
    return render(request, 'tasks/notes.html', {'subject_name': subject_name})

def faq(request):
    return render(request, 'tasks/faq.html')

def collection_detail(request, subject_slug, pk):
    subject_models = get_subject_models(subject_slug)
    if not subject_models:
        raise Http404
    Collection = subject_models['Collection']
    collection = get_object_or_404(Collection, pk=pk)
    tasks_info = []
    for task in collection.tasks.all():
        task_folder = os.path.join(collection.get_folder_path(), f'task_{task.number}')
        tex_exists = os.path.exists(os.path.join(task_folder, 'problem.tex'))
        pdf_exists = os.path.exists(os.path.join(task_folder, 'problem.pdf'))
        tasks_info.append({
            'number': task.number,
            'topics': task.topics.all(),
            'problem_tex': tex_exists,
            'problem_pdf': pdf_exists,
        })
    context = {
        'collection': collection,
        'tasks_info': tasks_info,
        'subject_slug': subject_slug,
    }
    return render(request, 'tasks/collection_detail.html', context)

@staff_member_required
def upload_task_files(request, subject_slug, collection_id, task_number):
    subject_models = get_subject_models(subject_slug)
    if not subject_models:
        raise Http404
    Collection = subject_models['Collection']
    Task = subject_models['Task']
    Topic = subject_models['Topic']
    collection = get_object_or_404(Collection, pk=collection_id)
    task = get_object_or_404(Task, collection=collection, number=task_number)
    task_folder = os.path.join(collection.get_folder_path(), f'task_{task.number}')
    tex_path = os.path.join(task_folder, 'problem.tex')
    pdf_path = os.path.join(task_folder, 'problem.pdf')
    tex_exists = os.path.exists(tex_path)
    pdf_exists = os.path.exists(pdf_path)

    if request.method == 'POST':
        tex_file = request.FILES.get('problem_tex')
        pdf_file = request.FILES.get('problem_pdf')
        if tex_file:
            with open(tex_path, 'wb+') as dest:
                for chunk in tex_file.chunks():
                    dest.write(chunk)
        if pdf_file:
            with open(pdf_path, 'wb+') as dest:
                for chunk in pdf_file.chunks():
                    dest.write(chunk)
        selected_topics = request.POST.getlist('topics')
        task.topics.set(selected_topics)
        return redirect('collection_detail', subject_slug=subject_slug, pk=collection.id)

    all_topics = Topic.objects.all()
    current_topics = task.topics.values_list('id', flat=True)
    context = {
        'collection': collection,
        'task_number': task_number,
        'all_topics': all_topics,
        'current_topics': current_topics,
        'subject_slug': subject_slug,
        'tex_exists': tex_exists,
        'pdf_exists': pdf_exists,
    }
    return render(request, 'tasks/upload_task.html', context)

@staff_member_required
def delete_task_file(request, subject_slug, collection_id, task_number, file_type):
    subject_models = get_subject_models(subject_slug)
    if not subject_models:
        raise Http404
    Collection = subject_models['Collection']
    Task = subject_models['Task']
    collection = get_object_or_404(Collection, pk=collection_id)
    task = get_object_or_404(Task, collection=collection, number=task_number)
    task_folder = os.path.join(collection.get_folder_path(), f'task_{task.number}')
    if file_type == 'tex':
        file_path = os.path.join(task_folder, 'problem.tex')
    elif file_type == 'pdf':
        file_path = os.path.join(task_folder, 'problem.pdf')
    else:
        raise Http404
    if os.path.exists(file_path):
        os.remove(file_path)
    return redirect('collection_detail', subject_slug=subject_slug, pk=collection.id)

@require_GET
def download_collection_file(request, subject_slug, folder_name, task_number, filename):
    file_path = os.path.join(settings.BASE_DIR, 'subject', subject_slug, 'media', 'collections', folder_name, f'task_{task_number}', filename)
    if not os.path.exists(file_path):
        raise Http404
    content_type = 'application/pdf' if filename.endswith('.pdf') else 'text/plain'
    with open(file_path, 'rb') as f:
        response = HttpResponse(f.read(), content_type=content_type)
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response

@require_GET
def download_constants_pdf(request, subject_slug):
    file_path = os.path.join(settings.BASE_DIR, 'subject', subject_slug, 'media', 'constants.pdf')
    if not os.path.exists(file_path):
        raise Http404
    with open(file_path, 'rb') as f:
        response = HttpResponse(f.read(), content_type='application/pdf')
    response['Content-Disposition'] = 'attachment; filename="constants.pdf"'
    response['Content-Length'] = os.path.getsize(file_path)
    return response

@require_GET
def download_image(request, subject_slug, filename):
    file_path = os.path.join(settings.BASE_DIR, 'subject', subject_slug, 'media', 'images', filename)
    if not os.path.exists(file_path):
        raise Http404
    content_type = 'image/jpeg' if filename.endswith('.jpg') or filename.endswith('.jpeg') else 'image/png' if filename.endswith('.png') else 'application/octet-stream'
    with open(file_path, 'rb') as f:
        return HttpResponse(f.read(), content_type=content_type)

def last_olympiad_tasks(request):
    """Возвращает список задач последней олимпиады из сессии."""
    tasks = request.session.get('last_olympiad_tasks', [])
    return JsonResponse(tasks, safe=False)


@xframe_options_exempt
def view_pdf(request, filename):
    """
    Отдаёт PDF-файл из временной папки.
    Если передан параметр ?download=1, файл скачивается (attachment).
    Иначе отображается в браузере (inline) для использования в iframe.
    """
    file_path = os.path.join(settings.TEMP_PDF_ROOT, filename)

    # 1. Проверяем существование файла
    if not os.path.exists(file_path):
        raise Http404("Файл не найден")

    # 2. Проверяем права доступа (файл должен принадлежать текущему пользователю)
    # Ожидаемый формат имени: olimpiad_<user_id>_<timestamp>.pdf
    parts = filename.split('_')
    if len(parts) >= 3 and parts[0] == 'olimpiad':
        user_id_from_file = parts[1]
        if str(request.user.id) != user_id_from_file:
            raise Http404("Доступ запрещён")

    # 3. Определяем заголовок Content-Disposition
    if request.GET.get('download') == '1':
        disposition = 'attachment'   # скачивание
    else:
        disposition = 'inline'       # просмотр в браузере

    # 4. Отдаём файл
    response = FileResponse(open(file_path, 'rb'), content_type='application/pdf')
    response['Content-Disposition'] = f'{disposition}; filename="{filename}"'
    return response

@xframe_options_exempt
def pdf_viewer(request, filename):
    """
    Отображает страницу с iframe для просмотра PDF и виджетом таймера.
    """
    if not request.user.is_authenticated:
        return redirect('login')

    # 1. Проверяем существование файла
    file_path = os.path.join(settings.TEMP_PDF_ROOT, filename)
    if not os.path.exists(file_path):
        raise Http404("Файл не найден")

    # 2. Проверяем права (файл должен принадлежать текущему пользователю)
    parts = filename.split('_')
    if len(parts) >= 3 and parts[0] == 'olimpiad':
        user_id_from_file = parts[1]
        if str(request.user.id) != user_id_from_file:
            raise Http404("Доступ запрещён")

    # 3. Читаем данные о времени из сессии
    start_time_str = request.session.get('olympiad_start_time')
    duration_seconds = request.session.get('olympiad_duration_seconds', 0)

    if start_time_str:
        try:
            start_time = datetime.fromisoformat(start_time_str)
        except ValueError:
            start_time = timezone.now()
    else:
        # Если данные отсутствуют, используем текущее время (но таймер будет некорректен)
        start_time = timezone.now()
        # Можно также установить значение по умолчанию для отладки
        # duration_seconds = 3600  # 1 час

    # 4. Получаем список задач из сессии
    tasks_list = request.session.get('last_olympiad_tasks', [])

    tasks_json = json.dumps(tasks_list)
    context = {
        'filename': filename,
        'start_timestamp': int(start_time.timestamp()),
        'duration_seconds': duration_seconds,
        'tasks_json': tasks_json,
        'subject_slug': request.session.get('current_subject_slug', ''),
    }
    return render(request, 'tasks/pdf_viewer.html', context)

@login_required
@require_POST
def clear_olympiad_session(request):
    """Очищает сессионные данные об активной олимпиаде и удаляет PDF-файл."""
    filename = request.session.pop('olympiad_filename', None)
    if filename:
        file_path = os.path.join(settings.TEMP_PDF_ROOT, filename)
        if os.path.exists(file_path):
            os.remove(file_path)
    request.session.pop('olympiad_start_time', None)
    request.session.pop('olympiad_duration_seconds', None)
    return JsonResponse({'status': 'ok'})

def _get_images_dir(subject_slug):
    """Возвращает путь к папке с изображениями для предмета."""
    return os.path.join(settings.BASE_DIR, 'subject', subject_slug, 'media', 'images')

def _user_can_manage_images(user, subject_slug):
    """Проверяет, может ли пользователь управлять изображениями предмета."""
    if user.is_superuser:
        return True
    # Получаем название предмета с заглавной буквы (для групп)
    subject_name = {
        'astronomy': 'Астрономия',
        'biology': 'Биология',
        'physics': 'Физика',
        'geography': 'География',
    }.get(subject_slug, subject_slug.capitalize())
    admin_group = f'{subject_name} (admin)'
    creator_group = f'{subject_name} (creator)'
    return user.is_staff and (user.groups.filter(name__in=[admin_group, creator_group]).exists())

@staff_member_required
def manage_images(request, subject_slug):
    if not _user_can_manage_images(request.user, subject_slug):
        return redirect('admin:index')

    images_dir = _get_images_dir(subject_slug)
    os.makedirs(images_dir, exist_ok=True)

    if request.method == 'POST':
        print("POST received")
        
        # Удаление файла
        if 'delete' in request.POST:
            filename = request.POST.get('delete')
            if filename:
                file_path = os.path.join(images_dir, filename)
                if os.path.exists(file_path) and os.path.isfile(file_path):
                    os.remove(file_path)
                    messages.success(request, f'Файл "{filename}" удалён.')
                else:
                    messages.error(request, f'Файл "{filename}" не найден.')
            return redirect('manage_images', subject_slug=subject_slug)

        # Загрузка файлов
        uploaded_files = request.FILES.getlist('image_files')
        print("uploaded_files count:", len(uploaded_files))
        
        if uploaded_files:
            for uploaded_file in uploaded_files:
                print("Saving file:", uploaded_file.name)
                file_path = os.path.join(images_dir, uploaded_file.name)
                with open(file_path, 'wb+') as dest:
                    for chunk in uploaded_file.chunks():
                        dest.write(chunk)
                print("Saved to:", file_path)
            messages.success(request, f'Успешно загружено {len(uploaded_files)} файлов.')
        else:
            messages.error(request, 'Файлы не найдены.')

        return redirect('manage_images', subject_slug=subject_slug)

    # GET: список файлов
    files = []
    if os.path.exists(images_dir):
        for f in os.listdir(images_dir):
            full_path = os.path.join(images_dir, f)
            if os.path.isfile(full_path):
                files.append({
                    'name': f,
                    'size': os.path.getsize(full_path),
                    'modified': os.path.getmtime(full_path),
                })
    files.sort(key=lambda x: x['name'])

    context = {
        'subject_slug': subject_slug,
        'files': files,
        'title': f'Управление изображениями ({subject_slug})',
    }
    return render(request, 'admin/manage_images.html', context)

