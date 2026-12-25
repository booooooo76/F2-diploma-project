# РОЗДІЛ 2. ОБҐРУНТУВАННЯ АРХІТЕКТУРНИХ РІШЕНЬ ТА ПРОЄКТУВАННЯ СИСТЕМИ

Розділ містить обґрунтування архітектурного стилю і патернів проєктування, модель архітектури C4 на трьох рівнях, опис серверного ядра і контуру безпеки, контракт API з топологією маршрутів, сценарії використання, модель даних та інтеграційний аудит. Діаграми C4, ERD і блок-схеми алгоритмів подано у форматі Mermaid.js (Diagrams-as-Code); у діаграмах C4 тип кожного елемента вказано в квадратних дужках ([Person], [Software System], [Container: технологія], [Component: тип]), кольори відповідають стандартній палітрі C4, зв’язки підписано дією та протоколом. Діаграму прецедентів побудовано в CASE-засобі StarUML. Вимоги, на які посилаються описи, визначено в [специфікації вимог](srs.md); ключові архітектурні рішення зафіксовано в [ADR](adr/).

## 2.1 Обґрунтування архітектурного стилю та патернів проєктування

<a id="architecture-rationale"></a>

### 2.1.1 Архітектурний стиль макрорівня

Для системи обрано подієво-орієнтований модульний моноліт (event-driven modular monolith). Серверна частина — одна кодова база Python і один артефакт релізу, що розгортається як чотири процеси з різними точками входу: API-застосунок (FastAPI), Scanner Worker (Celery), Outbox Relay і Gamification Consumer ([C4 Level 2](#diagram-level2)). Код поділено на сім модулів за обмеженими контекстами (bounded contexts) предметної області: identity, catalog, library, scanner, reading, notes, gamification. Кожен модуль володіє власною схемою PostgreSQL і власною роллю СУБД. Доступ до чужої схеми на рівні SQL заборонено правами ролей, а на рівні коду — контрактами import-linter у CI: модуль імпортує лише публічний фасад іншого модуля (`<module>/api.py`), а не його внутрішні класи.

Модулі взаємодіють у двох режимах; режим визначається вимогою до консистентності:

- **синхронний виклик фасаду в межах процесу** — коли результат потрібен у тій самій відповіді API. Наприклад, модуль reading отримує жанри видання від модуля catalog перед записом сесії читання. Виклик не має мережевої затримки і не потребує розподілених транзакцій;
- **асинхронна доменна подія** через Transactional Outbox і Apache Kafka — коли реакція іншого модуля може відставати: нарахування досвіду, обчислення серій, присвоєння досягнень. Подієвий режим застосовано лише між модулями-джерелами подій (library, reading, notes, scanner) і модулем gamification; повної подієвої децентралізації система не має.

Таблиця 2.1 — Відповідність архітектурного стилю нефункціональним вимогам

| Вимога SRS | Механізм стилю, що забезпечує вимогу |
| --- | --- |
| [SRS-NFR-PERF-01](srs.md#srs-nfr-perf-01): читання p95 ≤ 300 мс за 100 RPS | Виклики між модулями виконуються в процесі; профіль гейміфікації читається з CQRS-проєкції одним запитом за первинним ключем, без агрегування подій під час запиту |
| [SRS-NFR-PERF-02](srs.md#srs-nfr-perf-02): запис p95 ≤ 400 мс | Нарахування досвіду винесено з транзакції запису: запит фіксує сесію і рядок outbox, решту виконує Gamification Consumer |
| [SRS-NFR-PERF-03](srs.md#srs-nfr-perf-03): 202 Accepted p95 ≤ 1 с | HTTP-обробник лише перевіряє і зберігає зображення та ставить задачу в чергу; розпізнавання тривалістю до 30 с виконується в окремому процесі |
| [SRS-NFR-PERF-04](srs.md#srs-nfr-perf-04), [SRS-NFR-SCAL-01](srs.md#srs-nfr-scal-01): обробка ≤ 30 с, масштабування без змін коду | Scanner Worker — окремий контейнер з лімітом 2 vCPU і 2 ГБ; кількість обробників змінюється командою `docker compose up --scale scanner-worker=N`; навантаження OCR не конкурує за процесор з API |
| [SRS-NFR-PERF-05](srs.md#srs-nfr-perf-05): оновлення проєкції p95 ≤ 5 с | Outbox Relay опитує outbox з інтервалом 500 мс пакетами до 100 подій; Kafka доставляє подію споживачу без опитування бази даних |
| [SRS-NFR-REL-02](srs.md#srs-nfr-rel-02): 0 втрачених подій | Подія записується в outbox у тій самій транзакції, що й зміна даних ([ADR-001](adr/0001-choice-of-technology.md)); проблема подвійного запису (dual write) відсутня |
| [SRS-NFR-REL-06](srs.md#srs-nfr-rel-06): перебудова проєкцій ≤ 10 хв | Журнал Kafka зберігає події без обмеження строку; проєкції відтворюються повторним читанням топіків |

Альтернативні стилі відхилено з таких причин. Мікросервісна архітектура потребує окремого розгортання сервісів, мережевих викликів і розподілених транзакцій (Saga) для операцій на кшталт підтвердження кандидатів сканера, що одночасно змінює дані модулів scanner і library. Для одного розробника і цільового навантаження 100 RPS це збільшує обсяг інфраструктурного коду без виграшу в масштабованості, яку вже забезпечує винесення Scanner Worker в окремий процес. Класичний моноліт без подій і окремих процесів не виконує [SRS-NFR-PERF-03](srs.md#srs-nfr-perf-03) і [SRS-NFR-PERF-04](srs.md#srs-nfr-perf-04): розпізнавання зображення 12 Мп займає процесор на десятки секунд і блокує обробники HTTP-запитів, а синхронне нарахування досвіду в кожному запиті запису зв’язує модулі-джерела з модулем gamification.

### 2.1.2 Ризики обраного стилю та засоби їх обмеження

- **Відкладена узгодженість (eventual consistency).** Показники гейміфікації відстають від даних модулів-джерел на p95 ≤ 5 с. Відповідь `GET /api/v1/gamification/profile` містить поле `updatedAt`; після запису сесії клієнт показує стан «показники оновлюються», доки `updatedAt` не стане пізнішим за час запису. Операції, що потребують строгої узгодженості (додавання підтверджених кандидатів до бібліотеки), виконуються однією локальною транзакцією без подій.
- **Єдина точка відмови (SPOF).** Усі контейнери працюють на одній віртуальній машині; Apache Kafka і PostgreSQL мають по одному екземпляру. Рішення відповідає цільовій доступності 99,0 % (до 7 год 18 хв простою на місяць, [SRS-NFR-REL-01](srs.md#srs-nfr-rel-01)). Наслідки відмов обмежено: недоступність Kafka не блокує запис даних — події накопичуються в outbox і публікуються після відновлення брокера; недоступність Redis переводить кінцеві точки автентифікації і сканера у відповідь 503 (fail-closed), решта API працює без кешу; PostgreSQL відновлюється з щоденної резервної копії (RPO ≤ 24 год, [SRS-NFR-OPS-02](srs.md#srs-nfr-ops-02)). Усі контейнери мають перевірку стану (healthcheck) і політику перезапуску `unless-stopped`.
- **Каскадні збої синхронних викликів.** Єдина синхронна мережева залежність запитів клієнта — бібліографічні API. Кожен виклик має таймаут 3 с; виконується не більше 3 спроб із затримками 0,5 с і 1 с між ними. Після розмикання Circuit Breaker (≥ 50 % помилок серед ≥ 10 викликів у вікні 30 с) запити протягом 30 с одразу надсилаються до Open Library. Тому найгірша тривалість пошуку становить 13,5 с за замкненого Circuit Breaker і 3 с за розімкненого, а обробники API не вичерпуються очікуванням недоступного сервісу ([алгоритм 3](#algorithms)).
- **Ресурсна зв’язність через спільний екземпляр СУБД.** Модулі ізольовано логічно, але не фізично: тривалий запит одного модуля впливає на інші. Роль СУБД модуля і `statement_timeout` 2 с (для ролі перебудови проєкцій — 10 хв) встановлюються на початку кожної транзакції командою рівня транзакції, а розмір спільного пулу з’єднань обмежено. Окремий пул на модуль не використано: він унеможливив би одну локальну транзакцію для операцій, що змінюють дані двох модулів. У такій транзакції фасад другого модуля вмикає його роль лише на час власних запитів, тому ізоляція схем зберігається.
- **Еволюція схем подій.** Споживач залежить від структури подій. Кожна подія має атрибут `schema_version`; дозволено лише зворотно сумісні зміни (додавання необов’язкових полів), несумісна зміна вимагає нового типу події. Подія з непідтримуваною версією переміщується в DLQ і не блокує партицію ([алгоритм 2](#algorithms)).
- **Витрати (FinOps).** Ліміти пам’яті контейнерів за [SRS-NFR-SCAL-02](srs.md#srs-nfr-scal-02) разом зі службовими контейнерами (Redis, MinIO, Outbox Relay, Gamification Consumer, Caddy, засоби моніторингу) становлять близько 6,4 ГБ, тому система розгортається на одній віртуальній машині з 4 vCPU і 8 ГБ RAM без платних керованих сервісів. Бібліографічні API використовуються в межах безкоштовної добової квоти Google Books; кешування результатів на 7 діб, а порожніх результатів — на 1 год, зменшує кількість зовнішніх викликів.

Кластер Kafka з трьох брокерів і реплікацію PostgreSQL не застосовано: вони потроюють споживання пам’яті брокером і не потрібні для доступності 99,0 %.

### 2.1.3 Патерни мікрорівня

Таблиця 2.2 — Патерни проєктування рівня коду

| Патерн | Де реалізовано | Проблема зв’язності або ізоляції, яку вирішує |
| --- | --- | --- |
| Ports and Adapters (гексагональна архітектура) | Кожен модуль API-застосунку і Scanner Worker: доменне ядро залежить від портів (Python Protocol), адаптери реалізують порти | Залежність домену від інфраструктури: правила оцінки кандидатів і обчислення серій не імпортують FastAPI, SQLAlchemy чи PaddleOCR; доменні тести виконуються без бази даних і мережі |
| Dependency Injection | API — механізм `Depends` FastAPI; Scanner Worker і Gamification Consumer — композиційний корінь під час старту процесу | Створення залежностей усередині сервісів; заміна адаптерів тестовими дублерами без зміни коду сервісу |
| Repository | Репозиторій на агрегат (`LibraryEntryRepository`, `ScanJobRepository`, `NoteRepository`); методи приймають `owner_id` | Розсіяні SQL-запити в сервісах; фільтр за власником задається в одному місці, що закриває IDOR на рівні доступу до даних (підрозділ [2.4](#appsec)) |
| Unit of Work | `PgScanUnitOfWork` у Scanner Worker, Unit of Work модулів API-застосунку | Неатомарність: зміна агрегату і рядок outbox фіксуються однією транзакцією або не фіксуються взагалі |
| Transactional Outbox, Idempotent Consumer | Таблиці `messaging.outbox_events` і `gamification.processed_events` | Подвійний запис у базу даних і брокер; повторна доставка за гарантією at-least-once без повторного нарахування |
| CQRS | Модуль gamification: модель запису — події, модель читання — проєкції `player_profiles`, `genre_skills`, `user_achievements` | Читання профілю на кожній сторінці клієнта без агрегування історії; перебудова проєкцій після зміни правил ([SRS-FUN-24](srs.md#srs-fun-24)) |
| Strategy | `MessageToneStrategy` (класичний і іронічний тон); правила досягнень як об’єкти-специфікації `AchievementRule` | Розгалуження за тоном і умовами досягнень у коді сервісу; новий тон або нове правило додається новим класом без зміни споживача |
| Anti-Corruption Layer | Відображення відповідей Google Books і Open Library у доменну модель `Edition` | Проникнення структур зовнішніх API в домен; зміна формату зовнішнього API локалізується в адаптері |
| Circuit Breaker, Retry, Cache-Aside | `ResilientCatalogClient` | Каскадні збої та вичерпання квоти зовнішнього API |

CQRS застосовано лише в модулі gamification. В інших модулях модель читання збігається з моделлю запису, і розділення моделей додало б синхронізацію без виграшу в продуктивності. Патерн Singleton у прикладному коді не використовується, оскільки глобальний стан ускладнює тестування. Єдиний об’єкт на процес — модель PaddleOCR: її завантажує композиційний корінь під час старту Scanner Worker і передає адаптеру через DI.

Патерни не усувають двох видів зв’язності, які прийнято свідомо: спільного екземпляра PostgreSQL (обмежено таймаутами і пулами з’єднань, підрозділ 2.1.2) і залежності споживача від схеми подій (обмежено версіонуванням схем).

### 2.1.4 Архітектурні рішення (ADR)

| ID | Рішення | Статус | Пов’язані вимоги |
| --- | --- | --- | --- |
| [ADR-001](adr/0001-choice-of-technology.md) | Вибір брокера доменних подій: Apache Kafka замість RabbitMQ і Redis Streams | Approved | [SRS-NFR-REL-02](srs.md#srs-nfr-rel-02), [SRS-NFR-REL-06](srs.md#srs-nfr-rel-06), [SRS-NFR-PERF-05](srs.md#srs-nfr-perf-05), [SRS-FUN-24](srs.md#srs-fun-24) |

## 2.2 Контекстне та контейнерне моделювання системи (C4 Model)

<a id="diagram-level1"></a>

### 2.2.1 Рівень 1. System Context

```mermaid
%%{init: {"theme": "base", "themeVariables": {"fontSize": "16px", "fontFamily": "Arial", "primaryColor": "#ECECFF", "primaryBorderColor": "#9370DB", "primaryTextColor": "#1A1A1A", "lineColor": "#8A8A8A", "textColor": "#1A1A1A", "edgeLabelBackground": "#FFF3C4", "clusterBkg": "#FFFFFF", "clusterBorder": "#444444"}}}%%
flowchart TB
  reader(["<b>Читач</b><br/>[Person]<br/><br/>Веде особисту бібліотеку, фіксує<br/>читання, сканує полиці, створює нотатки"])
  admin(["<b>Адміністратор</b><br/>[Person]<br/><br/>Налаштовує правила гейміфікації,<br/>запускає перебудову проєкцій"])

  babelshelf["<b>Babelshelf</b><br/>[Software System]<br/><br/>Трекінг читання з розпізнаванням<br/>книжкових полиць і подієвою гейміфікацією"]

  gbooks["<b>Google Books API</b><br/>[Software System]<br/><br/>Основне джерело<br/>бібліографічних метаданих"]
  olib["<b>Open Library API</b><br/>[Software System]<br/><br/>Резервне джерело<br/>бібліографічних метаданих"]

  reader -. "Керує бібліотекою,<br/>завантажує фото полиць<br/>[HTTPS]" .-> babelshelf
  admin -. "Налаштовує правила,<br/>запускає перебудову<br/>[HTTPS]" .-> babelshelf
  babelshelf -. "Пошук видань за назвою,<br/>автором, ISBN<br/>[REST / HTTPS, JSON]" .-> gbooks
  babelshelf -. "Резервний пошук<br/>[REST / HTTPS, JSON]" .-> olib

  classDef person fill:#08427B,stroke:#073B6F,color:#fff
  classDef system fill:#1168BD,stroke:#0B4884,color:#fff
  classDef external fill:#999999,stroke:#8A8A8A,color:#fff
  class reader,admin person
  class babelshelf system
  class gbooks,olib external
```

Рисунок 2.1 — Діаграма контексту системи (C4 Level 1: System Context)

| Елемент | Тип | Опис | Трасування |
| --- | --- | --- | --- |
| Читач | Person | Основний користувач: бібліотека, сесії читання, сканер, нотатки, показники гейміфікації | [SRS-FUN-01…SRS-FUN-23](srs.md#21-модуль-ідентифікація-та-доступ), [SRS-FUN-25](srs.md#srs-fun-25) |
| Адміністратор | Person | Користувач із роллю admin: конфігурація правил нарахування та перебудова проєкцій | [SRS-FUN-24](srs.md#srs-fun-24), [SRS-NFR-SEC-06](srs.md#srs-nfr-sec-06) |
| Babelshelf | System | Система, що проєктується | [SRS, розділ 1](srs.md#1-system-context-контекст-системи) |
| Google Books API | System_Ext | Основне джерело метаданих; взаємодія REST / HTTPS, відповіді JSON, обмеження добовою квотою | [SRS-FUN-07](srs.md#srs-fun-07), [SRS-NFR-REL-04](srs.md#srs-nfr-rel-04) |
| Open Library API | System_Ext | Резервне джерело метаданих; використовується після розмикання Circuit Breaker | [SRS-NFR-REL-04](srs.md#srs-nfr-rel-04) |

Усі взаємодії користувачів із системою виконуються через HTTPS (TLS 1.2/1.3) відповідно до [SRS-NFR-SEC-07](srs.md#srs-nfr-sec-07).

<a id="diagram-level2"></a>

### 2.2.2 Рівень 2. Container

Діаграму контейнерів подано двома рисунками, щоб зв’язки не перетиналися: рисунок 2.2 показує обробку запитів клієнтів, рисунок 2.3 — асинхронний контур розпізнавання зображень і подієвої гейміфікації. Номери на стрілках рисунка 2.3 задають порядок кроків.

```mermaid
%%{init: {"theme": "base", "themeVariables": {"fontSize": "16px", "fontFamily": "Arial", "primaryColor": "#ECECFF", "primaryBorderColor": "#9370DB", "primaryTextColor": "#1A1A1A", "lineColor": "#8A8A8A", "textColor": "#1A1A1A", "edgeLabelBackground": "#FFF3C4", "clusterBkg": "#FFFFFF", "clusterBorder": "#444444"}, "flowchart": {"curve": "linear", "nodeSpacing": 40, "rankSpacing": 70}}}%%
flowchart TB
  reader(["<b>Читач</b><br/>[Person]"])
  admin(["<b>Адміністратор</b><br/>[Person]"])

  subgraph babelshelf["Babelshelf [Software System]"]
    spa["<b>Вебклієнт</b><br/>[Container: Vue 3, TypeScript]"]
    mobile["<b>Android-клієнт</b><br/>[Container: Capacitor]"]
    proxy["<b>Reverse Proxy</b><br/>[Container: Caddy 2]<br/><br/>TLS, HSTS, CORS"]
    api["<b>API-застосунок</b><br/>[Container: Python, FastAPI]<br/><br/>identity, catalog, library, scanner,<br/>reading, notes, gamification"]
    s3[("<b>MinIO</b><br/>[Container]<br/>Фото")]
    redis[("<b>Redis 7</b><br/>[Container]<br/>Кеш, ліміти, черга")]
    pg[("<b>PostgreSQL 16</b><br/>[Container]<br/>Дані модулів + outbox")]
  end
  bib["<b>Google Books API,<br/>Open Library API</b><br/>[Software System]"]
  mon["<b>Моніторинг</b><br/>[Container: OTel Collector,<br/>Prometheus, Grafana]"]

  reader -. "HTTPS" .-> spa
  reader -. "Android" .-> mobile
  admin -. "HTTPS" .-> spa
  spa -. "REST / HTTPS" .-> proxy
  mobile -. "REST / HTTPS" .-> proxy
  proxy -. "HTTP :8000" .-> api
  api -. "Запис фото<br/>[S3 API]" .-> s3
  api -. "Кеш, ліміти, задачі<br/>[RESP]" .-> redis
  api -. "Дані + outbox<br/>[SQL]" .-> pg
  api -. "Пошук видань<br/>[REST / HTTPS]" .-> bib
  api -. "Траси, метрики<br/>[OTLP]" .-> mon

  classDef person fill:#08427B,stroke:#073B6F,color:#fff
  classDef container fill:#438DD5,stroke:#3C7FC0,color:#fff
  classDef store fill:#2F6FB0,stroke:#24588C,color:#fff
  classDef external fill:#999999,stroke:#8A8A8A,color:#fff
  class reader,admin person
  class spa,mobile,proxy,api,mon container
  class s3,redis,pg store
  class bib external
  style babelshelf fill:#ffffff,stroke:#444,stroke-dasharray:5 5,color:#000
```

Рисунок 2.2 — Діаграма контейнерів: обробка запитів клієнтів (C4 Level 2: Container)

```mermaid
%%{init: {"theme": "base", "themeVariables": {"fontSize": "16px", "fontFamily": "Arial", "primaryColor": "#ECECFF", "primaryBorderColor": "#9370DB", "primaryTextColor": "#1A1A1A", "lineColor": "#8A8A8A", "textColor": "#1A1A1A", "edgeLabelBackground": "#FFF3C4", "clusterBkg": "#FFFFFF", "clusterBorder": "#444444"}, "flowchart": {"curve": "linear", "nodeSpacing": 40, "rankSpacing": 70}}}%%
flowchart LR
  subgraph babelshelf["Babelshelf [Software System]"]
    redis[("<b>Redis 7</b><br/>[Container]<br/>Черга Celery")]
    worker["<b>Scanner Worker</b><br/>[Container: Celery, PaddleOCR]<br/><br/>Розпізнавання корінців"]
    s3[("<b>MinIO</b><br/>[Container]<br/>Фото")]
    pg[("<b>PostgreSQL 16</b><br/>[Container]<br/>Outbox, проєкції")]
    relay["<b>Outbox Relay</b><br/>[Container: Python]"]
    kafka[("<b>Apache Kafka</b><br/>[Container]<br/>Журнал подій, DLQ")]
    consumer["<b>Gamification Consumer</b><br/>[Container: Python, aiokafka]<br/><br/>Досвід, серії, досягнення"]
  end
  bib["<b>Google Books API,<br/>Open Library API</b><br/>[Software System]"]

  redis -. "1. Задача<br/>[RESP]" .-> worker
  worker -. "2. Фото<br/>[S3 API]" .-> s3
  worker -. "3. Кандидати<br/>[REST / HTTPS]" .-> bib
  worker -. "4. Результат + подія<br/>[SQL]" .-> pg
  pg -. "5. Нові події<br/>[SQL]" .-> relay
  relay -. "6. Публікація<br/>[Kafka]" .-> kafka
  kafka -. "7. Споживання<br/>[Kafka]" .-> consumer
  consumer -. "8. Проєкції<br/>[SQL]" .-> pg

  classDef container fill:#438DD5,stroke:#3C7FC0,color:#fff
  classDef store fill:#2F6FB0,stroke:#24588C,color:#fff
  classDef external fill:#999999,stroke:#8A8A8A,color:#fff
  class worker,relay,consumer container
  class s3,redis,pg,kafka store
  class bib external
  style babelshelf fill:#ffffff,stroke:#444,stroke-dasharray:5 5,color:#000
```

Рисунок 2.3 — Діаграма контейнерів: асинхронна обробка (C4 Level 2: Container)

**Опис контейнерів**

| Контейнер | Технологія | Відповідальність | Трасування |
| --- | --- | --- | --- |
| Вебклієнт | Vue 3, TypeScript, Vite | Інтерфейс користувача й адміністратора; виклики REST API | [SRS-FUN-01…SRS-FUN-25](srs.md#2-functional-requirements-функціональні-вимоги) |
| Android-клієнт | Capacitor | Нативна оболонка тієї самої SPA; доступ до камери, декодування EAN-13 на пристрої | [SRS-FUN-10](srs.md#srs-fun-10), [SRS-FUN-14](srs.md#srs-fun-14) |
| Reverse Proxy | Caddy 2 | TLS-термінація з автоматичними сертифікатами, HSTS, CORS, роздавання статичних файлів SPA | [SRS-NFR-SEC-07](srs.md#srs-nfr-sec-07) |
| API-застосунок | Python, FastAPI | Модулі identity, catalog, library, scanner (прийом зображень і статус задач), reading, notes, gamification (читання проєкцій). Автентифікація JWT, RBAC, Token Bucket, Idempotency-Key. Запис подій у outbox у транзакції модуля. Компоненти серверного ядра описано в підрозділі [2.3.2](#diagram-level3-api) | [SRS-FUN-01…SRS-FUN-10](srs.md#srs-fun-01), [SRS-FUN-12…SRS-FUN-25](srs.md#srs-fun-12), [SRS-NFR-SEC-01…SRS-NFR-SEC-06](srs.md#srs-nfr-sec-01), [SRS-NFR-REL-03](srs.md#srs-nfr-rel-03) |
| Outbox Relay | Python | Окремий процес; публікує події з outbox у Kafka з ключем партиціювання `user_id` | [SRS-NFR-REL-02](srs.md#srs-nfr-rel-02), [ADR-001](adr/0001-choice-of-technology.md) |
| Gamification Consumer | Python, aiokafka | Ідемпотентні споживачі: нарахування досвіду, серії, рівні навичок, досягнення, сповіщення; перебудова проєкцій; щоденна періодична задача перевірки серій для сповіщень `streak_at_risk` і `streak_lost` | [SRS-FUN-20…SRS-FUN-25](srs.md#srs-fun-20), [SRS-NFR-PERF-05](srs.md#srs-nfr-perf-05), [SRS-NFR-REL-05](srs.md#srs-nfr-rel-05) |
| Scanner Worker | Celery, PaddleOCR, RapidFuzz | Розпізнавання корінців і формування кандидатів; деталізацію подано в підрозділі [2.3.1](#diagram-level3) | [SRS-FUN-11](srs.md#srs-fun-11), [SRS-NFR-PERF-04](srs.md#srs-nfr-perf-04), [SRS-NFR-QUAL-01](srs.md#srs-nfr-qual-01) |
| PostgreSQL | PostgreSQL 16 | Окрема схема на модуль; таблиці outbox і оброблених подій; CQRS-проєкції | [SRS-NFR-OPS-02](srs.md#srs-nfr-ops-02) |
| Redis | Redis 7 з ACL | Брокер задач Celery, кеш метаданих (Cache-Aside), лічильники Token Bucket, ключі ідемпотентності з TTL 24 год | [SRS-NFR-PERF-06](srs.md#srs-nfr-perf-06), [SRS-NFR-SEC-05](srs.md#srs-nfr-sec-05) |
| Apache Kafka | Kafka, KRaft, 1 брокер | Журнал доменних подій без обмеження строку зберігання; DLQ-топік | [SRS-NFR-REL-06](srs.md#srs-nfr-rel-06), [ADR-001](adr/0001-choice-of-technology.md) |
| Сховище зображень | MinIO (S3 API) | Тимчасове зберігання фото полиць; автоматичне видалення через 24 год | [SRS-NFR-SEC-08](srs.md#srs-nfr-sec-08) |
| OTel Collector, Prometheus і Grafana | OpenTelemetry, Prometheus, Grafana | Збір трас і метрик RED, панелі, сповіщення, синтетичні перевірки доступності | [SRS-NFR-OPS-03](srs.md#srs-nfr-ops-03), [SRS-NFR-REL-01](srs.md#srs-nfr-rel-01) |

**Протоколи взаємодії**

| Зв’язок | Протокол | Примітка |
| --- | --- | --- |
| Клієнти → Reverse Proxy | REST / HTTPS (TLS 1.2/1.3) | JSON; `multipart/form-data` для зображень |
| Reverse Proxy → API | HTTP/1.1 / TCP 8000 | Внутрішня мережа Docker, порт не публікується назовні |
| API, Worker, Relay, Consumer → PostgreSQL | SQL / TCP 5432 | Драйвер asyncpg; окремі ролі СУБД на модуль |
| API, Worker → Redis | RESP / TCP 6379 | ACL-користувачі з мінімальними правами; Redis не публікується назовні |
| Relay, Consumer → Kafka | Kafka protocol / TCP 9092 | Ключ партиціювання `user_id` зберігає порядок подій користувача |
| API, Worker → MinIO | S3 API / HTTP | Внутрішня мережа Docker |
| API, Worker → Google Books, Open Library | REST / HTTPS | Таймаут, Retry, Circuit Breaker відповідно до [SRS-NFR-REL-04](srs.md#srs-nfr-rel-04) |
| API, Worker, Consumer → Моніторинг (OTel Collector) | OTLP / gRPC 4317 | Траси та метрики; на діаграмі показано зв’язок від API, інші процеси експортують дані аналогічно |

Окремий API Gateway і зовнішній провайдер ідентичності не використовуються: функції TLS-термінації та маршрутизації виконує Caddy, а автентифікацію, ліміти та перевірку прав — API-застосунок. Обґрунтування наведено в журналі архітектурного рев’ю (AI Insights, ЛР № 5).

## 2.3 Компонентне моделювання та опис серверного ядра

На рівні компонентів деталізовано два контейнери: Scanner Worker, що виконує основне обчислювальне навантаження системи, і API-застосунок — серверне ядро, через яке проходять усі запити клієнтів. Підрозділ [2.3.3](#algorithms) містить алгоритми критичних вузлів цих контейнерів.

### 2.3.1 Компоненти Scanner Worker

<a id="diagram-level3"></a>

Для деталізації обрано контейнер Scanner Worker: він виконує основне обчислювальне навантаження системи ([SRS-NFR-PERF-04](srs.md#srs-nfr-perf-04)) і реалізує ключову функцію ідентифікації видань ([SRS-FUN-11](srs.md#srs-fun-11)). Компоненти розподілено за шарами Clean Architecture: вхідний шар, шар застосунку, доменне ядро та вихідні адаптери. Доменне ядро залежить лише від інтерфейсів (портів); реалізації портів підставляються через композиційний корінь (Dependency Injection). Порти позначено в підписах зв’язків (наприклад, `[TextRecognizerPort]`), адаптери є їхніми реалізаціями.

```mermaid
%%{init: {"theme": "base", "themeVariables": {"fontSize": "16px", "fontFamily": "Arial", "primaryColor": "#ECECFF", "primaryBorderColor": "#9370DB", "primaryTextColor": "#1A1A1A", "lineColor": "#8A8A8A", "textColor": "#1A1A1A", "edgeLabelBackground": "#FFF3C4", "clusterBkg": "#FFFFFF", "clusterBorder": "#444444"}, "flowchart": {"curve": "linear", "nodeSpacing": 35, "rankSpacing": 60}}}%%
flowchart TB
  redis[("<b>Redis</b><br/>[Container]<br/>Черга задач")]

  subgraph worker["Scanner Worker [Container: Python, Celery]"]
    consumer["<b>ScanTaskConsumer</b><br/>[Component: Celery task]<br/><br/>Приймає задачу, валідує payload"]
    errors["<b>TaskErrorHandler</b><br/>[Component: Celery signals]<br/><br/>До 2 повторів"]
    reaper["<b>ScanJobReaper</b><br/>[Component: Celery beat]<br/><br/>Повертає завислі задачі"]
    guard["<b>ScanJobGuard</b><br/>[Component: Guard]<br/><br/>Власник і статус задачі"]
    usecase["<b>RecognizeShelfUseCase</b><br/>[Component: Application Service]<br/><br/>Оркеструє конвеєр"]
    telemetry["<b>TelemetryInstrumentation</b><br/>[Component: OTel SDK]<br/><br/>Спани і метрики"]
    grouper["<b>SpineGrouper</b><br/>[Component: Domain Service]<br/><br/>Групує текст за корінцями"]
    matcher["<b>CandidateMatcher</b><br/>[Component: Domain Service]<br/><br/>RapidFuzz, поріг T"]
    ocr["<b>PaddleOcrAdapter</b><br/>[Component: Adapter]"]
    catalog["<b>ResilientCatalogClient</b><br/>[Component: Adapter]<br/><br/>Кеш, Retry, Circuit Breaker"]
    storage["<b>S3ImageStorage</b><br/>[Component: Adapter]"]
    uow["<b>PgScanUnitOfWork</b><br/>[Component: Repository]<br/><br/>Результат + outbox"]
  end

  bib["<b>Google Books API,<br/>Open Library API</b><br/>[Software System]"]
  s3[("<b>MinIO</b><br/>[Container]")]
  pg[("<b>PostgreSQL</b><br/>[Container]")]
  otel["<b>OTel Collector</b><br/>[Container]"]

  redis -. "Задача [RESP]" .-> consumer
  consumer -. "Винятки" .-> errors
  consumer -. "Перевірка" .-> guard
  consumer -. "Запуск" .-> usecase
  reaper ~~~ guard
  telemetry -. "Спани" .-> usecase
  usecase -. "Групування" .-> grouper
  usecase -. "Оцінка" .-> matcher
  grouper ~~~ ocr
  matcher ~~~ catalog
  usecase -. "[TextRecognizerPort]" .-> ocr
  usecase -. "[CandidateSourcePort]" .-> catalog
  usecase -. "[ImageStoragePort]" .-> storage
  usecase -. "[ScanUnitOfWorkPort]" .-> uow
  guard -. "Статус задачі" .-> uow
  reaper -. "processing > 120 с" .-> uow
  catalog -. "REST / HTTPS" .-> bib
  storage -. "S3 API" .-> s3
  uow -. "SQL" .-> pg
  telemetry -. "OTLP" .-> otel

  classDef component fill:#85BBF0,stroke:#5D82A8,color:#000
  classDef container fill:#438DD5,stroke:#3C7FC0,color:#fff
  classDef store fill:#2F6FB0,stroke:#24588C,color:#fff
  classDef external fill:#999999,stroke:#8A8A8A,color:#fff
  class consumer,errors,reaper,guard,usecase,telemetry,grouper,matcher,ocr,catalog,storage,uow component
  class otel container
  class redis,s3,pg store
  class bib external
  style worker fill:#ffffff,stroke:#444,stroke-dasharray:5 5,color:#000
```

Рисунок 2.4 — Діаграма компонентів контейнера Scanner Worker (C4 Level 3: Component)

**Опис компонентів**

| Шар | Компонент | Роль | Взаємодія | Трасування |
| --- | --- | --- | --- | --- |
| Вхідний | ScanTaskConsumer | Точка входу Celery-задачі; не містить бізнес-логіки | Отримує повідомлення з Redis; викликає валідатор, guard і сценарій через DI | [SRS-FUN-11](srs.md#srs-fun-11) |
| Вхідний | TaskPayloadValidator | Перевіряє структуру повідомлення (`job_id`, `schema_version`) моделлю Pydantic; власник і ключ зображення читаються з PostgreSQL, а не з повідомлення | Некоректне повідомлення відхиляється без повторів | [SRS-NFR-SEC-06](srs.md#srs-nfr-sec-06) |
| Вхідний | ScanJobGuard | Аналог guard для черги: повідомлення в Redis не є довіреним, тому власник і статус задачі звіряються із записом у PostgreSQL; повторна доставка задачі не запускає повторної обробки | Читає задачу через `ScanUnitOfWorkPort` | [SRS-NFR-SEC-06](srs.md#srs-nfr-sec-06), [SRS-NFR-REL-05](srs.md#srs-nfr-rel-05) |
| Вхідний | ScanJobReaper | Періодична задача Celery beat: задачі зі статусом `processing`, не завершені за 120 с (аварійне завершення обробника), повертає в чергу або після 2 повторів переводить у `failed` | Працює через `ScanUnitOfWorkPort` | [SRS-NFR-REL-05](srs.md#srs-nfr-rel-05) |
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

### 2.3.2 Серверне ядро: компоненти API-застосунку

<a id="diagram-level3-api"></a>

API-застосунок обробляє всі запити клієнтів, тому саме в ньому зосереджено засоби автентифікації, авторизації і валідації. Компоненти розподілено за трьома шарами: вхідним (Inbound — проміжні обробники ASGI, маршрутизатори, залежності FastAPI), шаром ядра (Core — сервіси застосунку і доменна модель модулів) і вихідним (Outbound — репозиторії та клієнти зовнішніх систем). Залежності спрямовано всередину: шар ядра не імпортує FastAPI, SQLAlchemy, клієнти Redis і MinIO, а звертається до вихідних адаптерів через порти.

```mermaid
%%{init: {"theme": "base", "themeVariables": {"fontSize": "16px", "fontFamily": "Arial", "primaryColor": "#ECECFF", "primaryBorderColor": "#9370DB", "primaryTextColor": "#1A1A1A", "lineColor": "#8A8A8A", "textColor": "#1A1A1A", "edgeLabelBackground": "#FFF3C4", "clusterBkg": "#FFFFFF", "clusterBorder": "#444444"}, "flowchart": {"nodeSpacing": 28, "rankSpacing": 55}}}%%
flowchart TB
  proxy["<b>Reverse Proxy</b><br/>[Container: Caddy 2]"]

  subgraph api["API-застосунок [Container: Python, FastAPI]"]
    direction TB
    ctx["<b>RequestContextMiddleware</b><br/>[Component: ASGI middleware]<br/><br/>Correlation ID, спан OTel"]
    rl["<b>RateLimiter</b><br/>[Component: ASGI middleware]<br/><br/>Token Bucket, 429 + Retry-After"]
    authn["<b>AuthenticationDependency</b><br/>[Component: FastAPI Depends]<br/><br/>Перевірка JWT ES256,<br/>контекст користувача"]
    routers["<b>Routers + DTO</b><br/>[Component: APIRouter, Pydantic v2]<br/><br/>Схеми запитів extra=forbid,<br/>моделі відповідей"]
    guards["<b>AuthorizationGuards</b><br/>[Component: FastAPI Depends]<br/><br/>RBAC require_role"]
    idem["<b>IdempotencyGuard</b><br/>[Component: FastAPI Depends]<br/><br/>Idempotency-Key, TTL 24 год"]
    problems["<b>ProblemDetailsHandler</b><br/>[Component: exception handlers]<br/><br/>RFC 9457 без стеку викликів"]
    services["<b>Application Services</b><br/>[Component: модулі identity, catalog,<br/>library, scanner, reading, notes, gamification]<br/><br/>Сценарії використання"]
    domain["<b>Domain Model</b><br/>[Component: агрегати, доменні сервіси]<br/><br/>Інваріанти агрегатів"]
    repos["<b>Repositories + Unit of Work</b><br/>[Component: SQLAlchemy Core, asyncpg]<br/><br/>Фільтр owner_id,<br/>outbox у транзакції"]
    intake["<b>ImageIntake</b><br/>[Component: Adapter, Pillow]<br/><br/>Сигнатура, ≤ 12 Мп,<br/>видалення EXIF"]
    publisher["<b>TaskPublisher</b><br/>[Component: Celery client]<br/><br/>Задача розпізнавання"]
    catalog["<b>ResilientCatalogClient</b><br/>[Component: Adapter]<br/><br/>Кеш, Retry, Circuit Breaker"]
    auditlog["<b>SecurityAuditLogger</b><br/>[Component: Adapter]<br/><br/>Запис identity.auth_events"]
  end

  pg[("<b>PostgreSQL</b><br/>[Container: PostgreSQL 16]")]
  redis[("<b>Redis</b><br/>[Container: Redis 7]")]
  s3[("<b>Сховище зображень</b><br/>[Container: MinIO]")]
  bib["<b>Google Books API,<br/>Open Library API</b><br/>[Software System]"]

  proxy -. "Запит<br/>[HTTP / TCP 8000]" .-> ctx
  ctx -. "Передає запит" .-> rl
  rl -. "Передає запит" .-> authn
  authn -. "Користувач, роль" .-> routers
  routers -. "Перевірка ролі" .-> guards
  routers -. "Перевірка ключа" .-> idem
  routers -. "Виклик сценарію<br/>[DTO → команда]" .-> services
  routers -. "Винятки" .-> problems
  services -. "Інваріанти" .-> domain
  services -. "[UnitOfWorkPort]" .-> repos
  services -. "[ImageIntakePort]" .-> intake
  services -. "[TaskQueuePort]" .-> publisher
  services -. "[CatalogPort]" .-> catalog
  services -. "[SecurityAuditPort]" .-> auditlog
  repos -. "SQL<br/>[TCP 5432]" .-> pg
  auditlog -. "INSERT<br/>[TCP 5432]" .-> pg
  rl -. "EVALSHA<br/>[RESP]" .-> redis
  idem -. "SET NX<br/>[RESP]" .-> redis
  publisher -. "LPUSH<br/>[RESP]" .-> redis
  intake -. "PutObject<br/>[S3 API]" .-> s3
  catalog -. "GET<br/>[REST / HTTPS]" .-> bib

  classDef component fill:#85BBF0,stroke:#5D82A8,color:#000
  classDef container fill:#438DD5,stroke:#3C7FC0,color:#fff
  classDef external fill:#999999,stroke:#8A8A8A,color:#fff
  class ctx,rl,authn,routers,guards,idem,problems,services,domain,repos,intake,publisher,catalog,auditlog component
  class proxy,pg,redis,s3 container
  class bib external
  style api fill:#ffffff,stroke:#444,stroke-dasharray:5 5,color:#000
```

Рисунок 2.5 — Діаграма компонентів API-застосунку (C4 Level 3: Component)

Шлях запиту через шари серверного ядра:

1. **Inbound.** `RequestContextMiddleware` присвоює запиту Correlation ID (заголовок `X-Request-ID`), відкриває спан OpenTelemetry і передає запит далі. `RateLimiter` атомарно списує токен із відра користувача або IP-адреси скриптом Lua у Redis; за порожнього відра повертається 429 із заголовком Retry-After. `AuthenticationDependency` перевіряє підпис і атрибути JWT і формує незмінний об’єкт `CurrentUser(id, role)`; ідентифікатор користувача далі береться лише з цього об’єкта, а не з тіла чи шляху запиту.
2. **Inbound.** Маршрутизатор десеріалізує тіло в DTO Pydantic v2 з режимом `extra="forbid"` і обмеженнями з контракту OpenAPI. `AuthorizationGuards` перевіряє роль на рівні маршрутизатора; `IdempotencyGuard` реєструє ключ `Idempotency-Key` до виконання операції. Маршрутизатор перетворює DTO на команду сервісу застосунку; DTO не передається в домен.
3. **Core.** Сервіс застосунку відкриває Unit of Work, завантажує агрегат через репозиторій з фільтром `owner_id = CurrentUser.id`, виконує операцію доменної моделі, яка перевіряє інваріанти (наприклад, `page_to ≥ page_from`, допустимий перехід статусу запису бібліотеки), і реєструє доменну подію.
4. **Outbound.** Unit of Work в одній транзакції записує зміни агрегату і рядок `messaging.outbox_events`. Адаптери зовнішніх систем викликаються через порти: `ImageIntake` — для зображень, `TaskPublisher` — для постановки задачі після фіксації транзакції, `ResilientCatalogClient` — для пошуку видань.
5. **Відповідь.** Маршрутизатор серіалізує результат моделлю відповіді, тому службові поля (`password_hash`, `family_id`, `version` агрегатів інших модулів) не потрапляють у відповідь. Винятки перетворює `ProblemDetailsHandler` на `application/problem+json`; для помилок 5xx клієнт отримує лише Correlation ID, а стек викликів записується в журнал.

Таблиця 2.3 — Інтерфейси та інваріанти компонентів API-застосунку

| Шар | Компонент | Інтерфейс | Інваріант |
| --- | --- | --- | --- |
| Inbound | RequestContextMiddleware | ASGI middleware | Кожен запит має Correlation ID; заголовок клієнта приймається лише у форматі UUID, інакше генерується новий |
| Inbound | RateLimiter | ASGI middleware, скрипт Lua у Redis | Списання токена атомарне; за недоступного Redis кінцеві точки `/auth/*` і `/scan-jobs` повертають 503 |
| Inbound | AuthenticationDependency | `Depends(current_user)` | Приймається лише алгоритм ES256; `iss`, `aud`, `exp` перевіряються; користувач з позначкою `deleted_at` не автентифікується |
| Inbound | Routers + DTO | `APIRouter`, моделі Pydantic | Невідомі поля відхиляються з кодом 422; модель відповіді явно перелічує поля |
| Inbound | AuthorizationGuards | `Depends(require_role("admin"))` на рівні маршрутизатора `/admin` | Нова кінцева точка адміністрування успадковує перевірку ролі |
| Inbound | IdempotencyGuard | `Depends(idempotency)` | Повтор із тим самим ключем протягом 24 год повертає збережену відповідь; ключ прив’язано до користувача і маршруту |
| Inbound | ProblemDetailsHandler | обробники винятків FastAPI | Відповідь не містить стеку викликів, SQL і шляхів файлів |
| Core | Application Services | команди і запити модулів | Транзакція не охоплює мережеві виклики зовнішніх API |
| Core | Domain Model | агрегати, доменні сервіси | Не залежить від інфраструктурних бібліотек |
| Outbound | Repositories + Unit of Work | `UnitOfWorkPort` | Кожен запит до даних користувача містить умову `user_id = :owner_id`; SQL формується лише з параметрами |
| Outbound | ImageIntake | `ImageIntakePort` | Зберігається лише перекодоване зображення без EXIF під ключем, згенерованим сервером |
| Outbound | TaskPublisher | `TaskQueuePort` | Задача публікується після фіксації транзакції; повідомлення містить лише `job_id` і `schema_version` |
| Outbound | ResilientCatalogClient | `CatalogPort` | Звертається лише до двох хостів зі списку дозволених; таймаут 3 с |
| Outbound | SecurityAuditLogger | `SecurityAuditPort` | Записи не містять паролів, токенів і значень cookie |

### 2.3.3 Алгоритми критичних вузлів

<a id="algorithms"></a>

Алгоритми записано з дотриманням правил оформлення: `:=` — присвоювання, `=` і `≠` — порівняння, `AND`, `OR`, `NOT` — логічні операції, `X[i]` — i-й елемент масиву з нумерацією від 0, `|X|` — кількість елементів. Блок-схеми використовують позначення ДСТУ ISO 5807: овал — початок і кінець, прямокутник — процес, ромб — рішення, паралелограм — ввід і вивід, прямокутник з подвійними бічними сторонами — визначений процес (підпрограма).

#### Алгоритм 1. Конвеєр розпізнавання книжкової полиці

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
%%{init: {"theme": "base", "themeVariables": {"fontSize": "16px", "fontFamily": "Arial", "primaryColor": "#ECECFF", "primaryBorderColor": "#9370DB", "primaryTextColor": "#1A1A1A", "lineColor": "#8A8A8A", "textColor": "#1A1A1A", "edgeLabelBackground": "#FFF3C4", "clusterBkg": "#FFFFFF", "clusterBorder": "#444444"}}}%%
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

Рисунок 2.6 — Блок-схема алгоритму 1 «Конвеєр розпізнавання книжкової полиці»

Обробка граничних випадків: зображення без тексту і нечитабельний файл завершують задачу статусом `failed` без повторів; тимчасова недоступність каталогу і таймаут OCR повторюються не більше 2 разів; цикл обмежено 60 ітераціями; повторна доставка задачі з черги не змінює стан задачі, що вже обробляється або завершена. Задачу, що залишилася в статусі `processing` після аварійного завершення обробника, повертає в чергу компонент `ScanJobReaper` (підрозділ [2.3.1](#diagram-level3)).

#### Алгоритм 2. Ідемпотентна обробка події гейміфікації

Реалізується контейнером Gamification Consumer; вимоги [SRS-FUN-20](srs.md#srs-fun-20)…[SRS-FUN-23](srs.md#srs-fun-23), [SRS-NFR-REL-02](srs.md#srs-nfr-rel-02), [SRS-NFR-REL-05](srs.md#srs-nfr-rel-05).

Вхід: подія `E` з Kafka. Параметри: група споживачів `G`, максимальна підтримувана версія схеми `V_max`, максимальна кількість спроб `3`.

1. Якщо `E.schema_version > V_max OR E.user_id = NULL`, подія публікується в DLQ з причиною `unsupported_event` і перехід до кроку 9.
2. `a := 0`. Початок транзакції: `r := ProcessedEvents.InsertIgnore(G, E.id)`. Якщо `r = 0` (подію вже оброблено), транзакція відкочується і перехід до кроку 9.
3. `Rule := XpRules.Get(E.event_type)`; `p := E.payload.pages`. Якщо `Rule = NULL OR Rule.active = FALSE`, то `xp := 0`, інакше `xp := Rule.xp + Rule.xp_per_page × p`. Якщо задано денний ліміт, то `xp := MIN(xp, Rule.daily_xp_limit − XpDaily.Get(E.user_id, E.event_type, E.payload.local_date))`; нараховане значення додається до `XpDaily` ([специфікація подій](events.md)).
4. `P := Profiles.GetForUpdate(E.user_id)`; `P.xp := P.xp + xp`; `P.level := ⌊√(P.xp / 100)⌋ + 1`.
5. Якщо `E.event_type = 'reading_session_logged'`: `ReadingDays.InsertIgnore(E.user_id, E.payload.local_date)`; для `g = 0..|E.payload.genre_ids| − 1`: `Skill.pages_read := Skill.pages_read + p`, `Skill.level := ⌊Skill.pages_read / 500⌋` для жанру `E.payload.genre_ids[g]`.
6. Обчислення серії: `d := Today(E.payload.timezone)`; `s := 0`; `c := 0`. Якщо день `d` не містить читання, то `d := d − 1` (серія не втрачається до кінця поточного дня). Поки `ReadingDays.Exists(E.user_id, d) AND c < 3650`: `s := s + 1`; `d := d − 1`; `c := c + 1`. `P.current_streak := s`; `P.longest_streak := MAX(P.longest_streak, s)`; `P.last_reading_date := MAX(P.last_reading_date, E.payload.local_date)`.
7. `NewAch := Achievements.Evaluate(P, E)`; для кожного нового досягнення створюється сповіщення в тоні користувача. `P.version := P.version + 1`. Фіксація транзакції.
8. Якщо фіксація неуспішна: відкат, `a := a + 1`; якщо `a < 3`, очікування `2^(a − 1)` с і повтор з кроку 2; інакше подія публікується в DLQ з причиною `processing_failed`.
9. Фіксація офсету Kafka. Кінець.

```mermaid
%%{init: {"theme": "base", "themeVariables": {"fontSize": "16px", "fontFamily": "Arial", "primaryColor": "#ECECFF", "primaryBorderColor": "#9370DB", "primaryTextColor": "#1A1A1A", "lineColor": "#8A8A8A", "textColor": "#1A1A1A", "edgeLabelBackground": "#FFF3C4", "clusterBkg": "#FFFFFF", "clusterBorder": "#444444"}}}%%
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
  D2 -- Ні --> X1["xp := Rule.xp + Rule.xp_per_page × p<br/>xp := MIN(xp, залишок денного ліміту)"]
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

Рисунок 2.7 — Блок-схема алгоритму 2 «Ідемпотентна обробка події гейміфікації»

Обробка граничних випадків: повторна доставка події не змінює стан завдяки первинному ключу `processed_events`; події поза хронологічним порядком не порушують серію, оскільки серія обчислюється за множиною днів `reading_days`, а не інкрементно; цикл обчислення серії обмежено 3650 ітераціями; подія з непідтримуваною версією схеми не блокує партицію, а переміщується в DLQ.

#### Алгоритм 3. Отримання метаданих видань з Circuit Breaker і резервним джерелом

Реалізується компонентом `ResilientCatalogClient`; вимоги [SRS-NFR-REL-04](srs.md#srs-nfr-rel-04), [SRS-NFR-PERF-06](srs.md#srs-nfr-perf-06).

Вхід: рядок пошуку `Q`, кількість результатів `Limit`. Стан Circuit Breaker `CB` зберігається в Redis і спільний для всіх процесів.

1. Якщо `|Q| < 2`, то `Result := ∅` і перехід до кроку 8.
2. `Key := SHA256(Normalize(Q))`; `C := Redis.Get(Key)`. Якщо `C ≠ NULL`, то `Result := C` і перехід до кроку 8.
3. Якщо `CB.state = 'open' AND Now() − CB.opened_at < 30 с`, перехід до кроку 6. Якщо `CB.state = 'open'` і 30 с минуло, то `CB.state := 'half_open'`.
4. `a := 0`; `ok := FALSE`. Поки `a < 3 AND ok = FALSE`: `Resp := GoogleBooks.Get(Q, Limit, Timeout := 3 с)`. Якщо `Resp.status = 200`, то `Result := Map(Resp.items)`, `ok := TRUE`, успіх фіксується в `CB`, і якщо `CB.state = 'half_open'`, то `CB.state := 'closed'`. Якщо `Resp.status = 429 OR Resp.status ≥ 500 OR Resp.timeout = TRUE`, то `a := a + 1` і, якщо `a < 3`, очікування `0,5 × 2^(a − 1)` с перед наступною спробою. За інших кодів 4xx `Result := ∅`, `ok := TRUE`.
5. Якщо `ok = FALSE`: помилка фіксується в `CB`; якщо `CB.state = 'half_open' OR (CB.calls ≥ 10 AND CB.failures / CB.calls ≥ 0,5)`, то `CB.state := 'open'`, `CB.opened_at := Now()`.
6. Якщо `ok = FALSE`: `Resp := OpenLibrary.Get(Q, Limit, Timeout := 3 с)`. Якщо `Resp.status = 200`, то `Result := Map(Resp.docs)`, інакше `Result := ERROR` і перехід до кроку 8.
7. Якщо `|Result| > 0`, то `Result := Editions.UpsertBySource(Result)` (запис у `catalog.editions` за унікальним ключем (`source`, `source_id`), щоб кожен результат мав внутрішній ідентифікатор) і `Redis.Set(Key, Result, TTL := 7 діб)`; інакше `Redis.Set(Key, ∅, TTL := 1 год)` (кешування порожнього результату захищає квоту від повторних запитів). Порожня відповідь Open Library не кешується, оскільки це джерело неповно охоплює кириличні видання.
8. Вивід `Result`. Кінець.

```mermaid
%%{init: {"theme": "base", "themeVariables": {"fontSize": "16px", "fontFamily": "Arial", "primaryColor": "#ECECFF", "primaryBorderColor": "#9370DB", "primaryTextColor": "#1A1A1A", "lineColor": "#8A8A8A", "textColor": "#1A1A1A", "edgeLabelBackground": "#FFF3C4", "clusterBkg": "#FFFFFF", "clusterBorder": "#444444"}}}%%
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
  D5 -- Так --> P2["a := a + 1<br/>IF a < 3 THEN Sleep(0,5 × 2^(a − 1) с)"]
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

Рисунок 2.8 — Блок-схема алгоритму 3 «Отримання метаданих видань з Circuit Breaker і резервним джерелом»

Обробка граничних випадків: порожній або однолітерний запит не надсилається до зовнішніх API; кількість повторів обмежено трьома; у розімкненому стані Circuit Breaker запити одразу спрямовуються до Open Library; недоступність обох джерел повертає `ERROR`, що в алгоритмі 1 враховується як помилка корінця, а в API — як відповідь 503. Open Library описує твір із кодами ISBN усіх його видань, тому код зберігається лише тоді, коли він є шуканим або єдиним; метадані Google Books для того самого ISBN замінюють метадані Open Library. Паралельні операції запису в каталог виконуються послідовно під транзакційним блокуванням СУБД, що унеможливлює взаємні блокування.

## 2.4 Контур безпеки програмного рішення (Application Security)

<a id="appsec"></a>

Контур безпеки спроєктовано за рівнем 1 стандарту OWASP ASVS ([SRS-NFR-SEC-11](srs.md#srs-nfr-sec-11)) і переліком OWASP API Security Top 10 (2023). Кожен засіб захисту прив’язано до компонента серверного ядра (підрозділ [2.3.2](#diagram-level3-api)) або контейнера ([C4 Level 2](#diagram-level2)).

### 2.4.1 Модель загроз

Таблиця 2.4 — Модель загроз STRIDE

| Категорія STRIDE | Загроза для Babelshelf | Засіб захисту | Компонент |
| --- | --- | --- | --- |
| Spoofing (підміна) | Перебір паролів, використання викраденого refresh-токена | Argon2id, блокування після 5 невдалих спроб, ротація refresh-токенів з виявленням повторного використання | AuthenticationDependency, модуль identity |
| Tampering (модифікація) | Зміна чужих записів, присвоєння полів `role`, `xp`, `user_id` через тіло запиту | Фільтр `owner_id` у репозиторіях, DTO з `extra="forbid"`, оптимістичне блокування `If-Match` | Repositories, Routers + DTO |
| Repudiation (відмова від дій) | Заперечення входу або зміни правил нарахування | Журнал подій безпеки з Correlation ID | SecurityAuditLogger |
| Information Disclosure (розкриття) | Доступ до чужих нотаток, геолокація в EXIF фото, стек викликів у відповіді | Відповідь 404 для чужих ресурсів, видалення EXIF, RFC 9457 без деталей реалізації | Repositories, ImageIntake, ProblemDetailsHandler |
| Denial of Service (відмова в обслуговуванні) | Масове завантаження зображень, «бомби декомпресії», вичерпання квоти Google Books | Token Bucket, ліміти тіла запиту і кількості пікселів, кеш і Circuit Breaker | RateLimiter, ImageIntake, ResilientCatalogClient |
| Elevation of Privilege (підвищення привілеїв) | Виклик кінцевих точок `/admin` читачем | RBAC на рівні маршрутизатора, роль лише з підписаного токена | AuthorizationGuards |

### 2.4.2 Автентифікація та керування сесіями

- **Зберігання паролів.** Паролі хешуються алгоритмом Argon2id (бібліотека `argon2-cffi`) з параметрами m = 19 МіБ, t = 2, p = 1 і 16-байтовою випадковою сіллю; хеш зберігається у форматі PHC ([SRS-NFR-SEC-02](srs.md#srs-nfr-sec-02)). Якщо параметри в збереженому хеші застаріли, після успішного входу хеш перераховується. Пароль перевіряється на довжину 12–128 символів і відсутність у локальному списку зі 100 000 скомпрометованих паролів ([SRS-NFR-SEC-01](srs.md#srs-nfr-sec-01)).
- **Захист від перебору облікових записів.** Для невідомої адреси виконується перевірка з фіктивним хешем, тому час відповіді не залежить від існування облікового запису. Повідомлення про помилку однакове для неіснуючої адреси і невірного пароля. Лічильник невдалих спроб ведеться за нормалізованою адресою незалежно від існування облікового запису; після 5 невдалих спроб за 15 хв вхід для адреси блокується на 15 хв з відповіддю 429 ([SRS-NFR-SEC-04](srs.md#srs-nfr-sec-04)).
- **Access-токен.** JWT підписується алгоритмом ES256 (бібліотека PyJWT), строк дії — 15 хв ([SRS-NFR-SEC-03](srs.md#srs-nfr-sec-03)). Токен містить `iss`, `aud`, `sub`, `role`, `iat`, `exp`, `jti` і заголовок `kid`. Сервер приймає лише алгоритм ES256 зі списку дозволених, що блокує атаки з `alg: none` і підміною алгоритму на HS256; допустиме розходження годинників — 30 с. Ключ підпису передається контейнеру через Docker secrets; заголовок `kid` дає змогу ротувати ключ без примусового виходу користувачів.
- **Зберігання токенів на клієнті.** Access-токен зберігається лише в пам’яті застосунку (сховище Pinia), а не в `localStorage`, тому XSS-скрипт не може прочитати токен після перезавантаження сторінки. Refresh-токен передається тільки в cookie `refresh_token` з атрибутами HttpOnly, Secure, SameSite=Strict, Path=/api/v1/auth.
- **Ротація refresh-токенів.** Refresh-токен одноразовий, строк дії — 30 днів; у базі даних зберігається лише його хеш SHA-256 (`identity.refresh_tokens.token_hash`). Кожне оновлення видає новий токен того самого ланцюга `family_id`. Повторне пред’явлення використаного токена анулює весь ланцюг і записується як подія `refresh_reuse_detected`. Вкладки браузера мають спільну cookie, тому клієнт оновлює токени під блокуванням Web Locks: одночасні запити двох вкладок не сприймаються як повторне пред’явлення.

### 2.4.3 Авторизація та контроль доступу до об’єктів

- **Контроль доступу до функцій (BFLA).** Маршрутизатор `/admin` підключається із залежністю `require_role("admin")`, тому всі його кінцеві точки, у тому числі додані пізніше, успадковують перевірку. Роль береться лише з підписаного access-токена; зміна ролі набуває чинності не пізніше ніж через 15 хв, після завершення строку дії токена.
- **Контроль доступу до об’єктів (BOLA/IDOR).** Ідентифікатор власника не приймається з тіла, шляху чи параметрів запиту. Кожен метод репозиторію ресурсів користувача отримує `owner_id` з `CurrentUser` і додає до запиту умову `WHERE user_id = :owner_id`. Відсутність рядка повертає 404 Not Found без розрізнення «не існує» і «належить іншому» ([SRS-NFR-SEC-06](srs.md#srs-nfr-sec-06)). Сесія читання посилається на запис бібліотеки складеним зовнішнім ключем (`user_id`, `library_entry_id`), тому зв’язати сесію з чужим записом неможливо і на рівні СУБД.
- **Контроль доступу до властивостей об’єктів (BOPLA).** DTO запитів перелічують лише поля, які користувач має право змінювати; поля `role`, `xp`, `user_id`, `status` задачі розпізнавання в DTO відсутні, а невідомі поля відхиляються з кодом 422 (захист від Mass Assignment). Моделі відповідей перелічують поля явно.
- **Перевірка.** Для кожної кінцевої точки автоматизований тест перевіряє три випадки: запит без токена (401), запит до ресурсу іншого користувача (404), запит читача до `/admin` (403).

### 2.4.4 Валідація вхідних даних і захист від ін’єкцій

- **Схеми запитів.** Pydantic v2 у строгому режимі перевіряє типи, довжини і діапазони відповідно до контракту [openapi.yaml](api/openapi.yaml); параметри фільтрації (`status`, `kind`, `period`) приймаються лише зі значень перелічуваних типів.
- **SQL-ін’єкції.** Запити формуються засобами SQLAlchemy Core з прив’язаними параметрами; формування SQL конкатенацією рядків заборонено правилом статичного аналізу (Ruff, правило S608) у CI. Ролі СУБД модулів мають права лише на власну схему, тому навіть успішна ін’єкція не дає доступу до даних інших модулів.
- **Завантаження зображень.** `ImageIntake` перевіряє сигнатуру файлу (JPEG, PNG, WebP), а не розширення чи заголовок Content-Type. Зображення декодується Pillow з обмеженням `MAX_IMAGE_PIXELS` = 12 000 000, що блокує «бомби декомпресії». Далі зображення перекодовується в JPEG без метаданих EXIF ([SRS-NFR-SEC-08](srs.md#srs-nfr-sec-08)) і зберігається під ключем `scans/{job_id}.jpg`; ім’я файлу від клієнта не використовується, тому обхід шляхів (path traversal) неможливий.
- **Відображення даних.** Текст нотаток зберігається без змін і відображається клієнтом Vue через текстову інтерполяцію; директива `v-html` для даних користувача не використовується, що разом із політикою CSP (підрозділ 2.4.6) запобігає XSS.
- **SSRF.** Сервер не завантажує ресурси за URL, наданими клієнтом. `ResilientCatalogClient` звертається лише до `www.googleapis.com` і `openlibrary.org`; обкладинки видань завантажує браузер клієнта.

### 2.4.5 Обмеження ресурсів і захист від перебору

Таблиця 2.5 — Обмеження частоти і розміру запитів

| Об’єкт обмеження | Ліміт | Ключ лічильника | Відповідь |
| --- | --- | --- | --- |
| Запити до API | 60 за хвилину | `user_id` | 429 + Retry-After |
| Кінцеві точки `/auth/*` | 20 за хвилину | IP-адреса | 429 + Retry-After |
| Невдалі спроби входу | 5 за 15 хв, блокування на 15 хв | нормалізована адреса email | 429 + Retry-After |
| Завантаження зображень | 10 за годину | `user_id` | 429 + Retry-After |
| Тіло запиту `POST /scan-jobs` | 10 МБ | — | 413 |
| Тіло інших запитів | 256 КБ | — | 413 |
| Розмір сторінки списку | `limit` ≤ 100 | — | 422 |

Лічильники реалізовано алгоритмом Token Bucket у Redis одним скриптом Lua, тому списання токена атомарне для кількох екземплярів API ([SRS-NFR-SEC-05](srs.md#srs-nfr-sec-05)). Ліміт розміру тіла застосовує Caddy до читання тіла застосунком, а API повторно перевіряє розмір файлу.

### 2.4.6 Захист транспорту, заголовки безпеки та CORS

- **TLS.** Caddy приймає лише TLS 1.2 і 1.3, автоматично отримує сертифікати ACME і додає заголовок `Strict-Transport-Security: max-age=31536000; includeSubDomains` ([SRS-NFR-SEC-07](srs.md#srs-nfr-sec-07)). Порти PostgreSQL, Redis, Kafka і MinIO не публікуються за межі внутрішньої мережі Docker.
- **Заголовки безпеки.** Для SPA встановлюється політика `Content-Security-Policy: default-src 'self'; img-src 'self' https://books.google.com https://covers.openlibrary.org https://archive.org https://*.archive.org; connect-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'`, а також `X-Content-Type-Options: nosniff` і `Referrer-Policy: strict-origin-when-cross-origin`. Домен archive.org потрібен, оскільки Open Library переадресовує на нього частину обкладинок.
- **CORS.** Вебклієнт завантажується з того самого origin, що й API (`https://babelshelf.example`), і CORS не потребує. Android-клієнт працює у WebView Capacitor з налаштуванням `server.hostname = app.babelshelf.example`, тому його origin — `https://app.babelshelf.example`. Caddy дозволяє лише цей origin із `Access-Control-Allow-Credentials: true`, методами `GET`, `POST`, `PUT`, `PATCH`, `DELETE`, заголовками `Authorization`, `Content-Type`, `Idempotency-Key`, `If-Match` і відкритими заголовками `Location`, `Retry-After`, `ETag`. Origin `app.babelshelf.example` належить тому самому сайту, що й API, тому cookie з атрибутом SameSite=Strict надсилається і з Android-клієнта.

### 2.4.7 Секрети, залежності та середовище виконання

- **Секрети.** Ключ підпису JWT, паролі ролей СУБД, ключі MinIO і пароль Redis передаються контейнерам через Docker secrets і читаються з `/run/secrets` ([SRS-NFR-SEC-09](srs.md#srs-nfr-sec-09)). Файли `.env` внесено до `.gitignore`; Gitleaks перевіряє кожен коміт у pre-commit і CI.
- **Залежності.** Версії залежностей Python зафіксовано lock-файлом із хешами пакетів. У CI виконуються `pip-audit`, сканування образів Trivy (0 вразливостей рівнів Critical і High), SonarQube Quality Gate і OWASP ZAP Baseline ([SRS-NFR-SEC-11](srs.md#srs-nfr-sec-11)); Dependabot щотижня пропонує оновлення.
- **Контейнери.** Процеси запускаються від непривілейованого користувача з файловою системою лише для читання (крім каталогу тимчасових файлів); у продуктивному середовищі вимкнено режим налагодження FastAPI і документацію `/docs`. Redis вимагає автентифікації ACL; кожен процес отримує користувача Redis лише з необхідними командами.

### 2.4.8 Журналювання подій безпеки

`SecurityAuditLogger` записує в таблицю `identity.auth_events` події `login_succeeded`, `login_failed`, `logout`, `refresh_reuse_detected`, `account_deleted`, а також дії адміністратора `xp_rule_changed` і `projection_rebuild_started` ([SRS-NFR-SEC-10](srs.md#srs-nfr-sec-10)). Запис містить час, `user_id`, IP-адресу, Correlation ID і, для дій адміністратора, змінені значення в полі `details`; паролі, токени і значення cookie не записуються. Записи старші 30 днів видаляються щоденною задачею. Grafana надсилає сповіщення за понад 20 подій `login_failed` за хвилину і за кожну подію `refresh_reuse_detected`.

### 2.4.9 Відповідність OWASP API Security Top 10

Таблиця 2.6 — Покриття ризиків OWASP API Security Top 10 (2023)

| Ризик | Засіб захисту | Підрозділ |
| --- | --- | --- |
| API1 Broken Object Level Authorization | Фільтр `owner_id` у репозиторіях, 404 для чужих ресурсів, перевірка власника через фасади модулів | 2.4.3 |
| API2 Broken Authentication | Argon2id, ES256 зі списком дозволених алгоритмів, ротація refresh-токенів, блокування перебору | 2.4.2 |
| API3 Broken Object Property Level Authorization | DTO з `extra="forbid"`, явні моделі відповідей | 2.4.3 |
| API4 Unrestricted Resource Consumption | Token Bucket, ліміти тіла і пікселів, пагінація `limit` ≤ 100 | 2.4.5 |
| API5 Broken Function Level Authorization | `require_role("admin")` на рівні маршрутизатора | 2.4.3 |
| API6 Unrestricted Access to Sensitive Business Flows | Ліміт 10 зображень за годину; ідемпотентність створення ресурсів | 2.4.5 |
| API7 Server Side Request Forgery | Список дозволених хостів зовнішніх API; сервер не завантажує URL клієнта | 2.4.4 |
| API8 Security Misconfiguration | TLS, HSTS, CSP, CORS з одним origin, вимкнений режим налагодження | 2.4.6, 2.4.7 |
| API9 Improper Inventory Management | Єдиний контракт OpenAPI, версія в шляху `/api/v1`, перевірка відповідності в CI | [2.5](#api-contracts) |
| API10 Unsafe Consumption of APIs | Валідація і відображення відповідей зовнішніх API в доменну модель, таймаути, Circuit Breaker | [2.3.3](#algorithms) |

## 2.5 Специфікація міжсервісних контрактів та топологія API-маршрутів

<a id="api-contracts"></a>

### 2.5.1 Контракт OpenAPI

Інтерфейс між клієнтами (вебклієнт і Android-клієнт) і контейнером «API-застосунок» ([C4 Level 2](#diagram-level2)) описано за підходом API-First у форматі OpenAPI 3.1. Деталізовану специфікацію 29 кінцевих точок (endpoints) зафіксовано у файлі [openapi.yaml](api/openapi.yaml); файл проходить валідацію Redocly CLI без помилок і попереджень і придатний для генерації серверних заглушок FastAPI та клієнтського SDK TypeScript.

Ключові рішення контракту:

- **Автентифікація.** Схема `bearerAuth` (JWT ES256, 15 хв) застосовується до всіх операцій, крім реєстрації, входу і `/health`. Refresh-токен передається лише в cookie `refresh_token` з атрибутами HttpOnly, Secure, SameSite=Strict і Path=/api/v1/auth, тому недоступний JavaScript-коду клієнта ([SRS-NFR-SEC-03](srs.md#srs-nfr-sec-03)).
- **Формат помилок.** Усі помилки повертаються як `application/problem+json` (RFC 9457) з полем `errors` для помилок валідації окремих полів. Задокументовано коди 401, 403, 404, 409, 412, 413, 415, 422, 429 (із заголовком Retry-After) і 503.
- **Ідемпотентність.** Операції `POST`, що створюють ресурси, вимагають заголовка `Idempotency-Key` ([SRS-NFR-REL-03](srs.md#srs-nfr-rel-03)).
- **Оптимістичне блокування.** Операції `PATCH` над записами бібліотеки і нотатками вимагають заголовка `If-Match` з ETag версії; конфлікт версій повертає 412.
- **Асинхронне розпізнавання.** `POST /scan-jobs` повертає 202 Accepted і заголовок Location; клієнт опитує `GET /scan-jobs/{jobId}` з інтервалом із заголовка Retry-After.
- **Захист від IDOR.** Запит до ресурсу іншого користувача повертає 404 ([SRS-NFR-SEC-06](srs.md#srs-nfr-sec-06)).

Асинхронна взаємодія між контейнерами (Outbox Relay → Apache Kafka → Gamification Consumer) використовує конверт CloudEvents 1.0: атрибути `id` (= `outbox_events.id`), `type` (= `event_type`), `subject` (= `user_id`), `time`, `dataschema` (версія схеми). Поле `data` події `reading_session_logged` містить `session_id`, `library_entry_id`, `edition_id`, `local_date`, `timezone`, `duration_min`, `pages` (= `page_to` − `page_from` + 1) і `genre_ids`, що потрібні алгоритму 2 (підрозділ [2.3.3](#algorithms)) без додаткових запитів до інших модулів. Склад `data` кожного типу події та правила їх урахування визначає [специфікація доменних подій](events.md).

### 2.5.2 Топологія інтерфейсних маршрутів

<a id="api-topology"></a>

Карта маршрутів містить усі 29 операцій контракту [openapi.yaml](api/openapi.yaml); шляхи наведено відносно базового URL `https://babelshelf.example/api/v1`. Позначка «Bearer» означає обов’язковий access-токен у заголовку Authorization, «IK» — обов’язковий заголовок Idempotency-Key, «IM» — обов’язковий заголовок If-Match. Ідентифікатор користувача не передається в жодному маршруті: його визначає `AuthenticationDependency` з токена.

Таблиця 2.7 — Карта інтерфейсних маршрутів системи

| ID | Метод | Шлях (URI) | Вхідні параметри / Payload | Призначення | Контейнер-обробник |
| --- | --- | --- | --- | --- | --- |
| API-REQ-01 | POST | `/auth/register` | Body `RegisterRequest`: `email` (email, ≤ 254), `password` (string, 12–128), `timezone` (IANA, ≤ 64), `privacyNoticeAccepted` (const true) | Реєстрація, 201 `User` | API-застосунок, модуль identity |
| API-REQ-02 | POST | `/auth/login` | Body `LoginRequest`: `email`, `password` (≤ 128) | Вхід, 200 `AccessToken` + cookie `refresh_token` | API-застосунок, identity |
| API-REQ-03 | POST | `/auth/refresh` | Cookie `refresh_token`; тіло відсутнє | Ротація токенів, 200 `AccessToken` | API-застосунок, identity |
| API-REQ-04 | POST | `/auth/logout` | Cookie `refresh_token` | Завершення сесії, 204 | API-застосунок, identity |
| API-REQ-05 | GET | `/me` | Bearer | Профіль, 200 `User` | API-застосунок, identity |
| API-REQ-06 | PATCH | `/me` | Bearer; Body `UserPatch`: `tone` (enum), `timezone` (≤ 64), мінімум одне поле | Тон сповіщень і часовий пояс, 200 `User` | API-застосунок, identity |
| API-REQ-07 | DELETE | `/me` | Bearer | Видалення облікового запису, 202 | API-застосунок, identity |
| API-REQ-08 | GET | `/me/export` | Bearer | Архів даних, 200 `UserDataExport` | API-застосунок, identity (читає фасади інших модулів) |
| API-REQ-09 | GET | `/editions` | Bearer; Query: `q` (string, 2–200) або `isbn` (ISBN-13), `limit` (1–20) | Пошук видань, 200 `items[]` ≤ 20 | API-застосунок, catalog |
| API-REQ-10 | GET | `/editions/{editionId}` | Bearer; Path `editionId` (uuid) | Видання, 200 `Edition` | API-застосунок, catalog |
| API-REQ-11 | GET | `/library` | Bearer; Query: `status` (enum), `page` (≥ 1), `limit` (1–100) | Записи бібліотеки, 200 `LibraryEntryPage` | API-застосунок, library |
| API-REQ-12 | POST | `/library` | Bearer, IK; Body `LibraryEntryCreate`: `editionId` (uuid), `status` (enum) | Додавання видання, 201 `LibraryEntry` | API-застосунок, library |
| API-REQ-13 | PATCH | `/library/{entryId}` | Bearer, IM; Path `entryId` (uuid); Body `LibraryEntryPatch`: `status` (enum) | Зміна статусу, 200 `LibraryEntry` + ETag | API-застосунок, library |
| API-REQ-14 | POST | `/scan-jobs` | Bearer, IK; `multipart/form-data`: `image` (binary, JPEG/PNG/WebP, ≤ 10 МБ, ≤ 12 Мп) | Прийом зображення, 202 `ScanJob` + Location | API-застосунок, scanner (розпізнавання — Scanner Worker асинхронно) |
| API-REQ-15 | GET | `/scan-jobs/{jobId}` | Bearer; Path `jobId` (uuid) | Статус і кандидати, 200 `ScanJob` + Retry-After | API-застосунок, scanner (читання з PostgreSQL) |
| API-REQ-16 | POST | `/scan-jobs/{jobId}/confirmations` | Bearer, IK; Path `jobId`; Body `ScanConfirmation`: `candidateIds` (uuid[], 1–60, унікальні), `status` (enum) | Додавання підтверджених кандидатів, 201 `ScanConfirmationResult` | API-застосунок, scanner і library в одній транзакції |
| API-REQ-17 | POST | `/reading-sessions` | Bearer, IK; Body `ReadingSessionCreate`: `libraryEntryId` (uuid), `sessionDate` (date), `durationMin` (1–1440), `pageFrom`, `pageTo` (1–10000) | Сесія читання, 201 `ReadingSession` | API-застосунок, reading (гейміфікація — Gamification Consumer асинхронно) |
| API-REQ-18 | GET | `/stats` | Bearer; Query: `period` (day, week, month, year), `date` (date) | Статистика, 200 `ReadingStats` | API-застосунок, reading |
| API-REQ-19 | GET | `/notes` | Bearer; Query: `editionId` (uuid), `kind` (enum), `tag` (1–50), `page`, `limit` (1–100) | Нотатки, 200 `NotePage` | API-застосунок, notes |
| API-REQ-20 | POST | `/notes` | Bearer, IK; Body `NoteCreate`: `editionId`, `kind`, `body` (1–10000), `page`, `tags` (≤ 20), `severity`, `reproSteps` (≤ 5000) | Нотатка, цитата, баг-репорт сюжету, практична дія, 201 `Note` | API-застосунок, notes |
| API-REQ-21 | PATCH | `/notes/{noteId}` | Bearer, IM; Path `noteId`; Body `NotePatch`: `body`, `tags`, `actionStatus` | Зміна нотатки, 200 `Note` | API-застосунок, notes |
| API-REQ-22 | DELETE | `/notes/{noteId}` | Bearer; Path `noteId` (uuid) | Видалення нотатки, 204 | API-застосунок, notes |
| API-REQ-23 | GET | `/gamification/profile` | Bearer | Показники гейміфікації з проєкцій, 200 `GamificationProfile` | API-застосунок, gamification (читання) |
| API-REQ-24 | GET | `/notifications` | Bearer; Query: `unreadOnly` (boolean), `page`, `limit` (1–100) | Сповіщення, 200 `NotificationPage` | API-застосунок, gamification (читання) |
| API-REQ-25 | PATCH | `/notifications/{notificationId}` | Bearer; Path `notificationId` (uuid); Body `NotificationPatch`: `read` (const true) | Позначення сповіщення прочитаним, 200 `Notification` | API-застосунок, gamification |
| API-REQ-26 | GET | `/admin/xp-rules` | Bearer, роль admin | Правила нарахування, 200 `XpRule[]` | API-застосунок, gamification |
| API-REQ-27 | PUT | `/admin/xp-rules/{eventType}` | Bearer, роль admin; Path `eventType` (enum); Body `XpRuleWrite`: `xp` (0–1000), `xpPerPage` (0–100), `active` | Встановлення правила, 200 `XpRule` | API-застосунок, gamification |
| API-REQ-28 | POST | `/admin/projection-rebuilds` | Bearer, роль admin | Запуск перебудови проєкцій, 202 `ProjectionRebuild` | API-застосунок (команда), Gamification Consumer (виконання) |
| API-REQ-29 | GET | `/health` | Без автентифікації | Синтетична перевірка доступності, 200 / 503 | API-застосунок |

Усі маршрути, що змінюють стан, використовують методи POST, PUT, PATCH або DELETE і вимагають access-токена, крім реєстрації, входу та операцій з cookie `refresh_token`. Чутливі дані (паролі, токени, ідентифікатори користувачів) не передаються в рядку запиту URL, тому не потрапляють у журнали проксі та історію браузера.

### 2.5.3 Потоки даних

<a id="data-flows"></a>

**DF-1. Прийом зображення полиці та отримання кандидатів (API-REQ-14, 15, 16)**

1. Клієнт надсилає `POST /api/v1/scan-jobs` через HTTPS з тілом `multipart/form-data` (поле `image`) і заголовками `Authorization: Bearer`, `Idempotency-Key`. Android-клієнт перед відправленням зменшує зображення до 12 Мп.
2. Caddy завершує TLS, перевіряє розмір тіла (не більше 10 МБ, інакше 413 без передавання тіла в API) і проксіює запит на порт 8000 внутрішньої мережі Docker, додаючи `X-Forwarded-For`.
3. API-застосунок: `RateLimiter` списує токен ліміту 10 зображень за годину; `AuthenticationDependency` перевіряє JWT; `IdempotencyGuard` виконує `SET NX` ключа `idem:{user_id}:{key}` з TTL 24 год. FastAPI записує файл у тимчасовий файл на диску потоково, не завантажуючи його в пам’ять повністю.
4. `ImageIntake` перевіряє сигнатуру файлу, декодує зображення з обмеженням 12 Мп, перекодовує його в JPEG без EXIF і виконує `PutObject` у MinIO під ключем `scans/{job_id}.jpg`.
5. Unit of Work виконує `INSERT INTO scanner.scan_jobs (id, user_id, image_key, status) VALUES (…, 'queued')` і фіксує транзакцію; `TaskPublisher` публікує в Redis задачу з полями `job_id` і `schema_version`. Клієнт отримує 202 Accepted, заголовки `Location: /api/v1/scan-jobs/{jobId}` і `Retry-After: 3`.
6. Scanner Worker забирає задачу з Redis, читає задачу і ключ зображення з PostgreSQL, отримує зображення з MinIO і виконує [алгоритм 1](#algorithms). Обробник не має вхідних HTTP-з’єднань і не надсилає даних клієнту.
7. Клієнт опитує `GET /api/v1/scan-jobs/{jobId}` з інтервалом із заголовка Retry-After; API виконує `SELECT … FROM scanner.scan_jobs WHERE id = :job_id AND user_id = :owner_id` і для статусу `completed` повертає до 60 кандидатів.
8. Клієнт надсилає `POST /api/v1/scan-jobs/{jobId}/confirmations` з ідентифікаторами обраних кандидатів; API в одній транзакції створює записи бібліотеки й рядки outbox (специфікація UC-01, підрозділ [2.6](#use-cases)).

**DF-2. Сесія читання та оновлення показників гейміфікації (API-REQ-17, 23)**

1. Клієнт надсилає `POST /api/v1/reading-sessions` з JSON-тілом до 256 КБ і заголовком `Idempotency-Key`.
2. Модуль reading перевіряє належність запису бібліотеки користувачу, отримує жанри видання через фасад модуля catalog і в одній транзакції виконує `INSERT INTO reading.reading_sessions` та `INSERT INTO messaging.outbox_events` з подією `reading_session_logged`. Клієнт отримує 201 Created.
3. Outbox Relay кожні 500 мс вибирає до 100 неопублікованих подій (`SELECT … WHERE published_at IS NULL ORDER BY occurred_at LIMIT 100 FOR UPDATE SKIP LOCKED`), публікує їх у Kafka з ключем партиції `user_id` і підтвердженням `acks=all`, після чого встановлює `published_at`.
4. Gamification Consumer отримує подію, виконує [алгоритм 2](#algorithms) і фіксує офсет після фіксації транзакції PostgreSQL.
5. Клієнт запитує `GET /api/v1/gamification/profile`; API читає проєкцію `gamification.player_profiles` за первинним ключем `user_id`.

**DF-3. Оновлення токенів (API-REQ-03)**

1. Після відповіді 401 на будь-який запит клієнт надсилає `POST /api/v1/auth/refresh` з параметром `credentials: "include"`; браузер або WebView додає cookie `refresh_token`. Тіло запиту відсутнє.
2. API обчислює SHA-256 від значення cookie і в одній транзакції виконує `SELECT … FROM identity.refresh_tokens WHERE token_hash = :hash FOR UPDATE`. Якщо токен уже використано, усі токени ланцюга `family_id` анулюються, записується подія `refresh_reuse_detected`, клієнт отримує 401.
3. Для чинного токена встановлюється `used_at`, створюється новий токен того самого ланцюга; клієнт отримує новий access-токен у тілі і новий refresh-токен у заголовку Set-Cookie. Клієнт повторює вихідний запит один раз.

### 2.5.4 Мережеві обмеження

Таблиця 2.8 — Мережеві обмеження інтерфейсу

| Обмеження | Значення | Місце застосування |
| --- | --- | --- |
| Максимальний розмір тіла | 10 МБ для `POST /scan-jobs`; 256 КБ для інших маршрутів | Caddy (`request_body max_size`), повторна перевірка в API |
| Пагінація | `page` ≥ 1 (за замовчуванням 1), `limit` 1–100 (за замовчуванням 20); відповідь містить `total` | API-REQ-11, 19, 24 |
| Розмір результатів пошуку | `limit` 1–20 | API-REQ-09 |
| Кількість кандидатів | ≤ 60 на задачу | API-REQ-15, 16 |
| CORS | Дозволено лише origin `https://app.babelshelf.example` з credentials; вебклієнт працює на тому самому origin, що й API | Caddy |
| Обмеження частоти | 60 запитів за хвилину на користувача; 20 за хвилину з IP для `/auth/*`; 10 зображень за годину | `RateLimiter` |
| Таймаути | Caddy → API: 75 с для `GET /me/export` (формування архіву до 60 с, [SRS-NFR-COMP-01](srs.md#srs-nfr-comp-01)), 30 с для інших маршрутів; API → Google Books, Open Library: 3 с на виклик | Caddy, `ResilientCatalogClient` |
| Стиснення | gzip і zstd для відповідей `application/json` | Caddy |
| Протокол | HTTPS (TLS 1.2/1.3), HTTP/2 | Caddy |

## 2.6 Моделювання користувацького досвіду та транзакційних сценаріїв (Use Cases)

<a id="use-cases"></a>

### 2.6.1 Діаграма прецедентів

Діаграму прецедентів побудовано в CASE-засобі StarUML за нотацією UML 2.5; модель зберігається у файлі [babelshelf-use-cases.mdj](uml/babelshelf-use-cases.mdj).

![Рисунок 2.9 — Діаграма прецедентів системи Babelshelf](images/use-case-diagram.png)

Рисунок 2.9 — Діаграма прецедентів системи Babelshelf

Межа системи (Subject) «Babelshelf» містить прецеденти; первинні актори розташовані ліворуч, вторинні — праворуч.

Таблиця 2.9 — Актори діаграми прецедентів

| Актор | Тип | Опис |
| --- | --- | --- |
| Читач | Первинний | Користувач з роллю reader: бібліотека, сканер, сесії читання, нотатки, показники гейміфікації |
| Адміністратор | Первинний | Користувач з роллю admin; успадковує всі прецеденти Читача (узагальнення) і має прецеденти адміністрування |
| Google Books API | Вторинний | Основне джерело бібліографічних метаданих |
| Open Library API | Вторинний | Резервне джерело бібліографічних метаданих |

Таблиця 2.10 — Прецеденти та зв’язки між ними

| Прецедент | Актори | Зв’язки |
| --- | --- | --- |
| Зареєструватися | Читач | — |
| Увійти в систему | Читач | — |
| Знайти видання в каталозі | Читач | «include» Отримати метадані видання |
| Додати видання до бібліотеки | Читач | — |
| Відсканувати книжкову полицю (UC-01) | Читач | «include» Отримати метадані видання; розширюється прецедентом «Додати видання за штрихкодом ISBN» |
| Додати видання за штрихкодом ISBN | Читач | «extend» Відсканувати книжкову полицю (умова: серед кандидатів немає потрібного видання); «include» Отримати метадані видання |
| Отримати метадані видання | Google Books API | Розширюється прецедентом «Скористатися резервним джерелом метаданих» |
| Скористатися резервним джерелом метаданих | Open Library API | «extend» Отримати метадані видання (умова: Circuit Breaker розімкнено або Google Books повернув помилку) |
| Зафіксувати сесію читання (UC-02) | Читач | «include» Оновити показники гейміфікації |
| Оновити показники гейміфікації | — | Розширюється прецедентом «Отримати сповіщення про досягнення» |
| Отримати сповіщення про досягнення | Читач | «extend» Оновити показники гейміфікації (умова: виконано умову досягнення) |
| Переглянути статистику читання | Читач | — |
| Переглянути показники гейміфікації | Читач | — |
| Створити нотатку | Читач | Узагальнення для «Створити баг-репорт сюжету» і «Додати практичну дію» |
| Експортувати особисті дані | Читач | — |
| Видалити обліковий запис | Читач | — |
| Налаштувати правила нарахування досвіду | Адміністратор | — |
| Перебудувати проєкції гейміфікації | Адміністратор | — |

Для специфікації обрано два прецеденти, що проходять через усі контейнери системи: UC-01 охоплює асинхронну обробку зображення і зовнішні API, UC-02 — транзакцію запису з подією і подієвий конвеєр гейміфікації.

### 2.6.2 UC-01. Відсканувати книжкову полицю

| Атрибут | Значення |
| --- | --- |
| ID та назва | UC-01: Відсканувати книжкову полицю та додати розпізнані видання до бібліотеки |
| Первинний актор | Читач |
| Вторинні актори | Google Books API, Open Library API |
| Короткий опис | Читач фотографує полицю; система розпізнає корінці, знаходить відповідні видання і після підтвердження додає їх до особистої бібліотеки однією транзакцією. Сценарій замінює ручне введення 20–30 видань одним фото |
| Вимоги | [SRS-FUN-10](srs.md#srs-fun-10)…[SRS-FUN-13](srs.md#srs-fun-13), [SRS-NFR-PERF-03](srs.md#srs-nfr-perf-03), [SRS-NFR-PERF-04](srs.md#srs-nfr-perf-04), [SRS-NFR-SEC-08](srs.md#srs-nfr-sec-08) |

**Передумови (Preconditions)**

Продуктові:

1. Користувач автентифікований: access-токен чинний (строк дії не вичерпано), роль reader або admin, обліковий запис не має позначки `deleted_at`.
2. Ліміт сканера не вичерпано: протягом останньої години користувач завантажив менше 10 зображень.
3. Відкрито екран «Сканер»; у Android-клієнті надано дозвіл на камеру, у вебклієнті обрано файл JPEG, PNG або WebP.

Інфраструктурні:

1. Перевірка стану API-застосунку (`GET /health`) повертає 200; Redis і PostgreSQL доступні.
2. У MinIO існує бакет `scans` з правилом автоматичного видалення об’єктів через 24 год.
3. Щонайменше один Scanner Worker підписаний на чергу `scan`, моделі PaddleOCR завантажено.
4. Таблиці `scanner.scan_jobs`, `scanner.scan_candidates`, `library.library_entries` і `messaging.outbox_events` існують у поточній версії міграцій.

**Основний успішний сценарій (Happy Path)**

| Крок | Дія актора | Реакція та відповідь системи |
| --- | --- | --- |
| 1 | Читач фотографує полицю та ініціює розпізнавання | Клієнт надсилає `POST /api/v1/scan-jobs` (`multipart/form-data`, поле `image`, заголовки `Authorization: Bearer`, `Idempotency-Key`). Caddy перевіряє, що тіло не перевищує 10 МБ |
| 2 | — | API перевіряє підпис ES256 і строк дії JWT, списує токен ліміту `rl:scan:{user_id}` скриптом Lua в Redis, реєструє ключ ідемпотентності командою `SET idem:{user_id}:{key} NX EX 86400` |
| 3 | — | `ImageIntake` перевіряє сигнатуру файлу, декодує зображення з обмеженням 12 Мп, перекодовує в JPEG без EXIF і виконує `PutObject` у MinIO під ключем `scans/{job_id}.jpg` |
| 4 | — | Транзакція: `INSERT INTO scanner.scan_jobs (id, user_id, image_key, status, attempts) VALUES (…, 'queued', 0)`; після `COMMIT` задача `{job_id, schema_version}` публікується в чергу Redis. Відповідь 202 Accepted, `Location: /api/v1/scan-jobs/{jobId}`, `Retry-After: 3` |
| 5 | Читач очікує результат на екрані з індикатором обробки | Клієнт опитує `GET /api/v1/scan-jobs/{jobId}` з інтервалом Retry-After; API виконує `SELECT … WHERE id = :job_id AND user_id = :owner_id` і повертає статус `queued` або `processing` |
| 6 | — | Scanner Worker виконує алгоритм 1: `UPDATE scan_jobs SET status = 'processing', started_at = now()`, OCR, групування корінців, пошук кандидатів через `ResilientCatalogClient` (алгоритм 3); у транзакції `INSERT INTO scanner.scan_candidates`, `UPDATE scan_jobs SET status = 'completed'`, `INSERT INTO messaging.outbox_events` (`scan_completed`) |
| 7 | Читач переглядає список кандидатів і відмічає правильні видання | Наступне опитування повертає `status = completed` і до 60 кандидатів з оцінкою ≥ 85 та ознакою `alreadyInLibrary` |
| 8 | Читач обирає статус «заплановано» і підтверджує вибір | Клієнт надсилає `POST /api/v1/scan-jobs/{jobId}/confirmations` (`candidateIds`, `status`, `Idempotency-Key`). API в одній транзакції: `SELECT … FROM scanner.scan_candidates c JOIN scanner.scan_jobs j ON j.id = c.job_id WHERE j.id = :job_id AND j.user_id = :owner_id AND c.id = ANY(:ids)`; `INSERT INTO library.library_entries … ON CONFLICT (user_id, edition_id) DO NOTHING RETURNING id`; `INSERT INTO messaging.outbox_events` (`library_entry_added`) для кожного створеного запису; `COMMIT`. Відповідь 201 `ScanConfirmationResult` |
| 9 | Читач бачить нові записи у бібліотеці | Клієнт оновлює список `GET /api/v1/library`; Outbox Relay публікує події, Gamification Consumer нараховує досвід (p95 ≤ 5 с) |

**Постумови (Postconditions)**

1. `scanner.scan_jobs.status = 'completed'`, заповнено `started_at` і `finished_at`; у `scanner.scan_candidates` збережено кандидатів задачі.
2. У `library.library_entries` створено по одному запису для кожного підтвердженого видання, якого не було в бібліотеці.
3. У `messaging.outbox_events` записано подію `scan_completed` і по одній події `library_entry_added` на кожен створений запис; після публікації ретранслятором заповнено `published_at`.
4. Ключі ідемпотентності кроків 1 і 8 зберігаються в Redis 24 год разом із первинними відповідями; лічильник ліміту сканера зменшено на 1.
5. Зображення видаляється з MinIO правилом життєвого циклу не пізніше ніж через 24 год.
6. Трасу запитів і обробки збережено в OpenTelemetry; гістограма тривалості задачі оновлена.

**Альтернативні потоки (Alternative Flows)**

AF-01A. Частину видань уже додано до бібліотеки

| Атрибут | Значення |
| --- | --- |
| Старт із кроку | 8 |
| Умова-тригер | Серед підтверджених кандидатів є видання, для яких існує запис `library_entries` цього користувача (тип 2: помилка бізнес-валідації) |
| Повернення на крок | 9 |

| Крок | Дія актора | Реакція та відповідь системи |
| --- | --- | --- |
| 1 | — | `INSERT … ON CONFLICT (user_id, edition_id) DO NOTHING` пропускає наявні видання; події для них не створюються |
| 2 | Читач бачить повідомлення «N видань уже є у бібліотеці» | Відповідь 201 містить створені записи і масив `skippedEditionIds` |

AF-01B. Потрібного видання немає серед кандидатів

| Атрибут | Значення |
| --- | --- |
| Старт із кроку | 7 |
| Умова-тригер | Читач не знайшов видання серед кандидатів або задача завершилася без кандидатів (тип 1: зміна способу досягнення мети, «extend» «Додати видання за штрихкодом ISBN») |
| Повернення на крок | 9 |

| Крок | Дія актора | Реакція та відповідь системи |
| --- | --- | --- |
| 1 | Читач обирає «Сканувати штрихкод» і наводить камеру на штрихкод EAN-13 | Android-клієнт декодує ISBN-13 на пристрої |
| 2 | — | `GET /api/v1/editions?isbn={isbn}`: перевірка формату `^97[89][0-9]{10}$`, пошук у кеші Redis, за промаху — алгоритм 3; відповідь 200 з виданням |
| 3 | Читач підтверджує видання | `POST /api/v1/library` з `editionId` і `Idempotency-Key`: `INSERT INTO library.library_entries`, подія `library_entry_added` в outbox; відповідь 201 |

AF-01C. Перевищено ліміт сканера

| Атрибут | Значення |
| --- | --- |
| Старт із кроку | 2 |
| Умова-тригер | Відро `rl:scan:{user_id}` порожнє: за останню годину завантажено 10 зображень (тип 2) |
| Повернення на крок | 1 |

| Крок | Дія актора | Реакція та відповідь системи |
| --- | --- | --- |
| 1 | — | API повертає 429 `application/problem+json` із заголовком `Retry-After`; зображення не зберігається, ключ ідемпотентності не реєструється |
| 2 | Читач бачить час, через який можна повторити сканування, або обирає AF-01B | Клієнт блокує кнопку розпізнавання до завершення інтервалу Retry-After |

AF-01D. Файл не є зображенням допустимого формату

| Атрибут | Значення |
| --- | --- |
| Старт із кроку | 3 |
| Умова-тригер | Сигнатура файлу не відповідає JPEG, PNG або WebP, або зображення перевищує 12 Мп (тип 2) |
| Повернення на крок | 1 |

| Крок | Дія актора | Реакція та відповідь системи |
| --- | --- | --- |
| 1 | — | API повертає 415 (сигнатура) або 422 (кількість пікселів); запис `scan_jobs` не створюється, ключ ідемпотентності видаляється командою `DEL` |
| 2 | Читач обирає інший файл | Клієнт показує допустимі формати і максимальну роздільну здатність |

**Виключні потоки (Exception Flows)**

EF-01A. Аварійне завершення обробника під час розпізнавання

| Атрибут | Значення |
| --- | --- |
| Назва збою | Процес Scanner Worker завершився під час обробки задачі |
| Умова тригеру | Обробник перевищив ліміт пам’яті 2 ГБ або контейнер перезапущено, коли задача мала статус `processing` |

| Крок | Дії для UI / користувача | Технічні дії сервера та БД |
| --- | --- | --- |
| 1 | Клієнт продовжує показувати індикатор обробки | Celery працює з `acks_late=True`, тому непідтверджена задача повертається в чергу. `ScanJobGuard` бачить статус `processing` і повторно задачу не виконує |
| 2 | — | Періодична задача `ScanJobReaper` (кожні 60 с) виконує `UPDATE scanner.scan_jobs SET status = 'queued', attempts = attempts + 1 WHERE status = 'processing' AND started_at < now() - interval '120 seconds' AND attempts < 2` і повторно публікує задачу; задачі з `attempts = 2` переводить у `failed` з кодом `processing_timeout` |
| 3 | Якщо повтор успішний, читач отримує кандидатів (повернення на крок 7 Happy Path); інакше бачить «Не вдалося розпізнати фото. Спробуйте інше фото або штрихкод» | Подія фіксується в метриці `scan_jobs_failed_total`; Grafana надсилає сповіщення, якщо частка невдалих задач за годину перевищує 10 % |

EF-01B. Недоступні обидва бібліографічні джерела

| Атрибут | Значення |
| --- | --- |
| Назва збою | Пошук кандидатів неможливий |
| Умова тригеру | Circuit Breaker розімкнено, і Open Library повертає помилку або таймаут для всіх корінців задачі |

| Крок | Дії для UI / користувача | Технічні дії сервера та БД |
| --- | --- | --- |
| 1 | Клієнт продовжує показувати індикатор обробки | Алгоритм 1 отримує `ERROR` для всіх корінців і встановлює код `catalog_unavailable`; кандидати не записуються; задача повертається в чергу з затримкою `30 × attempts` с (не більше 2 повторів) |
| 2 | Після вичерпання повторів читач бачить «Каталог тимчасово недоступний. Фото зберігається 24 год — повторіть пізніше» | `UPDATE scan_jobs SET status = 'failed', error_code = 'catalog_unavailable', finished_at = now()`; зображення залишається в MinIO до спливання 24 год; стан Circuit Breaker видно на панелі Grafana |

EF-01C. Відмова PostgreSQL під час підтвердження кандидатів

| Атрибут | Значення |
| --- | --- |
| Назва збою | Транзакція кроку 8 не зафіксована |
| Умова тригеру | Розрив з’єднання з PostgreSQL або перевищення `statement_timeout` під час виконання транзакції |

| Крок | Дії для UI / користувача | Технічні дії сервера та БД |
| --- | --- | --- |
| 1 | Клієнт показує «Збереження не вдалося, повторюємо…» | Транзакція відкочується повністю (`ROLLBACK`): жодного запису бібліотеки і жодної події не створено. `IdempotencyGuard` видаляє ключ, оскільки первинна відповідь не сформована. API повертає 503 з `Retry-After: 2` |
| 2 | — | Клієнт автоматично повторює запит до 3 разів із затримками 2, 4 і 8 с з тим самим `Idempotency-Key`; повторні запити не створюють дублікатів завдяки `ON CONFLICT` і ключу ідемпотентності |
| 3 | Якщо повтори невдалі, читач бачить «Сервіс тимчасово недоступний. Обрані видання збережено на пристрої — підтвердіть пізніше» | Вибір кандидатів зберігається в пам’яті клієнта; кандидати залишаються в `scan_candidates`, тому підтвердження можна повторити без нового сканування |

### 2.6.3 UC-02. Зафіксувати сесію читання

| Атрибут | Значення |
| --- | --- |
| ID та назва | UC-02: Зафіксувати сесію читання та оновити показники гейміфікації |
| Первинний актор | Читач |
| Вторинні актори | — |
| Короткий опис | Читач вносить сесію читання; система зберігає її і асинхронно нараховує досвід, оновлює серію, рівні навичок і досягнення. Сценарій формує щоденну мотивацію користувача |
| Вимоги | [SRS-FUN-15](srs.md#srs-fun-15), [SRS-FUN-20](srs.md#srs-fun-20)…[SRS-FUN-23](srs.md#srs-fun-23), [SRS-NFR-PERF-02](srs.md#srs-nfr-perf-02), [SRS-NFR-PERF-05](srs.md#srs-nfr-perf-05), [SRS-NFR-REL-02](srs.md#srs-nfr-rel-02) |

**Передумови (Preconditions)**

Продуктові:

1. Користувач автентифікований, роль reader або admin.
2. У бібліотеці користувача існує запис зі статусом «читаю» або «заплановано».
3. Відкрито картку запису бібліотеки з формою сесії читання.

Інфраструктурні:

1. PostgreSQL доступний; ролі модулів reading і messaging мають права на запис у свої схеми.
2. Outbox Relay запущено; Apache Kafka приймає записи в топік доменних подій.
3. Gamification Consumer входить до групи споживачів `gamification` і має призначені партиції.
4. У таблиці `gamification.xp_rules` є активне правило для типу події `reading_session_logged`.

**Основний успішний сценарій (Happy Path)**

| Крок | Дія актора | Реакція та відповідь системи |
| --- | --- | --- |
| 1 | Читач вводить дату, тривалість і діапазон сторінок та зберігає сесію | Клієнт надсилає `POST /api/v1/reading-sessions` (`libraryEntryId`, `sessionDate`, `durationMin`, `pageFrom`, `pageTo`) із заголовками `Authorization: Bearer` і `Idempotency-Key` |
| 2 | — | API перевіряє JWT і ліміт 60 запитів за хвилину, реєструє ключ ідемпотентності; DTO Pydantic перевіряє типи і діапазони, доменна модель — інваріант `pageTo ≥ pageFrom` |
| 3 | — | Модуль reading: `SELECT … FROM library.library_entries WHERE id = :entry_id AND user_id = :owner_id` через фасад модуля library; отримання `page_count` і `genre_ids` видання через фасад модуля catalog; перевірка `pageTo ≤ 1,5 × page_count` і `sessionDate` від 7 днів тому до поточної дати в часовому поясі користувача ([специфікація подій](events.md)) |
| 4 | — | Транзакція: `INSERT INTO reading.reading_sessions`; `INSERT INTO messaging.outbox_events` (`reading_session_logged`, `payload`: `session_id`, `library_entry_id`, `edition_id`, `local_date`, `timezone`, `duration_min`, `pages`, `genre_ids`; `schema_version = 1`); `COMMIT`. Відповідь 201 `ReadingSession`; первинна відповідь зберігається з ключем ідемпотентності |
| 5 | Читач бачить збережену сесію і оновлену статистику | Клієнт запитує `GET /api/v1/stats?period=week`; API агрегує `reading_sessions` за тиждень у часовому поясі користувача |
| 6 | — | Outbox Relay публікує подію в Kafka з ключем `user_id` і `acks=all`, встановлює `published_at` |
| 7 | — | Gamification Consumer виконує алгоритм 2: `INSERT INTO gamification.processed_events … ON CONFLICT DO NOTHING`, нарахування досвіду за правилом, `INSERT INTO reading_days`, оновлення `genre_skills`, обчислення серії, перевірка досягнень, `UPDATE player_profiles`, `COMMIT`, фіксація офсету Kafka |
| 8 | Читач відкриває екран гейміфікації | `GET /api/v1/gamification/profile` читає `player_profiles` за первинним ключем; `updatedAt` пізніший за час збереження сесії |

**Постумови (Postconditions)**

1. У `reading.reading_sessions` створено один рядок сесії.
2. У `messaging.outbox_events` записано подію `reading_session_logged` із заповненим `published_at`.
3. У `gamification.processed_events` записано пару (`consumer_group`, `event_id`); повторна доставка події не змінить показників.
4. У `gamification.player_profiles` збільшено `xp` і `version`; у `reading_days` є рядок дати сесії; `genre_skills` оновлено для жанрів видання; за виконання умов створено записи `user_achievements` і `notifications`.
5. Офсет групи `gamification` у Kafka зафіксовано після фіксації транзакції PostgreSQL.
6. Ключ ідемпотентності з первинною відповіддю зберігається в Redis 24 год.

**Альтернативні потоки (Alternative Flows)**

AF-02A. Сторінка поза межами видання

| Атрибут | Значення |
| --- | --- |
| Старт із кроку | 3 |
| Умова-тригер | `pageTo` більша за `page_count` видання у понад 1,5 раза (тип 2); обсяг у каталозі може належати іншому виданню твору |
| Повернення на крок | 1 |

| Крок | Дія актора | Реакція та відповідь системи |
| --- | --- | --- |
| 1 | — | API повертає 422 `application/problem+json` з `errors: [{field: "pageTo", message: "…"}]`; транзакція не відкривається; ключ ідемпотентності видаляється |
| 2 | Читач виправляє діапазон сторінок | Клієнт підсвічує поле `pageTo` і показує кількість сторінок видання |

AF-02B. Недопустима дата сесії

| Атрибут | Значення |
| --- | --- |
| Старт із кроку | 3 |
| Умова-тригер | `sessionDate` пізніша за поточну дату в часовому поясі користувача або раніша за неї більше ніж на 7 днів (тип 2) |
| Повернення на крок | 1 |

| Крок | Дія актора | Реакція та відповідь системи |
| --- | --- | --- |
| 1 | — | API повертає 422 з помилкою поля `sessionDate`; дата порівнюється в часовому поясі `users.timezone`, а не сервера |
| 2 | Читач обирає іншу дату | Клієнт обмежує вибір дати останніми 7 днями |

AF-02C. Сесія для запису зі статусом «заплановано»

| Атрибут | Значення |
| --- | --- |
| Старт із кроку | 4 |
| Умова-тригер | Запис бібліотеки має статус `planned` (тип 1: доменне правило переходу статусу) |
| Повернення на крок | 5 |

| Крок | Дія актора | Реакція та відповідь системи |
| --- | --- | --- |
| 1 | — | У тій самій транзакції виконується `UPDATE library.library_entries SET status = 'reading', version = version + 1` і записується подія `library_entry_status_changed` |
| 2 | Читач бачить, що видання перемістилося до розділу «Читаю» | Відповідь 201; клієнт оновлює запис бібліотеки |

AF-02D. Запис бібліотеки не належить користувачу або видалений

| Атрибут | Значення |
| --- | --- |
| Старт із кроку | 3 |
| Умова-тригер | `SELECT` з умовою `user_id = :owner_id` не повертає рядка (тип 2) |
| Повернення на крок | 1 |

| Крок | Дія актора | Реакція та відповідь системи |
| --- | --- | --- |
| 1 | — | API повертає 404 без розрізнення «не існує» і «належить іншому»; спроба записується в журнал застосунку з Correlation ID |
| 2 | Читач повертається до бібліотеки | Клієнт оновлює список `GET /api/v1/library` |

AF-02E. Сесія для завершеної або покинутої книги

| Атрибут | Значення |
| --- | --- |
| Старт із кроку | 4 |
| Умова-тригер | Запис бібліотеки має статус `finished` або `abandoned` (тип 1: доменне правило) |
| Повернення на крок | 1 |

| Крок | Дія актора | Реакція та відповідь системи |
| --- | --- | --- |
| 1 | — | API повертає 409; сесія і подія не записуються |
| 2 | Читач повертає книзі статус «читаю» і повторює запис сесії | Клієнт не пропонує форму сесії для таких книг |

**Виключні потоки (Exception Flows)**

EF-02A. Брокер Kafka недоступний

| Атрибут | Значення |
| --- | --- |
| Назва збою | Подію не можна опублікувати |
| Умова тригеру | Outbox Relay отримує помилку з’єднання або таймаут від Kafka на кроці 6 |

| Крок | Дії для UI / користувача | Технічні дії сервера та БД |
| --- | --- | --- |
| 1 | Читач отримує підтвердження збереження сесії (крок 4 не залежить від Kafka) | Подія залишається в outbox з `published_at IS NULL`; Outbox Relay повторює публікацію з експоненційною затримкою від 1 до 30 с |
| 2 | Екран гейміфікації показує «Показники оновлюються» | Клієнт порівнює `updatedAt` профілю з часом збереження сесії; Grafana надсилає сповіщення, якщо найстаріша неопублікована подія старша за 60 с |
| 3 | Після відновлення брокера показники оновлюються без дій користувача | Relay публікує накопичені події в порядку `occurred_at`; споживач обробляє їх за алгоритмом 2 |

EF-02B. Споживач не може обробити подію

| Атрибут | Значення |
| --- | --- |
| Назва збою | Помилка транзакції Gamification Consumer |
| Умова тригеру | Взаємне блокування, розрив з’єднання з PostgreSQL або помилка правила досягнення на кроці 7 |

| Крок | Дії для UI / користувача | Технічні дії сервера та БД |
| --- | --- | --- |
| 1 | Сесія збережена; показники тимчасово не оновлюються | Транзакція відкочується, разом з нею відкочується і рядок `processed_events`; виконується до 3 спроб із затримками 1 і 2 с |
| 2 | — | Після 3 невдалих спроб подія публікується в DLQ-топік з причиною `processing_failed`; офсет фіксується, щоб не блокувати партицію; Grafana надсилає сповіщення |
| 3 | Після виправлення причини показники оновлюються | Адміністратор запускає перебудову проєкцій (`POST /api/v1/admin/projection-rebuilds`), яка повторно відтворює події користувача |

EF-02C. Втрата відповіді після фіксації транзакції

| Атрибут | Значення |
| --- | --- |
| Назва збою | Клієнт не отримав відповідь 201 |
| Умова тригеру | Розрив мобільного з’єднання після `COMMIT` на кроці 4 |

| Крок | Дії для UI / користувача | Технічні дії сервера та БД |
| --- | --- | --- |
| 1 | Клієнт показує «Немає з’єднання, повторюємо…» | Клієнт повторює запит з тим самим `Idempotency-Key` |
| 2 | Читач бачить одну збережену сесію | `IdempotencyGuard` знаходить ключ із збереженою відповіддю і повертає первинну відповідь 201 без повторного `INSERT`; досвід нараховується один раз |

## 2.7 Проєктування та документування моделей даних

<a id="data-model"></a>

Шар збереження даних реалізовано в PostgreSQL 16. Кожен модуль модульного моноліту володіє окремою схемою: `identity`, `catalog`, `library`, `reading`, `notes`, `scanner`, `messaging`, `gamification`. Зовнішні ключі всередині схеми модуля є фізичними обмеженнями `FOREIGN KEY`; посилання між схемами різних модулів є логічними: стовпець зберігає ідентифікатор, а цілісність забезпечує код модуля-власника, що зберігає незалежність модулів (bounded contexts) і дає змогу в майбутньому винести модуль в окремий сервіс. Первинні ключі — UUIDv7, що генеруються застосунком: на відміну від UUIDv4 вони монотонно зростають у часі й не фрагментують B-Tree-індекси.

### 2.7.1 Схема доменних даних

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
    uuid correlation_id
    jsonb details "NULL, дії адміністратора"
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
    varchar code UK
    varchar name UK
    varchar branch "гілка дерева навичок"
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
    timestamptz finished_at "NULL, перше завершення"
    timestamptz added_at
    timestamptz updated_at
  }
  reading_sessions {
    uuid id PK
    uuid library_entry_id FK "логічний, модуль library"
    uuid user_id FK "логічний, модуль identity"
    uuid idempotency_key "UK разом з user_id"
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

Рисунок 2.10 — ER-діаграма схеми доменних даних

### 2.7.2 Схема подій і проєкцій гейміфікації

Сутності `users` і `genres` на цій діаграмі показано як довідкові: їхні атрибути наведено в підрозділі 2.7.1.

```mermaid
erDiagram
  outbox_events ||--o{ processed_events : "обробляється"
  users ||--|| player_profiles : "має"
  users ||--o{ reading_days : "читав"
  users ||--o{ xp_daily : "накопичує"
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
    int daily_xp_limit "NULL, 1..10000"
    boolean active
    int version
    uuid updated_by FK
    timestamptz updated_at
  }
  xp_daily {
    uuid user_id PK, FK
    event_type event_type PK
    date day PK
    int xp "CHECK >= 0"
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

Рисунок 2.11 — ER-діаграма схеми подій і проєкцій гейміфікації

### 2.7.3 Перелічувані типи

| Тип | Значення | Використання |
| --- | --- | --- |
| `user_role` | `reader`, `admin` | `users.role` |
| `message_tone` | `classic`, `ironic` | `users.tone`, `notifications.tone` |
| `auth_event_type` | `login_succeeded`, `login_failed`, `logout`, `refresh_reuse_detected`, `account_deleted`, `xp_rule_changed`, `projection_rebuild_started` | `auth_events.event_type` |
| `edition_source` | `google_books`, `open_library` | `editions.source` |
| `entry_status` | `planned`, `reading`, `finished`, `abandoned` | `library_entries.status` |
| `note_kind` | `note`, `quote`, `plot_bug`, `practical_action` | `notes.kind` |
| `severity` | `critical`, `major`, `minor`, `trivial` | `plot_bug_details.severity` |
| `action_status` | `todo`, `in_progress`, `done` | `practical_actions.status` |
| `scan_status` | `queued`, `processing`, `completed`, `failed` | `scan_jobs.status` |
| `scan_error_code` | `image_unreadable`, `no_text_detected`, `catalog_unavailable`, `processing_timeout` | `scan_jobs.error_code` |
| `event_type` | `library_entry_added`, `library_entry_status_changed`, `library_entry_finished`, `reading_session_logged`, `note_created`, `scan_completed` | `outbox_events.event_type`, `xp_rules.event_type` |
| `notification_type` | `achievement_awarded`, `streak_at_risk`, `streak_lost` | `notifications.type` |
| `rebuild_status` | `running`, `completed`, `failed` | `projection_rebuilds.status` |

Значення перелічуваних типів збігаються зі значеннями `enum` у контракті [openapi.yaml](api/openapi.yaml).

### 2.7.4 Специфікація таблиць

**identity.users** — облікові записи ([SRS-FUN-01](srs.md#srs-fun-01), [SRS-FUN-06](srs.md#srs-fun-06)).

| Поле | Тип | Обмеження | Опис |
| --- | --- | --- | --- |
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
| --- | --- | --- | --- |
| `id` | UUID | PK | Ідентифікатор токена |
| `user_id` | UUID | FK → users, ON DELETE CASCADE | Власник |
| `family_id` | UUID | NOT NULL | Ланцюг ротації; повторне пред’явлення анулює всі токени ланцюга |
| `token_hash` | CHAR(64) | NOT NULL, UNIQUE | SHA-256 від значення токена; саме значення не зберігається |
| `expires_at` | TIMESTAMPTZ | NOT NULL | Створення + 30 днів |
| `used_at`, `revoked_at` | TIMESTAMPTZ | NULL | Моменти використання та анулювання |
| `created_at` | TIMESTAMPTZ | NOT NULL | Час видачі |

**identity.auth_events** — журнал подій безпеки ([SRS-NFR-SEC-10](srs.md#srs-nfr-sec-10)).

| Поле | Тип | Обмеження | Опис |
| --- | --- | --- | --- |
| `id` | BIGINT | PK, GENERATED ALWAYS AS IDENTITY | Порядковий номер |
| `user_id` | UUID | FK → users, NULL | NULL для спроби входу з невідомою адресою |
| `event_type` | auth_event_type | NOT NULL | Тип події |
| `ip` | INET | NOT NULL | IP-адреса клієнта |
| `correlation_id` | UUID | NOT NULL | Correlation ID запиту для зіставлення з трасами |
| `details` | JSONB | NULL | Для дій адміністратора — тип події правила і нові значення; паролі й токени не записуються |
| `created_at` | TIMESTAMPTZ | NOT NULL | Час події; записи старші 30 днів видаляються щодоби |

**catalog.editions**, **catalog.genres**, **catalog.edition_genres** — локальний каталог видань, наповнюваний з бібліографічних джерел.

| Таблиця | Поле | Тип | Обмеження | Опис |
| --- | --- | --- | --- | --- |
| editions | `id` | UUID | PK | Ідентифікатор видання |
| editions | `isbn13` | CHAR(13) | UNIQUE, NULL, CHECK `^97[89][0-9]{10}$` | ISBN-13; NULL для видань без ISBN |
| editions | `title` | VARCHAR(500) | NOT NULL | Назва |
| editions | `authors` | TEXT[] | NOT NULL, ≤ 20 елементів | Автори в порядку на обкладинці |
| editions | `language` | CHAR(2) | NULL | Код мови ISO 639-1 |
| editions | `page_count` | INTEGER | NULL, CHECK 1..10000 | Кількість сторінок |
| editions | `cover_url` | TEXT | NULL | URL обкладинки з джерела |
| editions | `source`, `source_id` | edition_source, VARCHAR(64) | NOT NULL, UNIQUE (`source`, `source_id`) | Джерело і зовнішній ідентифікатор; запобігає дублюванню під час імпорту |
| editions | `created_at`, `updated_at` | TIMESTAMPTZ | NOT NULL | Час створення і зміни |
| genres | `id`, `code`, `name` | SMALLINT, VARCHAR(32), VARCHAR(64) | PK; UNIQUE; UNIQUE | Фіксований довідник із 20 жанрів для рівнів навичок ([специфікація подій](events.md)) |
| genres | `branch` | VARCHAR(32) | NOT NULL | Гілка дерева навичок |
| edition_genres | `edition_id`, `genre_id` | UUID, SMALLINT | PK (`edition_id`, `genre_id`), FK | Зв’язок M:N видань і жанрів |

**library.library_entries** — записи особистої бібліотеки ([SRS-FUN-08](srs.md#srs-fun-08), [SRS-FUN-09](srs.md#srs-fun-09), [SRS-FUN-13](srs.md#srs-fun-13)).

| Поле | Тип | Обмеження | Опис |
| --- | --- | --- | --- |
| `id` | UUID | PK; UNIQUE (`user_id`, `id`) | Ідентифікатор запису; складений унікальний ключ прискорює пошук запису за власником |
| `user_id` | UUID | NOT NULL, логічний FK → identity.users | Власник |
| `edition_id` | UUID | NOT NULL, логічний FK → catalog.editions; UNIQUE (`user_id`, `edition_id`) | Видання; одне видання — один запис у бібліотеці користувача |
| `status` | entry_status | NOT NULL | Статус читання |
| `version` | INTEGER | NOT NULL, DEFAULT 1 | Версія для оптимістичного блокування (ETag / If-Match) |
| `finished_at` | TIMESTAMPTZ | NULL | Час першого переходу у статус `finished`; після встановлення не змінюється |
| `added_at`, `updated_at` | TIMESTAMPTZ | NOT NULL | Час додавання і зміни |

**reading.reading_sessions** — сесії читання ([SRS-FUN-15](srs.md#srs-fun-15), [SRS-FUN-16](srs.md#srs-fun-16)).

| Поле | Тип | Обмеження | Опис |
| --- | --- | --- | --- |
| `id` | UUID | PK | Ідентифікатор сесії |
| `library_entry_id`, `user_id` | UUID | NOT NULL, логічний FK → library.library_entries (`id`, `user_id`) | Належність запису користувачу перевіряє фасад модуля library перед записом; `user_id` дубльовано для індексу статистики |
| `idempotency_key` | UUID | NOT NULL; UNIQUE (`user_id`, `idempotency_key`) | Ключ запиту: повтор не створює другої сесії, навіть якщо запис у Redis втрачено ([SRS-NFR-REL-03](srs.md#srs-nfr-rel-03)) |
| `session_date` | DATE | NOT NULL | Дата сесії в часовому поясі користувача |
| `duration_min` | SMALLINT | NOT NULL, CHECK 1..1440 | Тривалість, хв |
| `page_from`, `page_to` | INTEGER | NOT NULL, CHECK `page_from` ≥ 1 AND `page_to` ≥ `page_from` | Діапазон сторінок |
| `created_at` | TIMESTAMPTZ | NOT NULL | Час запису |

**notes.notes**, **notes.plot_bug_details**, **notes.practical_actions**, **notes.tags**, **notes.note_tags** — нотатки та їх різновиди ([SRS-FUN-17](srs.md#srs-fun-17)…[SRS-FUN-19](srs.md#srs-fun-19)).

| Таблиця | Поле | Тип | Обмеження | Опис |
| --- | --- | --- | --- | --- |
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
| --- | --- | --- | --- | --- |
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
| --- | --- | --- | --- |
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
| --- | --- | --- | --- | --- |
| processed_events | `consumer_group`, `event_id` | VARCHAR(64), UUID | PK (`consumer_group`, `event_id`) | Ідентифікатори оброблених подій (Idempotent Consumer) |
| processed_events | `processed_at` | TIMESTAMPTZ | NOT NULL | Час обробки |
| xp_rules | `event_type` | event_type | PK | Тип події |
| xp_rules | `xp`, `xp_per_page` | INTEGER | NOT NULL, CHECK 0..1000; 0..100 | Нарахування за подію і за сторінку |
| xp_rules | `daily_xp_limit` | INTEGER | NULL, CHECK 1..10000 | Найбільший досвід за тип події на день; NULL — без обмеження |
| xp_daily | `user_id`, `event_type`, `day` | UUID, event_type, DATE | PK (`user_id`, `event_type`, `day`) | День у часовому поясі користувача |
| xp_daily | `xp` | INTEGER | NOT NULL, CHECK `xp` ≥ 0 | Досвід, нарахований за день |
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

### 2.7.5 План індексування

| Таблиця | Індекс | Тип | Запит, який прискорюється |
| --- | --- | --- | --- |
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

## 2.8 Інтеграційний аудит та висновок про готовність архітектури до реалізації

<a id="integration-audit"></a>

Модель даних (підрозділ [2.7](#data-model)), контракт API ([openapi.yaml](api/openapi.yaml)), алгоритми (підрозділ [2.3.3](#algorithms)), контур безпеки (підрозділ [2.4](#appsec)) і сценарії використання (підрозділ [2.6](#use-cases)) перевірено на узгодженість сутностей, типів і значень. Розбіжності 1–3 виявлено під час проєктування моделі даних, контракту й алгоритмів, розбіжності 4–9 — під час консолідації розділу; усі їх усунено до фіксації артефактів. Протоколи перевірок наведено в журналі AI Insights (ЛР № 6 і ЛР № 7).

Таблиця 2.11 — Відповідність типів даних API і схеми бази даних

| Атрибут | OpenAPI | PostgreSQL | Узгодженість |
| --- | --- | --- | --- |
| Ідентифікатори ресурсів | `string`, `format: uuid` | UUID | Збігаються |
| Часові мітки | `string`, `format: date-time` (RFC 3339) | TIMESTAMPTZ | Збігаються; сервер повертає UTC |
| Дати сесій і статистики | `string`, `format: date` | DATE | Збігаються |
| ISBN | `pattern: ^97[89][0-9]{10}$` | CHAR(13) з таким самим CHECK | Збігаються |
| Оцінка схожості | `number`, 0..100, `multipleOf: 0.01` | NUMERIC(5,2), CHECK 0..100 | Збігаються |
| Досвід гравця | `integer`, `format: int64` | BIGINT | Збігаються |
| Статуси і різновиди | `enum` | перелічувані типи PostgreSQL | Значення ідентичні (підрозділ 2.7.3) |
| Версія ресурсу | `version`, ETag | `version` INTEGER | Збігаються |

Таблиця 2.12 — Розбіжності, виявлені й усунені під час аудиту

| № | Розбіжність | Усунення |
| --- | --- | --- |
| 1 | Алгоритм 1 зберігає `scan_candidates.edition_id`, а алгоритм 3 повертав результати зовнішніх API без внутрішніх ідентифікаторів: зовнішній ключ на `catalog.editions` неможливо було заповнити | До алгоритму 3 додано крок `Editions.UpsertBySource(Result)` перед кешуванням |
| 2 | [SRS-FUN-25](srs.md#srs-fun-25) вимагає сповіщень про пропуски читання, а алгоритм 2 запускається лише подією; за відсутності читання подій немає | Контейнер Gamification Consumer доповнено щоденною періодичною задачею перевірки серій, що створює сповіщення `streak_at_risk` і `streak_lost`; опис контейнера на [C4 Level 2](#diagram-level2) оновлено |
| 3 | [SRS-NFR-OPS-04](srs.md#srs-nfr-ops-04) вимагала специфікації OpenAPI, згенерованої з коду, що суперечить підходу API-First | Вимогу змінено: контракт `docs/api/openapi.yaml` є первинним, відповідність реалізації перевіряється Schemathesis у CI |
| 4 | [SRS-NFR-REL-04](srs.md#srs-nfr-rel-04) передбачала до 3 повторних спроб (4 виклики), а алгоритм 3 виконував 3 виклики і очікував після останньої невдалої спроби | Вимогу уточнено: не більше 3 спроб із затримками 0,5 с і 1 с; в алгоритмі 3 затримка виконується лише перед наступною спробою |
| 5 | Повідомлення задачі розпізнавання містило `user_id` і `image_key` за описом Scanner Worker і лише `job_id` за описом `TaskPublisher` | Повідомлення містить лише `job_id` і `schema_version`; власник і ключ зображення читаються з PostgreSQL |
| 6 | Аварійне завершення обробника залишало задачу в статусі `processing`, а `ScanJobGuard` відхиляв її повторну доставку | Додано періодичну задачу `ScanJobReaper` (підрозділ [2.3.1](#diagram-level3), EF-01A) |
| 7 | Поле `Notification.readAt` не мало операції, що його встановлює | До контракту додано `PATCH /notifications/{notificationId}` (API-REQ-25) |
| 8 | Cookie з атрибутом SameSite=Strict не надсилалася з WebView Capacitor з origin `https://localhost`; [SRS-NFR-SEC-07](srs.md#srs-nfr-sec-07) дозволяла CORS лише для вебклієнта | Origin Android-клієнта змінено на `https://app.babelshelf.example`; вимогу SRS-NFR-SEC-07 уточнено (підрозділ [2.4.6](#appsec)) |
| 9 | Дії адміністратора не журналювалися, хоча змінюють нарахування досвіду всім користувачам | До `auth_event_type` додано `xp_rule_changed` і `projection_rebuild_started`, до `auth_events` — поля `correlation_id` і `details` |

Висновок про готовність (Production Readiness): архітектурний стиль, компоненти серверного ядра, контур безпеки, контракт API, сценарії використання, модель даних і алгоритми узгоджені між собою і з вимогами [SRS](srs.md) версії 1.2; блокерів для переходу до реалізації (розділ 3) не виявлено. Значення порогу `T` алгоритму 1 є параметром конфігурації й підлягає калібруванню на тестовому наборі зображень ([SRS-NFR-QUAL-01](srs.md#srs-nfr-qual-01)).

## Висновки до розділу 2

<a id="chapter-conclusions"></a>

У розділі обґрунтовано і спроєктовано архітектуру системи Babelshelf. Обрано подієво-орієнтований модульний моноліт: сім модулів за обмеженими контекстами в одному API-застосунку і три окремі процеси — Scanner Worker, Outbox Relay і Gamification Consumer. Такий поділ виконує вимоги до затримки запитів (p95 ≤ 300 мс для читання, 202 Accepted не довше 1 с для прийому зображення) і до масштабування обробників без розподілених транзакцій; вибір брокера подій зафіксовано в ADR-001. Ризики стилю — відкладену узгодженість показників гейміфікації, єдину точку відмови і залежність від зовнішніх бібліографічних API — обмежено механізмами Transactional Outbox, Circuit Breaker з резервним джерелом і відмовою в обслуговуванні критичних кінцевих точок за недоступності Redis.

Архітектуру деталізовано за моделлю C4 на трьох рівнях. Для Scanner Worker і API-застосунку описано компоненти, їхні інтерфейси й інваріанти, для трьох критичних вузлів — алгоритми з блок-схемами. Контур безпеки охоплює модель загроз STRIDE і всі десять ризиків OWASP API Security Top 10 (2023). Контракт OpenAPI 3.1 містить 29 операцій; карту маршрутів, потоки даних і мережеві обмеження узгоджено з контрактом. Поведінку системи описано діаграмою прецедентів і специфікаціями двох наскрізних прецедентів з альтернативними і виключними потоками. Модель даних налічує 26 таблиць у 8 схемах PostgreSQL.

Наскрізний інтеграційний аудит виявив і усунув дев’ять розбіжностей між моделлю даних, контрактом API, алгоритмами, сценаріями і вимогами. Якість тексту документації перевіряє markdownlint у GitHub Actions під час кожного Pull Request. Результати розділу є вихідними даними для розділу 3: реалізації модулів у порядку календарного плану, починаючи з базової функціональності серверної та клієнтської частин.
