# PLAN — Генеративный движок презентатора (CC-04)

**Date:** 2026-07-17
**Status:** PLANNED
**Bead(s):** none (bd unavailable)
**Epic:** серия CC (CC-01 bootstrap → CC-02 chat → CC-03 presenter → **CC-04 deck-engine**)
**Chain:** `dinal-cc04` seq `1`
**Context:** См. `HANDOFF_deck-engine_2026-07-17.md` (данные сессии, ошибки, точные значения) и
детальный пофазовый план `tmp/plans/PLAN-CC-04-deck-engine.md` (7 фаз с реализацией). ТЗ:
`.scratch/TASK-04-deck-engine.md`.

---

## Problem Statement

Старый презентатор (CC-03) клонирует слайды из `template.pptx` и впихивает контент в именованные боксы 10
фиксированных макетов. «Шаг метода» с 4 полями не ложится ни в один бланк → структуризатор кладёт в
ближайший → полупустые слайды с проступающими плейсхолдерами («КИКЕР РАЗДЕЛА», «Лид-абзац»). Это не баг
заполнения, а принципиальная негодность шаблонного подхода. Нужен **генеративный движок**: каждый слайд
рисуется с нуля из дизайн-кода ДИНАЛа, дизайн-код гарантируется **проверками движка, роняющими сборку**
(а не промптом), текст сотрудника — дословно, изображения агент не генерирует. Прототип готов и просмотрен
глазами (`.scratch/prototype/`, целевой рендер `out/v2/contact-sheet-v2.jpg`) — его портируем.

## Key Findings

- **Шаблоны негодны принципиально** — плейсхолдер-блид это следствие подхода, не заполнения. → drives Фаза 0 (снос).
- **Дизайн-код нельзя оставлять промптом** — модель обойдёт. Прототип доказал: проверки Canvas (`assert_fits`,
  `_check_accents`, `_check_bounds`) роняют нарушения физически. → drives Фаза 2 (движок+тесты).
- **`LINE_BASE=1.2` критичен** — OOXML `lnSpc` считается от одинарного интервала (≈1.2 кегля), без множителя
  замер занижает высоту на 20% и блоки наезжают. → drives Фаза 0 (перенос measure) + Фаза 2 (Flow).
- **Пороги (air 0.45 / dominance 2.0 / accents 2)** в прототипе — class-атрибуты; калибровка на плотных
  материалах неизбежна. → выносим в константы модуля (Фаза 0).
- **`hero 150` — согласованное расширение брендбука** (потолок 88); дальше дизайн-кода без спроса не выходить. → Фаза 0 (коммент).
- **Транспорт deck↔backend (NDJSON + /artifact GET) переживает разворот** — меняется только набор stage и payload. → Фаза 4 (минимум).
- **Job-агент/presigned/attachments/usage CC-03 не трогаем** — сантехника цела. → сокращает Фазу 4.
- **UTF-8 stdout fix в `app.py` сохранить** — реальный баг Windows cp1251, Саня велел оставить. → Фаза 0/3.

Полные данные, RGB-токены, грабли python-pptx, NDJSON-форма, deletion-list — в handoff (Evidence & Data).

## Anti-Goals (What NOT To Do)

- ❌ Не редактировать прототип `.scratch/prototype/` — референс, переносишь, не правишь на месте.
- ❌ Не добавлять генерацию изображений (Flux/Nano Banana). Только фото сотрудника (contain/cover).
- ❌ Не оставлять дизайн-код пожеланием промпта — только проверки движка, роняющие сборку.
- ❌ Не менять транспорт deck↔backend и сантехнику CC-03 (job/presigned/attachments) — только payload/stage.
- ❌ Не коммитить `.env`/`services/deck/.env` (реальный `POLZA_API_KEY`). Реальный polza/deck в автотестах запрещены.
- ❌ Не пушить без явной команды Сани. Не выходить за дизайн-код дальше `hero 150` без спроса.

## Plan

Детальная реализация каждой фазы — в `tmp/plans/PLAN-CC-04-deck-engine.md`. Ниже — контур с целями,
обоснованием, файлами и валидацией. Порядок 0→6 последовательный.

### Фаза 0 — Снос старого + перенос движка

