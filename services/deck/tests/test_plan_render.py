"""CC-06 Фаза 3: /plan + /render + размещение по СОДЕРЖИМОМУ. Все LLM — фейки.

Ключевые доказательства:
- размещение и скоринг идут по РАЗБОРУ картинки (тема/числа), не по имени файла:
  переименование файла в мусор не меняет ни confidence, ни reason;
- битая/нераспознанная картинка -> unplaced, прогон цел;
- /plan НЕ рендерит (отдаёт spec+раскладку); /render собирает подтверждённую спеку
  без вызова композитора.
"""
import json
import sys
from pathlib import Path

from fastapi.testclient import TestClient

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT))
sys.path.insert(0, str(_ROOT / "pipeline"))

from pipeline import compose as compose_mod  # noqa: E402
from pipeline.placement import build_placements, score_match  # noqa: E402
import app as app_mod  # noqa: E402

_PHOTOS = _ROOT / "tests" / "fixtures" / "photos"

DASH = {"kind": "dashboard", "topic": "дашборд возврата отказов, реанимировано",
        "numbers": ["1 132 269 ₽"], "confidence": 0.82}
BROKEN = {"kind": "unrecognized", "topic": "не распознано", "numbers": [], "confidence": 0.0}

# Слайд-доказательство: числа совпадают с разбором DASH.
PROOF_SLIDE = {
    "bg": "dark", "anchor": "center",
    "blocks": [
        {"type": "eyebrow", "text": "ОТКАЗЫ · РЕЗУЛЬТАТ", "span": 5},
        {"type": "number", "role": "display", "text": "1 132 269 ₽", "span": 5},
        {"type": "text", "role": "body", "content": "уже вернулись в кассу из отказов.", "span": 5},
        {"type": "shot", "source": "IMG_2026.png", "caption": "скриншот: дашборд", "region": "right"},
    ],
}


# ----------------------------------------------------------- скоринг по содержимому

def test_number_match_scores_high_with_reason():
    conf, reason = score_match(DASH, "возврат составил 1 132 269 ₽ за квартал")
    assert conf == 0.9
    assert "1132269" in reason.replace(" ", "")


def test_topic_overlap_scores_medium():
    conf, reason = score_match(DASH, "Реанимировано из отказов — процесс работает")
    assert 0.3 <= conf <= 0.7
    assert "тема пересекается" in reason


def test_unrecognized_scores_zero():
    conf, reason = score_match(BROKEN, "любой текст")
    assert conf == 0.0 and "не распознан" in reason


def test_renaming_file_changes_nothing_scoring_is_content_based():
    # ДОКАЗАТЕЛЬСТВО «по содержимому»: тот же разбор под мусорным именем — тот же скоринг.
    spec_a = {"slides": [json.loads(json.dumps(PROOF_SLIDE))]}
    spec_b = json.loads(json.dumps(spec_a))
    spec_b["slides"][0]["blocks"][3]["source"] = "фвыа_123.png"  # мусорное имя

    pa, _ = build_placements(spec_a, {"IMG_2026.png": DASH})
    pb, _ = build_placements(spec_b, {"фвыа_123.png": DASH})
    assert pa[0]["matchConfidence"] == pb[0]["matchConfidence"] == 0.9
    assert pa[0]["reason"] == pb[0]["reason"]
    assert pa[0]["slide"] == pb[0]["slide"]


def test_build_placements_splits_placed_and_unplaced():
    spec = {"slides": [PROOF_SLIDE]}
    analyses = {"IMG_2026.png": DASH, "снимок.jpg": BROKEN,
                "лишний.png": {"kind": "photo", "topic": "фото офиса", "numbers": [],
                               "confidence": 0.7}}
    placements, unplaced = build_placements(spec, analyses)
    assert len(placements) == 1 and placements[0]["imageId"] == "IMG_2026.png"
    assert placements[0]["thesis"] == "1 132 269 ₽"
    by_id = {u["imageId"]: u for u in unplaced}
    assert "не распознан" in by_id["снимок.jpg"]["reason"]
    # Формулировка адресована сотруднику: что делать, а не почему движку не подошло.
    assert "укажите слайд" in by_id["лишний.png"]["reason"]
    assert "фото офиса" in by_id["лишний.png"]["reason"]


# ------------------------------------------------- compose получает разборы скринов

class _FakeResp:
    def __init__(self, content):
        self.choices = [type("C", (), {"message": type("M", (), {"content": content})()})()]

    def model_dump(self):
        return {"usage": {"prompt_tokens": 1, "completion_tokens": 1, "cost_rub": 0.01}}


def test_compose_threads_shot_analyses_into_prompt(monkeypatch):
    good = {"slides": [{"bg": "dark", "anchor": "center", "blocks": [
        {"type": "heading", "role": "hero", "text": "Отчёт"}]}]}
    calls = []

    class _C:
        class chat:
            class completions:
                @staticmethod
                def create(model, messages, temperature):
                    calls.append(messages)
                    return _FakeResp(json.dumps(good, ensure_ascii=False))

    monkeypatch.setattr(compose_mod, "_client", lambda: _C())
    compose_mod.compose("Отчёт", mode="live", shot_analyses={"IMG_2026.png": DASH})
    user_msg = calls[0][-1]["content"]
    assert "СКРИНШОТЫ" in user_msg and "дашборд возврата отказов" in user_msg
    assert "IMG_2026.png" in user_msg
    assert "ТОЧНОЕ имя файла" in user_msg


