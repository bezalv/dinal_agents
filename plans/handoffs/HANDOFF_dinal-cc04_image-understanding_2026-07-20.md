# HANDOFF — CC-06 понимание изображений + раскладка + предпросмотр

**Date:** 2026-07-20
**Chain:** `dinal-cc04` seq `2`
**Parent:** `plans/handoffs/HANDOFF_deck-engine_2026-07-17.md` (seq 1)
**Auto:** false
**Status:** CC-04 · CC-05 · CC-05b — DONE, committed & **pushed**. CC-06 Фаза 0 (контракты) — DONE (код, НЕ пушено).
**⚠️ Очередь сдвинута (Саня, 2026-07-21): CC-07 (методология в композитор) выполняется ПЕРВОЙ, CC-06 (картинки) — ПОСЛЕ CC-07.** См. «Очередь задач» ниже.
**Repo:** `c:\dev\Dinal_agents` · branch `master` · remote `origin` = github.com/bezalv/dinal_agents · `master` == `origin/master`
**Bead(s):** none (bd недоступен в этой среде)

---

## Очередь задач (обновлено 2026-07-21)

1. **CC-07 — методология в композитор** — ✅ **DONE по качеству** (код, НЕ пушено; TS-ладдер отдельно).
   Двухфазный композитор (`plan_outline` Фаза A → вёрстка Фаза B, план в `debug/plan.json`), переписан
   `compose_system_prompt.md` + новый `plan_system_prompt.md`, типографика чисел `pipeline/numfmt.py`
   (грабля verbatim решена: страж сверяет только буквы, цифры вне сверки — тест-инвариант), мягкие дек-чеки
   `engine.render.deck_warnings` (≤2 фонов, шкала цифр — warning, не роняют). Primary: ТРАКТ+sell живьём,
   контактные листы ДО(`*-cc05b`/`sell/`)/ПОСЛЕ(`*-cc07`) в `.scratch` — методология видна глазом
   (оглавление-заголовки, параллелизм, ритм фонов, числа в русской типографике). Стоило ~132₽ (3 прогона).
2. **CC-08 — детерминированный last-resort ремонт раскладки** — ✅ **DONE** (код, НЕ пушено). Вскрылось на
   primary CC-07: LLM-recompose (вероятностный) надёжно не дожимает ~1 плотный слайд/дек. `pipeline/repair.py`:
   при исчерпании N попыток recompose — детерминированный ремонт БЕЗ LLM: компактизация (роль заголовка
   hero→…→h3 + узкие gaps) → при перегрузе разбивка самого многоэлементного блока (list/steps/абзацы) на 2
   слайда с повтором заголовка-якоря. Дословность цела (режем/переносим, verbatim-тест обязателен, зелёный).
   Врезан в `build_deck` (recompose первый → ремонт бэкапом). Доказан БЕСПЛАТНО на купленных спеках
   `.scratch/*-cc07-debug/` → `*-cc08` (meth 16→17 разбивкой, sell 18→18 компактизацией, оба рендерятся).
   Салвейдж `*-cc07` оставлен как эталон «как должно лечь» (Саня).
3. **CC-06 — понимание картинок + раскладка + предпросмотр** — ✅ **DONE, primary пройден** (2026-07-23, код НЕ закоммичен — ждёт команды).
   Ф1 движок: `shot`-рамка (flow/right 360px центр/full, подпись, contain) + `Canvas._check_collision`
   картинка↔текст (bleed исключён). Ф2 `pipeline/vision.py` (пин gemini-2.5-flash, битый→unrecognized без сети).
   Ф3 deck `/plan`+`/render` + `placement.py` (matchConfidence детерминированно: числа 0.9 / тема 0.35-0.7 /
   догадка 0.2). Ф4 backend: миграция `20260721063720` (analysis/pendingLayout/awaiting_layout), двухфазный job
   (фото→план→пауза→layout_preview), `confirm-layout`+`GET layout`, sweep паузу не трогает, vision-кэш.
   Ф5 webapp: LayoutPreview (перестановка/убрать/назначить unplaced) + восстановление после reload.
   E2E: скрин→пауза→reload→confirm→артефакт. Ремонт CC-08 дорос: left-column стратегия (спаны к рамке,
   number не ужимается — перенос цифры запрещён).
   **Primary (реальный polza, ~111₽):** sell-text + 21 реальный скрин (мусорные имена) → vision 21/21 (2.45₽,
   conf 0.9-1.0) → раскладка 6 привязок (2×числа 90%, 2×тема 45%, 2×догадка 20%) + 15 честных unplaced →
   предпросмотр (визуальный лист + таблица) → правка Сани (неправомерные отказы → слайд 8) через НАСТОЯЩИЙ
   `applyLayoutEdits` → рендер БЕСПЛАТНО (пре-пасс ремонтом, 0 LLM) → `sell-cc06.pptx` 18 слайдов, 7 скринов
   в нейтральных рамках. **Rename-пруф:** `фыва_прв_001.png` → тот же слайд «1 132 269 ₽» (90%, по числам);
   потребовался промпт-фикс «копируй имена ПОСИМВОЛЬНО» (LLM галлюцинировал имя по образцу таймстампов —
   первый rename-прогон 36₽ это вскрыл). Артефакты: `.scratch/sell-cc06*` (pptx, contact-sheet,
   layout-preview.jpg, debug-дампы). Лестница: pytest 111, contracts 48, backend 47+28, webapp 45, e2e 5,
   typecheck 0, architecture 174.
   Осталось (вне CC-06): приёмы изображений из методологии (кроп/обесцвечивание/единая ширина), мультискрин
   на слайд, визуальный редактор раскладки.

