#!/usr/bin/env python3
"""
ПОЛНЫЙ структурный diff двух спек колоды.

Зачем отдельный инструмент. За CC-13 Ф0 всплыли две ошибки ИЗМЕРЕНИЯ: «три различия»
вместо восьми (сравнивались только тип и роль блока, а `gap` и `layout` в обход) и
«39% чистоты» вместо 56% (вычиталось число вызовов вместо числа слайдов). Обе нашлись
только потому, что владелец усомнился в слишком гладком результате. Чужое сомнение —
не механизм контроля.

Здесь обход РЕКУРСИВНЫЙ и полный: сравниваются все ключи всех уровней, включая те, о
которых сравнивающий не подумал. «Различий N» перестаёт зависеть от того, куда смотрел
человек.

Использование:
    python tools/spec_diff.py a.json b.json [--labels "модель" "движок"] [--only 1,2,5]
"""
import argparse
import io
import json
import sys


def walk(node, path=()):
    """Все листья структуры: путь -> значение. Списки индексируются числом."""
    if isinstance(node, dict):
        for k, v in node.items():
            yield from walk(v, path + (k,))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from walk(v, path + (i,))
    else:
        yield path, node


def fmt_path(path):
    out = ""
    for p in path:
        out += f"[{p}]" if isinstance(p, int) else (f".{p}" if out else p)
    return out


def diff_nodes(a, b):
    """Полный diff двух узлов: (путь, было, стало). Отсутствие ключа — тоже различие."""
    da, db = dict(walk(a)), dict(walk(b))
    keys = sorted(set(da) | set(db), key=lambda p: [str(x) for x in p])
    out = []
    for k in keys:
        va, vb = da.get(k, "<нет>"), db.get(k, "<нет>")
        if va != vb:
            out.append((fmt_path(k), va, vb))
    return out


def diff_specs(spec_a, spec_b, only=None):
    """Послайдовый diff. Возвращает {slide_index: [(путь, было, стало)]} + расхождение длины."""
    sa, sb = spec_a.get("slides", []), spec_b.get("slides", [])
    report = {}
    for i in range(max(len(sa), len(sb))):
        idx = i + 1
        if only and idx not in only:
            continue
        if i >= len(sa) or i >= len(sb):
            report[idx] = [("<слайд отсутствует>", i < len(sa), i < len(sb))]
            continue
        d = diff_nodes(sa[i], sb[i])
        if d:
            report[idx] = d
    return report, (len(sa), len(sb))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Полный структурный diff двух спек колоды")
    ap.add_argument("a")
    ap.add_argument("b")
    ap.add_argument("--labels", nargs=2, default=("A", "B"))
    ap.add_argument("--only", help="номера слайдов через запятую")
    ap.add_argument("--quiet", action="store_true", help="только сводка")
    args = ap.parse_args(argv)

    a = json.load(io.open(args.a, encoding="utf-8"))
    b = json.load(io.open(args.b, encoding="utf-8"))
    only = {int(x) for x in args.only.split(",")} if args.only else None
    report, (na, nb) = diff_specs(a, b, only)

    la, lb = args.labels
    print(f"слайдов: {la} {na} | {lb} {nb}")
    if not report:
        print("различий нет ни в одном поле")
        return 0

    total = sum(len(v) for v in report.values())
    print(f"слайдов с различиями: {len(report)} | различающихся полей всего: {total}")
    if args.quiet:
        print("слайды:", sorted(report))
        return 0

    for idx in sorted(report):
        print(f"\n слайд {idx:>2}")
        for path, va, vb in report[idx]:
            print(f"    {path}: {la}={va!r}  ->  {lb}={vb!r}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
