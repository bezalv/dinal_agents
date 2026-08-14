#!/usr/bin/env python3
"""
Сборка колоды с ПЕР-СЛАЙДОВЫМ ретраем (CC-05).

Прошлая механика (CC-04) роняла рендер всей колоды при провале ОДНОГО слайда и
рекомпоновывала весь дек — на длинных колодах это лотерея (перепаковка одного слайда
двигала другой). Слайды независимы по вертикали (каждый — свой холст), поэтому чиним
владеющий слой: полный compose один раз, затем послайдовая проверка; упавший слайд
пересобирается В ИЗОЛЯЦИИ (`recompose_slide`, текст ошибки Canvas в контексте), соседние
не трогаются. После N неудач по слайду — честный `DeckBuildError` с указанием слайда.
"""
import json
from pathlib import Path

from engine.brand import CompositionError
from engine.render import render, validate_slide, validate_spec

from .archetype import assign_archetypes
from .form import apply_form
from .compose import compose, plan_outline, recompose_slide
from .numfmt import format_numbers_in_slides, format_numbers_in_spec
from .repair import RepairFailed, repair_slide

# Лимит ДОРОГИХ LLM-пересборок на ОДИН слайд перед детерминированным ремонтом (CC-08).
# Ремонт — надёжный бесплатный бэкап, поэтому 3 платные попытки избыточны: 2 «умных» захода
# LLM, дальше чинит движок. Урезано с 3 после стоимостной регрессии (recompose жёг токены).
PER_SLIDE_ATTEMPTS = 2


class DeckBuildError(Exception):
    """Слайд не удалось разложить в дизайн-код за отведённые попытки."""


def _deck_context(slides):
    """Короткий конспект колоды для промпта пересборки — чтобы слайд не выпал из ритма."""
    lines = []
    for i, s in enumerate(slides, 1):
        head = ""
        for b in s["blocks"]:
            if b["type"] in ("heading", "number"):
                head = b.get("text", "")
                break
            if b["type"] == "eyebrow" and not head:
                head = b.get("text", "")
        lines.append(f"{i}. фон {s.get('bg', 'light')} — {head[:40]}")
    return "\n".join(lines)


def _dump(debug_dir, name, obj):
    if debug_dir:
        Path(debug_dir, name).write_text(
            json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8"
        )


def compose_spec(cleaned, photo_names, mode, usage, debug_dir=None, shot_analyses=None,
                 photos_dir=None):
    """Фазы A+B композитора -> отформатированная валидная спека (БЕЗ рендера).

    Вынесено из build_deck для CC-06: `/plan` собирает спеку и раскладку скринов,
    рендер идёт ПОЗЖЕ отдельным шагом после подтверждения сотрудником.
    """
    # Фаза A (CC-07) — нарратив ДО вёрстки: план заголовков+типов. Деградация: если план
    # не удался, НЕ теряем весь job — верстаем однофазно (outline=None), как до CC-07.
    outline = None
    try:
        outline = plan_outline(cleaned, mode=mode, usage_out=usage)
        _dump(debug_dir, "plan.json", outline)
    except Exception as exc:  # noqa: BLE001 — Фаза A необязательна, деградируем осознанно
        print(f"[build] Фаза A (план) не удалась, верстаю однофазно: {exc}")

    # Фаза B — вёрстка по плану (или однофазно при outline=None).
    spec = compose(cleaned, photos=photo_names, mode=mode, usage_out=usage, outline=outline,
                   shot_analyses=shot_analyses)
    _dump(debug_dir, "base_spec.json", spec)  # сохранить ДО валидации — не потерять при падении
    spec = prepare_spec(spec, photos_dir, debug_dir)
    validate_spec(spec)  # схема всей колоды — один раз
    return spec


def prepare_spec(spec, photos_dir=None, debug_dir=None):
    """Сырая спека композитора -> спека, готовая к рендеру: числа, форма, архетипы.

    ОБЯЗАТЕЛЬНЫЙ шаг для ЛЮБОГО пути к рендеру, а не только для сквозной сборки. После
    CC-13 Ф2 модель не присылает `role` — кегли назначает движок, — поэтому спека без
    этого шага физически неполна. Путь `/render` (подтверждённая сотрудником раскладка)
    его пропускал и падал с `KeyError: 'role'` на живой колоде из восемнадцати слайдов:
    сборка доходила до конца планирования, тратила деньги и обрывалась у самой цели.

    Шаги идемпотентны — повторный вызов на уже подготовленной спеке ничего не меняет.
    """
    # Типографика чисел (CC-07) ДО валидации/рендера: движковые чеки видят финальный текст
    # и его ширину. Цифры вне сверки дословности — страж не задет (см. numfmt / test_numfmt).
    spec = format_numbers_in_spec(spec)

    # ФОРМА (CC-13 Ф2): кегли, ритм фонов и сетка — решение ДВИЖКА, не модели. Шаг стоит
    # до архетипов, потому что выбор архетипа читает роли (кегль KPI, потолок заголовка).
    # `taken` — сколько полей формы модель прислала по старой привычке: прямая метрика
    # того, усвоен ли новый контракт промптом.
    spec, taken = apply_form(spec, photos_dir or ".")
    if any(taken.values()):
        print(f"[form] модель прислала поля формы (движок их не читает): "
              f"{ {k: v for k, v in taken.items() if v} }")
    _dump(debug_dir, "form_taken.json", taken)

    # Композиционные архетипы (CC-12 Ф4) — ПОСЛЕ типографики: выбор смотрит на финальный
    # текст и его реальную ширину. Каждый кандидат проверяется движком локально, поэтому
    # шаг бесплатный и не может ухудшить слайд: не легло — остаётся сегодняшний поток.
    spec, choices = assign_archetypes(spec, photos_dir=photos_dir or ".")
    _dump(debug_dir, "archetypes.json", [c.as_row() for c in choices])
    _dump(debug_dir, "spec_with_archetypes.json", spec)
    return spec


