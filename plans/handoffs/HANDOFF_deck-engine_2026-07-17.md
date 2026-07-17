# HANDOFF — Генеративный движок презентатора (CC-04)

**Date:** 2026-07-17
**Chain:** `dinal-cc04` seq `1`
**Parent:** none (seq 1, new chain)
**Auto:** false
**Status:** CC-01/02/03 DONE & committed · CC-04 PLANNED, not started (no code yet)
**Bead(s):** none (bd unavailable in this environment)
**Repo:** `c:\dev\Dinal_agents` · branch `master` · remote `origin` = github.com/bezalv/dinal_agents

---

## Goal

Заменить шаблонный генератор презентаций (`services/deck`, CC-03) на **генеративный движок**: каждый
слайд рисуется с нуля из дизайн-кода ДИНАЛа, а не клонируется из `template.pptx`. Дизайн-код (типографика,
воздух, доминанта, акценты) соблюдается **проверками движка, которые роняют сборку**, а не пожеланиями в
промпте. Текст сотрудника — дословно (композитор раскладывает готовые слова по слайдам, но не переписывает).
Изображений агент не генерирует. Прототип нового движка готов и просмотрен глазами — его нужно портировать.

Полная спецификация задачи: [.scratch/TASK-04-deck-engine.md](../../.scratch/TASK-04-deck-engine.md).
Детальный план реализации: [tmp/plans/PLAN-CC-04-deck-engine.md](../../tmp/plans/PLAN-CC-04-deck-engine.md)
(написан на прошлой сессии, 7 фаз). Парный план этой связки: `PLAN_deck-engine_2026-07-17.md` (рядом).

---

## Where We Are

Проект — монорепо на Bun workspaces. За 3 сессии сделаны и закоммичены CC-01/02/03:

- **`303f2a7`** — bootstrap шаблона (CC-01): Docker/postgres/prisma подняты, deps, backend+webapp бегут,
  primary signal (регистрация юзера) живой, remote `origin` = bezalv/dinal_agents добавлен и запушен.
- **`798faa0`** — `feat(chat): CC-02` — чат-ядро: агенты определены кодом, SSE-стриминг через polza LLM,
  ретрай (регенерация на месте), окно контекста (последние 20 сообщений), обрыв клиента убивает стрим.
- **`8ff6d81`** — `feat(presenter): CC-03` — презентатор: Python-пайплайн .pptx в `services/deck`, MinIO/S3
  `StorageService`, модель `Attachment`, presigned upload/download, job-agent переживает обрыв клиента,
  SSE-события stage/artifact. + 4 фоллоу-апа (LibreOffice-рендер, живой прогон, notice, двойной коммит).

**Рабочее дерево чистое, кроме `tmp/` и этого handoff.** `tmp/plans/` содержит локальные планы CC-02/03/04
(не коммитились — таково пожелание Сани держать планы локально). Фоновые сервисы (backend/webapp/deck/docker)
на конец прошлой сессии прибиты.

**CC-04 кода ещё НЕТ.** План составлен и одобрен (4 развилки отвечены — см. ниже), но реализация не начата.
Эта сессия = только `/handoffplan`: упаковать контекст и передать свежей сессии на исполнение.

---

## The Task Series (контекст всех четырёх задач)

Саня прогонял задачи из `.scratch/TASK-0N-*.md`. Каждая — «Прочитай .scratch/TASK-0N и выполни».

1. **CC-01 bootstrap** — DONE `303f2a7`. Поднять локалку с нуля, primary signal регистрация.
2. **CC-02 chat-core** — DONE `798faa0`. TDD-first чат, агенты в коде, SSE, ретрай, окно контекста, abort.
3. **CC-03 presenter** — DONE `8ff6d81`. Python .pptx пайплайн, MinIO, Attachment, presigned, job survives disconnect.
4. **CC-04 deck-engine** — PLANNED. Заменить шаблонный генератор генеративным движком. ← СЛЕДУЮЩАЯ СЕССИЯ.

---

## CC-04 — что именно строить (суть)

### Принципы (НЕ пересматривать без веской причины — это осознанные решения Сани)

1. **Шаблоны выбрасываем целиком.** «Шаг метода» с 4 полями не ложится ни в `bullets`, ни в `icons`.
   Структуризатор впихивал контент в ближайший бланк → полупустые слайды с проступающими «КИКЕР РАЗДЕЛА».
   Это не баг заполнения, а принципиальная негодность подхода. Единство даёт дизайн-код, не общий макет.