### Коммиты (2026-07-21, НЕ пушено — ждёт команды Сани)
- `a5517e0` **CC-07** методология (двухфазность/numfmt+₽/дек-чеки/промпты).
- `f0aad30` **CC-08** детерминированный ремонт (`pipeline/repair.py` + build_deck).
- `87cf8fd` **CC-09** вертикальный баланс: растяжка fields в остаток высоты (база 28/кэп 72),
  текст полей small→body, advisory-чек баланса (<55% высоты при ≥3 блоках), промпт (center-шаги,
  запрет пустых слайдов, финал авторскими словами, стена правил→fields-метки),
  `PER_SLIDE_ATTEMPTS 3→2` (стоимостная регрессия: прогон 144₽ → после фикса 69₽).
  Валидировано живым `meth-cc10` (19 слайдов, сам дособрался) — ревью Сани закрыто целиком.
  Номер-якорь шага НЕ пиним (вариативность LLM — ок, решение Сани).
Полный ладдер зелёный: pytest **82**, contracts 48, typecheck 0, backend 40+25, webapp 40, e2e 4,
architecture ✓. Потрачено ~345₽ polza за сессию CC-07..09 (5 прогонов). Артефакты: `.scratch/meth-cc10-*`
(эталон ПОСЛЕ), `sell-cc08-*`, салвейдж-эталоны `*-cc07-*`, планы в `*-debug/plan.json`.

### CC-06 Фаза 0 — уже сделано (код, НЕ пушено, зелёное)
Контракты заморожены: `packages/contracts` — `attachmentAnalysisSchema` + `analysis` (`.nullable().optional()`)
в `attachmentSchema`; блок `shot {source,caption?,region?,height?}` (без colorField — рамка нейтральная) в
`deck.ts` + зеркало в `services/deck/schema/spec.schema.json`; SSE `layout_preview` + `confirmLayoutRequestSchema`
+ статус `awaiting_layout` в `chat.ts`. Тесты: +13 Zod (`attachment.test.ts` новый, `deck.test.ts`, `chat.test.ts`),
+5 pytest (`tests/test_schema.py` — shot проходит jsonschema). Зелёное: contracts 48, pytest 47, typecheck 0.
CC-06 продолжается с **Фазы 1** (движок: `shot` рендер+measure + `_check_collision` картинка↔текст) — ПОСЛЕ CC-07.

---

## Goal (следующая сессия — CC-06)

Научить презентатора **понимать приложенные скриншоты** (не генерировать!) и **раскладывать их по смыслу**
на слайды, чей тезис они доказывают, с **интерактивным предпросмотром** раскладки перед финальной сборкой.

Полное ТЗ: [.scratch/TASK-06-image-understanding.md](../../.scratch/TASK-06-image-understanding.md).
Детальный одобренный план: [tmp/plans/PLAN-CC-06-image-understanding.md](../../tmp/plans/PLAN-CC-06-image-understanding.md)
(6 фаз, 4 развилки закрыты, 3 правки Сани внесены). **Читать оба первым делом.**