**Goal:** Убрать шаблонный код; поднять движок ДИНАЛа в `services/deck/engine/`.
**Why:** Плейсхолдер-блид неисправим в шаблонной модели; движок из прототипа уже доказан рендером.

- Удалить: `src/generator.py`, `structurizer/{structurize,pipeline}.py`, `structurizer_system_prompt.md`,
  старый `schema/spec.schema.json`, `assets/template.pptx`, `assets/photos/`, `tests/test_generator.py`,
  `tests/fixtures/spec_demo.json` (полный список — handoff, «что удаляется»). Не комментировать — удалять.
- Портировать `.scratch/prototype/brand_v2.py` → `engine/brand.py`: пороги `MIN_AIR=0.45`/`MIN_DOMINANCE=2.0`/
  `MAX_ACCENTS=2` на уровень модуля (именованные константы); `_FONT_DIR`→`engine/fonts`; `ASSETS`→`engine/assets`;
  **сохранить `LINE_BASE=1.2`**; коммент про `hero 150` как согласованное расширение брендбука. Кроссплатформенно.
- Логотипы `logo_{color,black,white}.png` → `engine/assets`. Core Sans M `.otf` → `engine/fonts`.
- Перенести `extract/clean/config.py` → `pipeline/`. **Вынуть страж дословности из `structurize.py` →
  `pipeline/verbatim.py` ДО удаления** (иначе потеряется).

**Files:** новые `engine/brand.py`, `engine/fonts/`, `engine/assets/`, `pipeline/{extract,clean,config,verbatim}.py`; удаляемые — выше.
**Validates:** `python3 -c "import engine.brand"` ок; `python3 -m py_compile` перенесённых файлов.
**Rollback:** файлы под git (CC-03 в `8ff6d81`) — `git checkout services/deck` вернёт старый пайплайн.

### Фаза 1 — Контракт спеки (Zod + jsonschema) + примеры

**Goal:** Единый строгий контракт блоков, парсимый Zod (TS) и jsonschema (Python).
**Why:** Композитор и движок должны говорить на одном языке; строгость (`additionalProperties:false`) ловит дрейф.

- `packages/contracts/src/deck.ts`: Zod `Deck`/`Slide`/`Block` (discriminatedUnion по `type`; типы блоков —
  handoff «Порядок блоков»). Экспорт схем+типов. Тесты parse/reject.
- `services/deck/schema/spec.schema.json`: та же схема JSON Schema Draft 2020-12, строгая.
- `specs/trakt.json` + 1-2 примера по мотивам `compose_trakt_v2.py` (все 4 фона bg, steps, bleed-image).

**Files:** `packages/contracts/src/deck.ts` (+индекс/тест), `services/deck/schema/spec.schema.json`, `services/deck/specs/*.json`.
**Validates:** `bun run test:contracts`; jsonschema валидирует замороженные примеры.
**Rollback:** удалить `deck.ts`+схему; старый контракт уже снят в Фазе 0 (изолированно).

### Фаза 2 — Рендерер + Python-тесты движка (ГЛАВНАЯ страховка)

**Goal:** Спека блоков → `.pptx` через Canvas; каждое правило дизайн-кода роняет сборку и покрыто тестом.
**Why:** Это ядро «дизайн-код = код». Тесты — доказательство ТЗ п.2 (нарушение роняет с внятной ошибкой).

- `engine/render.py`: `render(spec, out_path, photos_dir) -> {slides, missing_photos}`. Валидация спеки
  jsonschema на входе. Пер-слайд: фон → Canvas → bleed/region-картинки вне потока → **двухпроходный Flow**
  (мерить высоты+gap, `anchor` top/center → стартовый y) → блоки по типам через Canvas-методы → `slide_number`
  → `c.check()` (роняет `CompositionError` с правилом и величиной нарушения).
- Резолв цветовых ролей (`strong/body/muted/accent/on-accent`) по `bg` — движок, не LLM.
- Python-тесты (`tests/test_engine.py`, `test_render.py`): на КАЖДОЕ правило нарушение → падение (нет
  доминанты; >2 акцентов; вылет за поля; воздух <45%; переполнение потока). Плюс: валидная спека собирает
  `.pptx` с ожидаемым числом слайдов; `trakt.json` собирается без ошибок.

