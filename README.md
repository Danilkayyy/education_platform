# Цифровая платформа технологического оборудования

Веб-платформа на Django: каталог оборудования, новости, цифровой учебник с защищённым просмотром PDF и AI-помощник по учебнику.

## Возможности

- Каталог с поиском и фильтрами, карточки оборудования, изображения, 3D-модели и VR-ссылки.
- Постраничный просмотр учебника для авторизованных пользователей.
- AI-помощник на базе Qwen3.8-27B-Multimodal и поиска по ChromaDB.
- Админка Django с журналом и мониторингом сервера, очередью AI и резервными копиями.
- PostgreSQL для данных, Redis для общего кэша и очередей фоновых задач.

## Технологии

- Python 3.10–3.11, Django 5.2.
- PostgreSQL, Redis, Celery.
- PDF: pypdf, PyMuPDF, PDF.js.
- AI/RAG: OpenAI-compatible Qwen API, Redis, ChromaDB, `intfloat/multilingual-e5-base`.
- HTML, CSS, JavaScript, Three.js.

**Поддерживается только PostgreSQL.** SQLite и MySQL не используются ни локально, ни на сервере. Все подключения к базе и ключи задаются через окружение, а не в исходниках.

## Быстрый запуск через Docker

Локальный Compose поднимает PostgreSQL, отдельные Redis для кеша и очереди Celery, Django/Gunicorn, worker, Nginx и Portainer. Сайт и Portainer можно открыть с другого устройства той же Wi-Fi сети. PostgreSQL и Redis доступны только внутри Docker-сети.

В PowerShell из корня проекта:

```powershell
Copy-Item .env.example .env
```

Откройте `.env` и замените `DJANGO_SECRET_KEY` и `POSTGRES_PASSWORD` случайными локальными значениями. `DJANGO_ALLOWED_HOSTS=*` предназначен только для локального демонстрационного запуска; production-настройки Django отклоняют wildcard, когда `DJANGO_DEBUG=false`. Файл `.env` исключён из Git и Docker-образа. Для локального AI задайте `QWEN_API_KEY`; сервер читает ключ из отдельного файла. Без ключа сайт работает, а AI-помощник остаётся офлайн.

Запустите стек и проверьте его состояние:

```powershell
.\ops\local-stack.ps1 -Action Start
docker compose exec web python manage.py createsuperuser
.\ops\local-stack.ps1 -Action Status
```

Скрипт ждёт готовности контейнеров и выводит адреса сайта и Portainer для активных сетевых интерфейсов. По умолчанию сайт доступен на порту 18080, Portainer по HTTP — на 19443, по HTTPS — на 19444. При первом открытии Portainer создайте собственную учётную запись администратора; готового логина и пароля в конфигурации нет. HTTP используйте только в доверенной локальной сети: учётные данные и сессия в этом режиме не шифруются. HTTPS-сертификат Portainer создаётся самим приложением и может вызвать предупреждение браузера.

Для управления и диагностики:

```powershell
.\ops\local-stack.ps1 -Action Restart
.\ops\local-stack.ps1 -Action Diagnose
.\ops\local-stack.ps1 -Action Stop
```

Обычная остановка сохраняет named volumes: PostgreSQL, брокер Redis, медиа, статика, приватный PDF-кэш, Chroma, кэш моделей и Portainer. Redis-кэш краткоживущий и хранится только в памяти. Не используйте `docker compose down -v`, если нужно оставить данные: эта команда удалит локальную PostgreSQL, файлы, индекс Chroma и состояние Portainer. Индекс учебника можно построить после загрузки PDF через админку:

```powershell
docker compose exec web python manage.py rebuild_textbook_embeddings
```

Логи доступны через `docker compose logs -f web worker nginx`. В Docker-образ не попадают `.env`, секреты, пользовательские медиа, индекс Chroma и кэш защищённых страниц учебника.

## Проверка тестов

Полный набор тестов запускается в отдельном временном Docker Compose-проекте на серверном образе приложения. Исходники подключаются в контейнер только для чтения; PostgreSQL и Redis создаются отдельно, а тестовые контейнеры и данные удаляются после завершения. Рабочие база и Redis не используются.

```bash
bash ops/test/run_server_tests.sh
```

На сервере, где Docker доступен только через `sudo`, запустите `sudo bash ops/test/run_server_tests.sh`.

## Оценка качества поиска по учебнику

После построения индекса выполните фиксированный тест из 40 запросов. Чтобы увидеть целевые страницы, ранги и первые десять найденных страниц по каждому вопросу, добавьте `--include-diagnostics`. В диагностике нет текста фрагментов учебника.

```bash
docker compose exec web python manage.py evaluate_textbook_rag --include-diagnostics
```