Суть: сотрудник кидает скрины с мусорными именами (`IMG_2026.png`, вперемешку). Матчинг по имени негоден.
Агент САМ смотрит картинку (multimodal), понимает что на ней, ставит на слайд-доказательство. Перед `.pptx` —
предпросмотр «скрин A → слайд 6, почему», сотрудник подтверждает/переставляет. Только потом сборка.

---

## ⚠️ Next Action

**СНАЧАЛА CC-07** (методология в композитор) — см. «Очередь задач» ↑ и `.scratch/TASK-07-composer-methodology.md`.
CC-07 — крупная/архитектурная: сначала план + уточняющие вопросы, код после одобрения Сани (как CC-06).

**ПОТОМ CC-06 — с Фазы 1** (Фаза 0 контрактов уже сделана). Правка 1 Сани (блокер входа CC-06):
**до Фазы 6 (primary) взять папку скринов — Alex кладёт в `C:\dev\Dinal_agents\.scratch\shots\`** (мусорные имена —
часть теста, `.gitignore` их в репо не пустит). Текст для primary CC-06 — продающая **ДИНАЛ sell** (18 слайдов),
НЕ ТРАКТ: именно sell содержит скриншоты и гоняет всю цепочку понимания картинок.

Порядок фаз CC-06: 1 движок (`shot`+коллизия) → 2 vision → 3 deck `/plan`+`/render` → 4 backend
(пауза job + миграция) → 5 webapp → 6 E2E+primary. Фаза 0 (контракты) — DONE. Детали в плане.

---

## Закреплённые решения CC-06 (Саня, НЕ переспрашивать)

4 развилки (ответы дословно):
1. **Vision — в начале presenter-job**, кэш в `Attachment.analysis` (повторный прогон не платит). Upload-флоу НЕ трогаем.
2. **Deck-сервис расщепить на `/plan` + `/render`** (stateless), раскладка хранится в backend.
3. **Подтверждение — отдельный эндпоинт + кнопки в webapp** (НЕ парсим свободный текст чата).
4. **Приостановленная раскладка — JSON-поле `Message.pendingLayout`** + статус `awaiting_layout`.

3 правки к плану (внесены):
1. Handoff обязан явно сказать про папку скринов до Фазы 6 (см. Next Action ↑).
2. Коллизия Фазы 1 — **ТОЛЬКО картинка↔текст**, не весь долг движка. Не расползаться.
3. **Vision-модель уже выбрана probe'ом: пин `google/gemini-2.5-flash`** (см. Evidence). Свежей сессии probe НЕ гонять.

Незыблемое: дословность не ослабляем; генерацию картинок НЕ добавляем; дизайн-код не натягиваем на скрин
(он в нейтральной рамке-пруфе); vision/polza в автотестах ЗАПРЕЩЕНЫ (фейки); не пуш без команды.

---

## Что сделано ЭТОЙ сессией (CC-04 + CC-05 + CC-05b) — всё в origin/master

Стартовали с исполнения `PLAN_deck-engine_2026-07-17.md`. Сделали ТРИ задачи, два коммита, запушено.

### CC-04 — генеративный движок (коммит `35919da`)
Заменил шаблонный генератор (клонирование `template.pptx` + `fill_slide`) на генеративный: каждый слайд с нуля
из дизайн-кода, гарантированного ПРОВЕРКАМИ движка (роняют сборку), не промптом.
- **Снёс** (не закомментировал): `src/generator.py`, весь `structurizer/`, `assets/template.pptx`,
  `assets/photos/`, старую `spec.schema.json`, `tests/test_generator.py`, дубли шрифтов.
- **`engine/brand.py`** — порт `.scratch/prototype/brand_v2.py`: пороги в модульные константы, `LINE_BASE=1.2`
  (грабля OOXML lnSpc — не терять!), проверка ВЕРХНЕГО поля (п.1 Сани), `text_width()` для честного воздуха,
  `hero 150` с комментом-расширением брендбука.
- **`engine/render.py`** — спека блоков → Canvas → `.pptx`; резолв цветовых ролей по фону; двухпроходная
  укладка `top/center`; картинки вне потока; авто-логотип на 1/последнем слайде + номер слайда.
- **`pipeline/{extract,clean,config}.py`** — перенос из `structurizer/`. **`pipeline/verbatim.py`** — страж
  дословности (обход дерева блоков). **`pipeline/compose.py`** — LLM-композитор (пин `anthropic/claude-sonnet-4.5`),
  retry с текстом ошибки Canvas в контексте.
- **`packages/contracts/src/deck.ts`** (Zod) + **`schema/spec.schema.json`** (jsonschema Draft 2020-12) — строгий
  контракт блоков (discriminatedUnion по `type`), синхронны, оба принимают замороженные примеры `specs/{trakt,sampler}.json`.
- **`app.py`** — пайплайн `extract→clean→compose→render`, NDJSON `/generate`, `/artifact`, UTF-8 stdout fix сохранён.
- Backend `STAGE_LABELS`: `structurize→compose`, `generate→render`; фейк-deck этапы.
- Дизайн-код = проверки (каждая роняет `CompositionError`, покрыто pytest): нижнее+верхнее поле, воздух ≥45%,
  доминанта ≥2×, ≤2 акцента, переполнение потока.
- Primary: живая колода из `docs/Методология_создания_агентов.docx`, 0 плейсхолдеров, дизайн-код держится.

### CC-05 + CC-05b — качество композитора + пер-слайдовый ретрай + fields + осколки (коммит `5a4b16c`)
**CC-05:**
- Промпт композитора: иерархия внутри слайда, обзорная карта, ритм фонов, «сломай паттерн», сильнейший тезис
  во весь слайд.
- **Пер-слайдовый ретрай** (чинит владеющий слой, не симптом whole-deck): `pipeline/build.py` `build_deck` —
  полный compose → послайдовая проверка в изоляции (`engine/render.validate_slide`, throwaway-презентация) →
  упавший слайд `recompose_slide` пересобирает ОДИН (ошибка Canvas в контексте), **может разбить на 2**
  (сохраняя дословный текст), соседи целы; после N попыток честный `DeckBuildError` с id слайда; `debug_dir`
  дампит `base_spec.json`/`final_spec.json` — чтобы НЕ терять спеку при падении.
- `app.py` — whole-deck retry заменён на `build_deck`.

**CC-05b:**
- **Новый примитив `fields`** (labeled-строки: `{items:[{label,text}]}`, метка eyebrow-ролью приглушённо + текст
  `small`) — для служебных полей шага (Цель/Продукт/Проверка), чтобы не 4 равных абзаца. Контракт (Zod+jsonschema),
  рендер, `measure`, verbatim собирает label и text.
- **`Canvas._check_orphan`** — слайд-осколок (одинокий мелкий блок без заголовка ≥h3 на пустом холсте) роняется.
- Промпт: иерархия шага через `fields`, обзорная карта перед деталями, приоритет split (компактнее → 50/50 → запрет сироты).
- **Тюнинг движка** (калибровка на живом ТРАКТе, в комментах кода): `OVERFLOW_TOLERANCE=12px` (measure — оценка
  Pillow, модель не мыслит в пикселях), `ORPHAN_NO_HEADING_BELOW=28`, `DOMINANCE_REQUIRED_ABOVE=40`.
- **Фикс дословности**: композитор выбрасывал метку «Что делаем» ×10; промпт поправлен — названия полей это слова
  автора. После: пропало 6 слов (маркеры разделов), 0 выдуманных.
- Primary: живой ТРАКТ через `build_deck` end-to-end, 0 осколков, обзорная карта, иерархия шагов — уровень
  прототипа `.scratch/prototype/out/v2/`.

---

## Where We Are (состояние стека, на которое опирается CC-06)

### Стек (из CC-01/02/03, не меняли)
- Монорепо Bun workspaces: `backend` (Hono+Prisma+PostgreSQL), `webapp` (React CSR + TanStack), `website` (Astro),
  `packages/contracts` (Zod, общие клиент/бэкенд).
- DDD-lite: transport→application→domain/ports→infrastructure. `bun run architecture:check` стережёт границы.
- LLM polza.ai: OpenAI-совместимый (`https://polza.ai/api/v1`, Bearer, `usage.cost_rub`), офиц. `openai` SDK.
- SSE: backend `hono/streaming`; webapp сырой fetch+ReadableStream. События `token/stage/notice/artifact/done/error`
  (discriminatedUnion в `packages/contracts/src/chat.ts`).
