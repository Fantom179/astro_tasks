import os
from pathlib import Path
from decouple import config, Csv

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = config('SECRET_KEY')
DEBUG = config('DEBUG', default=False, cast=bool)
ALLOWED_HOSTS = ['localhost', '127.0.0.1', 'olimptasks.ru', 'www.olimptasks.ru', '.olimptasks.ru']
YANDEX_CAPTCHA_SITE_KEY = config('YANDEX_CAPTCHA_SITE_KEY', default='')
YANDEX_CAPTCHA_SECRET_KEY = config('YANDEX_CAPTCHA_SECRET_KEY', default='')
TELEGRAM_BOT_TOKEN = config('TELEGRAM_BOT_TOKEN')
TELEGRAM_ADMIN_CHAT_ID = config('TELEGRAM_ADMIN_CHAT_ID')
DATA_UPLOAD_MAX_MEMORY_SIZE = 20971520
FILE_UPLOAD_MAX_MEMORY_SIZE = 20971520


# Приложение
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'mptt',
    'tasks',
    'subject.astronomy',
    'subject.biology',
    'subject.physics',
    'subject.geography',
    'captcha',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'astro_site.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [os.path.join(BASE_DIR, 'templates')],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'astro_site.wsgi.application'

# Базы данных
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    },
    'astronomy_db': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'subject' / 'astronomy' / 'astronomy_db.sqlite3',
    },
    'biology_db': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'subject' / 'biology' / 'biology_db.sqlite3',
    },
    'physics_db': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'subject' / 'physics' / 'physics_db.sqlite3',
    },
    'geography_db': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'subject' / 'geography' / 'geography_db.sqlite3',
    },
}
DATABASE_ROUTERS = ['routers.AppDatabaseRouter']

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'ru-ru'
TIME_ZONE = 'Europe/Moscow'
USE_I18N = True
USE_TZ = True

# Static
STATIC_URL = '/static/'
STATIC_ROOT = os.path.join(BASE_DIR, 'staticfiles')
STATICFILES_DIRS = [BASE_DIR / 'tasks' / 'static']
STATICFILES_STORAGE = 'whitenoise.storage.CompressedManifestStaticFilesStorage'

# Media
MEDIA_URL = '/media/'
MEDIA_ROOT = os.path.join(BASE_DIR, 'media')

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

LOGIN_REDIRECT_URL = 'profile'
LOGOUT_REDIRECT_URL = 'profile'

SECURE_CROSS_ORIGIN_OPENER_POLICY = None

# ------------------------------------------------------------
# Настройки для работы через Cloudflare Tunnel
# ------------------------------------------------------------
# Туннель Cloudflare отправляет HTTP-запросы на origin (если правильно настроен),
# но на внешней стороне используется HTTPS. Django должен доверять заголовку X-Forwarded-Proto.
# При этом отключаем перенаправление на HTTPS, так как runserver не поддерживает HTTPS.
SECURE_SSL_REDIRECT = False

# Чтобы Django понимал, что реальный протокол — HTTPS, когда за ним стоит прокси
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')

# Куки безопасности: если сайт доступен только через HTTPS (через Cloudflare),
# можно включить secure-флаги. Но для локальной отладки с HTTP лучше отключить.
# В продакшене с Cloudflare эти флаги можно включить, но тогда локальный runserver
# с HTTP будет выдавать ошибки. Для простоты отключаем, т.к. безопасность обеспечивает Cloudflare.
CSRF_COOKIE_SECURE = False
SESSION_COOKIE_SECURE = False
USE_X_FORWARDED_HOST = True
# Если нужна поддержка HTTPS на внешней стороне, но при этом origin работает по HTTP,
# эти настройки должны быть False. Иначе браузер не примет куки для незащищённого соединения.
# Cloudflare сам шифрует трафик между клиентом и своим краем, поэтому внутри можно использовать HTTP.
TEMP_PDF_ROOT = os.path.join(MEDIA_ROOT, 'temp_pdfs')
SILENCED_SYSTEM_CHECKS = ['captcha.recaptcha_test_key_error']