**Files:** `services/deck/engine/render.py`, `services/deck/tests/test_engine.py`, `tests/test_render.py`.
**Validates:** `pytest services/deck/tests` — все правила ловятся, валидная спека собирается.
**Rollback:** `render.py` изолирован; откат = удалить, движок (Фаза 0) остаётся.

### Фаза 3 — Композитор + пайплайн

**Goal:** LLM раскладывает дословный текст в спеку блоков; движок собирает; провал check → ретрай композитора.
**Why:** Композитор — РЕЖИССЁР (доминанта/воздух/ритм/разбивка), не переписчик. Verbatim-страж + retry гарантируют слова автора.

- `compose_system_prompt.md`: первый абзац — незыблемая дословность; далее режиссура (размер=важность, воздух,
  один акцент, одна мысль), дублирующая проверки движка; разрешить разбивку на слайды и разумную плотность
  (слушать явные просьбы плотнее/свободнее); запрет выдумывать факты/картинки/формулировки.
- `pipeline/compose.py`: `compose(text, photos, mode, prior_error?, usage_out) -> spec`. polza (openai SDK,
  пин `anthropic/claude-sonnet-4.5`, temp низкая, system=промпт+схема). Внутр. retry: невалидный JSON/схема/
  verbatim-missing → повтор с ошибкой (2 попытки). usage аккумулировать (как CC-03).
- `pipeline/verbatim.py`: страж «слова автора не теряются» — `missing = author_words − spec_words`; непусто →
  ошибка стражу (в retry). Eyebrow/структурные метки не обязаны быть словами автора.
- `app.py` `/generate`: `extract → clean → compose → render`. **Внешний retry на `CompositionError`** → назад
  в compose (2 попытки), потом error-строка NDJSON. Этапы: `extract`→`compose`→`render`. Сохранить UTF-8 fix.

**Files:** `services/deck/compose_system_prompt.md`, `pipeline/compose.py`, `pipeline/verbatim.py`, `app.py`.
**Validates:** ручной `curl`-probe (в Фазе 6, реальный ключ — один дешёвый прогон); verbatim-тест (Фаза 5).
**Rollback:** вернуть `app.py` к `extract→clean→structurize→generate` невозможно (структуризатор удалён) —
  откат всей фичи = `git checkout services/deck` к `8ff6d81`.

### Фаза 4 — Backend (минимум)

**Goal:** Обновить только стык с deck; сантехника CC-03 неизменна.
**Why:** Разворот backend не требует — job/presigned/attachments/usage/notice/abort целы.

- `STAGE_LABELS` (`chat-service.ts`): `compose`→«Компоную», `render`→«Собираю колоду» (+`extract`/`finalize`).
  `structurize` больше не эмитится.
- `DeckClient` payload/парсинг — как CC-03 (deck принимает text/document/photos, отдаёт NDJSON+artifact). Не менять транспорт.
- Обновить фейк-deck в тестах: слать этапы нового набора (compose/render).

**Files:** `backend/src/modules/chat/application/chat-service.ts`, тестовый фейк-deck.
**Validates:** `bun run typecheck`; integration (Фаза 5).
**Rollback:** правка STAGE_LABELS точечная — вернуть строки.

### Фаза 5 — Тесты (авто; реальный polza/deck ЗАПРЕЩЕНЫ)

**Goal:** Зелёная сеть на всех границах на фейках.
**Why:** Правило CC-02/03 держится; фейки покрывают контракт/job/движок/verbatim.

- Contract: новая Zod-схема (Фаза 1). Backend integration: job на фейк-deck по новому контракту (этапы
  compose/render), артефакт+usage сохранены, обрыв не отменяет, падение deck→failed+retry. Python: движок
  (Фаза 2)+verbatim (страж ловит переписанный текст). Webapp: прогнать существующие (этапы — просто строки).

**Files:** тесты в `packages/contracts`, `backend/…/chat`, `services/deck/tests`.
**Validates:** `test:contracts`, `test:backend`, `test:webapp`, `pytest services/deck/tests` — все зелёные.
**Rollback:** тесты аддитивны.

### Фаза 6 — E2E + валидация + primary signal

**Goal:** Полная лестница зелёная + живая колода просмотрена глазами.
**Why:** Primary signal — реальная колода по дизайн-коду без плейсхолдеров (ТЗ acceptance).