- Хранилище: S3-совместимый `StorageService` (AWS SDK), локально MinIO (`SPACES_FORCE_PATH_STYLE=true`), presigned.

### Presenter-job (CC-03, CC-06 его РАСШИРЯЕТ — двухфазность)
- `backend/src/modules/chat/application/chat-service.ts`:
  - `startJob(prepared)` → `jobRegistry.start` + `void runJob` (detached — переживает обрыв клиента).
  - `runJob`: `deckClient.generate(deckInput)` стримит этапы → `registry.publish`; на `done` → проверка размера →
    notice для missing_photos → `finalize` → `openArtifact` → `putArtifact` (S3) → `createArtifactAttachment` →
    `completeAssistantMessage` (usage) → publish `artifact` + `done`; `finally registry.finish`.
  - `STAGE_LABELS = {extract, compose, render, finalize}`.
  - `classifyAttachments` (строка ~332): делит вложения на documents/photos по contentType; guard
    `attachment.key.startsWith('attachments/${userId}/')`.
- `application/job-registry.ts`: **in-memory pub/sub**. `start/isRunning/publish/finish/observe`. Переживает обрыв
  КЛИЕНТА, НЕ переживает рестарт backend (zombie-sweep на старте фейлит pending/streaming).
  **CC-06: `awaiting_layout` — НЕ зомби, sweep не должен его фейлить.**