### Доступ с других устройств и смена Wi-Fi

В `.env.example` локальный сайт и Portainer привязаны к `0.0.0.0`, то есть слушают сетевые интерфейсы компьютера. Ограничьте привязку локальным компьютером, задав `DEMO_BIND_IP=127.0.0.1` и `PORTAINER_BIND_IP=127.0.0.1`. Для устройств в той же сети Windows Firewall должен разрешать входящие подключения к 18080, 19443 и 19444 на частном сетевом профиле. Убедитесь, что Wi-Fi точка не изолирует клиентов друг от друга.

После запуска выполните:

```powershell
.\ops\local-stack.ps1 -Action Urls
```

Откройте показанный IPv4-адрес ноутбука с другого устройства той же доступной LAN. Сайт использует порт 18080, Portainer — 19443 по HTTP или 19444 по HTTPS. Если адрес или порт не отвечает, выполните `.\ops\local-stack.ps1 -Action Diagnose`; команда проверяет состояние Compose и локальные HTTP/TCP endpoints, но не меняет Windows Firewall.

После подключения к другой Wi-Fi сети IPv4 ноутбука может измениться. Контейнеры не нужно пересобирать из-за смены сети, но старый URL может перестать вести к ноутбуку. Повторно запустите команду `Urls` и используйте актуальный адрес. Доступ с устройств в произвольной внешней сети требует отдельного VPN или внешнего адреса и не включается этой настройкой.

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
pip install torch==2.10.0 --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
pip install -r requirements-rag.txt  # русская нормализация BM25
```

Первое скачивание PyTorch и модели эмбеддингов может занять время и потребовать несколько гигабайт свободного места.

### 3. Настройте локальное окружение

Эти значения действуют только в текущем окне PowerShell. Подставьте пароль, указанный при создании пользователя PostgreSQL. Для AI задайте `QWEN_API_KEY`; запросы отправляются на OpenAI-совместимый endpoint Qwen.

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
$env:QWEN_API_KEY = 'ваш-ключ-qwen'
```

Не добавляйте настоящие ключи или пароли в README, `.env` под Git или исходный код. При необходимости укажите `QWEN_CA_BUNDLE` с путём к PEM-файлу доверенных сертификатов. Запросы к API используют HTTPS, ключ не попадает в браузер.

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

Для прямого запуска Django из локального виртуального окружения также задайте `DB_ENGINE=postgresql` и параметры доступной PostgreSQL, как в шаге 3. Django завершит запуск с понятной ошибкой конфигурации, если база или её параметры отсутствуют.

## Развёртывание и обновление сервера

Этот раздел описывает рабочий Linux-сервер проекта. На нём нужны PostgreSQL, Redis, Nginx, виртуальное окружение Python, Gunicorn и Celery. Django в production завершается ошибкой конфигурации, если не заданы PostgreSQL, Redis или каталог приватного PDF-кэша; тихого перехода на SQLite или локальный кэш нет.

### Секреты и системные службы

Production-переменные хранятся вне репозитория в системных файлах окружения:

- `/etc/digital-textbook.env` — Django, Redis и приватный кэш.
- `/home/obuhov/.config/digital-textbook/qwen-api-key` — отдельный файл ключа Qwen, доступный только серверному процессу и смонтированный в контейнер read-only.
- `/etc/digital-textbook-db.env` — параметры PostgreSQL и резервного копирования.