def test_compose_omits_unrecognized_shots_from_prompt(monkeypatch):
    good = {"slides": [{"bg": "dark", "anchor": "center", "blocks": [
        {"type": "heading", "role": "hero", "text": "Отчёт"}]}]}
    calls = []

    class _C:
        class chat:
            class completions:
                @staticmethod
                def create(model, messages, temperature):
                    calls.append(messages)
                    return _FakeResp(json.dumps(good, ensure_ascii=False))

    monkeypatch.setattr(compose_mod, "_client", lambda: _C())
    compose_mod.compose("Отчёт", mode="live", shot_analyses={"битый.png": BROKEN})
    user_msg = calls[0][-1]["content"]
    assert "битый.png" not in user_msg, "нераспознанный скрин композитору не предлагается"


# --------------------------------------------------------------- /plan и /render

def _client():
    return TestClient(app_mod.app)


def test_plan_streams_stages_and_layout_without_render(monkeypatch):
    spec = {"slides": [PROOF_SLIDE]}
    monkeypatch.setattr(app_mod, "compose_spec",
                        lambda cleaned, names, mode, usage, shot_analyses=None: spec)
    monkeypatch.setattr(app_mod, "classify_image",
                        lambda path, usage_out=None: dict(DASH))
    monkeypatch.setattr(app_mod, "_download", lambda url, dest: dest.write_bytes(b"x"))

    resp = _client().post("/plan", json={
        "text": "возврат 1 132 269 ₽",
        "photos": [{"url": "http://s3/x", "filename": "IMG_2026.png"}],
        "mode": "live",
    })
    assert resp.status_code == 200
    lines = [json.loads(l) for l in resp.text.strip().splitlines()]
    stages = [l["stage"] for l in lines if "stage" in l]
    assert stages == ["extract", "analyze", "compose"]
    done = lines[-1]
    assert done["done"] and done["spec"] == spec
    assert done["placements"][0]["imageId"] == "IMG_2026.png"
    assert done["analyses"]["IMG_2026.png"]["kind"] == "dashboard"
    assert "artifact_id" not in done, "/plan не рендерит"


def test_plan_uses_backend_cached_analysis_without_vision(monkeypatch):
    spec = {"slides": [PROOF_SLIDE]}
    monkeypatch.setattr(app_mod, "compose_spec",
                        lambda cleaned, names, mode, usage, shot_analyses=None: spec)

    def no_vision(path, usage_out=None):
        raise AssertionError("vision не должен дёргаться при кэше")

    monkeypatch.setattr(app_mod, "classify_image", no_vision)
    resp = _client().post("/plan", json={
        "text": "текст",
        "photos": [{"url": "http://s3/x", "filename": "IMG_2026.png", "analysis": DASH}],
    })
    done = json.loads(resp.text.strip().splitlines()[-1])
    assert done["analyses"]["IMG_2026.png"] == DASH


def test_render_builds_confirmed_spec_without_compose(monkeypatch, tmp_path):
    # подтверждённая спека -> pptx; композитор НЕ зовётся (спека уже готова)
    def boom(*a, **k):
        raise AssertionError("compose не должен вызываться в /render")

    monkeypatch.setattr(app_mod, "compose_spec", boom)
    monkeypatch.setattr(app_mod, "ARTIFACT_DIR", tmp_path)

    import shutil as _sh
    monkeypatch.setattr(app_mod, "_download",
                        lambda url, dest: _sh.copy(str(_PHOTOS / "demo.jpg"), dest))

    spec = {"slides": [{
        "bg": "light", "anchor": "top",
        "blocks": [
            {"type": "heading", "role": "h2", "text": "Доказательство", "gap": 24},
            {"type": "shot", "source": "IMG_2026.png", "caption": "скриншот: дашборд",
             "height": 300, "span": 8},
        ],
    }]}
    resp = _client().post("/render", json={
        "spec": spec,
        "photos": [{"url": "http://s3/x", "filename": "IMG_2026.png"}],
    })
    lines = [json.loads(l) for l in resp.text.strip().splitlines()]
    assert lines[0] == {"stage": "render"}
    done = lines[-1]
    assert done["done"] and done["slides"] == 1 and done["byte_size"] > 0
    assert done["missing_photos"] == []
    assert (tmp_path / f"{done['artifact_id']}.pptx").is_file()


def test_render_rejects_spec_off_contract():
    resp = _client().post("/render", json={"spec": {"slides": [{"bg": "purple"}]}})
    assert resp.status_code == 422


def test_photo_block_counts_as_placed_like_a_screenshot():
    """Фотография, поставленная композитором блоком `image`, — размещена.

    Живой прогон CC-26: три фотографии объекта стояли на слайдах 1, 2 и 11, а предпросмотр
    показывал сотруднику все три как «не размещены» — сводка знала только про `shot`.
    """
    slide = {"bg": "light", "layout": "split", "blocks": [
        {"type": "heading", "role": "h2", "text": "Отель ЮГРА в Ханты-Мансийске"},
        {"type": "image", "source": "отель.jpg", "slot": "aside", "mode": "cover"},
    ]}
    analyses = {"отель.jpg": {"kind": "photo", "topic": "визуализация отеля ЮГРА",
                              "numbers": [], "confidence": 0.8}}
    placements, unplaced = build_placements({"slides": [slide]}, analyses)
    assert unplaced == []
    assert placements[0]["imageId"] == "отель.jpg" and placements[0]["slide"] == 1
