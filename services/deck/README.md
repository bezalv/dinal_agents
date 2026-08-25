# deck-service — генератор презентаций ДИНАЛ

Внутренний Python-сервис: принимает текст сотрудника (+ фото), собирает `.pptx`
по дизайн-коду ДИНАЛа и отдаёт его backend'у. **Слушает только localhost, наружу не
торчит, авторизации сотрудников внутри нет** — ходит сюда только backend монорепо.

Шаблон не клонируется: каждый слайд верстается с нуля. Модель отвечает за СМЫСЛ (как
порезать текст, каким блоком выразить мысль, где акцент), движок — за ФОРМУ (кегли,
сетка, ритм фонов, раскладка). Путь сборки:

    extract → clean → plan+compose (polza) → форма/архетипы → вёрстка в Chromium → .pptx

Вёрстка идёт в браузере (`engine/html` → Playwright → `engine/webrender`): геометрия
снимается с реального DOM, по ней же строится .pptx, поэтому проверенное и собранное —
одно и то же. `engine/measure` — CPU-модель геометрии для шагов подготовки (какой кегль
выбрать, какой архетип подойдёт); .pptx она не собирает.

## Запуск локально (Windows / Linux / macOS)

```bash
cd services/deck
python -m venv .venv
# Windows:  .venv\Scripts\pip install -r requirements.txt
# *nix:     .venv/bin/pip install -r requirements.txt
pip install -r requirements.txt

# браузер для вёрстки — обязателен, без него сборка падает уже после работы модели:
# Windows:  .venv\Scripts\python.exe -m playwright install chromium
# *nix:     .venv/bin/python -m playwright install chromium

cp .env.example .env          # впиши POLZA_API_KEY (свой ключ структуризатора)

# запуск (по умолчанию 127.0.0.1:8787):
python app.py
# либо: uvicorn app:app --host 127.0.0.1 --port 8787
```

Backend ходит на `DECK_SERVICE_URL` (по умолчанию `http://127.0.0.1:8787`).
Требуется **Python 3.12+** (проверено на 3.14) и **Chromium** (ставится командой выше;
в проде он должен быть в образе). LibreOffice нужен только для QA-рендера глазами.
Проверить готовность целиком: `bun run doctor` из корня репозитория.

## API

- `GET /health` → `{ok, template}`.
- `POST /generate` (JSON) → **NDJSON-стрим**:
  ```json
  { "document": {"url":"<presigned GET>","filename":"brief.docx"},
    "text": "...",                         // ровно одно из document|text
    "photos": [{"url":"<presigned GET>","filename":"фото1.jpg"}],
    "mode": "live" }
  ```
  Ответ построчно: `{"stage":"extract"}` → `{"stage":"compose"}` →
  `{"stage":"render"}` → `{"done":true,"artifact_id","byte_size","slides",
  "usage":{prompt_tokens,completion_tokens,cost_rub},"missing_photos":[...]}`.
  document/photos качаются по presigned URL **по filename** — так матчинг маркеров
  `[фото: имя]` к файлам по basename остаётся неизменным.
- `POST /plan` → NDJSON: разбор фото (vision) + спека + раскладка картинок на
  подтверждение сотрудником. Рендера здесь нет.
- `POST /render` → NDJSON: подтверждённая сотрудником спека → `.pptx`. Слайд, не
  влезающий в дизайн-код, чинится бесплатно (перебор раскладок, ремонт) и лишь потом
  уходит на платную пересборку к модели.
- `GET /artifact/{id}` → сырой `.pptx` (`FileResponse`), удаляется сразу после отдачи.
  Брошенные (backend не пришёл) подметаются по TTL (`DECK_ARTIFACT_TTL_SECONDS`, деф. 1 час).

## Тесты

```bash
pip install pytest
python -m pytest tests -q
```
Тесты идут без polza: сборка гоняется из сохранённых спек. Часть из них поднимает
Chromium (`test_webpath.py`, `test_render.py`, `test_shot.py`) — без установленного
браузера они падают. Тяжёлый рендер-QA — глазами (см. `CLAUDE.md`).

## Правки генератора

Перед изменением генератора читай **`CLAUDE.md`** рядом — там набитые грабли
фирменной вёрстки (фон слайда, формат текста, rId картинок, невстроенные шрифты).
Шрифты Core Sans M лежат в `assets/fonts/` (нужны автофиту на любой ОС).