Основные параметры: `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=false`, `DJANGO_ALLOWED_HOSTS`, `DJANGO_USE_HTTPS=true`, `DJANGO_CSRF_TRUSTED_ORIGINS`, `DB_ENGINE=postgresql`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT`, `REDIS_URL`, `PRIVATE_CACHE_ROOT`, `QWEN_API_KEY_FILE`, `QWEN_API_BASE`, `QWEN_MODEL`, `QWEN_API_TIMEOUT_SECONDS` (ожидание генерации, по умолчанию 40 секунд, допустимый диапазон 5–45 секунд) и URL Celery. Пароли, ключи и содержимое этих файлов в Git не загружайте.

Nginx завершает HTTPS и отдаёт статику и защищённый кэш страниц PDF. Обычные медиа лежат в `media/`; пользовательские файлы, PostgreSQL, Redis и каталог Chroma не являются частью Git-репозитория. Не удаляйте их при обновлении кода.

### Запуск приложения в Docker на сервере

`compose.server.yaml` запускает тот же образ, что и локальная сборка, но использует уже установленные на сервере PostgreSQL и Redis, системный Nginx и существующие каталоги данных. База и медиа не копируются в контейнер. Секреты Django и базы остаются в `/etc/digital-textbook.env` и `/etc/digital-textbook-db.env`; ключ Qwen хранится отдельно в файле с правами `0600` и монтируется в контейнер только для чтения.

После установки Docker Engine из официального репозитория Docker установите Buildx plugin: он нужен для сборки конфигурации с `network: host`. Проверьте UID/GID пользователя приложения и включите автозапуск Docker:

```bash
id obuhov
sudo systemctl enable --now docker
sudo apt install docker-buildx-plugin
docker compose version
docker buildx version
```

Сборка выполняется через Buildx Bake, потому что `compose.server.yaml` использует `network: host` на этапе установки зависимостей. Buildx требует явного разрешения `--allow network.host`. Значение `PRIVATE_CACHE_ROOT=/tmp` нужно только Bake для интерполяции Compose-файла во время сборки; при запуске контейнеров Compose читает фактический путь из серверного env-файла.

Из каталога приложения проверьте production-конфигурацию, создайте резервную копию и сначала поднимите только web. Старый Celery worker пока продолжает выполнять задачи:

```bash
cd /home/obuhov/workspaces/education-platform-live-pdf-lock-20261214
docker compose --env-file /etc/digital-textbook.env --env-file /etc/digital-textbook-db.env -f compose.server.yaml config --quiet
sudo systemctl start digital-textbook-backup.service
sudo env PRIVATE_CACHE_ROOT=/tmp docker buildx bake --allow network.host --file compose.server.yaml --progress plain --load web
docker compose --env-file /etc/digital-textbook.env --env-file /etc/digital-textbook-db.env -f compose.server.yaml up --no-build -d --wait --wait-timeout 180 web
docker compose --env-file /etc/digital-textbook.env --env-file /etc/digital-textbook-db.env -f compose.server.yaml ps
docker compose --env-file /etc/digital-textbook.env --env-file /etc/digital-textbook-db.env -f compose.server.yaml exec -T web python /app/ops/docker/healthcheck.py 8001
```

Compose подключает к контейнеру текущие `media/`, `staticfiles/`, `core/chroma_db/`, кэш учебника из `PRIVATE_CACHE_ROOT` и `/home/obuhov/.cache`. Каталоги должны быть доступны на запись пользователю приложения; `APP_UID` и `APP_GID` можно задать в окружении команды, если `obuhov` не использует UID/GID `1000`.

Для production-сервера с уже заполненным /home/obuhov/.cache задайте HF_HUB_OFFLINE=1 в /etc/digital-textbook.env: E5 и reranker будут загружаться из локального кэша без сетевых проверок Hugging Face. На новом сервере оставьте значение 0 до первой успешной загрузки моделей, затем включите offline-режим. Он не отключает обращения к API Qwen.

После успешной проверки контейнера `web` поменяйте в конфигурации виртуального хоста Nginx только upstream приложения с Unix-сокета Gunicorn на `http://127.0.0.1:8001`, проверьте конфигурацию (`nginx -t`) и перезагрузите Nginx. Проверка готовности требует прямого HTTP 200 от Gunicorn, поэтому HTTPS-редирект считается ошибкой. Затем остановите старые `gunicorn` и `digital-textbook-celery` и запустите контейнерный worker:

```bash
sudo systemctl stop gunicorn digital-textbook-celery
docker compose --env-file /etc/digital-textbook.env --env-file /etc/digital-textbook-db.env -f compose.server.yaml up -d worker
docker compose --env-file /etc/digital-textbook.env --env-file /etc/digital-textbook-db.env -f compose.server.yaml exec -T web python manage.py check_ai_worker --timeout 60
```

Так при проверке нового web старый worker остаётся активным, а после переключения не запускаются два Celery worker одновременно. TLS, текущий Nginx, PostgreSQL, Redis и резервное копирование остаются на хосте.

Контейнеры web и worker используют `restart: unless-stopped`; после перезагрузки сервера их поднимет Docker. Миграцию `0012_query_indexes` Compose применяет к текущей PostgreSQL до запуска web и worker. Для отката верните upstream Nginx на прежний Unix-сокет, остановите контейнерный worker и запустите systemd-службы.

### Обновление кода после перехода сервера на Docker

На сервере храните рабочий репозиторий и отдельный каталог релиза. Перед обновлением убедитесь, что рабочая копия чистая и доступ к GitHub настроен. Команды ниже выполняются от пользователя приложения. Каталог релиза должен быть новым.

