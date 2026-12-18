@echo off
chcp 65001 > nul
setlocal enabledelayedexpansion

echo ============================================
echo   Установка и настройка проекта
echo ============================================
echo.

cd /d "%~dp0"
echo Рабочая папка: %cd%

:: Определяем команду Python
set PYTHON_CMD=python
python --version >nul 2>&1
if errorlevel 1 (
    py --version >nul 2>&1
    if errorlevel 1 (
        echo Python не найден. Установите Python и добавьте его в PATH.
        pause
        exit /b 1
    ) else (
        set PYTHON_CMD=py
    )
)

if not exist "venv" (
    echo Создание виртуального окружения...
    %PYTHON_CMD% -m venv venv
    if errorlevel 1 (
        echo Ошибка при создании виртуального окружения.
        pause
        exit /b 1
    )
) else (
    echo Виртуальное окружение уже существует.
)

call venv\Scripts\activate.bat
if errorlevel 1 (
    echo Не удалось активировать виртуальное окружение.
    pause
    exit /b 1
)

%PYTHON_CMD% -m pip install --upgrade pip

if exist "requirements.txt" (
    echo Установка зависимостей из requirements.txt...
    pip install -r requirements.txt
    if errorlevel 1 (
        echo Ошибка при установке зависимостей.
        pause
        exit /b 1
    )
) else (
    echo Файл requirements.txt не найден. Пропускаем установку.
)

:: ============================================
:: Установка шрифтов
:: ============================================
echo.
echo Проверка и установка шрифтов Liberation (нужны для XeLaTeX)...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference = 'Stop'; $fontDir = Join-Path $env:LOCALAPPDATA 'Microsoft\Windows\Fonts'; if (-not (Test-Path (Join-Path $fontDir 'LiberationSerif-Regular.ttf'))) { Write-Host 'Скачивание шрифтов...'; $url = 'https://github.com/liberationfonts/liberation-fonts/releases/download/2.1.5/liberation-fonts-ttf-2.1.5.zip'; $zip = Join-Path $env:TEMP 'liberation.zip'; $ext = Join-Path $env:TEMP 'lib_fonts'; Invoke-WebRequest -Uri $url -OutFile $zip; Expand-Archive -Path $zip -DestinationPath $ext -Force; New-Item -ItemType Directory -Force -Path $fontDir | Out-Null; Get-ChildItem -Path $ext -Filter '*.ttf' -Recurse | ForEach-Object { Copy-Item $_.FullName -Destination $fontDir -Force; New-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows NT\CurrentVersion\Fonts' -Name $_.Name -Value $_.FullName -PropertyType String -Force | Out-Null }; Write-Host 'Шрифты успешно установлены!' } else { Write-Host 'Шрифты уже установлены.' }"

:: ============================================
:: Проверка LaTeX
:: ============================================
echo.
echo Проверка наличия XeLaTeX...
where xelatex >nul 2>&1
if errorlevel 1 (
    echo [ВНИМАНИЕ] XeLaTeX не найден в системе!
    echo Для генерации PDF вам нужно установить MiKTeX: https://miktex.org/download
    echo После установки перезапустите этот скрипт.
    echo.
) else (
    echo XeLaTeX найден. Все отлично!
)

:: ============================================
:: Миграции баз данных
:: ============================================
echo.
echo Применение миграций баз данных...
python manage.py migrate --skip-checks
python manage.py migrate --database=astronomy_db --skip-checks
python manage.py migrate --database=biology_db --skip-checks
python manage.py migrate --database=physics_db --skip-checks
python manage.py migrate --database=geography_db --skip-checks

if errorlevel 1 (
    echo Ошибка при применении миграций.
    pause
    exit /b 1
)

echo.
echo ============================================
echo   Готово! Окружение настроено.
echo   Для запуска сервера выполните:
echo       python manage.py runserver --skip-checks
echo ============================================
echo.
pause