def finish_deck(spec, mode, out_pptx, photos_dir, usage,
                per_slide_attempts=PER_SLIDE_ATTEMPTS, debug_dir=None):
    """Спека -> послайдовая проверка/пересборка/ремонт -> .pptx.

    Общий хвост build_deck и `/render` (CC-06: рендер подтверждённой спеки без compose).
    Кидает DeckBuildError, если слайд не лёг за `per_slide_attempts` LLM-попыток И
    детерминированный ремонт (CC-08) не помог.
    """
    slides = list(spec["slides"])
    # Две РАЗНЫЕ метрики (CC-13 Ф0). «Чистота» — сколько слайдов композитор отдал готовыми;
    # это качество МОДЕЛИ. «Закрыто бесплатно» — сколько не потребовало денег; это ДЕНЬГИ.
    # Складывать их в одно число нельзя: тогда ремонт молча закрывает цель за композитора,
    # и деградацию модели никто не заметит.
    stats = {"slides_clean": 0, "slides_repaired": 0, "slides_recomposed": 0,
             "repair_calls": 0, "recompose_calls": 0}

    # Идём по позициям. Упавший слайд пересобираем В ИЗОЛЯЦИИ: результат — 1 или 2 слайда
    # (разбивка при переполнении), вклеиваем на место позиции — соседи не двигаются логически,
    # только сдвигается нумерация (total пересчитываем). total берём актуальным каждый раз.
    i = 0
    while i < len(slides):
        attempts = 0
        repaired = False
        while True:
            total = len(slides)
            try:
                validate_slide(slides[i], i + 1, total, photos_dir)
                if repaired:
                    stats["slides_repaired"] += 1
                elif attempts:
                    stats["slides_recomposed"] += 1
                else:
                    stats["slides_clean"] += 1
                break
            except CompositionError as exc:
                # СНАЧАЛА БЕСПЛАТНО (CC-13 Ф0). Порядок был обратным: две платные пересборки
                # у модели, и лишь потом детерминированный ремонт. Из-за этого за три живых
                # прогона Ф5 ремонт не вызвался НИ РАЗУ — модель всегда успевала раньше, и
                # 60% бюджета уходило на то, что движок делает даром. Ремонт к тому же
                # усилился в CC-12 (лестница архетипов, подчинённые заголовки, ступени KPI).
                if not repaired:
                    try:
                        stats["repair_calls"] += 1
                        new_slides = repair_slide(slides[i], i + 1, total, photos_dir)
                    except RepairFailed:
                        pass  # не справился — платим модели, это её случай
                    else:
                        slides[i:i + 1] = format_numbers_in_slides(new_slides)
                        repaired = True
                        continue  # перепроверить slides[i] при живом total
                if attempts >= per_slide_attempts:
                    raise DeckBuildError(
                        f"слайд {i + 1}/{total}: ни ремонт, ни {attempts} пересборок "
                        f"не разложили слайд в дизайн-код. {exc}"
                    )
                attempts += 1
                stats["recompose_calls"] += 1
                new_slides = recompose_slide(
                    slides[i], str(exc), _deck_context(slides), i + 1, total,
                    mode=mode, usage_out=usage,
                )
                new_slides = format_numbers_in_slides(new_slides)  # та же типографика на пересборке
                slides[i:i + 1] = new_slides  # вклейка 1–2 слайдов на место упавшего
                repaired = False  # у нового слайда свои дефекты — ремонт снова в игре
        i += 1

    _dump(debug_dir, "final_spec.json", {"slides": slides})
    total = len(slides)
    stats["slides_total"] = total
    # Чистота композитора — качество МОДЕЛИ. Бесплатно закрытые — ДЕНЬГИ.
    stats["composer_clean_rate"] = stats["slides_clean"] / total if total else 0.0
    stats["free_rate"] = ((stats["slides_clean"] + stats["slides_repaired"]) / total
                          if total else 0.0)
    _dump(debug_dir, "build_stats.json", stats)

    # Финальный рендер — авторитетная проверка всей колоды с корректным total у каждого слайда.
    result = render({"slides": slides}, out_pptx, photos_dir=photos_dir)
    result["build_stats"] = stats
    return result


def build_deck(cleaned, photo_names, mode, out_pptx, photos_dir, usage,
               per_slide_attempts=PER_SLIDE_ATTEMPTS, debug_dir=None):
    """Полный compose -> послайдовая проверка/пересборка -> финальный рендер.

    Возвращает {slides, missing_photos, warnings}. Кидает DeckBuildError, если слайд не
    удалось разложить (с указанием слайда и причины). usage копится по всем вызовам Polza.
    `debug_dir` (опц.) — дампы plan/base_spec/final_spec для разбора без платного повтора.
    """
    spec = compose_spec(cleaned, photo_names, mode, usage, debug_dir=debug_dir,
                        photos_dir=photos_dir)
    return finish_deck(spec, mode, out_pptx, photos_dir, usage,
                       per_slide_attempts=per_slide_attempts, debug_dir=debug_dir)