```bash
repo=/home/obuhov/workspaces/education-platform-main
test -z "$(git -C "$repo" status --porcelain)" || exit 1
git -C "$repo" fetch origin main
git -C "$repo" merge --ff-only origin/main
revision=$(git -C "$repo" rev-parse --short HEAD)
release="/home/obuhov/workspaces/education-platform-live-$revision"
mkdir "$release"
git -C "$repo" archive HEAD | tar -x -C "$release"
ln -s /home/obuhov/backend/media "$release/media"
ln -s /home/obuhov/backend/staticfiles "$release/staticfiles"
ln -s /home/obuhov/backend/core/chroma_db "$release/core/chroma_db"
sudo bash "$release/ops/deploy/update_server.sh"
```

Скрипт проверяет Compose, собирает образ, запускает резервное копирование и обновляет web и worker. После запуска он проверяет HTTP и AI-воркер. При ошибке переключения скрипт восстанавливает предыдущий образ, если он доступен. Откат образа не отменяет миграции PostgreSQL. Миграции должны сохранять совместимость с предыдущей версией приложения.

Каталоги данных и файлы окружения должны уже существовать. Значения `APP_UID` и `APP_GID` при необходимости передайте через окружение `sudo`. Не запускайте обновление одновременно из разных каталогов.

Для диагностики проверяйте контейнеры, журналы и службы хоста из каталога активного релиза:

```bash
docker compose --env-file /etc/digital-textbook.env --env-file /etc/digital-textbook-db.env -f compose.server.yaml ps
docker compose --env-file /etc/digital-textbook.env --env-file /etc/digital-textbook-db.env -f compose.server.yaml logs --since 1h web worker
systemctl is-active postgresql redis-server nginx
sudo journalctl -u nginx --since today
```

### Мониторинг, задачи и резервные копии

- Мониторинг доступен суперпользователям Django в `/admin/monitoring/`.
- Prometheus и exporters настроены файлами из `ops/monitoring/` и слушают loopback-интерфейс сервера.
- Скрипты обслуживания, Nginx и systemd-конфигурации находятся в `ops/`. Ежечасная очистка AI-заданий и ежедневная очистка PDF-кэша запускаются systemd-таймерами в текущем Docker-образе приложения, поэтому они используют тот же код, что и web и worker.
- PostgreSQL и `media/` резервируются на сервере в `/var/backups/digital-textbook`; состояние отображается в админке. На сервере хранятся последние 14 копий.
- Новые копии содержат SHA-256 для базы и архива медиа. Проверить копию можно командой `sudo /usr/local/sbin/digital-textbook-backup --verify /var/backups/digital-textbook/backup-YYYYMMDDTHHMMSSZ`. Старые копии без контрольных сумм этой командой не проверяются.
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
- **AI показывает «офлайн»:** проверьте Redis, Celery worker, файл ключа Qwen и наличие активного учебника. Провайдер ограничивает частоту пятью запросами в минуту; общий скользящий лимитер использует Redis и действует на каждый вызов модели, включая повторную генерацию. Индекс создаётся командой `rebuild_textbook_embeddings`.
- **Учебник не открывается:** проверьте авторизацию, активный PDF и права Nginx на приватный кэш; PDF не должен раздаваться напрямую из `/media/`.
- **Нужен новый администратор:** выполните `python manage.py createsuperuser` для локальной базы или используйте уже настроенное окружение сервера.

## Файлы, которые не следует коммитить

`.env`, секреты, `db.sqlite3`, `media/`, `staticfiles/`, виртуальное окружение, локальный PDF-кэш и индекс `core/chroma_db/` исключены через `.gitignore`. Для нового клона перенесите необходимые медиа из защищённого хранилища и заново постройте индекс AI по активному PDF.
## Настройка гибридного RAG

Параметры BM25, E5 и Cross-Encoder задаются переменными окружения (пример — `.env.example`). Текущая конфигурация извлекает до 100 фрагментов (`RAG_RERANKER_CANDIDATE_POOL=100`), оставляет до 40 лучших уникальных страниц (`RAG_RERANKER_CANDIDATES=40`) и ранжирует их Cross-Encoder с весом `RAG_RERANKER_WEIGHT=0.75`. Это не позволяет нескольким фрагментам одной страницы вытеснить другие страницы из пула модели. Веса E5/BM25 задаются через `RAG_LEXICAL_RRF_WEIGHT`, константа RRF — через `RAG_RRF_RANK_CONSTANT`; профиль поиска включён в ключ кэша.

Фиксированный замер запускается командой `python manage.py evaluate_textbook_rag --include-diagnostics`. Для последовательного сравнения значений `K` и веса используйте `python manage.py benchmark_rag_grid --candidates 50 --weights 0.5 0.75 1.0 --output-dir /tmp/rag-weight-sweep`. Результаты замера 16.12.2026 и ограничения методики находятся в `docs/benchmarks/rag-weight-sweep-2026-12-16.md`.