- `infrastructure/deck-client.ts`: `generate` (POST /generate, парс NDJSON) + `openArtifact` (GET /artifact).
  Generic — прокидывает любой `stage`, парсит `done` по полям (`artifact_id,byte_size,slides,usage,missing_photos`).
  **CC-06: добавить `/plan` (без render) + `/render` вызовы.**
- `infrastructure/deck-fake.ts`: детерминированный фейк для тестов (этапы `extract/compose/render` + `done`).
  **CC-06: расширить под `/plan`+`layout_preview`+`/render`.**
- `infrastructure/attachment-storage.ts`: presign upload/download, `putArtifact`.

### Upload вложений (CC-06 НЕ трогает — vision в job, не в upload)
Клиент: presign (`POST` uploads) → PUT прямо в S3 → шлёт message с ключами вложений. `SendMessageAttachment`
= `{key, filename, contentType, byteSize}`. Backend `classifyAttachments` валидирует ключ по `attachments/${userId}/`.

### Prisma (CC-06 добавляет поля + миграция)
`backend/prisma/schema.prisma`:
- `model Attachment` (строка 96): `id/messageId/kind/filename/contentType/byteSize/storageKey/createdAt`.
  **CC-06: + `analysis Json?`** (кэш vision).
- `model Message`: **CC-06: + `pendingLayout Json?`**; `MessageStatus` enum **+= `awaiting_layout`**.
- Правило: НЕ писать migration.sql руками — декларативно в schema.prisma + генератор репо.

### Движок deck (CC-04/05/05b, CC-06 добавляет `shot` + коллизию)
`services/deck/`:
- `engine/brand.py` — примитивы Canvas + проверки (константы: `MIN_AIR=0.45`, `MIN_DOMINANCE=2.0`, `MAX_ACCENTS=2`,
  `DOMINANCE_REQUIRED_ABOVE=40`, `ORPHAN_MAX_OCCUPANCY=0.09`, `ORPHAN_NO_HEADING_BELOW=28`, `OVERFLOW_TOLERANCE=12`,
  `LINE_BASE=1.2`). `Canvas.check()` = bounds/air/dominance/accents/orphan. **CC-06: + `_check_collision` (картинка↔текст) + примитив `shot`.**
- `engine/render.py` — `render(spec,out,photos_dir)`, `validate_slide(...)`, `validate_spec(...)`. Блоки:
  eyebrow/heading/text/number/rule/list/steps/card/fields/image. **CC-06: + `shot`.**
- `pipeline/` — extract/clean/config/verbatim/compose/build. **CC-06: + `vision.py`.**
- `compose_system_prompt.md` — промпт композитора. Схема `schema/spec.schema.json`. Примеры `specs/{trakt,sampler}.json`.
- `app.py` — FastAPI, `/generate`(→build_deck)/`/artifact`/`/health`. **CC-06: расщепить на `/plan`+`/render`.**

---

## What We Tried — грабли и решения ЭТОЙ сессии (дорого переоткрывать)

### Инструмент/окружение
- **`python3` на машине — заглушка без версии.** Использовать `services/deck/.venv/Scripts/python.exe` (Python 3.14.3,
  все либы: pptx/PIL/jsonschema/openai/docx/**pymupdf(fitz)**/fonttools).
