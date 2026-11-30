# РОЗДІЛ 2. ПРОЄКТУВАННЯ АРХІТЕКТУРИ СИСТЕМИ

Архітектуру описано за моделлю C4 (Simon Brown) на трьох рівнях: контекст системи, контейнери та компоненти критичного контейнера. Діаграми подано у форматі Mermaid.js (Diagrams-as-Code) у нотації C4: тип кожного елемента вказано в квадратних дужках ([Person], [Software System], [Container: технологія], [Component: тип]), кольори відповідають стандартній палітрі C4, зв’язки підписано дією та протоколом. Вимоги, на які посилаються описи, визначено в [специфікації вимог](srs.md); ключові архітектурні рішення зафіксовано в [ADR](adr/).

## 2.1 Контекстне та контейнерне моделювання системи (C4 Model)

<a id="diagram-level1"></a>

### 2.1.1 Рівень 1. System Context

```mermaid
flowchart TB
  reader(["<b>Читач</b><br/>[Person]<br/><br/>Веде особисту бібліотеку, фіксує<br/>читання, сканує полиці, створює нотатки"])
  admin(["<b>Адміністратор</b><br/>[Person]<br/><br/>Налаштовує правила гейміфікації,<br/>запускає перебудову проєкцій"])

  bookoff["<b>BookOff</b><br/>[Software System]<br/><br/>Трекінг читання з розпізнаванням<br/>книжкових полиць і подієвою гейміфікацією"]

  gbooks["<b>Google Books API</b><br/>[Software System]<br/><br/>Основне джерело<br/>бібліографічних метаданих"]
  olib["<b>Open Library API</b><br/>[Software System]<br/><br/>Резервне джерело<br/>бібліографічних метаданих"]

  reader -. "Керує бібліотекою,<br/>завантажує фото полиць<br/>[HTTPS]" .-> bookoff
  admin -. "Налаштовує правила,<br/>запускає перебудову<br/>[HTTPS]" .-> bookoff
  bookoff -. "Пошук видань за назвою,<br/>автором, ISBN<br/>[REST / HTTPS, JSON]" .-> gbooks
  bookoff -. "Резервний пошук<br/>[REST / HTTPS, JSON]" .-> olib

  classDef person fill:#08427B,stroke:#073B6F,color:#fff
  classDef system fill:#1168BD,stroke:#0B4884,color:#fff
  classDef external fill:#999999,stroke:#8A8A8A,color:#fff
  class reader,admin person
  class bookoff system
  class gbooks,olib external
```

