from django.urls import path
from . import views

urlpatterns = [
    path('', views.index, name='index'),
    path('register/', views.register, name='register'),
    path('profile/', views.profile_view, name='profile'),
    path('profile/edit/', views.profile_edit, name='profile_edit'),
    path('profile/settings/', views.profile_settings, name='profile_settings'),
    path('profile/delete/', views.delete_account, name='delete_account'),
    path('check_email/', views.check_email, name='check_email'),
    path('faq/', views.faq, name='faq'),
    path('choose_subject/', views.choose_subject, name='choose_subject'),  # <-- добавить
    path('exit_subject/', views.exit_subject, name='exit_subject'),
    path('notes/', views.notes, name='notes'),
    path('search/', views.search_tasks, name='search_tasks'),
    path('random/', views.random_tasks, name='random_tasks'),
    path('save_solved/', views.save_solved, name='save_solved'),
    path('last_tasks/', views.last_tasks, name='last_tasks'),
    path('upload/<str:subject_slug>/<int:collection_id>/<int:task_number>/', views.upload_task_files, name='upload_task'),
    path('collection/<str:subject_slug>/<int:pk>/', views.collection_detail, name='collection_detail'),
    path('delete_file/<str:subject_slug>/<int:collection_id>/<int:task_number>/<str:file_type>/', views.delete_task_file, name='delete_task_file'),
    path('image/<str:subject_slug>/<str:filename>/', views.download_image, name='download_image'),
    path('download_collection/<str:subject_slug>/<str:folder_name>/<int:task_number>/<str:filename>/', views.download_collection_file, name='download_collection_file'),
    path('download_constants/<str:subject_slug>/', views.download_constants_pdf, name='download_constants_pdf'),
    path('last_olympiad_tasks/', views.last_olympiad_tasks, name='last_olympiad_tasks'),
    path('pdf_viewer/<str:filename>/', views.pdf_viewer, name='pdf_viewer'),
    path('view_pdf/<str:filename>/', views.view_pdf, name='view_pdf'),
    path('clear_olympiad_session/', views.clear_olympiad_session, name='clear_olympiad_session'),
    path('manage_images/<str:subject_slug>/', views.manage_images, name='manage_images'),
]