- E2E (фейки): чат с презентатором → артефакт → скачивание (как CC-03).
- Лестница: `typecheck`, `test:contracts`, `test:backend`, `test:webapp`, `E2E_BACKEND_PORT=43862 e2e:webapp`,
  `architecture:check`, `pytest`.
- **Primary (реальный ключ):** `Методология_создания_агентов.docx` → новый движок → `soffice --headless
  --convert-to pdf` → `pdftoppm -jpeg -r 110` → **смотреть глазами**: дизайн-код (фон/Core Sans M/6 цветов/
  сетка), доминанта видна, воздух, дословный текст, НЕТ плейсхолдеров. Контактный лист + скриншот 1 слайда — в отчёт.
- **Живой перегруз (ТЗ п.2):** спека, роняющая check → показать внятную ошибку.

**Files:** E2E-спека webapp (если новая), отчёт.
**Validates:** вся лестница + глазами. `usage.cost_rub` записан в Message.
**Rollback:** фича целиком — `git checkout services/deck backend packages/contracts` к `8ff6d81`.

## Dependencies & Order

- Строго 0→6. Фаза 0 (движок) и Фаза 1 (контракт) — фундамент, можно почти параллельно, но 0 первой (verbatim-вынос).
- Рендерер (2) до композитора (3) — композитор целится в готовый движок и проверки.
- Backend (4) после того как deck отдаёт новые этапы (3).
- Probe compose (реальный ключ, дешёвый) — вручную перед primary в Фазе 6.

## Risks & Mitigations

- **Двухпроходный center-anchor** (вероятно): мерить высоты до размещения, клампить при переполнении, покрыть тестом (Фаза 2).
- **Композитор мельчит вместо разбивки** (средне): проверки движка ловят (dominance/air), retry возвращает ошибку, промпт объясняет «не влезло = следующий слайд».
- **Verbatim vs eyebrow** (низко): страж проверяет только missing-слова контента; фабрикация структурных меток разрешена, промпт запрещает выдумывать контент.
- **Калибровка порогов на плотных материалах** (позже): вынесены в константы модуля — одна правка; отметить в отчёте как будущее.
- **LibreOffice подменяет шрифт** (известно): фит-проверке в превью не доверять; ширину мерить настоящим Core Sans M через `measure()`.

## Success Criteria

- **Minimum:** движок собирает валидную спеку в `.pptx`; каждое правило дизайн-кода роняет сборку (доказано pytest); контракт парсится Zod+jsonschema; вся авто-лестница зелёная на фейках.
- **Full:** живой прогон `Методология…docx` даёт колоду с соблюдённым дизайн-кодом, видимой доминантой, воздухом, дословным текстом, БЕЗ плейсхолдеров (просмотрено глазами, контактный лист в отчёте); `usage.cost_rub` в Message; старый шаблонный код удалён (не закомментирован); живой перегруз показывает внятную ошибку.

## Quick Start

```bash
# Восстановить контекст
cat plans/handoffs/HANDOFF_deck-engine_2026-07-17.md
cat tmp/plans/PLAN-CC-04-deck-engine.md
cat .scratch/TASK-04-deck-engine.md

# Ключевые исходники перед стартом (читать первыми)
#   .scratch/prototype/brand_v2.py           — движок для порта (целиком)
#   .scratch/prototype/compose_trakt_v2.py   — словарь спеки (референс)
#   services/deck/app.py                     — текущий пайплайн (переписывается; UTF-8 fix сохранить)
#   services/deck/CLAUDE.md                  — грабли python-pptx
#   backend/src/modules/chat/application/chat-service.ts  — STAGE_LABELS, job-диспетч

# Проверить стартовое состояние (до правок)
git status -s
python3 -m py_compile services/deck/app.py

# Первое конкретное действие Фазы 0:
#   1) удалить шаблонный код (см. deletion-list в handoff), не комментируя
#   2) mkdir services/deck/engine && портировать brand_v2.py → engine/brand.py
#      (пороги → КОНСТАНТЫ МОДУЛЯ, сохранить LINE_BASE=1.2, коммент про hero 150, кроссплатформенно)
#   3) вынуть verbatim-страж из structurize.py → pipeline/verbatim.py ДО удаления structurize.py
#   4) python3 -c "import engine.brand"  # зелёный импорт = Фаза 0 готова
```