| Елемент | Тип | Опис | Трасування |
|---|---|---|---|
| Читач | Person | Основний користувач: бібліотека, сесії читання, сканер, нотатки, показники гейміфікації | [SRS-FUN-01…SRS-FUN-23](srs.md#21-модуль-ідентифікація-та-доступ), [SRS-FUN-25](srs.md#srs-fun-25) |
| Адміністратор | Person | Користувач із роллю admin: конфігурація правил нарахування та перебудова проєкцій | [SRS-FUN-24](srs.md#srs-fun-24), [SRS-NFR-SEC-06](srs.md#srs-nfr-sec-06) |
| BookOff | System | Система, що проєктується | [SRS, розділ 1](srs.md#1-system-context-контекст-системи) |
| Google Books API | System_Ext | Основне джерело метаданих; взаємодія REST / HTTPS, відповіді JSON, обмеження добовою квотою | [SRS-FUN-07](srs.md#srs-fun-07), [SRS-NFR-REL-04](srs.md#srs-nfr-rel-04) |
| Open Library API | System_Ext | Резервне джерело метаданих; використовується після розмикання Circuit Breaker | [SRS-NFR-REL-04](srs.md#srs-nfr-rel-04) |

Усі взаємодії користувачів із системою виконуються через HTTPS (TLS 1.2/1.3) відповідно до [SRS-NFR-SEC-07](srs.md#srs-nfr-sec-07).

<a id="diagram-level2"></a>

### 2.1.2 Рівень 2. Container

```mermaid
%%{init: {"flowchart": {"nodeSpacing": 30, "rankSpacing": 110}}}%%
flowchart LR
  reader(["<b>Читач</b><br/>[Person]<br/><br/>Веде бібліотеку, фіксує<br/>читання, сканує полиці"])
  admin(["<b>Адміністратор</b><br/>[Person]<br/><br/>Налаштовує правила<br/>гейміфікації"])

  subgraph bookoff["BookOff [Software System]"]
    direction LR
    spa["<b>Вебклієнт</b><br/>[Container: Vue 3, TypeScript]<br/><br/>SPA: бібліотека, статистика,<br/>сканер, нотатки, адмін-розділ"]
    mobile["<b>Android-клієнт</b><br/>[Container: Capacitor]<br/><br/>Та сама SPA у нативній<br/>оболонці; камера, штрихкод"]
    proxy["<b>Reverse Proxy</b><br/>[Container: Caddy 2]<br/><br/>TLS, HSTS, CORS,<br/>маршрутизація /api/v1"]
    api["<b>API-застосунок</b><br/>[Container: Python, FastAPI]<br/><br/>Модульний моноліт: identity, catalog,<br/>scanner, reading, notes, gamification"]
    worker["<b>Scanner Worker</b><br/>[Container: Celery, PaddleOCR]<br/><br/>Розпізнавання корінців<br/>і пошук кандидатів"]
    relay["<b>Outbox Relay</b><br/>[Container: Python]<br/><br/>Публікує події<br/>з outbox у Kafka"]
    consumer["<b>Gamification Consumer</b><br/>[Container: Python, aiokafka]<br/><br/>Ідемпотентне нарахування,<br/>CQRS-проєкції, щоденна<br/>перевірка серій"]
    s3[("<b>Сховище зображень</b><br/>[Container: MinIO]<br/><br/>Фото полиць,<br/>видалення через 24 год")]
    redis[("<b>Redis</b><br/>[Container: Redis 7]<br/><br/>Черга Celery, кеш,<br/>ліміти, ключі ідемпотентності")]
    pg[("<b>PostgreSQL</b><br/>[Container: PostgreSQL 16]<br/><br/>Схема на модуль,<br/>outbox, проєкції")]
    kafka[("<b>Apache Kafka</b><br/>[Container: KRaft, 1 брокер]<br/><br/>Журнал доменних<br/>подій, DLQ")]
    mon["<b>Моніторинг</b><br/>[Container: OTel Collector,<br/>Prometheus, Grafana]<br/><br/>Метрики, траси, сповіщення"]
  end

  bib["<b>Google Books API,<br/>Open Library API</b><br/>[Software System]<br/><br/>Бібліографічні метадані"]

  reader -. "Використовує<br/>[HTTPS]" .-> spa
  reader -. "Використовує<br/>[Android]" .-> mobile
  admin -. "Адмін-розділ<br/>[HTTPS]" .-> spa
  spa -. "Виклики API<br/>[REST / HTTPS]" .-> proxy
  mobile -. "Виклики API<br/>[REST / HTTPS]" .-> proxy
  proxy -. "Проксіювання<br/>[HTTP / TCP 8000]" .-> api
  api -. "Дані модулів + outbox<br/>[SQL / TCP 5432]" .-> pg
  api -. "Задачі, кеш, ліміти<br/>[RESP / TCP 6379]" .-> redis
  api -. "Запис фото<br/>[S3 API / HTTP]" .-> s3
  api -. "Пошук видань<br/>[REST / HTTPS]" .-> bib
  api -. "Траси, метрики<br/>[OTLP / gRPC]" .-> mon
  worker -. "Отримання задач<br/>[RESP / TCP 6379]" .-> redis
  worker -. "Читання фото<br/>[S3 API / HTTP]" .-> s3
  worker -. "Результат + outbox<br/>[SQL / TCP 5432]" .-> pg
  worker -. "Пошук кандидатів<br/>[REST / HTTPS]" .-> bib
  relay -. "Вибірка outbox<br/>[SQL / TCP 5432]" .-> pg
  relay -. "Публікація подій<br/>[Kafka / TCP 9092]" .-> kafka
  consumer -. "Споживання подій<br/>[Kafka / TCP 9092]" .-> kafka
  consumer -. "Оновлення проєкцій<br/>[SQL / TCP 5432]" .-> pg

  classDef person fill:#08427B,stroke:#073B6F,color:#fff
  classDef container fill:#438DD5,stroke:#3C7FC0,color:#fff
  classDef external fill:#999999,stroke:#8A8A8A,color:#fff
  class reader,admin person
  class spa,mobile,proxy,api,worker,relay,consumer,pg,redis,kafka,s3,mon container
  class bib external
  style bookoff fill:#ffffff,stroke:#444,stroke-dasharray:5 5,color:#000
```

**Опис контейнерів**

| Контейнер | Технологія | Відповідальність | Трасування |
|---|---|---|---|
| Вебклієнт | Vue 3, TypeScript, Vite | Інтерфейс користувача й адміністратора; виклики REST API | [SRS-FUN-01…SRS-FUN-25](srs.md#2-functional-requirements-функціональні-вимоги) |
| Android-клієнт | Capacitor | Нативна оболонка тієї самої SPA; доступ до камери, декодування EAN-13 на пристрої | [SRS-FUN-10](srs.md#srs-fun-10), [SRS-FUN-14](srs.md#srs-fun-14) |
| Reverse Proxy | Caddy 2 | TLS-термінація з автоматичними сертифікатами, HSTS, CORS, роздавання статичних файлів SPA | [SRS-NFR-SEC-07](srs.md#srs-nfr-sec-07) |
| API-застосунок | Python, FastAPI | Модулі identity, catalog, scanner (прийом зображень і статус задач), reading, notes, gamification (читання проєкцій). Автентифікація JWT, RBAC, Token Bucket, Idempotency-Key. Запис подій у outbox у транзакції модуля | [SRS-FUN-01…SRS-FUN-10](srs.md#srs-fun-01), [SRS-FUN-12…SRS-FUN-25](srs.md#srs-fun-12), [SRS-NFR-SEC-01…SRS-NFR-SEC-06](srs.md#srs-nfr-sec-01), [SRS-NFR-REL-03](srs.md#srs-nfr-rel-03) |
| Outbox Relay | Python | Окремий процес; публікує події з outbox у Kafka з ключем партиціювання `user_id` | [SRS-NFR-REL-02](srs.md#srs-nfr-rel-02), [ADR-001](adr/0001-choice-of-technology.md) |
| Gamification Consumer | Python, aiokafka | Ідемпотентні споживачі: нарахування досвіду, серії, рівні навичок, досягнення, сповіщення; перебудова проєкцій; щоденна періодична задача перевірки серій для сповіщень `streak_at_risk` і `streak_lost` | [SRS-FUN-20…SRS-FUN-25](srs.md#srs-fun-20), [SRS-NFR-PERF-05](srs.md#srs-nfr-perf-05), [SRS-NFR-REL-05](srs.md#srs-nfr-rel-05) |
| Scanner Worker | Celery, PaddleOCR, RapidFuzz | Розпізнавання корінців і формування кандидатів; деталізацію подано в підрозділі [2.2](#diagram-level3) | [SRS-FUN-11](srs.md#srs-fun-11), [SRS-NFR-PERF-04](srs.md#srs-nfr-perf-04), [SRS-NFR-QUAL-01](srs.md#srs-nfr-qual-01) |
| PostgreSQL | PostgreSQL 16 | Окрема схема на модуль; таблиці outbox і оброблених подій; CQRS-проєкції | [SRS-NFR-OPS-02](srs.md#srs-nfr-ops-02) |
| Redis | Redis 7 з ACL | Брокер задач Celery, кеш метаданих (Cache-Aside), лічильники Token Bucket, ключі ідемпотентності з TTL 24 год | [SRS-NFR-PERF-06](srs.md#srs-nfr-perf-06), [SRS-NFR-SEC-05](srs.md#srs-nfr-sec-05) |
| Apache Kafka | Kafka, KRaft, 1 брокер | Журнал доменних подій без обмеження строку зберігання; DLQ-топік | [SRS-NFR-REL-06](srs.md#srs-nfr-rel-06), [ADR-001](adr/0001-choice-of-technology.md) |
| Сховище зображень | MinIO (S3 API) | Тимчасове зберігання фото полиць; автоматичне видалення через 24 год | [SRS-NFR-SEC-08](srs.md#srs-nfr-sec-08) |
| OTel Collector, Prometheus і Grafana | OpenTelemetry, Prometheus, Grafana | Збір трас і метрик RED, панелі, сповіщення, синтетичні перевірки доступності | [SRS-NFR-OPS-03](srs.md#srs-nfr-ops-03), [SRS-NFR-REL-01](srs.md#srs-nfr-rel-01) |

**Протоколи взаємодії**

| Зв’язок | Протокол | Примітка |
|---|---|---|
| Клієнти → Reverse Proxy | REST / HTTPS (TLS 1.2/1.3) | JSON; `multipart/form-data` для зображень |
| Reverse Proxy → API | HTTP/1.1 / TCP 8000 | Внутрішня мережа Docker, порт не публікується назовні |
| API, Worker, Relay, Consumer → PostgreSQL | SQL / TCP 5432 | Драйвер asyncpg; окремі ролі СУБД на модуль |
| API, Worker → Redis | RESP / TCP 6379 | ACL-користувачі з мінімальними правами; Redis не публікується назовні |
| Relay, Consumer → Kafka | Kafka protocol / TCP 9092 | Ключ партиціювання `user_id` зберігає порядок подій користувача |
| API, Worker → MinIO | S3 API / HTTP | Внутрішня мережа Docker |
| API, Worker → Google Books, Open Library | REST / HTTPS | Таймаут, Retry, Circuit Breaker відповідно до [SRS-NFR-REL-04](srs.md#srs-nfr-rel-04) |
| API, Worker, Consumer → Моніторинг (OTel Collector) | OTLP / gRPC 4317 | Траси та метрики; на діаграмі показано зв’язок від API, інші процеси експортують дані аналогічно |

Окремий API Gateway і зовнішній провайдер ідентичності не використовуються: функції TLS-термінації та маршрутизації виконує Caddy, а автентифікацію, ліміти та перевірку прав — API-застосунок. Обґрунтування наведено в журналі архітектурного рев’ю (AI Insights, ЛР № 5).

## 2.2 Компонентне моделювання критичного сервісу системи

<a id="diagram-level3"></a>

Для деталізації обрано контейнер Scanner Worker: він виконує основне обчислювальне навантаження системи ([SRS-NFR-PERF-04](srs.md#srs-nfr-perf-04)) і реалізує ключову функцію ідентифікації видань ([SRS-FUN-11](srs.md#srs-fun-11)). Компоненти розподілено за шарами Clean Architecture: вхідний шар, шар застосунку, доменне ядро та вихідні адаптери. Доменне ядро залежить лише від інтерфейсів (портів); реалізації портів підставляються через композиційний корінь (Dependency Injection). Порти позначено в підписах зв’язків (наприклад, `[TextRecognizerPort]`), адаптери є їхніми реалізаціями.

```mermaid
flowchart TB
  redis[("<b>Redis</b><br/>[Container: Redis 7]<br/><br/>Черга задач Celery")]

  subgraph worker["Scanner Worker [Container: Python, Celery]"]
    direction TB
    consumer["<b>ScanTaskConsumer</b><br/>[Component: Celery task]<br/><br/>Приймає задачу ScanRequested,<br/>валідує payload (Pydantic)"]
    guard["<b>ScanJobGuard</b><br/>[Component: Guard]<br/><br/>Перевіряє власника і статус<br/>задачі, блокує повторну обробку"]
    errors["<b>TaskErrorHandler</b><br/>[Component: Celery signals]<br/><br/>До 2 повторів, потім<br/>статус «помилка»"]
    usecase["<b>RecognizeShelfUseCase</b><br/>[Component: Application Service]<br/><br/>Оркеструє конвеєр<br/>розпізнавання полиці"]
    grouper["<b>SpineGrouper</b><br/>[Component: Domain Service]<br/><br/>Групує фрагменти тексту<br/>за корінцями"]
    matcher["<b>CandidateMatcher</b><br/>[Component: Domain Service]<br/><br/>Оцінка схожості RapidFuzz,<br/>відсіювання за порогом"]
    ocr["<b>PaddleOcrAdapter</b><br/>[Component: Adapter]<br/><br/>Детекція, поворот ±90°,<br/>розпізнавання тексту"]
    catalog["<b>ResilientCatalogClient</b><br/>[Component: Adapter]<br/><br/>Кеш Redis, Retry, Circuit Breaker,<br/>резервне джерело"]
    storage["<b>S3ImageStorage</b><br/>[Component: Adapter]<br/><br/>Читання зображення<br/>за ключем"]
    telemetry["<b>TelemetryInstrumentation</b><br/>[Component: OpenTelemetry SDK]<br/><br/>Спани етапів конвеєра,<br/>гістограми тривалості"]
    uow["<b>PgScanUnitOfWork</b><br/>[Component: Repository]<br/><br/>Результат задачі + подія<br/>outbox в одній транзакції"]
  end

  s3[("<b>Сховище зображень</b><br/>[Container: MinIO]")]
  pg[("<b>PostgreSQL</b><br/>[Container: схема scanner]")]
  otel["<b>OTel Collector</b><br/>[Container: OpenTelemetry]"]
  bib["<b>Google Books API,<br/>Open Library API</b><br/>[Software System]"]

  redis -. "Доставка задачі<br/>[RESP / Celery]" .-> consumer
  consumer -. "Перевіряє задачу<br/>[виклик через DI]" .-> guard
  consumer -. "Запускає сценарій<br/>[виклик через DI]" .-> usecase
  errors -. "Обробляє винятки<br/>[Celery signals]" .-> consumer
  guard -. "Читає статус задачі<br/>[ScanUnitOfWorkPort]" .-> uow
  usecase -. "Групує фрагменти" .-> grouper
  usecase -. "Оцінює кандидатів" .-> matcher
  usecase -. "Розпізнає текст<br/>[TextRecognizerPort]" .-> ocr
  usecase -. "Шукає кандидатів<br/>[CandidateSourcePort]" .-> catalog
  usecase -. "Отримує зображення<br/>[ImageStoragePort]" .-> storage
  usecase -. "Фіксує результат<br/>[ScanUnitOfWorkPort]" .-> uow
  storage -. "GetObject<br/>[S3 API / HTTP]" .-> s3
  uow -. "Транзакція<br/>[SQL / TCP 5432]" .-> pg
  catalog -. "Пошук видань<br/>[REST / HTTPS]" .-> bib
  telemetry -. "Інструментує етапи<br/>[декоратор, контекст спану]" .-> usecase
  telemetry -. "Експорт спанів<br/>[OTLP / gRPC]" .-> otel

  classDef component fill:#85BBF0,stroke:#5D82A8,color:#000
  classDef container fill:#438DD5,stroke:#3C7FC0,color:#fff
  classDef external fill:#999999,stroke:#8A8A8A,color:#fff
  class consumer,guard,errors,usecase,grouper,matcher,ocr,catalog,storage,uow,telemetry component
  class redis,s3,pg,otel container
  class bib external
  style worker fill:#ffffff,stroke:#444,stroke-dasharray:5 5,color:#000
```

**Опис компонентів**

| Шар | Компонент | Роль | Взаємодія | Трасування |
|---|---|---|---|---|
| Вхідний | ScanTaskConsumer | Точка входу Celery-задачі; не містить бізнес-логіки | Отримує повідомлення з Redis; викликає валідатор, guard і сценарій через DI | [SRS-FUN-11](srs.md#srs-fun-11) |
| Вхідний | TaskPayloadValidator | Перевіряє структуру повідомлення (`job_id`, `user_id`, `image_key`, `schema_version`) моделлю Pydantic | Некоректне повідомлення відхиляється без повторів | [SRS-NFR-SEC-06](srs.md#srs-nfr-sec-06) |
| Вхідний | ScanJobGuard | Аналог guard для черги: повідомлення в Redis не є довіреним, тому власник і статус задачі звіряються із записом у PostgreSQL; повторна доставка задачі не запускає повторної обробки | Читає задачу через `ScanUnitOfWorkPort` | [SRS-NFR-SEC-06](srs.md#srs-nfr-sec-06), [SRS-NFR-REL-05](srs.md#srs-nfr-rel-05) |
| Вхідний | TaskErrorHandler | Глобальний обробник помилок задачі: тимчасові помилки — до 2 повторів, постійні — статус «помилка» | Сигнали Celery `task_failure`, `task_retry` | [SRS-NFR-REL-05](srs.md#srs-nfr-rel-05) |
| Наскрізний | TelemetryInstrumentation | Спан на кожен етап конвеєра, гістограма тривалості задачі | Експорт OTLP у OTel Collector | [SRS-NFR-PERF-04](srs.md#srs-nfr-perf-04), [SRS-NFR-OPS-03](srs.md#srs-nfr-ops-03) |
| Застосунок | RecognizeShelfUseCase | Оркестрація: зображення → OCR → групування → кандидати → оцінка → фіксація | Залежить лише від портів і доменних сервісів | [SRS-FUN-11](srs.md#srs-fun-11) |
| Домен | SpineGrouper | Групує фрагменти тексту за геометрією рамок у корінці | Чиста функція без залежностей від інфраструктури | [SRS-FUN-11](srs.md#srs-fun-11) |
| Домен | CandidateMatcher | Обчислює оцінку схожості (RapidFuzz, token set ratio) і відсіює кандидатів за порогом | Чиста функція; поріг задається конфігурацією | [SRS-NFR-QUAL-01](srs.md#srs-nfr-qual-01) |
| Порти | TextRecognizerPort, CandidateSourcePort, ImageStoragePort, ScanUnitOfWorkPort | Інтерфейси (Python Protocol), від яких залежить ядро | Реалізуються адаптерами; підміняються тестовими дублерами | — |
| Вихідний | PaddleOcrAdapter | Реалізація розпізнавання на PaddleOCR; модель завантажується один раз на процес | Реалізує `TextRecognizerPort` | [SRS-NFR-PERF-04](srs.md#srs-nfr-perf-04) |
| Вихідний | ResilientCatalogClient | Кеш Redis, таймаут 3 с, Retry, Circuit Breaker, резервне джерело Open Library | Реалізує `CandidateSourcePort` | [SRS-NFR-REL-04](srs.md#srs-nfr-rel-04), [SRS-NFR-PERF-06](srs.md#srs-nfr-perf-06) |
| Вихідний | S3ImageStorage | Читання зображення з MinIO | Реалізує `ImageStoragePort` | [SRS-NFR-SEC-08](srs.md#srs-nfr-sec-08) |
| Вихідний | PgScanUnitOfWork | Запис результату задачі та події `ScanCompleted` в outbox однією транзакцією | Реалізує `ScanUnitOfWorkPort` | [SRS-NFR-REL-02](srs.md#srs-nfr-rel-02) |

Автентифікація JWT у цьому контейнері не виконується: він не має вхідних HTTP-інтерфейсів. Перевірка токена й прав доступу виконується в API-застосунку під час прийому зображення ([SRS-FUN-10](srs.md#srs-fun-10)), а Scanner Worker повторно звіряє власника задачі з даними PostgreSQL. Redis доступний лише у внутрішній мережі Docker з ACL-автентифікацією.

## 2.3 Документування архітектурних рішень (Architecture Decision Records)

| ID | Рішення | Статус | Пов’язані вимоги |
|---|---|---|---|
| [ADR-001](adr/0001-choice-of-technology.md) | Вибір брокера доменних подій: Apache Kafka замість RabbitMQ і Redis Streams | Approved | [SRS-NFR-REL-02](srs.md#srs-nfr-rel-02), [SRS-NFR-REL-06](srs.md#srs-nfr-rel-06), [SRS-NFR-PERF-05](srs.md#srs-nfr-perf-05), [SRS-FUN-24](srs.md#srs-fun-24) |

## 2.4 Проєктування та моделювання баз даних

<a id="data-model"></a>

Шар збереження даних реалізовано в PostgreSQL 16. Кожен модуль модульного моноліту володіє окремою схемою: `identity`, `catalog`, `library`, `reading`, `notes`, `scanner`, `messaging`, `gamification`. Зовнішні ключі всередині схеми модуля є фізичними обмеженнями `FOREIGN KEY`; посилання між схемами різних модулів є логічними: стовпець зберігає ідентифікатор, а цілісність забезпечує код модуля-власника, що зберігає незалежність модулів (bounded contexts) і дає змогу в майбутньому винести модуль в окремий сервіс. Первинні ключі — UUIDv7, що генеруються застосунком: на відміну від UUIDv4 вони монотонно зростають у часі й не фрагментують B-Tree-індекси.

### 2.4.1 Схема доменних даних

```mermaid
erDiagram
  users ||--o{ refresh_tokens : "видає"
  users ||--o{ auth_events : "породжує"
  users ||--o{ library_entries : "веде"
  editions ||--o{ library_entries : "додається до"
  editions ||--o{ edition_genres : "має"
  genres ||--o{ edition_genres : "класифікує"
  library_entries ||--o{ reading_sessions : "фіксує"
  users ||--o{ notes : "створює"
  editions ||--o{ notes : "стосується"
  notes ||--o| plot_bug_details : "уточнює"
  notes ||--o| practical_actions : "уточнює"
  users ||--o{ tags : "визначає"
  notes ||--o{ note_tags : "позначена"
  tags ||--o{ note_tags : "застосовано"
  users ||--o{ scan_jobs : "ініціює"
  scan_jobs ||--o{ scan_candidates : "містить"
  editions |o--o{ scan_candidates : "пропонується"

  users {
    uuid id PK "UUIDv7"
    citext email UK "до 254 символів"
    text password_hash "Argon2id, формат PHC"
    user_role role "reader | admin"
    message_tone tone "classic | ironic"
    varchar timezone "IANA, до 64"
    timestamptz privacy_accepted_at
    timestamptz created_at
    timestamptz updated_at
    timestamptz deleted_at "soft delete, NULL"
  }
  refresh_tokens {
    uuid id PK
    uuid user_id FK
    uuid family_id "ланцюг ротації"
    char token_hash UK "SHA-256, 64 hex"
    timestamptz expires_at
    timestamptz used_at "NULL"
    timestamptz revoked_at "NULL"
    timestamptz created_at
  }
  auth_events {
    bigint id PK "identity"
    uuid user_id FK "NULL для невідомого email"
    auth_event_type event_type
    inet ip
    timestamptz created_at
  }
  editions {
    uuid id PK
    char isbn13 UK "13 цифр, NULL"
    varchar title "до 500"
    text_array authors "text[]"
    char language "ISO 639-1"
    int page_count "CHECK 1..10000"
    text cover_url
    edition_source source "google_books | open_library"
    varchar source_id
    timestamptz created_at
    timestamptz updated_at
  }
  genres {
    smallint id PK
    varchar name UK
  }
  edition_genres {
    uuid edition_id PK, FK
    smallint genre_id PK, FK
  }
  library_entries {
    uuid id PK
    uuid user_id FK "логічний, модуль identity"
    uuid edition_id FK "логічний, модуль catalog"
    entry_status status
    int version "оптимістичне блокування"
    timestamptz added_at
    timestamptz updated_at
  }
  reading_sessions {
    uuid id PK
    uuid library_entry_id FK
    uuid user_id FK "разом з library_entry_id"
    date session_date
    smallint duration_min "CHECK 1..1440"
    int page_from "CHECK >= 1"
    int page_to "CHECK >= page_from"
    timestamptz created_at
  }
  notes {
    uuid id PK
    uuid user_id FK
    uuid edition_id FK
    note_kind kind
    text body "до 10000"
    int page "NULL"
    int version
    timestamptz created_at
    timestamptz updated_at
    timestamptz deleted_at "NULL"
  }
  plot_bug_details {
    uuid note_id PK, FK
    severity severity
    text repro_steps "до 5000"
  }
  practical_actions {
    uuid note_id PK, FK
    action_status status
    timestamptz completed_at "NULL"
  }
  tags {
    uuid id PK
    uuid user_id FK
    varchar name "до 50, UNIQUE з user_id"
  }
  note_tags {
    uuid note_id PK, FK
    uuid tag_id PK, FK
  }
  scan_jobs {
    uuid id PK
    uuid user_id FK
    text image_key "ключ об'єкта MinIO"
    scan_status status
    smallint attempts "0..3"
    scan_error_code error_code "NULL"
    timestamptz created_at
    timestamptz started_at "NULL"
    timestamptz finished_at "NULL"
  }
  scan_candidates {
    uuid id PK
    uuid job_id FK
    smallint spine_index "0..59"
    varchar recognized_text "до 300"
    uuid edition_id FK "NULL"
    numeric score "NUMERIC(5,2), 0..100"
    timestamptz confirmed_at "NULL"
  }
```

### 2.4.2 Схема подій і проєкцій гейміфікації

Сутності `users` і `genres` на цій діаграмі показано як довідкові: їхні атрибути наведено в підрозділі 2.4.1.

```mermaid
erDiagram
  outbox_events ||--o{ processed_events : "обробляється"
  users ||--|| player_profiles : "має"
  users ||--o{ reading_days : "читав"
  users ||--o{ genre_skills : "розвиває"
  genres ||--o{ genre_skills : "визначає"
  users ||--o{ user_achievements : "отримує"
  achievements ||--o{ user_achievements : "присвоюється"
  users ||--o{ notifications : "отримує"
  users ||--o{ projection_rebuilds : "запускає"

  outbox_events {
    uuid id PK "event_id, CloudEvents id"
    varchar aggregate_type "library_entry, reading_session, note, scan_job"
    uuid aggregate_id
    uuid user_id "ключ партиціювання Kafka"
    event_type event_type
    smallint schema_version
    jsonb payload
    timestamptz occurred_at
    timestamptz published_at "NULL до публікації"
  }
  processed_events {
    varchar consumer_group PK
    uuid event_id PK, FK
    timestamptz processed_at
  }
  xp_rules {
    event_type event_type PK
    int xp "0..1000"
    int xp_per_page "0..100"
    boolean active
    int version
    uuid updated_by FK
    timestamptz updated_at
  }
  player_profiles {
    uuid user_id PK, FK
    bigint xp "CHECK >= 0"
    smallint level
    int current_streak
    int longest_streak
    date last_reading_date "NULL"
    int version
    timestamptz updated_at
  }
  reading_days {
    uuid user_id PK, FK
    date day PK "у часовому поясі користувача"
  }
  genre_skills {
    uuid user_id PK, FK
    smallint genre_id PK, FK
    int pages_read
    smallint level
    timestamptz updated_at
  }
  achievements {
    smallint id PK
    varchar code UK
    varchar title
    jsonb condition "умова присвоєння"
  }
  user_achievements {
    uuid user_id PK, FK
    smallint achievement_id PK, FK
    uuid source_event_id "подія-тригер"
    timestamptz awarded_at
  }
  notifications {
    uuid id PK
    uuid user_id FK
    notification_type type
    message_tone tone
    varchar message "до 500"
    timestamptz created_at
    timestamptz read_at "NULL"
  }
  projection_rebuilds {
    uuid id PK
    uuid requested_by FK
    rebuild_status status
    timestamptz started_at
    timestamptz finished_at "NULL"
  }
  users {
    uuid id PK
  }
  genres {
    smallint id PK
  }
```

### 2.4.3 Перелічувані типи

| Тип | Значення | Використання |
|---|---|---|
| `user_role` | `reader`, `admin` | `users.role` |
| `message_tone` | `classic`, `ironic` | `users.tone`, `notifications.tone` |
| `auth_event_type` | `login_succeeded`, `login_failed`, `logout`, `refresh_reuse_detected`, `account_deleted` | `auth_events.event_type` |
| `edition_source` | `google_books`, `open_library` | `editions.source` |
| `entry_status` | `planned`, `reading`, `finished`, `abandoned` | `library_entries.status` |
| `note_kind` | `note`, `quote`, `plot_bug`, `practical_action` | `notes.kind` |
| `severity` | `critical`, `major`, `minor`, `trivial` | `plot_bug_details.severity` |
| `action_status` | `todo`, `in_progress`, `done` | `practical_actions.status` |
| `scan_status` | `queued`, `processing`, `completed`, `failed` | `scan_jobs.status` |
| `scan_error_code` | `image_unreadable`, `no_text_detected`, `catalog_unavailable`, `processing_timeout` | `scan_jobs.error_code` |
| `event_type` | `library_entry_added`, `library_entry_status_changed`, `reading_session_logged`, `note_created`, `scan_completed` | `outbox_events.event_type`, `xp_rules.event_type` |
| `notification_type` | `achievement_awarded`, `streak_at_risk`, `streak_lost` | `notifications.type` |
| `rebuild_status` | `running`, `completed`, `failed` | `projection_rebuilds.status` |

Значення перелічуваних типів збігаються зі значеннями `enum` у контракті [openapi.yaml](api/openapi.yaml).

### 2.4.4 Специфікація таблиць

**identity.users** — облікові записи ([SRS-FUN-01](srs.md#srs-fun-01), [SRS-FUN-06](srs.md#srs-fun-06)).

| Поле | Тип | Обмеження | Опис |
|---|---|---|---|
| `id` | UUID | PK | Ідентифікатор UUIDv7 |
| `email` | CITEXT | NOT NULL, UNIQUE, довжина ≤ 254 | Адреса електронної пошти без урахування регістру |
| `password_hash` | TEXT | NOT NULL | Хеш Argon2id у форматі PHC ([SRS-NFR-SEC-02](srs.md#srs-nfr-sec-02)) |
| `role` | user_role | NOT NULL, DEFAULT `reader` | Роль RBAC |
| `tone` | message_tone | NOT NULL, DEFAULT `classic` | Тон сповіщень ([SRS-FUN-25](srs.md#srs-fun-25)) |
| `timezone` | VARCHAR(64) | NOT NULL, DEFAULT `Europe/Kyiv` | Часовий пояс IANA для обчислення серій ([SRS-FUN-21](srs.md#srs-fun-21)) |
| `privacy_accepted_at` | TIMESTAMPTZ | NOT NULL | Момент підтвердження повідомлення про обробку даних ([SRS-NFR-COMP-02](srs.md#srs-nfr-comp-02)) |
| `created_at`, `updated_at` | TIMESTAMPTZ | NOT NULL | Час створення і зміни |
| `deleted_at` | TIMESTAMPTZ | NULL | Позначка видалення; фізичне видалення — протягом 24 год ([SRS-NFR-COMP-01](srs.md#srs-nfr-comp-01)) |

**identity.refresh_tokens** — одноразові refresh-токени з ротацією ([SRS-FUN-03](srs.md#srs-fun-03), [SRS-NFR-SEC-03](srs.md#srs-nfr-sec-03)).

| Поле | Тип | Обмеження | Опис |
|---|---|---|---|
| `id` | UUID | PK | Ідентифікатор токена |
| `user_id` | UUID | FK → users, ON DELETE CASCADE | Власник |
| `family_id` | UUID | NOT NULL | Ланцюг ротації; повторне пред’явлення анулює всі токени ланцюга |
| `token_hash` | CHAR(64) | NOT NULL, UNIQUE | SHA-256 від значення токена; саме значення не зберігається |
| `expires_at` | TIMESTAMPTZ | NOT NULL | Створення + 30 днів |
| `used_at`, `revoked_at` | TIMESTAMPTZ | NULL | Моменти використання та анулювання |
| `created_at` | TIMESTAMPTZ | NOT NULL | Час видачі |

**identity.auth_events** — журнал подій безпеки ([SRS-NFR-SEC-10](srs.md#srs-nfr-sec-10)).

| Поле | Тип | Обмеження | Опис |
|---|---|---|---|
| `id` | BIGINT | PK, GENERATED ALWAYS AS IDENTITY | Порядковий номер |
| `user_id` | UUID | FK → users, NULL | NULL для спроби входу з невідомою адресою |
| `event_type` | auth_event_type | NOT NULL | Тип події |
| `ip` | INET | NOT NULL | IP-адреса клієнта |
| `created_at` | TIMESTAMPTZ | NOT NULL | Час події; записи старші 30 днів видаляються щодоби |

**catalog.editions**, **catalog.genres**, **catalog.edition_genres** — локальний каталог видань, наповнюваний з бібліографічних джерел.

| Таблиця | Поле | Тип | Обмеження | Опис |
|---|---|---|---|---|
| editions | `id` | UUID | PK | Ідентифікатор видання |
| editions | `isbn13` | CHAR(13) | UNIQUE, NULL, CHECK `^97[89][0-9]{10}$` | ISBN-13; NULL для видань без ISBN |
| editions | `title` | VARCHAR(500) | NOT NULL | Назва |
| editions | `authors` | TEXT[] | NOT NULL, ≤ 20 елементів | Автори в порядку на обкладинці |
| editions | `language` | CHAR(2) | NULL | Код мови ISO 639-1 |
| editions | `page_count` | INTEGER | NULL, CHECK 1..10000 | Кількість сторінок |
| editions | `cover_url` | TEXT | NULL | URL обкладинки з джерела |
| editions | `source`, `source_id` | edition_source, VARCHAR(64) | NOT NULL, UNIQUE (`source`, `source_id`) | Джерело і зовнішній ідентифікатор; запобігає дублюванню під час імпорту |
| editions | `created_at`, `updated_at` | TIMESTAMPTZ | NOT NULL | Час створення і зміни |
| genres | `id`, `name` | SMALLINT, VARCHAR(64) | PK; UNIQUE | Довідник жанрів для рівнів навичок |
| edition_genres | `edition_id`, `genre_id` | UUID, SMALLINT | PK (`edition_id`, `genre_id`), FK | Зв’язок M:N видань і жанрів |

**library.library_entries** — записи особистої бібліотеки ([SRS-FUN-08](srs.md#srs-fun-08), [SRS-FUN-09](srs.md#srs-fun-09), [SRS-FUN-13](srs.md#srs-fun-13)).

| Поле | Тип | Обмеження | Опис |
|---|---|---|---|
| `id` | UUID | PK; UNIQUE (`user_id`, `id`) | Ідентифікатор запису; складений унікальний ключ використовує FK сесій читання |
| `user_id` | UUID | NOT NULL, логічний FK → identity.users | Власник |
| `edition_id` | UUID | NOT NULL, логічний FK → catalog.editions; UNIQUE (`user_id`, `edition_id`) | Видання; одне видання — один запис у бібліотеці користувача |
| `status` | entry_status | NOT NULL | Статус читання |
| `version` | INTEGER | NOT NULL, DEFAULT 1 | Версія для оптимістичного блокування (ETag / If-Match) |
| `added_at`, `updated_at` | TIMESTAMPTZ | NOT NULL | Час додавання і зміни |

**reading.reading_sessions** — сесії читання ([SRS-FUN-15](srs.md#srs-fun-15), [SRS-FUN-16](srs.md#srs-fun-16)).

| Поле | Тип | Обмеження | Опис |
|---|---|---|---|
| `id` | UUID | PK | Ідентифікатор сесії |
| `library_entry_id`, `user_id` | UUID | NOT NULL; FK (`user_id`, `library_entry_id`) → library_entries (`user_id`, `id`) | Складений ключ гарантує, що сесія належить власнику запису бібліотеки; `user_id` дубльовано для індексу статистики |
| `session_date` | DATE | NOT NULL | Дата сесії в часовому поясі користувача |
| `duration_min` | SMALLINT | NOT NULL, CHECK 1..1440 | Тривалість, хв |
| `page_from`, `page_to` | INTEGER | NOT NULL, CHECK `page_from` ≥ 1 AND `page_to` ≥ `page_from` | Діапазон сторінок |
| `created_at` | TIMESTAMPTZ | NOT NULL | Час запису |

**notes.notes**, **notes.plot_bug_details**, **notes.practical_actions**, **notes.tags**, **notes.note_tags** — нотатки та їх різновиди ([SRS-FUN-17](srs.md#srs-fun-17)…[SRS-FUN-19](srs.md#srs-fun-19)).

| Таблиця | Поле | Тип | Обмеження | Опис |
|---|---|---|---|---|
| notes | `id` | UUID | PK | Ідентифікатор нотатки |
| notes | `user_id`, `edition_id` | UUID | NOT NULL, логічні FK | Власник і видання |
| notes | `kind` | note_kind | NOT NULL | Різновид нотатки |
| notes | `body` | TEXT | NOT NULL, довжина 1..10000 | Текст або цитата |
| notes | `page` | INTEGER | NULL, CHECK 1..10000 | Сторінка |
| notes | `version` | INTEGER | NOT NULL, DEFAULT 1 | Оптимістичне блокування |
| notes | `created_at`, `updated_at`, `deleted_at` | TIMESTAMPTZ | `deleted_at` NULL | Час створення, зміни, позначка видалення |
| plot_bug_details | `note_id` | UUID | PK, FK → notes ON DELETE CASCADE | Деталі баг-репорту; рядок існує лише для `kind = plot_bug` |
| plot_bug_details | `severity`, `repro_steps` | severity, TEXT | NOT NULL; довжина ≤ 5000 | Рівень і кроки відтворення |
| practical_actions | `note_id` | UUID | PK, FK → notes ON DELETE CASCADE | Деталі практичної дії; лише для `kind = practical_action` |
| practical_actions | `status`, `completed_at` | action_status, TIMESTAMPTZ | NOT NULL; NULL | Статус і час виконання |
| tags | `id`, `user_id`, `name` | UUID, UUID, VARCHAR(50) | PK; UNIQUE (`user_id`, `name`) | Теги користувача |
| note_tags | `note_id`, `tag_id` | UUID | PK (`note_id`, `tag_id`), FK | Зв’язок M:N нотаток і тегів |

**scanner.scan_jobs**, **scanner.scan_candidates** — задачі розпізнавання ([SRS-FUN-10](srs.md#srs-fun-10)…[SRS-FUN-13](srs.md#srs-fun-13)).

| Таблиця | Поле | Тип | Обмеження | Опис |
|---|---|---|---|---|
| scan_jobs | `id` | UUID | PK | Ідентифікатор задачі |
| scan_jobs | `user_id` | UUID | NOT NULL, логічний FK | Власник; перевіряється `ScanJobGuard` |
| scan_jobs | `image_key` | TEXT | NOT NULL | Ключ об’єкта в MinIO; об’єкт видаляється через 24 год |
| scan_jobs | `status` | scan_status | NOT NULL, DEFAULT `queued` | Статус задачі |
| scan_jobs | `attempts` | SMALLINT | NOT NULL, DEFAULT 0, CHECK 0..3 | Кількість спроб обробки ([SRS-NFR-REL-05](srs.md#srs-nfr-rel-05)) |
| scan_jobs | `error_code` | scan_error_code | NULL; NOT NULL лише для `failed` (CHECK) | Причина помилки |
| scan_jobs | `created_at`, `started_at`, `finished_at` | TIMESTAMPTZ | `started_at`, `finished_at` NULL | Часові мітки життєвого циклу |
| scan_candidates | `id` | UUID | PK | Ідентифікатор кандидата |
| scan_candidates | `job_id` | UUID | FK → scan_jobs ON DELETE CASCADE | Задача |
| scan_candidates | `spine_index` | SMALLINT | NOT NULL, CHECK 0..59 | Номер корінця на зображенні |
| scan_candidates | `recognized_text` | VARCHAR(300) | NOT NULL | Розпізнаний текст корінця |
| scan_candidates | `edition_id` | UUID | NULL, логічний FK → catalog.editions | Знайдене видання |
| scan_candidates | `score` | NUMERIC(5,2) | NOT NULL, CHECK 0..100 | Оцінка схожості ([SRS-FUN-11](srs.md#srs-fun-11)) |
| scan_candidates | `confirmed_at` | TIMESTAMPTZ | NULL | Момент підтвердження користувачем |

**messaging.outbox_events** — журнал доменних подій (Transactional Outbox, [ADR-001](adr/0001-choice-of-technology.md)).

| Поле | Тип | Обмеження | Опис |
|---|---|---|---|
| `id` | UUID | PK | Ідентифікатор події (атрибут `id` CloudEvents), ключ ідемпотентності |
| `aggregate_type`, `aggregate_id` | VARCHAR(32), UUID | NOT NULL | Тип і ідентифікатор агрегату-джерела |
| `user_id` | UUID | NOT NULL | Ключ партиціювання Kafka |
| `event_type` | event_type | NOT NULL | Тип події |
| `schema_version` | SMALLINT | NOT NULL, DEFAULT 1 | Версія схеми `payload` |
| `payload` | JSONB | NOT NULL | Дані події |
| `occurred_at` | TIMESTAMPTZ | NOT NULL | Час події |
| `published_at` | TIMESTAMPTZ | NULL | Час публікації в Kafka; записи не видаляються (резервне джерело журналу) |

**gamification** — проєкції та службові таблиці споживачів ([SRS-FUN-20](srs.md#srs-fun-20)…[SRS-FUN-25](srs.md#srs-fun-25)).

| Таблиця | Поле | Тип | Обмеження | Опис |
|---|---|---|---|---|
| processed_events | `consumer_group`, `event_id` | VARCHAR(64), UUID | PK (`consumer_group`, `event_id`) | Ідентифікатори оброблених подій (Idempotent Consumer) |
| processed_events | `processed_at` | TIMESTAMPTZ | NOT NULL | Час обробки |
| xp_rules | `event_type` | event_type | PK | Тип події |
| xp_rules | `xp`, `xp_per_page` | INTEGER | NOT NULL, CHECK 0..1000; 0..100 | Нарахування за подію і за сторінку |
| xp_rules | `active`, `version`, `updated_by`, `updated_at` | BOOLEAN, INTEGER, UUID, TIMESTAMPTZ | NOT NULL | Стан правила і аудит змін адміністратором |
| player_profiles | `user_id` | UUID | PK | Профіль гравця |
| player_profiles | `xp`, `level` | BIGINT, SMALLINT | NOT NULL, CHECK `xp` ≥ 0 | Досвід і рівень |
| player_profiles | `current_streak`, `longest_streak`, `last_reading_date` | INTEGER, INTEGER, DATE | NOT NULL, NOT NULL, NULL | Поточна і найдовша серії, дата останнього читання |
| player_profiles | `version`, `updated_at` | INTEGER, TIMESTAMPTZ | NOT NULL | Версія і час оновлення проєкції |
| reading_days | `user_id`, `day` | UUID, DATE | PK (`user_id`, `day`) | Дні з читанням; база обчислення серії, стійка до подій поза порядком |
| genre_skills | `user_id`, `genre_id` | UUID, SMALLINT | PK (`user_id`, `genre_id`) | Навичка за жанром |
| genre_skills | `pages_read`, `level`, `updated_at` | INTEGER, SMALLINT, TIMESTAMPTZ | NOT NULL | Прочитані сторінки і рівень |
| achievements | `id`, `code`, `title`, `condition` | SMALLINT, VARCHAR(64), VARCHAR(200), JSONB | PK; UNIQUE; NOT NULL; NOT NULL | Довідник досягнень і умови присвоєння |
| user_achievements | `user_id`, `achievement_id` | UUID, SMALLINT | PK (`user_id`, `achievement_id`) | Присвоєне досягнення; PK унеможливлює повторне присвоєння |
| user_achievements | `source_event_id`, `awarded_at` | UUID, TIMESTAMPTZ | NOT NULL | Подія-тригер і час присвоєння |
| notifications | `id`, `user_id`, `type`, `tone`, `message` | UUID, UUID, notification_type, message_tone, VARCHAR(500) | PK; NOT NULL | Сповіщення в обраному тоні |
| notifications | `created_at`, `read_at` | TIMESTAMPTZ | `read_at` NULL | Час створення і прочитання |
| projection_rebuilds | `id`, `requested_by`, `status`, `started_at`, `finished_at` | UUID, UUID, rebuild_status, TIMESTAMPTZ, TIMESTAMPTZ | PK; NOT NULL; `finished_at` NULL | Запуски перебудови проєкцій ([SRS-FUN-24](srs.md#srs-fun-24)) |

### 2.4.5 План індексування

| Таблиця | Індекс | Тип | Запит, який прискорюється |
|---|---|---|---|
| users | UNIQUE (`email`) WHERE `deleted_at` IS NULL | B-Tree, частковий | Автентифікація за адресою пошти |
| refresh_tokens | UNIQUE (`token_hash`); (`family_id`) | B-Tree | Пошук токена під час оновлення; анулювання ланцюга |
| auth_events | (`user_id`, `created_at` DESC); (`created_at`) | B-Tree; BRIN | Аналіз спроб входу; щоденне очищення за строком зберігання |
| editions | UNIQUE (`isbn13`) WHERE `isbn13` IS NOT NULL | B-Tree, частковий | Пошук за ISBN ([SRS-FUN-14](srs.md#srs-fun-14)) |
| editions | (`title` gin_trgm_ops) | GIN (pg_trgm) | Нечіткий пошук за назвою у власному каталозі |
| library_entries | UNIQUE (`user_id`, `edition_id`); (`user_id`, `status`) | B-Tree | Перевірка дублікатів; список бібліотеки з фільтром ([SRS-NFR-PERF-01](srs.md#srs-nfr-perf-01)) |
| reading_sessions | (`user_id`, `session_date` DESC) | B-Tree | Статистика за періоди ([SRS-FUN-16](srs.md#srs-fun-16)) |
| notes | (`user_id`, `edition_id`, `created_at` DESC) WHERE `deleted_at` IS NULL | B-Tree, частковий | Нотатки до видання |
| note_tags | (`tag_id`) | B-Tree | Фільтр нотаток за тегом |
| scan_jobs | (`user_id`, `created_at` DESC); (`status`) WHERE `status` IN (`queued`, `processing`) | B-Tree; частковий | Історія задач; моніторинг незавершених задач |
| scan_candidates | (`job_id`) | B-Tree | Отримання кандидатів задачі |
| outbox_events | (`occurred_at`) WHERE `published_at` IS NULL | B-Tree, частковий | Вибірка неопублікованих подій ретранслятором |
| outbox_events | (`user_id`, `occurred_at`) | B-Tree | Перебудова проєкцій одного користувача |
| notifications | (`user_id`, `created_at` DESC) WHERE `read_at` IS NULL | B-Tree, частковий | Непрочитані сповіщення |

Векторні індекси (HNSW, IVF) не застосовуються: система не зберігає ембедингів, а нечіткий пошук назв виконується метриками RapidFuzz і триграмним індексом.

## 2.5 Специфікація міжсервісних контрактів (API)

<a id="api-contracts"></a>

Інтерфейс між клієнтами (вебклієнт і Android-клієнт) і контейнером «API-застосунок» ([C4 Level 2](#diagram-level2)) описано за підходом API-First у форматі OpenAPI 3.1. Деталізовану специфікацію кінцевих точок (endpoints) зафіксовано у файлі [openapi.yaml](api/openapi.yaml); файл проходить валідацію Redocly CLI без помилок і попереджень і придатний для генерації серверних заглушок FastAPI та клієнтського SDK TypeScript.

Ключові рішення контракту:

- **Автентифікація.** Схема `bearerAuth` (JWT ES256, 15 хв) застосовується до всіх операцій, крім реєстрації, входу і `/health`. Refresh-токен передається лише в cookie `refresh_token` з атрибутами HttpOnly, Secure, SameSite=Strict і Path=/api/v1/auth, тому недоступний JavaScript-коду клієнта ([SRS-NFR-SEC-03](srs.md#srs-nfr-sec-03)).
- **Формат помилок.** Усі помилки повертаються як `application/problem+json` (RFC 9457) з полем `errors` для помилок валідації окремих полів. Задокументовано коди 401, 403, 404, 409, 412, 413, 415, 422, 429 (із заголовком Retry-After) і 503.
- **Ідемпотентність.** Операції `POST`, що створюють ресурси, вимагають заголовка `Idempotency-Key` ([SRS-NFR-REL-03](srs.md#srs-nfr-rel-03)).
- **Оптимістичне блокування.** Операції `PATCH` над записами бібліотеки і нотатками вимагають заголовка `If-Match` з ETag версії; конфлікт версій повертає 412.
- **Асинхронне розпізнавання.** `POST /scan-jobs` повертає 202 Accepted і заголовок Location; клієнт опитує `GET /scan-jobs/{jobId}` з інтервалом із заголовка Retry-After.
- **Захист від IDOR.** Запит до ресурсу іншого користувача повертає 404 ([SRS-NFR-SEC-06](srs.md#srs-nfr-sec-06)).

Таблиця 2.1 — Критичні операції контракту

| Операція | Метод і шлях | Успішна відповідь | Вимога SRS |
|---|---|---|---|
| `createScanJob` | POST /api/v1/scan-jobs | 202, `ScanJob` | [SRS-FUN-10](srs.md#srs-fun-10) |
| `getScanJob` | GET /api/v1/scan-jobs/{jobId} | 200, `ScanJob` з кандидатами | [SRS-FUN-11](srs.md#srs-fun-11), [SRS-FUN-12](srs.md#srs-fun-12) |
| `confirmScanCandidates` | POST /api/v1/scan-jobs/{jobId}/confirmations | 201, `ScanConfirmationResult` | [SRS-FUN-13](srs.md#srs-fun-13) |
| `createReadingSession` | POST /api/v1/reading-sessions | 201, `ReadingSession` | [SRS-FUN-15](srs.md#srs-fun-15) |
| `getGamificationProfile` | GET /api/v1/gamification/profile | 200, `GamificationProfile` | [SRS-FUN-20](srs.md#srs-fun-20)…[SRS-FUN-23](srs.md#srs-fun-23) |
| `login`, `refreshTokens` | POST /api/v1/auth/login, POST /api/v1/auth/refresh | 200, `AccessToken` | [SRS-FUN-02](srs.md#srs-fun-02), [SRS-FUN-03](srs.md#srs-fun-03) |

Асинхронна взаємодія між контейнерами (Outbox Relay → Apache Kafka → Gamification Consumer) використовує конверт CloudEvents 1.0: атрибути `id` (= `outbox_events.id`), `type` (= `event_type`), `subject` (= `user_id`), `time`, `dataschema` (версія схеми). Поле `data` події `reading_session_logged` містить `session_id`, `library_entry_id`, `local_date`, `timezone`, `pages` (= `page_to` − `page_from` + 1) і `genre_ids`, що потрібні алгоритму 2 підрозділу 2.6 без додаткових запитів до інших модулів.

## 2.6 Моделювання логіки критичних вузлів

<a id="algorithms"></a>

Алгоритми записано з дотриманням правил оформлення: `:=` — присвоювання, `=` і `≠` — порівняння, `AND`, `OR`, `NOT` — логічні операції, `X[i]` — i-й елемент масиву з нумерацією від 0, `|X|` — кількість елементів. Блок-схеми використовують позначення ДСТУ ISO 5807: овал — початок і кінець, прямокутник — процес, ромб — рішення, паралелограм — ввід і вивід, прямокутник з подвійними бічними сторонами — визначений процес (підпрограма).

### 2.6.1 Алгоритм 1. Конвеєр розпізнавання книжкової полиці

Реалізується компонентом `RecognizeShelfUseCase` контейнера Scanner Worker ([C4 Level 3](#diagram-level3)); вимоги [SRS-FUN-11](srs.md#srs-fun-11), [SRS-NFR-PERF-04](srs.md#srs-nfr-perf-04), [SRS-NFR-REL-05](srs.md#srs-nfr-rel-05).

Вхід: `JobId`. Параметри: поріг схожості `T := 85`, максимальна кількість корінців `60`, таймаут OCR `25 с`.

1. `Job := ScanJobs.Get(JobId)`. Якщо `Job = NULL OR Job.status ≠ 'queued'`, алгоритм завершується без змін (повторна доставка задачі).
2. `Job.status := 'processing'`; `Job.started_at := Now()`.
3. `Image := Storage.Get(Job.image_key)`. Якщо `Image = NULL`, то `Code := 'image_unreadable'` і перехід до кроку 10.
4. `Fragments := OCR(Image, Timeout := 25 с)`; `n := |Fragments|`. Якщо таймаут вичерпано, то `Code := 'processing_timeout'`; якщо `n = 0`, то `Code := 'no_text_detected'`; в обох випадках перехід до кроку 10.
5. `Spines := GroupBySpine(Fragments)`; `m := MIN(|Spines|, 60)`; `i := 0`; `k := 0`; `Err := 0`.
6. Поки `i < m`: `Q := Normalize(Spines[i].text)`. Якщо `|Q| < 3`, корінець пропускається. Інакше `R := Catalog.Search(Q, 5)` (алгоритм 3). Якщо `R = ERROR`, то `Err := Err + 1`. Інакше `j* := argmax Score(Q, R[j])` для `j = 0..|R| − 1`, `s := Score(Q, R[j*])`; якщо `|R| > 0 AND s ≥ T`, то `Candidates[k] := (i, R[j*], s)`, `k := k + 1`. Після кожної ітерації `i := i + 1`.
7. Якщо `m > 0 AND Err = m`, то `Code := 'catalog_unavailable'` і перехід до кроку 10.
8. `Candidates := Dedup(Candidates)` — для видання, знайденого на кількох корінцях, залишається кандидат з найбільшою оцінкою.
9. В одній транзакції: запис `Candidates` у `scan_candidates`, `Job.status := 'completed'`, `Job.finished_at := Now()`, запис події `scan_completed` в outbox. Кінець.
10. `Job.attempts := Job.attempts + 1`. Якщо `Code ∈ {'processing_timeout', 'catalog_unavailable'} AND Job.attempts ≤ 2`, то `Job.status := 'queued'` і задача повторно ставиться в чергу із затримкою `30 × Job.attempts` с; інакше `Job.status := 'failed'`, `Job.error_code := Code`, `Job.finished_at := Now()`.

```mermaid
flowchart TD
  S([Початок]) --> IN[/Ввід: JobId/]
  IN --> L1["Job := ScanJobs.Get(JobId)"]
  L1 --> D1{"Job = NULL OR Job.status ≠ 'queued'"}
  D1 -- Так --> E0([Кінець])
  D1 -- Ні --> P1["Job.status := 'processing'<br/>Job.started_at := Now()"]
  P1 --> P2["Image := Storage.Get(Job.image_key)"]
  P2 --> D2{"Image = NULL"}
  D2 -- Так --> F1["Code := 'image_unreadable'"]
  D2 -- Ні --> P3["Fragments := OCR(Image, Timeout := 25 с)<br/>n := |Fragments|"]
  P3 --> D3{"OCR.timeout = TRUE"}
  D3 -- Так --> F2["Code := 'processing_timeout'"]
  D3 -- Ні --> D4{"n = 0"}
  D4 -- Так --> F3["Code := 'no_text_detected'"]
  D4 -- Ні --> P4["Spines := GroupBySpine(Fragments)<br/>m := MIN(|Spines|, 60)<br/>i := 0; k := 0; Err := 0"]
  P4 --> D5{"i < m"}
  D5 -- Так --> P5["Q := Normalize(Spines[i].text)"]
  P5 --> D6{"|Q| < 3"}
  D6 -- Так --> INC["i := i + 1"]
  D6 -- Ні --> SR[["R := Catalog.Search(Q, 5)<br/>(алгоритм 3)"]]
  SR --> D7{"R = ERROR"}
  D7 -- Так --> P6["Err := Err + 1"]
  P6 --> INC
  D7 -- Ні --> P7["j* := argmax Score(Q, R[j]), j = 0..|R| − 1<br/>s := Score(Q, R[j*])"]
  P7 --> D8{"|R| > 0 AND s ≥ T"}
  D8 -- Так --> P8["Candidates[k] := (i, R[j*], s)<br/>k := k + 1"]
  D8 -- Ні --> INC
  P8 --> INC
  INC --> D5
  D5 -- Ні --> D9{"m > 0 AND Err = m"}
  D9 -- Так --> F4["Code := 'catalog_unavailable'"]
  D9 -- Ні --> P9["Candidates := Dedup(Candidates)<br/>BEGIN<br/>ScanCandidates.Insert(Candidates)<br/>Job.status := 'completed'; Job.finished_at := Now()<br/>Outbox.Insert('scan_completed', Job.id)<br/>COMMIT"]
  P9 --> OUT[/Вивід: Job.status, k/]
  OUT --> E1([Кінець])
  F1 --> FX
  F2 --> FX
  F3 --> FX
  F4 --> FX
  FX["Job.attempts := Job.attempts + 1"] --> D10{"Code ∈ {'processing_timeout', 'catalog_unavailable'}<br/>AND Job.attempts ≤ 2"}
  D10 -- Так --> RQ["Job.status := 'queued'<br/>Queue.Enqueue(JobId, Delay := 30 × Job.attempts с)"]
  D10 -- Ні --> FL["Job.status := 'failed'<br/>Job.error_code := Code<br/>Job.finished_at := Now()"]
  RQ --> E2([Кінець])
  FL --> E2
```

Обробка граничних випадків: зображення без тексту і нечитабельний файл завершують задачу статусом `failed` без повторів; тимчасова недоступність каталогу і таймаут OCR повторюються не більше 2 разів; цикл обмежено 60 ітераціями; повторна доставка задачі з черги не змінює стан задачі, що вже обробляється або завершена.

### 2.6.2 Алгоритм 2. Ідемпотентна обробка події гейміфікації

Реалізується контейнером Gamification Consumer; вимоги [SRS-FUN-20](srs.md#srs-fun-20)…[SRS-FUN-23](srs.md#srs-fun-23), [SRS-NFR-REL-02](srs.md#srs-nfr-rel-02), [SRS-NFR-REL-05](srs.md#srs-nfr-rel-05).

Вхід: подія `E` з Kafka. Параметри: група споживачів `G`, максимальна підтримувана версія схеми `V_max`, максимальна кількість спроб `3`.

1. Якщо `E.schema_version > V_max OR E.user_id = NULL`, подія публікується в DLQ з причиною `unsupported_event` і перехід до кроку 9.
2. `a := 0`. Початок транзакції: `r := ProcessedEvents.InsertIgnore(G, E.id)`. Якщо `r = 0` (подію вже оброблено), транзакція відкочується і перехід до кроку 9.
3. `Rule := XpRules.Get(E.event_type)`; `p := E.payload.pages`. Якщо `Rule = NULL OR Rule.active = FALSE`, то `xp := 0`, інакше `xp := Rule.xp + Rule.xp_per_page × p`.
4. `P := Profiles.GetForUpdate(E.user_id)`; `P.xp := P.xp + xp`; `P.level := ⌊√(P.xp / 100)⌋ + 1`.
5. Якщо `E.event_type = 'reading_session_logged'`: `ReadingDays.InsertIgnore(E.user_id, E.payload.local_date)`; для `g = 0..|E.payload.genre_ids| − 1`: `Skill.pages_read := Skill.pages_read + p`, `Skill.level := ⌊Skill.pages_read / 500⌋` для жанру `E.payload.genre_ids[g]`.
6. Обчислення серії: `d := Today(E.payload.timezone)`; `s := 0`; `c := 0`. Якщо день `d` не містить читання, то `d := d − 1` (серія не втрачається до кінця поточного дня). Поки `ReadingDays.Exists(E.user_id, d) AND c < 3650`: `s := s + 1`; `d := d − 1`; `c := c + 1`. `P.current_streak := s`; `P.longest_streak := MAX(P.longest_streak, s)`; `P.last_reading_date := MAX(P.last_reading_date, E.payload.local_date)`.
7. `NewAch := Achievements.Evaluate(P, E)`; для кожного нового досягнення створюється сповіщення в тоні користувача. `P.version := P.version + 1`. Фіксація транзакції.
8. Якщо фіксація неуспішна: відкат, `a := a + 1`; якщо `a < 3`, очікування `2^(a − 1)` с і повтор з кроку 2; інакше подія публікується в DLQ з причиною `processing_failed`.
9. Фіксація офсету Kafka. Кінець.

```mermaid
flowchart TD
  S([Початок]) --> IN[/Ввід: подія E з Kafka/]
  IN --> D0{"E.schema_version > V_max OR E.user_id = NULL"}
  D0 -- Так --> DLQ1["DLQ.Publish(E, 'unsupported_event')"]
  DLQ1 --> OFF
  D0 -- Ні --> A["a := 0"]
  A --> TX["BEGIN<br/>r := ProcessedEvents.InsertIgnore(G, E.id)"]
  TX --> D1{"r = 0"}
  D1 -- Так --> RB["ROLLBACK"]
  RB --> OFF
  D1 -- Ні --> P1["Rule := XpRules.Get(E.event_type)<br/>p := E.payload.pages"]
  P1 --> D2{"Rule = NULL OR Rule.active = FALSE"}
  D2 -- Так --> X0["xp := 0"]
  D2 -- Ні --> X1["xp := Rule.xp + Rule.xp_per_page × p"]
  X0 --> P2
  X1 --> P2["P := Profiles.GetForUpdate(E.user_id)<br/>P.xp := P.xp + xp<br/>P.level := ⌊√(P.xp / 100)⌋ + 1"]
  P2 --> D3{"E.event_type = 'reading_session_logged'"}
  D3 -- Ні --> ACH
  D3 -- Так --> P3["ReadingDays.InsertIgnore(E.user_id, E.payload.local_date)<br/>g := 0; nG := |E.payload.genre_ids|"]
  P3 --> D4{"g < nG"}
  D4 -- Так --> P4["Skill := Skills.Get(E.user_id, E.payload.genre_ids[g])<br/>Skill.pages_read := Skill.pages_read + p<br/>Skill.level := ⌊Skill.pages_read / 500⌋<br/>g := g + 1"]
  P4 --> D4
  D4 -- Ні --> P5["d := Today(E.payload.timezone)<br/>s := 0; c := 0"]
  P5 --> D5{"ReadingDays.Exists(E.user_id, d) = FALSE"}
  D5 -- Так --> P6["d := d − 1"]
  D5 -- Ні --> D6
  P6 --> D6{"ReadingDays.Exists(E.user_id, d) AND c < 3650"}
  D6 -- Так --> P7["s := s + 1; d := d − 1; c := c + 1"]
  P7 --> D6
  D6 -- Ні --> P8["P.current_streak := s<br/>P.longest_streak := MAX(P.longest_streak, s)<br/>P.last_reading_date := MAX(P.last_reading_date, E.payload.local_date)"]
  P8 --> ACH[["NewAch := Achievements.Evaluate(P, E)<br/>Notifications.Create(NewAch, User.tone)"]]
  ACH --> CM["P.version := P.version + 1<br/>COMMIT"]
  CM --> OK{"COMMIT = OK"}
  OK -- Так --> OFF["Kafka.CommitOffset(E)"]
  OK -- Ні --> ER["ROLLBACK<br/>a := a + 1"]
  ER --> D7{"a < 3"}
  D7 -- Так --> W["Sleep(2^(a − 1) с)"]
  W --> TX
  D7 -- Ні --> DLQ2["DLQ.Publish(E, 'processing_failed')"]
  DLQ2 --> OFF
  OFF --> E1([Кінець])
```

Обробка граничних випадків: повторна доставка події не змінює стан завдяки первинному ключу `processed_events`; події поза хронологічним порядком не порушують серію, оскільки серія обчислюється за множиною днів `reading_days`, а не інкрементно; цикл обчислення серії обмежено 3650 ітераціями; подія з непідтримуваною версією схеми не блокує партицію, а переміщується в DLQ.

### 2.6.3 Алгоритм 3. Отримання метаданих видань з Circuit Breaker і резервним джерелом

Реалізується компонентом `ResilientCatalogClient`; вимоги [SRS-NFR-REL-04](srs.md#srs-nfr-rel-04), [SRS-NFR-PERF-06](srs.md#srs-nfr-perf-06).

Вхід: рядок пошуку `Q`, кількість результатів `Limit`. Стан Circuit Breaker `CB` зберігається в Redis і спільний для всіх процесів.

1. Якщо `|Q| < 2`, то `Result := ∅` і перехід до кроку 8.
2. `Key := SHA256(Normalize(Q))`; `C := Redis.Get(Key)`. Якщо `C ≠ NULL`, то `Result := C` і перехід до кроку 8.
3. Якщо `CB.state = 'open' AND Now() − CB.opened_at < 30 с`, перехід до кроку 6. Якщо `CB.state = 'open'` і 30 с минуло, то `CB.state := 'half_open'`.
4. `a := 0`; `ok := FALSE`. Поки `a < 3 AND ok = FALSE`: `Resp := GoogleBooks.Get(Q, Limit, Timeout := 3 с)`. Якщо `Resp.status = 200`, то `Result := Map(Resp.items)`, `ok := TRUE`, успіх фіксується в `CB`, і якщо `CB.state = 'half_open'`, то `CB.state := 'closed'`. Якщо `Resp.status = 429 OR Resp.status ≥ 500 OR Resp.timeout = TRUE`, то `a := a + 1` і очікування `MIN(0,5 × 2^(a − 1), 4)` с. За інших кодів 4xx `Result := ∅`, `ok := TRUE`.
5. Якщо `ok = FALSE`: помилка фіксується в `CB`; якщо `CB.state = 'half_open' OR (CB.calls ≥ 10 AND CB.failures / CB.calls ≥ 0,5)`, то `CB.state := 'open'`, `CB.opened_at := Now()`.
6. Якщо `ok = FALSE`: `Resp := OpenLibrary.Get(Q, Limit, Timeout := 3 с)`. Якщо `Resp.status = 200`, то `Result := Map(Resp.docs)`, інакше `Result := ERROR` і перехід до кроку 8.
7. Якщо `|Result| > 0`, то `Result := Editions.UpsertBySource(Result)` (запис у `catalog.editions` за унікальним ключем (`source`, `source_id`), щоб кожен результат мав внутрішній ідентифікатор) і `Redis.Set(Key, Result, TTL := 7 діб)`; інакше `Redis.Set(Key, ∅, TTL := 1 год)` (кешування порожнього результату захищає квоту від повторних запитів).
8. Вивід `Result`. Кінець.

```mermaid
flowchart TD
  S([Початок]) --> IN[/Ввід: Q, Limit/]
  IN --> D0{"|Q| < 2"}
  D0 -- Так --> EM["Result := ∅"]
  EM --> OUT
  D0 -- Ні --> K["Key := SHA256(Normalize(Q))<br/>C := Redis.Get(Key)"]
  K --> D1{"C ≠ NULL"}
  D1 -- Так --> RC["Result := C"]
  RC --> OUT
  D1 -- Ні --> D2{"CB.state = 'open' AND Now() − CB.opened_at < 30 с"}
  D2 -- Так --> FB
  D2 -- Ні --> H["IF CB.state = 'open' THEN CB.state := 'half_open'<br/>a := 0; ok := FALSE"]
  H --> D3{"a < 3 AND ok = FALSE"}
  D3 -- Так --> G[/"Resp := GoogleBooks.Get(Q, Limit, Timeout := 3 с)"/]
  G --> D4{"Resp.status = 200"}
  D4 -- Так --> P1["Result := Map(Resp.items)<br/>ok := TRUE<br/>CB.RecordSuccess()<br/>IF CB.state = 'half_open' THEN CB.state := 'closed'"]
  P1 --> D3
  D4 -- Ні --> D5{"Resp.status = 429 OR Resp.status ≥ 500 OR Resp.timeout = TRUE"}
  D5 -- Так --> P2["a := a + 1<br/>Sleep(MIN(0,5 × 2^(a − 1), 4) с)"]
  P2 --> D3
  D5 -- Ні --> P3["Result := ∅; ok := TRUE"]
  P3 --> D3
  D3 -- Ні --> D6{"ok = TRUE"}
  D6 -- Так --> SV
  D6 -- Ні --> P4["CB.RecordFailure()"]
  P4 --> D7{"CB.state = 'half_open' OR (CB.calls ≥ 10 AND CB.failures / CB.calls ≥ 0,5)"}
  D7 -- Так --> P5["CB.state := 'open'<br/>CB.opened_at := Now()"]
  D7 -- Ні --> FB
  P5 --> FB[/"Resp := OpenLibrary.Get(Q, Limit, Timeout := 3 с)"/]
  FB --> D8{"Resp.status = 200"}
  D8 -- Так --> P6["Result := Map(Resp.docs)"]
  P6 --> SV
  D8 -- Ні --> ERR["Result := ERROR"]
  ERR --> OUT
  SV{"|Result| > 0"}
  SV -- Так --> T1["Result := Editions.UpsertBySource(Result)<br/>Redis.Set(Key, Result, TTL := 7 діб)"]
  SV -- Ні --> T2["Redis.Set(Key, ∅, TTL := 1 год)"]
  T1 --> OUT
  T2 --> OUT
  OUT[/Вивід: Result/] --> E([Кінець])
```

Обробка граничних випадків: порожній або однолітерний запит не надсилається до зовнішніх API; кількість повторів обмежено трьома; у розімкненому стані Circuit Breaker запити одразу спрямовуються до Open Library; недоступність обох джерел повертає `ERROR`, що в алгоритмі 1 враховується як помилка корінця, а в API — як відповідь 503.

## 2.7 Інтеграційний аудит та верифікація цілісності доменів

<a id="integration-audit"></a>

Схему даних (підрозділ 2.4), контракт API ([openapi.yaml](api/openapi.yaml)) і алгоритми (підрозділ 2.6) перевірено на узгодженість сутностей, типів і значень. Виявлені розбіжності усунено до фіксації артефактів; протокол перевірки наведено в журналі AI Insights (ЛР № 6).

Таблиця 2.2 — Відповідність типів даних API і схеми бази даних

| Атрибут | OpenAPI | PostgreSQL | Узгодженість |
|---|---|---|---|
| Ідентифікатори ресурсів | `string`, `format: uuid` | UUID | Збігаються |
| Часові мітки | `string`, `format: date-time` (RFC 3339) | TIMESTAMPTZ | Збігаються; сервер повертає UTC |
| Дати сесій і статистики | `string`, `format: date` | DATE | Збігаються |
| ISBN | `pattern: ^97[89][0-9]{10}$` | CHAR(13) з таким самим CHECK | Збігаються |
| Оцінка схожості | `number`, 0..100, `multipleOf: 0.01` | NUMERIC(5,2), CHECK 0..100 | Збігаються |
| Досвід гравця | `integer`, `format: int64` | BIGINT | Збігаються |
| Статуси і різновиди | `enum` | перелічувані типи PostgreSQL | Значення ідентичні (підрозділ 2.4.3) |
| Версія ресурсу | `version`, ETag | `version` INTEGER | Збігаються |

Таблиця 2.3 — Розбіжності, виявлені й усунені під час аудиту

| № | Розбіжність | Усунення |
|---|---|---|
| 1 | Алгоритм 1 зберігає `scan_candidates.edition_id`, а алгоритм 3 повертав результати зовнішніх API без внутрішніх ідентифікаторів: зовнішній ключ на `catalog.editions` неможливо було заповнити | До алгоритму 3 додано крок `Editions.UpsertBySource(Result)` перед кешуванням |
| 2 | [SRS-FUN-25](srs.md#srs-fun-25) вимагає сповіщень про пропуски читання, а алгоритм 2 запускається лише подією; за відсутності читання подій немає | Контейнер Gamification Consumer доповнено щоденною періодичною задачею перевірки серій, що створює сповіщення `streak_at_risk` і `streak_lost`; опис контейнера на [C4 Level 2](#diagram-level2) оновлено |
| 3 | [SRS-NFR-OPS-04](srs.md#srs-nfr-ops-04) вимагала специфікації OpenAPI, згенерованої з коду, що суперечить підходу API-First | Вимогу змінено: контракт `docs/api/openapi.yaml` є первинним, відповідність реалізації перевіряється Schemathesis у CI |

Висновок про готовність (Production Readiness): специфікації шару даних, контракту API і критичних алгоритмів узгоджені між собою і з вимогами [SRS](srs.md); блокерів для переходу до реалізації (Розділ 3) не виявлено. Значення порогу `T` алгоритму 1 є параметром конфігурації й підлягає калібруванню на тестовому наборі зображень ([SRS-NFR-QUAL-01](srs.md#srs-nfr-qual-01)).