- **Рабочая директория bash-тула прыгает** — использовать абсолютные пути или `git -C /c/dev/Dinal_agents`.
- **cp1251 в консоли git-bash** ест кириллицу в `print()` → мусор ИЛИ `UnicodeEncodeError` на `→` (→).
  В скриптах-прогонах ОБЯЗАТЕЛЬНО `sys.stdout.reconfigure(encoding='utf-8', errors='replace')`. Логика при этом
  верна — краказябры только в выводе. app.py уже reconfigure'ит.
- **POSIX-путь `/c/...` ≠ Windows-питон** — питон на Windows не понимает `/c/Users/...`, пиши `C:\Users\...`
  (raw-строка). Иначе файл уходит в `C:\c\Users\...`.

### Рендер/QA (важно для CC-06 контактных листов)
- **Core Sans M НЕ установлен системно** → LibreOffice подставляет широкий шрифт, заголовки переносятся на лишнюю
  строку, body ложно наезжает В ПРЕВЬЮ (сам `.pptx` корректен — `measure()` мерит настоящим шрифтом через Pillow).
  **Решение (сделано, персистентно):** собрал 2 лица «Core Sans M» (Regular←45, Bold←65) через fontTools, поставил
  в `%LOCALAPPDATA%\Microsoft\Windows\Fonts` + HKCU реестр. Теперь LibreOffice рисует честно. **Уже стоит, повторно не надо.**
- **`pdftoppm` на машине НЕТ** — растеризовать PDF через `pymupdf (fitz)` из venv + контактный лист через PIL.
- **soffice**: `C:\Program Files\LibreOffice\program\soffice.exe`. Конвертация: `soffice --headless --convert-to pdf x.pptx`.
- Контактный лист-паттерн: fitz `page.get_pixmap(dpi=46-60)` → PIL montage (cols×rows) → jpg.

### Композиция/движок
- **Композитор пакует длинный заголовок в `hero`** (150px) → переполнение → падение. Фикс промпта: `hero`/`number`
  только 1-3 слова/число; длинный заголовок → display/h1/h2; титул = eyebrow+hero(коротко)+lead.
- **Доминанта ≥2× на КАЖДОМ слайде — слишком строго** для плотных слайдов-читалок (карточки, метка+абзац).
  Калибровка: `DOMINANCE_REQUIRED_ABOVE=40` (иерархия только если есть заголовок ≥h2). eyebrow исключён из доминанты.
- **whole-deck retry хрупок** на 18 слайдах (падение 1 слайда рушит всё) → пер-слайдовый ретрай + **разбивка**
  (recompose может вернуть 1-2 слайда). Корень падений — recompose не умел разбивать; дал разбивку — легло.
- **Микро-перелёты 1-8px** LLM не мог согнать (не мыслит в пикселях) → `OVERFLOW_TOLERANCE=12px` (measure — оценка).
- **Ложный orphan на h3-слайде** (h3=28 считался «не заголовком») → `ORPHAN_NO_HEADING_BELOW=28`.
- **Дословность: композитор дропал метку «Что делаем»** (счёл служебной) — 27 слов. Фикс промпта (названия полей =
  слова автора) → 6 остаточных. Гейт compose возвращает валидную спеку с остатком (толеранс из CC-03, морфология шумит).

### Деньги (polza реальный — НЕ копейки на плотном материале!)
- 7390-символьный docx → ~17-30 слайдов → 60-80k токенов → **~40-62₽ за прогон** (НЕ «копеечно»).
- **Терял деньги + спеку дважды**: (1) баг `str` vs `Path` в старом `_compose_and_render` (крашил ПОСЛЕ compose);
  (2) `build_deck` не сохранял спеку при падении. **Решение: `debug_dir` дампит `base_spec.json` сразу после compose** —
  можно калибровать движок на купленной спеке БЕСПЛАТНО (render — не платный, только compose/recompose платные).
  **Правило на CC-06: сохранять vision-результаты и spec ДО падения, не жечь повторно.**

---

## Evidence & Data — точные значения (не переоткрывать)

### Vision-модель CC-06 (probe `GET /models` уже сделан)
- **Пин классификатора: `google/gemini-2.5-flash`** (мультимодальная, дешёвая, читает числа/подписи).
- Композитор остаётся `anthropic/claude-sonnet-4.5`.
- Эскалация если плохо читает Bitrix-дашборды: `google/gemini-2.5-pro` или `openai/gpt-4o` (одна строка пина).
- Мультимодальные в каталоге polza (на 2026-07-20): `anthropic/claude-sonnet-4.5/4.6/5`, `anthropic/claude-opus-4.8`,
  `google/gemini-2.5-{flash,flash-lite,pro}`, `google/gemini-3.x-*`, `openai/gpt-4o`, `openai/gpt-4.1{,-mini,-nano}`,
  `qwen/qwen3-vl-*` (8b/30b/32b/235b), `baidu/ernie-4.5-vl`. Vision через `chat/completions` с `image_url`
  (base64 data-uri) в контенте — polza поддерживает.

