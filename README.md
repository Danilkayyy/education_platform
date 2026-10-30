# Цифровая платформа технологического оборудования

Веб-платформа на Django: каталог оборудования, новости, цифровой учебник с защищённым просмотром PDF и AI-помощник по учебнику.

## Возможности

- Каталог с поиском и фильтрами, карточки оборудования, изображения, 3D-модели и VR-ссылки.
- Постраничный просмотр учебника для авторизованных пользователей.
- AI-помощник на базе GigaChat и векторного поиска ChromaDB.
- Админка Django с журналом и мониторингом сервера, очередью AI и резервными копиями.
- PostgreSQL для данных, Redis для общего кэша и очередей фоновых задач.

## Технологии

- Python 3.10–3.11, Django 5.2.
- PostgreSQL, Redis, Celery.
- PDF: pypdf, PyMuPDF, PDF.js.
- AI/RAG: GigaChat, ChromaDB, `intfloat/multilingual-e5-base`.
- HTML, CSS, JavaScript, Three.js.

**MySQL не поддерживается.** В production используется PostgreSQL. Настройки ниже также запускают локальную разработку на PostgreSQL, чтобы она соответствовала серверу.

## Запуск на ноутбуке (Windows)

### 1. Установите необходимые службы

Установите Python 3.10 или 3.11, PostgreSQL и Redis. Создайте в PostgreSQL пользователя и базу данных, например через `psql`:

```sql
CREATE ROLE digital_textbook LOGIN PASSWORD 'замените-на-свой-локальный-пароль';
CREATE DATABASE digital_textbook OWNER digital_textbook;
```

Если база или пользователь уже созданы, этот шаг повторять не нужно. Redis должен быть доступен на локальном порту 6379. На Windows его можно запустить через WSL или Docker.

### 2. Склонируйте проект и установите Python-зависимости

Откройте PowerShell в папке проекта:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install torch==2.2.2 --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
```

Первое скачивание PyTorch и модели эмбеддингов может занять время и потребовать несколько гигабайт свободного места.

### 3. Настройте локальное окружение

Эти значения действуют только в текущем окне PowerShell. Подставьте пароль, указанный при создании пользователя PostgreSQL. Для AI задайте ключ GigaChat; без него страницы сайта будут доступны, но AI-помощник не сможет отвечать.

```powershell
$env:DJANGO_DEBUG = 'true'
$env:DJANGO_ALLOWED_HOSTS = 'localhost,127.0.0.1'
$env:DB_ENGINE = 'postgresql'
$env:POSTGRES_DB = 'digital_textbook'
$env:POSTGRES_USER = 'digital_textbook'
$env:POSTGRES_PASSWORD = 'замените-на-свой-локальный-пароль'
$env:POSTGRES_HOST = '127.0.0.1'
$env:POSTGRES_PORT = '5432'
$env:REDIS_URL = 'redis://127.0.0.1:6379/0'
$env:CELERY_BROKER_URL = 'redis://127.0.0.1:6379/2'
$env:CELERY_RESULT_BACKEND = 'redis://127.0.0.1:6379/3'
$env:PRIVATE_CACHE_ROOT = Join-Path (Get-Location) 'private_cache'
$env:GIGACHAT_AUTH_KEY = 'ваш-ключ-gigachat'
```

Не добавляйте настоящие ключи или пароли в README, `.env` под Git или исходный код. При необходимости укажите `GIGACHAT_CA_BUNDLE` с путём к PEM-файлу доверенных сертификатов.

### 4. Подготовьте базу и учётную запись администратора

```powershell
python manage.py migrate
python manage.py createsuperuser
```

### 5. Запустите сайт и фонового AI-работника

В первом окне PowerShell:

```powershell
python manage.py runserver
```

Во втором окне снова активируйте `.venv`, задайте переменные окружения из шага 3 и запустите Celery:

```powershell
celery -A backend worker --pool=solo --loglevel=info
```

Сайт откроется на [http://127.0.0.1:8000/](http://127.0.0.1:8000/). Войти в админку можно по адресу `/admin/`.

### 6. Добавьте учебник и подготовьте AI-поиск

Загрузите PDF в админке в разделе **Учебники** и активируйте его. После этого постройте локальный индекс:

```powershell
python manage.py rebuild_textbook_embeddings
```

При необходимости можно указать PDF вручную:

```powershell
python manage.py rebuild_textbook_embeddings --pdf 'C:\путь\к\учебнику.pdf' --chunk-size 1200 --chunk-overlap 200
```

Первое построение индекса скачивает модель `intfloat/multilingual-e5-base`. Оно может занять несколько минут. Индекс Chroma хранится локально и не коммитится в Git.

> В настройках проекта оставлен SQLite как временный запасной вариант для разработки. Эта инструкция явно задаёт `DB_ENGINE=postgresql`, поэтому локальный запуск выше использует PostgreSQL. На сервере SQLite не используется.

## Развёртывание и обновление сервера

Этот раздел описывает рабочий Linux-сервер проекта. На нём нужны PostgreSQL, Redis, Nginx, виртуальное окружение Python, Gunicorn и Celery. Django в production завершается ошибкой конфигурации, если не заданы PostgreSQL, Redis или каталог приватного PDF-кэша; тихого перехода на SQLite или локальный кэш нет.

### Секреты и системные службы

Production-переменные хранятся вне репозитория в системных файлах окружения:

- `/etc/digital-textbook.env` — Django, Redis, AI и приватный кэш.
- `/etc/digital-textbook-db.env` — параметры PostgreSQL и резервного копирования.

Основные параметры: `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=false`, `DJANGO_ALLOWED_HOSTS`, `DJANGO_USE_HTTPS=true`, `DJANGO_CSRF_TRUSTED_ORIGINS`, `DB_ENGINE=postgresql`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT`, `REDIS_URL`, `PRIVATE_CACHE_ROOT`, `GIGACHAT_AUTH_KEY` и URL Celery. Пароли, ключи и содержимое этих файлов в Git не загружайте.