2. **Дизайн-код = проверки движка, а не промпт.** Ключевой урок прототипа: типографику нельзя оставлять
   пожеланием — модель обойдёт при любом промпте. Правила должны быть ПРОВЕРКАМИ Canvas, роняющими сборку.
   Модель физически не может нарушить дизайн-код, т.к. других величин у неё нет.
3. **Текст сотрудника — дословно. Незыблемо.** ИИ не переписывает и не сокращает. Композитор решает
   ВИЗУАЛЬНУЮ форму (доминанта / воздух / сетка), но не трогает слова. Страж дословности из старого
   структуризатора переносится.
4. **Изображений агент НЕ генерирует.** Только типографика/цвет/сетка/геометрия. Есть фото сотрудника —
   вставляем (contain/cover, пропорции не искажаем). Нет — слайд держится на композиции/цифре/геометрии.
   Никаких Flux/Nano Banana.
5. **Модель композитора — пин `anthropic/claude-sonnet-4.5`.** Как у структуризатора. Без сетевого GET /models.

### 4 развилки — как Саня ответил (закрыты, не переспрашивать)

- **Вертикальная укладка:** «Поток + gap» (Flow из прототипа: блок начинается там, где кончился предыдущий).
- **Дословность:** «Слова автора не теряются» — страж дословности обязателен, ловит переписанный текст.
- **Что при провале проверки Canvas:** «Ретрай композитора» — движок падает с внятной ошибкой (какое правило,
  на сколько нарушено), это сигнал композитору переразложить контент (меньше блоков = следующий слайд),
  а не мельчить шрифт. Backend ретраит composer.
- **Набор блоков:** «Полный список» — все типы блоков сразу: `heading | text | eyebrow | number | card |
  list | image | rule | steps` (расширяемо).

### Новый контракт спеки

Старый `{layout, ...поля}` удаляется. Новый: **слайд = список блоков на сетке**.
- `Deck = { slides: Slide[] }`
- `Slide = { bg: dark|light|chalk|accent, anchor: top|center, blocks: Block[] }`
- `Block` — discriminated union по `type`; поля: роль типошкалы (`hero`/`display`/`h1`/…/`body`/`small`),
  цветовая роль, место на сетке (`col`, `span`), для картинок `contain`/`cover` + `focus`, контент = дословный текст.
- Строгая (`additionalProperties: false`), валидируется на входе движка, одинаково парсится **Zod** в
  `packages/contracts` (клиент/бэкенд) и **jsonschema** в Python (deck). Цветовые роли резолвит движок по bg.
- Примеры заморозить в `services/deck/specs/` (в т.ч. по мотивам `compose_trakt_v2`).

### Пайплайн

`extract → clean → compose (LLM) → render (движок) → .pptx`
- `extract`, `clean` — как есть, не трогать без нужды.
- `structurize` → `compose`: LLM получает системный промпт композитора + дословный текст, отдаёт спеку блоков.
- `render` — новый: спека → движок → `.pptx`. Никакого клонирования `template.pptx`.
- `usage` от polza (`cost_rub`, токены) аккумулировать и пробрасывать как в CC-03; backend пишет в Message.

---

## Prototype — что портировать (`.scratch/prototype/`, РЕФЕРЕНС, НЕ РЕДАКТИРОВАТЬ на месте)

### `brand_v2.py` — движок (портируется в `services/deck/engine/brand.py`)

Прочитан целиком на прошлой сессии. Ключевое (детали в самом файле — читать первым делом):
- Дизайн-пространство **1280×720**, сетка **12 колонок**, `MARGIN 72`, `GUTTER 20`. Хелперы `px()` (EMU из px),
  `pt()`, `col(start, span)` → (x, width).
- **Типошкала:** `hero 150 / display 88 / h1 60 / h2 40 / h3 28 / lead 24 / body 20 / small 16 / eyebrow 14`.
  ⚠️ **`hero` 150px — осознанное расширение брендбука вверх** (потолок брендбука 88). Ради правила
  «размер = важность». **В коде обязателен комментарий, что это согласованное с продуктом расширение.**
  Не выходить за дизайн-код дальше без спроса Сани.
- 6 брендовых цветов + производные для текста на тёмном/светлом: `CHARCOAL` (тёмный фон), `CHALK`/`CHALK_LINE`
  (светлый мел), `WHITE`, `SALAT` (салатовый акцент), `GREEN_DARK`, `TEXT_BODY_ON_DARK/LIGHT`,
  `TEXT_MUTED_ON_DARK/LIGHT`. (Точные RGB — в файле.)