### Движок — константы (`engine/brand.py`)
`SLIDE_W,SLIDE_H=1280,720`; `MARGIN=72`; `GUTTER=20`; `COLUMNS=12`; `EMU_PER_PX=9525`. Типошкала: hero150/display88/
h1 60/h2 40/h3 28/lead24/body20/small16/eyebrow14. Пороги: `MIN_AIR=0.45`, `MIN_DOMINANCE=2.0`, `MAX_ACCENTS=2`,
`DOMINANCE_REQUIRED_ABOVE=40`, `ORPHAN_MAX_OCCUPANCY=0.09`, `ORPHAN_NO_HEADING_BELOW=28`, `OVERFLOW_TOLERANCE=12`,
`LINE_BASE=1.2`. Цвета: SALAT `#72D32C`, GREEN `#1EB519`, GREEN_DARK `#028E37`, CHALK `#F9F4F4`, CHARCOAL `#111C24`,
WHITE `#FFF`, CHALK_LINE `#E8E1E1`. Фон-роли → заливка: dark→CHARCOAL, light→WHITE, chalk→CHALK, accent→GREEN_DARK.

### Контракт спеки (для CC-06 `shot` блока)
Блок = discriminatedUnion по `type`. Общие поля: `col`(0-11), `span`(1-12), `gap`(≥0), `color`(роль). Типы:
eyebrow/heading{role}/text{role,content}/number{role}/rule{width?}/list{role,items}/steps{items:{num,text}}/
card{paras,role?}/fields{items:{label,text}}/image{source,mode:contain|cover,focus?,height?,bleed?,region:flow|right|full}.
Цветовые роли (движок резолвит по фону): strong/body/muted/accent/on-accent. Slide `{bg,anchor:top|center,blocks}`. Deck `{slides}`.
**CC-06 добавляет `shot {source, caption?, region?:right|full|flow, height?}` — нейтральная рамка-пруф** (эталон
`.scratch/sell/sell-sheet.jpg` слайд 04: тонкая рамка справа, скрин contain внутри, текст слайда слева).

### shot_zone эталон (`.scratch/sell/`)
`sell-sheet.jpg` слайд 04 (04/05): тёмный слайд, слева eyebrow `02 · ОТКАЗЫ · РЕЗУЛЬТАТ` + hero-число `1 132 269 ₽` +
body, СПРАВА нейтральная тонкая рамка-контур со скрином внутри и подписью `[ скриншот: дашборд «Реанимировано» — …]`.
Рамка НЕ в бренд-цветах (чужая картинка живёт в своей зоне). Слайд 01 — тот самый долг: логотип `динал` наезжает на
body-текст (коллизия, CC-06 ловит картинка↔текст, полный долг — отдельно).

### Артефакты сессии (в `.scratch/`, gitignored — для просмотра, НЕ в индексе)
- `meth-live-contact-sheet.jpg` + `meth-live.pptx` — CC-04 живая колода (18 слайдов, есть осколки).
- `meth-cc05-contact-sheet.jpg` — CC-05 (24 слайда, осколки-фрагменты).
- `meth-cc05b-contact-sheet.jpg` + `meth-cc05b.pptx` — CC-05b финал (17 слайдов, 0 осколков, обзорная карта, fields).

### Стоимость сессии (реальный polza)
CC-04 primary ~62₽ (+ потерянные прогоны из-за багов). CC-05 ~48₽. CC-05b: упавший прогон 41₽ + финал 28₽.
GET /models — бесплатно.

---

## Env / секреты / запуск

- **Секреты:** `POLZA_API_KEY` (36 симв, `pza_…`) в `.env` (backend) и `services/deck/.env` (deck). НЕ коммитить
  (оба gitignored, проверено), НЕ печатать. `POLZA_MODEL`/`POLZA_BASE_URL` опц. переопределения.
