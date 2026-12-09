# F2-diploma-project

Кваліфікаційний проєкт бакалавра зі спеціальності F2 «Інженерія програмного забезпечення».

- **Робоча назва теми:** Подієво-орієнтована система гейміфікованого трекінгу читання з модулем розпізнавання книжкових полиць
- **Робоча назва продукту:** Babelshelf

## Структура репозиторію

```text
.
├── docs/                документація за принципом Docs-as-Code
├── src/
│   ├── backend/         серверна частина: Python 3.12, FastAPI, SQLAlchemy, Alembic
│   │   ├── babelshelf/
│   │   │   ├── modules/ модулі за обмеженими контекстами (identity, catalog, library,
│   │   │   │            scanner, reading, notes, gamification); фасад модуля — api.py
│   │   │   ├── shared/  спільна інфраструктура: БД, Redis, Correlation ID, RFC 9457
│   │   │   └── system/  службові кінцеві точки (/health)
│   │   ├── migrations/  міграції Alembic (схема PostgreSQL на модуль)
│   │   └── tests/
│   └── frontend/        клієнтська частина: Vue 3, TypeScript, Vite, Pinia, Tailwind CSS;
│                        Caddy роздає збірку і передає /api/* серверній частині
└── docker-compose.yml   локальне середовище
```

## Запуск

Потрібні Docker Desktop, а для розробки без контейнерів — Python 3.11+ з [uv](https://docs.astral.sh/uv/) і Node.js 22.18+.

```bash
docker compose up -d --build
```

- Клієнт: <http://localhost:8080>
- Перевірка стану API: <http://localhost:8080/api/v1/health>
- Інтерактивна документація API (крім production): <http://localhost:8000/api/docs>

Сервіс `migrate` застосовує міграції перед стартом API. PostgreSQL доступний на хості через порт 5433 (змінна `POSTGRES_HOST_PORT`), Redis — через 6379.

### Серверна частина

```bash
cd src/backend
uv sync
uv run uvicorn babelshelf.main:create_app --factory --reload
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run lint-imports
uv run pytest
```

Інтеграційні тести (міграції, API модулів) виконуються, якщо задано `BABELSHELF_TEST_DATABASE_URL` і `BABELSHELF_TEST_REDIS_URL`, наприклад `postgresql+asyncpg://babelshelf:babelshelf@127.0.0.1:5433/babelshelf_test` і `redis://127.0.0.1:6379/15` (базу `babelshelf_test` створити один раз). Без них виконуються лише модульні тести.

### Клієнтська частина

```bash
cd src/frontend
npm ci
npm run dev
npm run lint:check && npm run format:check && npm run type-check && npx vitest run
```

Під час `npm run dev` запити `/api` передаються на `http://localhost:8000`.

## Безперервна інтеграція

| Workflow | Перевірки |
| --- | --- |
| `backend-ci.yml` | Ruff, mypy (strict), import-linter (межі модулів), pytest з PostgreSQL і покриттям ≥ 70 % |
| `frontend-ci.yml` | oxlint, ESLint, Prettier, vue-tsc, Vitest, збирання |
| `security.yml` | Gitleaks (секрети в історії Git), Trivy (вразливості залежностей, Dockerfile, секрети); щотижня і для кожного PR |

## Документація

- [Зміст і календарний план](docs/README.md) — навігація за розділами пояснювальної записки та статус етапів.
- [Thesis Proposal](docs/proposal.md) — назва, актуальність, тип архітектури, ключові функції та технологічний стек.

## Угоди

Повідомлення комітів оформлюються за специфікацією [Conventional Commits](https://www.conventionalcommits.org/).