- **`measure()`** — замер реальной шириной Core Sans M через Pillow. ⚠️ **ГРАБЛЯ, которую вскрыл прототип:**
  `lnSpc` в OOXML считается от одинарного интервала шрифта (≈1.2 кегля), а не от кегля → множитель
  **`LINE_BASE = 1.2` ОБЯЗАТЕЛЕН**, иначе замер занижает высоту на 20% и блоки наезжают. НЕ ПОТЕРЯТЬ.
- **`Flow`** — вертикальная укладка потоком.
- **`Canvas`** — холст, который знает своё содержимое и проверяет себя. Проверки (каждая роняет `CompositionError`):
  - `_check_bounds` — не вылезать за поля, кроме явного `bleed=True` (фото на вылет).
  - `_check_air` — ≥45% воздуха (`MIN_AIR = 0.45`).
  - `_check_dominance` — главное крупнее следующего ≥2× (`MIN_DOMINANCE = 2.0`).
  - `_check_accents` — салатовый акцент ≤2 мест (`MAX_ACCENTS = 2`).
  - ⚠️ Пороги (0.45 / 2.0 / 2) — в прототипе class-атрибуты Canvas. **В CC-04 вынести в именованные
    константы модуля** — их придётся калибровать на плотных материалах (таблицы, финансы) одной правкой.
- Методы Canvas (видно по `compose_trakt_v2.py`): `.text(txt, style, x, y, w, color, align=)`, `.picture(path,
  x, y, w, h, focus=, bleed=)`, `.logo(x, y, height=, variant=)`, `.accent(x, y, w, h)`, `.card(x, y, w, h,
  fill=, line=)`, `.check()` (запускает все проверки). Модульные `background(slide, prs, bg)`, `slide_number(...)`.
- Шрифты Core Sans M едут рядом: `services/deck/engine/fonts/` (как в CC-03). Хардкода Windows-путей нет.

### `compose_trakt_v2.py` — ручная композиция (референс словаря спеки, НЕ портируется как код)

12 слайдов «Метод ТРАКТ», каждый = функция, вызывающая методы Canvas с явными координатами. Доказывает
движок и задаёт словарь спеки. Паттерны, которые должна уметь выразить схема блоков:
- Титул: `eyebrow(SALAT) → hero(название) → lead` на CHARCOAL, логотип внизу.
- «Одна мысль»: `eyebrow → display → accent-полоска → body` на CHALK/WHITE/GREEN_DARK.
- Раздел с фото на вылет (`bleed=True`, `col(7)`, `focus=(0.5,0.4)`) + крупная цифра `hero`.
- `steps`: нумерованные ряды — `h1`-номер (приглушённый, не акцент!) + `h3`-текст, 5 шагов на слайд.
  Ключевой коммент из прототипа: «пять салатовых цифр = пять акцентов = ноль акцентов» → номера приглушены.
- «Сломанный паттерн»: 10 карточек в ряд, одна выбита (CHARCOAL+SALAT) — глаз ловит именно её.
- Финал: не «спасибо», а конкретный призыв к действию.
Фоны использованы: CHARCOAL (тёмный), CHALK (мел), WHITE, GREEN_DARK — все 4 роли bg встречаются.

### `out/v2/contact-sheet-v2.jpg` — целевой рендер

Красивый результат, просмотрен глазами: доминанта, воздух, один акцент, dark/light/chalk/green фоны, Core Sans M.
Это визуальный эталон, к которому движок должен приводить.

---

## Что уже построено (CC-01/02/03) — состояние, на которое опирается CC-04

### Стек
- **Монорепо:** Bun workspaces. `backend` (Hono + Prisma + PostgreSQL), `webapp` (React CSR + TanStack
  Router/Query/Form), `website` (Astro), `packages/contracts` (Zod-контракты, общие клиент/бэкенд).
- **DDD-lite прогрессивный:** transport → application → domain/ports → infrastructure. `bun run architecture:check`
  стережёт границы модулей. Backend-контексты: `backend/src/modules/<context>` (публичное только через `index.ts`).
- **LLM-провайдер polza.ai:** OpenAI-совместимый (`https://polza.ai/api/v1`, Bearer, `usage.cost_rub`),
  официальный `openai` SDK со сменой baseURL, пин `anthropic/claude-sonnet-4.5`.