- **Фейки тестов:** `CHAT_LLM_FAKE=true`, `DECK_FAKE=…`. Схема хочет строку 'true'/'false', не '1'.
- **E2E:** `E2E_BACKEND_PORT=43862` (порт 53862 занят Telegram — НЕ убивать). `bunx playwright install chromium`
  если нет (chromium-1217 стоит).
- **MinIO:** `docker compose up -d minio createbuckets`; `SPACES_FORCE_PATH_STYLE=true` обязателен. Postgres_test и
  MinIO контейнеры поднимаются docker-compose.
- **Deck venv:** `services/deck/.venv/Scripts/python.exe` (3.14.3). **soffice/шрифты** — см. What We Tried.
- **Порт deck:** `DECK_PORT` (по умолч. 8787), localhost.

## Command Ladder (из корня репо)
`bun run typecheck` · `bun run test:contracts` · `bun run test:backend` (нужны postgres_test+MinIO) ·
`bun run test:webapp` · `E2E_BACKEND_PORT=43862 bun run e2e:webapp` (chromium) · `bun run architecture:check` ·
`services/deck/.venv/Scripts/python.exe -m pytest services/deck/tests -q`. Питон-синтаксис: `... -m py_compile file.py`.
На конец сессии всё зелёное: pytest 42, typecheck 0, contracts 35, backend 25, webapp 40, e2e 4, architecture ✓.

## Decision Log — инструкции Сани этой сессии (дословно, что закреплено)
- Стиль: обращаться «Саня», неформально, не yes-man (спорить если неправ).
- CC-04: «Фазу 0 не начинай, будет дополнение» → дал 3 добавления (верхнее поле, ошибка Canvas в retry-контекст,
  verbatim обход дерева в Фазе 3). «Оставь калибровку доминанты, коммент что откалибрована на живом ТРАКТе».
  «Закоммить CC-04… Не пушить» → потом отдельно пуш.
- CC-05: «Промпт-качество и пер-слайдовый ретрай оформлю как CC-05».
- CC-05b: «убрать осколки… fields-примитив разрешаю (тот случай когда для иерархии нужен примитив)».
  «Коммит CC-05+05b — после моего просмотра, одним feat». → одобрил, закоммичено `5a4b16c`, запушено.
- CC-06: 4 развилки отвечены (vision в job / deck /plan+/render / эндпоинт+кнопки / Message.pendingLayout).
  3 правки (папка скринов до Фазы 6 / коллизия только картинка↔текст / записать vision-модель).
- Общее: примерно каждый крупный прогон — реальный polza с разрешения; спеку/деньги не терять; артефакты в `.scratch`.

---

## Open Questions / на будущее (не блокеры)
- **Папка скринов** для primary — запросить у Alex (блокер Фазы 6, см. Next Action).
- **Известный долг движка (НЕ CC-06):** полные коллизии всех блоков + авто-размер контейнеров под текст
  (кнопка/логотип наехали в demo `.scratch/sell` слайд 01). CC-06 закрывает только картинка↔текст.
- Мультискрин на слайд, визуальный редактор раскладки, калибровка порогов на не-ТРАКТ материале (таблицы/финансы).
- Источник изображений (генерация запрещена, только приложенные) — по-прежнему вне скоупа.

## Self-check (валидация handoff)
- ✔ Goal, Next Action, 4 развилки + 3 правки CC-06, план-ссылка.
- ✔ Что сделано (CC-04/05/05b) с файлами/константами/коммитами; всё запушено.
- ✔ Where We Are: job-flow, upload, JobRegistry, Prisma, движок — точки, которые CC-06 расширяет, помечены.
- ✔ What We Tried: окружение (python3/cp1251/POSIX-путь), рендер (шрифт/pdftoppm/soffice), композиция, деньги.
- ✔ Evidence: vision-модель (probe сделан), константы движка, контракт, shot-эталон, артефакты, стоимость.
- ✔ Env/секреты/лестница/Decision Log.

## Next Action (повтор)
Читать `.scratch/TASK-06-image-understanding.md` + `tmp/plans/PLAN-CC-06-image-understanding.md`. Начать **Фазу 0**
(контракты: `Attachment.analysis`, блок `shot`, SSE `layout_preview`, `confirm-layout`, статус `awaiting_layout`).
Параллельно — **запросить у Alex папку скринов** (блокер Фазы 6). Vision-модель уже выбрана: `google/gemini-2.5-flash`.

---

## Session Closed
**Closed at:** 2026-07-20
**Commit:** 10f66e0
**Session status:** Handed off to next session (CC-06)