Nginx завершает HTTPS и отдаёт статику и защищённый кэш страниц PDF. Обычные медиа лежат в `media/`; пользовательские файлы, PostgreSQL, Redis и каталог Chroma не являются частью Git-репозитория. Не удаляйте их при обновлении кода.

### Обычное обновление кода

Команды выполняются на сервере из каталога приложения. Они применяют миграции и собирают статику, но не удаляют данные PostgreSQL или медиафайлы.

Перед обновлением проверьте, что `origin` указывает на private-репозиторий с этой версией проекта:

```bash
cd /home/obuhov/backend
git remote -v
# Только при переносе на новый репозиторий настройте адрес один раз:
# git remote set-url origin <URL-private-репозитория>
git pull --ff-only origin main
source venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py check --deploy
sudo systemctl restart gunicorn digital-textbook-celery
sudo systemctl reload nginx
```

После обновления проверьте службы и страницу входа:

```bash
systemctl is-active postgresql redis-server nginx gunicorn digital-textbook-celery
curl -I https://ваш-домен/login/
```

Для журналов используйте:

```bash
sudo journalctl -u gunicorn -u digital-textbook-celery --since today
sudo journalctl -u nginx --since today
```

### Мониторинг, задачи и резервные копии

- Мониторинг доступен суперпользователям Django в `/admin/monitoring/`.
- Prometheus и exporters настроены файлами из `ops/monitoring/` и слушают loopback-интерфейс сервера.
- Скрипты обслуживания, Nginx и systemd drop-in конфигурации находятся в `ops/`.
- PostgreSQL и `media/` резервируются на сервере в `/var/backups/digital-textbook`; состояние отображается в админке. На сервере хранятся последние 14 копий.
- Резервная копия на том же сервере помогает при ошибке приложения, но не заменяет копию вне сервера.
- При обновлении уже работающего сервера не переустанавливайте systemd-юниты и службы без необходимости. Для изменения инфраструктуры сначала проверьте действующие конфигурации в `/etc/systemd/system/` и `/etc/nginx/`.

## Основные адреса сайта

| Адрес | Назначение |
|---|---|
| `/` | Главная, нужен вход |
| `/catalog/` | Каталог оборудования |
| `/catalog/<id>/` | Карточка оборудования |
| `/digital-textbook/` | Учебник и AI-помощник, нужен вход |
| `/news/` | Новости |
| `/login/`, `/register/` | Вход и регистрация |
| `/admin/` | Админка Django |
| `/admin/monitoring/` | Мониторинг, только для суперпользователей |
| `/ai/ask/` | API AI, требует входа и CSRF-проверки |
| `/ai/status/` | Статус AI, требует входа |
| `/api/pdf/page/?page=42` | Страница PDF для авторизованной сессии |

## Типовые действия и диагностика

```bash
python manage.py check
python manage.py showmigrations
python manage.py rebuild_textbook_embeddings
```

- **Не открывается сайт локально:** проверьте `DJANGO_DEBUG=true`, доступность PostgreSQL и соответствие `POSTGRES_*` локальной базе.
- **AI показывает «офлайн»:** проверьте Redis, запущенный Celery worker, `GIGACHAT_AUTH_KEY` и наличие активного учебника. Индекс создаётся командой `rebuild_textbook_embeddings`.
- **Учебник не открывается:** проверьте авторизацию, активный PDF и права Nginx на приватный кэш; PDF не должен раздаваться напрямую из `/media/`.
- **Нужен новый администратор:** выполните `python manage.py createsuperuser` для локальной базы или используйте уже настроенное окружение сервера.

## Файлы, которые не следует коммитить

`.env`, секреты, `db.sqlite3`, `media/`, `staticfiles/`, виртуальное окружение, локальный PDF-кэш и индекс `core/chroma_db/` исключены через `.gitignore`. Для нового клона перенесите необходимые медиа из защищённого хранилища и заново постройте индекс AI по активному PDF.