- **SSE:** backend — `hono/streaming` streamSSE; webapp — сырой `fetch` + `ReadableStream` (platform HttpClient
  умеет только `.json()`). События token/stage/notice/artifact/done/error (discriminatedUnion).
- **Хранилище:** S3-совместимый `StorageService` (AWS SDK), локально MinIO (нужен `SPACES_FORCE_PATH_STYLE=true`),
  presigned PUT/GET.

### Ключевые файлы CC-02/03 (CC-04 их трогает минимально)
- `backend/src/modules/chat/application/chat-service.ts` — job-диспетч, `STAGE_LABELS` (extract/structurize/
  generate/finalize → **в CC-04 меняется на compose/render**), notice-когда-док+текст, `void runJob` (detached).
- `backend/src/modules/chat/transport/…` — streamSSE; `prepared.notices` эмитятся В ТРАНСПОРТЕ после подписки
  observer (не в runJob — иначе теряются до подписки; см. Errors ниже).
- `services/deck/app.py` — FastAPI, NDJSON `/generate` (строка на этап + финальные метаданные),
  `GET /artifact/{id}` (binary, удаляется после отдачи), zombie-sweep, TTL-cleanup. **CC-04 переписывает
  пайплайн** (structurize→compose, generator→render), транспорт NDJSON сохраняется.
- `DeckClient` (backend) — что шлём deck'у и формат ответа. Держать протокол deck↔backend из CC-03
  (NDJSON-стрим этапов + артефакт отдельным GET), менять только payload, не транспорт.

### Job-agent (CC-03, переживает разворот, не трогать)
In-memory `JobRegistry`, переживает обрыв клиента (`void runJob`), zombie-sweep на старте (pending/streaming
→ failed), TTL-cleanup артефактов. Всё это CC-04 менять не нужно.

---

## What We Tried — ошибки и решения по ходу серии (дорого переоткрывать)

### CC-01
- `git remote add origin <url>` заблокировал auto-mode классификатор (URL из файла задачи, не из сообщения
  юзера). Решение: спросил через AskUserQuestion, Саня: «Да, привяжи и запушь».

### CC-02
- **Env-каскад:** сделал `POLZA_API_KEY` required → сломались все тестовые литералы `env: AppEnv`. Решение:
  добавил поля в каждый (routes.test, auth.integration, access-tokens.test, storage/service.test,
  chat.integration) + env.test.ts. Тот же паттерн повторился в CC-03 для DECK/SPACES полей.
- **Contracts typecheck:** `role:'assistant'` / `type:'token'` расширились до `string` → сломали `toEqual`.
  Решение: аннотировал тест-литералы типами DTO.
- **E2E:** порт 53862 занят Telegram (репо-производный порт) → override `E2E_BACKEND_PORT=43862`.
  **Telegram НЕ убивать (политика).** Также браузер Playwright не стоял → `bunx playwright install chromium`.
  Также `CHAT_LLM_FAKE='1'` невалиден (схема хочет 'true'/'false') → 'true'.

### CC-03
- **Fake deck byteSize:** `byteSize:16` не совпал с реальным 7-байтным телом → presigned PUT ContentLength
  отбил. Решение: выставил byteSize под реальный размер.
- **Disconnect-тест дедлок:** ждал drain до release. Решение: упростил до «job detached, бежит без наблюдателя».
- **Notice терялся:** notices публиковались в runJob синхронно ДО подписки SSE-observer → терялись. Решение:
  эмитить `prepared.notices` в транспорте streamSSE (после attach observer), убрал из runJob.
