# deck-service — генератор презентаций ДИНАЛ

Внутренний Python-сервис: принимает текст сотрудника (+ фото), собирает `.pptx`
по брендовому шаблону ДИНАЛа (`python-pptx`, клонирование слайдов-примеров) и
отдаёт его backend'у. **Слушает только localhost, наружу не торчит, авторизации
сотрудников внутри нет** — ходит сюда только backend монорепо.

Перенесён из `Presentation_Dinal` (копия, исходный репозиторий — архив). Supabase
вырезан: хранение — забота backend'а (S3/MinIO). Пайплайн `extract → clean →
structurize(polza) → generator` не переписывался.

## Запуск локально (Windows / Linux / macOS)

```bash
cd services/deck
python -m venv .venv
# Windows:  .venv\Scripts\pip install -r requirements.txt
# *nix:     .venv/bin/pip install -r requirements.txt
pip install -r requirements.txt

cp .env.example .env          # впиши POLZA_API_KEY (свой ключ структуризатора)

# запуск (по умолчанию 127.0.0.1:8787):
python app.py
# либо: uvicorn app:app --host 127.0.0.1 --port 8787
```

Backend ходит на `DECK_SERVICE_URL` (по умолчанию `http://127.0.0.1:8787`).
Требуется **Python 3.12+** (проверено на 3.14). Для генерации LibreOffice НЕ нужен
(он только для QA-рендера глазами).

## API

- `GET /health` → `{ok, template}`.
- `POST /generate` (JSON) → **NDJSON-стрим**:
  ```json
  { "document": {"url":"<presigned GET>","filename":"brief.docx"},
    "text": "...",                         // ровно одно из document|text
    "photos": [{"url":"<presigned GET>","filename":"фото1.jpg"}],
    "mode": "live" }
  ```
  Ответ построчно: `{"stage":"extract"}` → `{"stage":"structurize"}` →
  `{"stage":"generate"}` → `{"done":true,"artifact_id","byte_size","slides",
  "usage":{prompt_tokens,completion_tokens,cost_rub},"missing_photos":[...]}`.
  document/photos качаются по presigned URL **по filename** — так матчинг маркеров
  `[фото: имя]` к файлам по basename остаётся неизменным.
- `GET /artifact/{id}` → сырой `.pptx` (`FileResponse`), удаляется сразу после отдачи.
  Брошенные (backend не пришёл) подметаются по TTL (`DECK_ARTIFACT_TTL_SECONDS`, деф. 1 час).

## Тесты

```bash
pip install pytest
python -m pytest tests -q
```
`tests/test_generator.py` — оффлайн-сборка `.pptx` из `tests/fixtures/spec_demo.json`
(без polza), проверяет число слайдов. Тяжёлый рендер-QA — глазами (см. `CLAUDE.md`).

## Правки генератора

Перед изменением генератора читай **`CLAUDE.md`** рядом — там набитые грабли
фирменной вёрстки (фон слайда, формат текста, rId картинок, невстроенные шрифты).
Шрифты Core Sans M лежат в `assets/fonts/` (нужны автофиту на любой ОС).
