# Repolith

Repolith помогает разработчикам разобраться в незнакомом репозитории и найти нужный фрагмент кода. В дальнейшем система будет формировать ответы на вопросы по найденным фрагментам. Такой подход называется RAG (Retrieval-Augmented Generation).

## Объём практики

Цель практики — собрать рабочий прототип. Пользователь загружает ZIP с кодом Python-репозитория, затем он просматривает дерево файлов, выполняет поиск и открывает найденный фрагмент по пути к файлу и номерам строк.


## Архитектура

```text
Repolith/
├── backend/                           # Серверная часть на FastAPI
│   ├── Dockerfile
│   ├── pyproject.toml
│   ├── uv.lock
│   ├── migrations/                    # Изменения схемы PostgreSQL
│   │   ├── env.py                     # Подключение Alembic к базе данных
│   │   ├── script.py.mako             # Шаблон новой миграции
│   │   └── versions/                  # Файлы миграций
│   ├── src/repolith/                  # Пакет приложения
│   │   ├── main.py                    # Точка входа FastAPI
│   │   ├── api/                       # Маршруты HTTP API
│   │   ├── db/                        # Модели и подключение к PostgreSQL
│   │   ├── projects/                  # Место для работы с загруженными проектами
│   │   ├── analysis/                  # Место для разбора файлов Python
│   │   └── search/                    # Место для индексации и поиска
│   └── tests/                         # Тесты
├── frontend/                          # Пользовательский интерфейс на Vue
│   ├── Dockerfile
│   ├── index.html
│   ├── package.json
│   ├── package-lock.json
│   ├── tsconfig.json
│   ├── vite.config.ts
│   ├── nginx.conf
│   └── src/                           # Код интерфейса
│       ├── main.ts
│       ├── App.vue
│       ├── api/                       # Запросы к серверной части
│       ├── components/                # Место для общих компонентов интерфейса
│       └── views/                     # Место для страниц интерфейса
├── data/                              # Данные для локального запуска
│   └── archives/                      # Локальный каталог для исходных ZIP
├── docs/
├── fixtures/                          # Данные для проверок
│   └── demo-repository/               # Место для контрольного репозитория
├── .env.example
├── compose.dev.yaml
├── compose.prod.yaml
└── README.md
```

## База данных и хранение данных

![Схема базы данных Repolith](docs/assets/erd.svg)

- PostgreSQL — проекты, загруженные версии репозиториев, исходный код и поисковый индекс. Для полнотекстового поиска в таблице `chunks` запланированы поле `search_vector` типа `tsvector` и GIN-индекс по нему.
- `/data/archives/` — исходные ZIP. Локально используется каталог `./data/archives/`, на сервере — том Docker.
- `/tmp/repolith/imports/` — временные файлы распакованных репозиториев.

## Технологии и версии

| Компонент | Версии |
|---|---|
| Серверная часть | Python 3.12.13, FastAPI 0.165.0, Uvicorn 0.55.0, SQLAlchemy 2.1.9, Alembic 1.20.1, psycopg 3.3.9, uv 0.13.9 |
| Интерфейс | Node.js 24.16.0, Vue 3.5.46, TypeScript 5.9.3, Vite 8.4.0 |
| Инфраструктура | PostgreSQL 18.7, Nginx 1.30.0, Docker Compose |


## Запуск

Для обоих режимов нужны Docker и Docker Compose.
Команды выполняются из корня проекта.

### Локальная разработка

```sh
docker compose -f compose.dev.yaml up --build
```

### Серверная сборка

Создайте `.env` по примеру `.env.example` и задайте пароль базы данных в `POSTGRES_PASSWORD`. Адрес и порт сервера задают `BIND_ADDRESS` и `WEB_PORT`.

```sh
docker compose -f compose.prod.yaml up -d --build
```

## Проверка

Документация API открывается по пути `/api/docs`. Проверка:

```sh
curl http://localhost:5173/api/health
curl http://localhost:8080/api/health
```