- **UnicodeEncodeError (primary run #2 упал):** `'charmap' codec` — Windows cp1251 stdout падал на кириллице
  в `print()`. Решение: UTF-8 reconfigure stdout/stderr в начале `app.py` (Саня: «Оставь. Он реальный и
  безобидный»). **Этот фикс в `app.py` СОХРАНИТЬ при переписывании пайплайна.**
- **Рендер (#1) находка:** бренд идеален, НО плейсхолдер-блид («КИКЕР РАЗДЕЛА», «Лид-абзац») на незаполненных
  полях; в LibreOffice подставлялась кириллическая тофу (Core Sans M имеет полную кириллицу — артефакт
  LibreOffice, не баг pptx). Это привело к архитектурному развороту → CC-04.

### Архитектурный разворот (пивот на CC-04)
Саня отверг мой вопрос про плейсхолдеры и сказал: «Стоп — меняем архитектуру. Шаблонную колоду выбрасываем
целиком. Генератор рисует каждый слайд с нуля из дизайн-кода. Прототип готов в `.scratch/prototype/`.
Жди задачу CC-04.» Двухкоммитный split CC-02/CC-03 — вариант 1 (прагматичный, не bisectable, принят Саней).
Реконструкцию снимка CC-02 не делал. Follow-up #2 (живой прогон .docx+фото) снят разворотом.

---

## Anti-Goals (что НЕ делать в CC-04)

- ❌ **НЕ редактировать прототип** в `.scratch/prototype/` — референс, из него переносишь, не правишь на месте.
- ❌ **НЕ добавлять генерацию изображений** (Flux/Nano Banana и т.п.).
- ❌ **НЕ пушить без явной команды** Сани.
- ❌ **НЕ выходить за дизайн-код** дальше `hero 150` без спроса.
- ❌ **НЕ коммитить `.env` / `services/deck/.env`** — там реальный `POLZA_API_KEY` (36 символов, `pza_…`).
- ❌ **Реальный polza + реальный deck в автотестах ЗАПРЕЩЕНЫ** — только фейки (`CHAT_LLM_FAKE`, `DECK_FAKE`).
- ❌ **НЕ менять транспорт deck↔backend** (NDJSON-стрим + артефакт GET) — только payload.
- ❌ **НЕ трогать job-агент/presigned/attachments CC-03** — сантехника переживает разворот.
- ❌ **НЕ впихивать бизнес-правила в роуты/экраны**; композитор не переписывает текст сотрудника.

---

## Тесты (страховка CC-04)

- Реальный polza/deck в автотестах запрещены (фейки).
- **Python-тесты движка — ГЛАВНАЯ страховка.** На каждое правило Canvas — тест, что нарушение роняет сборку:
  слайд без доминанты → падает; >2 акцентов → падает; вылет за поля → падает; воздуха <45% → падает.
  Плюс тест: валидная спека собирает `.pptx` с ожидаемым числом слайдов.
- Тест дословности: страж ловит переписанный текст.
- Contract-тесты новой Zod-схемы блоков.
- Backend integration: прогон job на фейковом deck по новому контракту; usage записан; обрыв не отменяет.
- E2E (фейки): чат с презентатором → артефакт → скачивание (как в CC-03).
- Зелёные обязательны: `typecheck`, `test:contracts`, `test:backend`, `test:webapp`, `e2e:webapp`,
  `architecture:check`, Python-тесты движка.

---

## Acceptance Contract (CC-04)

1. **Primary signal:** живой прогон на реальном ключе. Документ `Методология_создания_агентов.docx`
   (в uploads / у Сани) через новый движок → отрендерить (LibreOffice → PDF → картинки, как в CC-03) →
   **посмотреть глазами**. Колода должна: соблюдать дизайн-код (фон, Core Sans M, 6 цветов, сетка); иметь
   доминанту (правило «размер=важность» видно); дышать воздухом; содержать дословный текст; НЕ содержать
   плейсхолдеров (их больше нет как класса). Контактный лист рендера — часть отчёта.
2. Любое нарушение дизайн-кода роняет сборку с внятной ошибкой (доказать тестом + одним живым примером
   перегруженного слайда).
3. `usage` (`cost_rub`) записан в Message.
4. Старый шаблонный код (`fill_slide`, клонирование, TEMPLATES/FILL, `template.pptx` как источник макетов)
   удалён, не закомментирован.
5. Все зелёные чек-команды (см. Тесты).

---

## Env / секреты / запуск (справка для следующей сессии)

- **Секреты:** `POLZA_API_KEY` (36 симв, `pza_…`) — в `.env` (backend) и `services/deck/.env` (deck читает
  свой). НИКОГДА не коммитить, не печатать в отчётах.
- **Фейки для тестов:** `CHAT_LLM_FAKE=true`, `DECK_FAKE=…`. Схема env хочет строку 'true'/'false', не '1'.
- **E2E:** `E2E_BACKEND_PORT=43862` (порт 53862 занят Telegram, не убивать). `bunx playwright install chromium`
  если браузер не стоит.
- **MinIO:** `SPACES_FORCE_PATH_STYLE=true` обязателен локально.
- **Локальная БД:** Docker Compose (`docker-compose.yml`, `docs/LOCAL_DATABASE.md`) — источник правды.
- **Python:** deck-сервис на Python 3.14, FastAPI. Колёса python-pptx/pillow под 3.14 проверены (CC-03).
- **Порт deck:** `DECK_PORT` (по умолч. 8787), слушает localhost.

---

## Open Questions / на будущее (не блокеры)

- Источник изображений (сейчас только фото сотрудника; генерация запрещена) — оставить на будущее, отметить в отчёте.
- Калибровка порогов (0.45/2.0/2) на плотных материалах (таблицы, финансы) — потому и выносим в константы.
- Новые типы блоков сверх стартового списка — схема расширяема.
- `services/deck/CLAUDE.md` — грабли python-pptx (фон слайда, rId картинок, подмена шрифта) остаются в силе,
  прочитать перед кодом.

---

## Файлы-ориентиры для старта CC-04 (читать первыми)

1. [.scratch/TASK-04-deck-engine.md](../../.scratch/TASK-04-deck-engine.md) — спец задачи (полная).
2. [tmp/plans/PLAN-CC-04-deck-engine.md](../../tmp/plans/PLAN-CC-04-deck-engine.md) — детальный план 7 фаз.
3. `.scratch/prototype/brand_v2.py` — движок для порта (читать целиком).
4. `.scratch/prototype/compose_trakt_v2.py` — словарь спеки (референс).
5. `.scratch/prototype/out/v2/contact-sheet-v2.jpg` — визуальный эталон.
6. `services/deck/app.py` — текущий пайплайн (переписывается, UTF-8 fix сохранить).
7. `services/deck/CLAUDE.md` — грабли python-pptx.
8. `backend/src/modules/chat/application/chat-service.ts` — STAGE_LABELS, job-диспетч.
9. `packages/contracts/` — куда ложится новая Zod-схема блоков.

---

## Evidence & Data — точные значения (не переоткрывать)

### Бренд-токены (RGB, из `services/deck/CLAUDE.md`)
- Салат (акцент): `#72D32C`
- Зелёный: `#1EB519`
- Тёмно-зелёный: `#028E37`
- Меловой (светлый фон): `#F9F4F4`
- Угольный (тёмный фон): `#111C24`
- Белый: `#FFFFFF`
- Шрифт: **Core Sans M** (заголовки — Medium, прописные; текст — Regular/Light). Трекинг кикеров 0.14em.
- Типошкала брендбука (1280×720): display 88 / h1 60 / h2 40 / h3 28 / lead 24 / body 20 / small 16 / eyebrow 14.
  `hero 150` — расширение сверх брендбука (там потолок 88), согласовано с Саней.

### Старый генератор — что сносим (механика, из `services/deck/CLAUDE.md`)
Старый подход НЕ рисовал с нуля: открывал `assets/template.pptx` (10 готовых слайдов-примеров), КЛОНИРОВАЛ
нужный, подставлял текст в ИМЕНОВАННЫЕ боксы (`Text 1`…`Text N`), удалял исходные 10. `TEMPLATES` — карта
макет→индекс (`title=0, section=1, bullets=2, icons=3, columns=4, quote=5, table=6, chart=7, image=8,
final=9`). `FILL` — какой ключ спеки в какой бокс. **Всё это удаляется** (`fill_slide`, `TEMPLATES`, `FILL`,
`set_text_keep_format`, клонирование, `template.pptx` как источник макетов). Именно этот подход давал
плейсхолдер-блид на незаполненных полях — принципиальная негодность, а не баг.

### Грабли python-pptx (остаются в силе для нового движка, из `services/deck/CLAUDE.md`)
- **Фон слайда** задан на уровне слайда (`<p:cSld>/<p:bg>`), не фигурой. Новый движок рисует фон сам
  (`background(slide, prs, bg)` из прототипа) — но помнить, что фон = свойство слайда.
- **Формат текста:** нельзя `text_frame.text = "…"` (сносит шрифт/размер/цвет). Прототип пишет через runs корректно.
- **Картинки:** `<p:pic>` ссылается через `r:embed`/rId — при программной вставке следить за связью.
- **Шрифты не встроены** в `.pptx` (Core Sans M только по имени). QA-рендер через LibreOffice подставляет
  другой шрифт с другой шириной → **фит-проверке текста в LibreOffice-превью НЕ доверять**. Финальную ширину
  мерить настоящим шрифтом (это и делает `measure()` через Pillow).

### QA-рендер (как смотреть колоду глазами, из `services/deck/CLAUDE.md`)
```
soffice --headless --convert-to pdf out.pptx
pdftoppm -jpeg -r 110 out.pdf slide
```
→ смотреть картинки. LibreOffice установлен на прошлой сессии (CC-03 follow-up #1).

### Deck↔backend протокол (NDJSON, из `services/deck/app.py` docstring — транспорт НЕ меняем)
`POST /generate` (JSON): `{document:{url,filename} | text, photos:[{url,filename}], mode:'live'|'read',
audience?, length?}`. Ответ — NDJSON, строка на этап: `{"stage":"extract"}` … затем финал
`{"done":true, "artifact_id","byte_size","slides","usage":{prompt_tokens,completion_tokens,cost_rub},
"missing_photos":[...]}`. При ошибке: `{"error":"Тип: сообщение"}`. `GET /artifact/{id}` → raw .pptx
(FileResponse, удаляется сразу после отдачи). `GET /health`. document/photos качаются по presigned URL в
work-dir ПО filename (матчинг маркеров `[фото: имя]` по basename). **В CC-04 меняется только набор stage**
(`structurize`→`compose`, `generate`→`render`), не транспорт.

### Новая структура `services/deck/` (из PLAN-CC-04, Фаза 0)
```
app.py                # пайплайн extract→clean→compose→render, NDJSON /generate + /artifact (UTF-8 fix сохранить)
engine/
  brand.py            # порт brand_v2.py; пороги 0.45/2.0/2 → КОНСТАНТЫ МОДУЛЯ; hero-коммент; кроссплатформенно
  render.py           # НОВОЕ: спека блоков → Canvas → .pptx
  fonts/*.otf         # Core Sans M (как CC-03)
  assets/logo_{color,black,white}.png
pipeline/
  extract.py, clean.py, config.py   # перенос из structurizer/ как есть
  compose.py          # НОВОЕ: LLM-композитор (polza + схема + verbatim + retry)
  verbatim.py         # страж дословности (вынести из structurize.py ДО удаления)
compose_system_prompt.md            # НОВОЕ, писать самому
schema/spec.schema.json             # новый контракт блоков
specs/*.json                        # замороженные примеры (trakt по мотивам compose_trakt_v2)
tests/                              # test_engine.py, test_render.py, test_verbatim.py
```
**Удаляется:** `src/generator.py`, `structurizer/structurize.py`, `structurizer/pipeline.py`,
`structurizer/structurizer_system_prompt.md`, старый `schema/spec.schema.json`, `assets/template.pptx`,
`assets/photos/`, `tests/test_generator.py`, `tests/fixtures/spec_demo.json`, каталоги `src/`, `structurizer/`
(после переноса extract/clean/config/verbatim).

### Цветовые роли спеки (движок резолвит по фону)
LLM говорит РОЛЬ, не RGB: `strong` (доминанта), `body`, `muted`, `accent` (салат на тёмном / тёмно-зелёный
eyebrow на светлом), `on-accent`. Это ключевой механизм: композитор не выбирает цвета, только семантику —
движок гарантирует бренд.

### Порядок блоков спеки (discriminated union по `type`, из PLAN-CC-04)
Общие поля блока: `col`(0-11), `span`(1-12), `gap`(≥0, деф.0), `color`(роль). Типы:
`eyebrow{text}`, `heading{role:hero|display|h1|h2|h3, text}`, `text{role:lead|body|small, text|paras[]}`,
`number{role:hero|display, text}`, `rule{width?,color?}`, `list{role:body|lead, items[]}`,
`steps{items:{num,text}[]}`, `card{role?, paras[]}`, `image{source, mode:contain|cover, focus?, height?,
bleed?, region?:flow|right|full}`. Slide: `{bg, anchor:top|center, blocks}`. Deck: `{slides}`.

### Двухпроходный Flow (риск, покрыть тестом)
`center`-anchor требует ДВУХ проходов: сначала померить суммарную высоту блоков (`measure` + `gap`), затем
вычислить стартовый `y` (top → от верхнего поля; center → центрировать в рабочей зоне), потом размещать.
Переполнение → клампить и/или ронять `_check_bounds`. Bleed/region-картинки размещаются ВНЕ потока.

---

## Decision Log — ключевые инструкции Сани (дословно, по ходу серии)

Стиль общения: обращаться «Саня», неформально/по-братски, не yes-man (спорить, если неправ). Все важные
решения принимал Саня; ниже — что закреплено и не переспрашивается.

**CC-02 (chat-core):**
- Модель: сначала «sonnet» → уточнил `claude-sonnet-4.5`. Ретрай: «Регенерация на месте». Агент: «Фиксирован».
  Проба ключа: «Да, один копеечный вызов».
- «Заглушку презентатора убери из стрима… поле `availability: 'available'|'coming_soon'`… POST /chats
  с недоступным агентом отдаёт 422. Стрим об этом не знает.»
- «Окно контекста… последние N сообщений (начни с 20)… константа в реестре агента… Системный промпт всегда первым.»
- «Обрыв клиента должен убивать стрим… AbortSignal… Частичный текст сохраняем, статус failed. costRub…
  суммы расходов считай SQL-ом на бэкенде, не складывай float'ы на клиенте.»

**CC-03 (presenter):**
- «Начинай с Фазы 1 — и проверь колёса python-pptx/pillow под Python 3.14 первым же делом» (колёса ок).
- «Zombie-сообщения после рестарта бэкенда… sweep на старте… pending/streaming → failed.»
- «TTL на артефакты в deck-сервисе… Чисти по TTL (час хватит) или удаляй сразу после успешной отдачи.» (сделано и то, и то).
- Follow-ups: «Установи LibreOffice, отрендери, посмотри фон/логотип/шрифты/пропорции»; «Живой прогон .docx+фото,
  маркер `[фото: имя]`»; «Приложены и документ, и текст → notice, что текст проигнорирован (или 422)»;
  «Закоммить CC-02 и CC-03 раздельно, двумя коммитами» (вариант 1, прагматичный split, не bisectable — принято).
- «UnicodeEncodeError-фикс… оставь. Он реальный и безобидный.»

**Архитектурный разворот → CC-04:**
- «Стоп — меняем архитектуру презентатора. Шаблонную колоду выбрасываем целиком. Генератор больше не клонирует
  слайды из template.pptx, а рисует каждый слайд с нуля из дизайн-кода ДИНАЛа. Не трогай пока services/deck
  и старый пайплайн. Прототип нового движка готов в .scratch/prototype/. Жди задачу CC-04.»

**CC-04 (4 развилки, дословно):** «Поток + gap»; «Слова автора не теряются»; «Ретрай композитора»; «Полный список».

## Command Ladder — валидация (запускать из корня репо)

Быстрые сигналы сначала, широкие потом:
- `bun run typecheck` — типы по всему монорепо.
- `bun run test:contracts` — Zod-контракты (`packages/contracts`), сюда ляжет новая схема блоков.
- `bun run test:backend` — backend (Hono/Prisma), integration через `app.request`.
- `bun run test:webapp` — webapp (React).
- `E2E_BACKEND_PORT=43862 bun run e2e:webapp` — Playwright (порт-override из-за Telegram; браузер:
  `bunx playwright install chromium`).
- `bun run architecture:check` — границы модулей (обязателен при изменении модулей/контрактов/платформы/UI).
- `pytest services/deck/tests` — Python-тесты движка (ГЛАВНАЯ страховка CC-04).
- Python-синтаксис: `python3 -m py_compile <файл>.py` после правок (привычка Сани — перепроверять себя).

Правило Сани: перед «готово» — перечислить, что конкретно проверено (синтаксис ✓, логика ✓, нет хардкода
секретов ✓), а не «всё ок». Для важных задач — прогнать субагента `reviewer`/`code-reviewer` на чистом контексте.

## Self-check (валидация handoff)

- ✔ Goal, Where We Are, задача-серия, принципы CC-04, 4 развилки, контракт, пайплайн — покрыты.
- ✔ Прототип (brand_v2/compose_trakt_v2/contact-sheet) описан с граблями (LINE_BASE, пороги, hero).
- ✔ What We Tried — все ошибки CC-01/02/03 с фиксами (env-каскад, порт Telegram, notice-таймінг,
  UnicodeError, disconnect-дедлок, byteSize).
- ✔ Anti-Goals, Acceptance, Env/секреты, точные RGB/токены, NDJSON-протокол, структура каталога, deletion-list.
- ✔ Decision Log дословных инструкций Сани, командная лестница.
- ✔ Файлы-ориентиры + Next Action указывают на Фазу 1 плана.

---

## Next Action

Начать **Фазу 1** плана `tmp/plans/PLAN-CC-04-deck-engine.md`: удалить старый шаблонный код
(`fill_slide`, клонирование, TEMPLATES/FILL) + портировать `.scratch/prototype/brand_v2.py` →
`services/deck/engine/brand.py` (сохранив `LINE_BASE=1.2`, комментарий про `hero 150`, вынеся пороги
0.45/2.0/2 в модульные константы). Затем Python-тесты движка (главная страховка) — TDD-first.
