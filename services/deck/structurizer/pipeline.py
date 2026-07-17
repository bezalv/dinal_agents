#!/usr/bin/env python3
"""
Структуризатор · связка end-to-end.

    файл (.txt/.docx) -> [extract] -> [clean] -> [structurize/LLM] -> spec.json
                      -> [src/generator.py] -> .pptx

Запуск:
    python structurizer/pipeline.py <input> [--mode live|read] [--out out/x.pptx]
"""
import argparse
import json
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parent
sys.path.insert(0, str(_HERE))                 # extract/clean/structurize
sys.path.insert(0, str(_ROOT / "src"))         # generator

from extract import extract_text
from clean import clean
from structurize import structurize
import generator

DEFAULT_TEMPLATE = _ROOT / "assets" / "template.pptx"


def run(input_path, mode="live", out_pptx=None, spec_path=None,
        template=DEFAULT_TEMPLATE, save_cleaned=True):
    input_path = Path(input_path)
    stem = input_path.stem
    out_pptx = Path(out_pptx) if out_pptx else _ROOT / "out" / f"{stem}.pptx"
    spec_path = Path(spec_path) if spec_path else _ROOT / "specs" / f"{stem}.json"
    out_pptx.parent.mkdir(parents=True, exist_ok=True)
    spec_path.parent.mkdir(parents=True, exist_ok=True)

    print(f"[1/4] извлечение: {input_path}")
    raw = extract_text(str(input_path))
    print(f"[2/4] чистка: {len(raw)} симв")
    cleaned = clean(raw)
    if save_cleaned:
        cl_path = spec_path.with_name(f"{stem}.cleaned.txt")
        cl_path.write_text(cleaned, encoding="utf-8")
        print(f"      очищенный текст -> {cl_path}")
    print(f"[3/4] структуризация (mode={mode})")
    spec = structurize(cleaned, mode=mode)
    spec_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"      спека -> {spec_path}")
    print(f"[4/4] сборка .pptx")
    generator.generate(str(template), str(spec_path), str(out_pptx))
    return {"spec": str(spec_path), "pptx": str(out_pptx), "cleaned": cleaned, "spec_obj": spec}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("--mode", choices=["live", "read"], default="live")
    ap.add_argument("--out")
    ap.add_argument("--spec")
    ap.add_argument("--template", default=str(DEFAULT_TEMPLATE))
    a = ap.parse_args()
    res = run(a.input, mode=a.mode, out_pptx=a.out, spec_path=a.spec, template=a.template)
    print(f"\nГОТОВО: {res['pptx']}")
