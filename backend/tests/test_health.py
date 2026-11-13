from app.nutrition import _clean, analyze_week, suggest_week
from app.models import Recipe


def prof(eiwit="vlees", basis="pasta", keuken="italiaans", kcal=600, veg=180, score=4):
    return _clean({"kcal": kcal, "groente_g": veg, "eiwit": eiwit, "basis": basis, "keuken": keuken, "score": score,
                   "schijf": {"groente_fruit": True, "zetmeel": True, "eiwit": True}})


def test_clean_bounds_and_defaults():
    p = _clean({"kcal": "9999", "groente_g": -5, "eiwit": "draak", "basis": "PASTA", "score": 9})
    assert p["kcal"] == 2000 and p["groente_g"] == 0 and p["eiwit"] == "vlees" and p["basis"] == "pasta" and p["score"] == 5


def test_week_signals_repetition_fish_veg():
    week = [(f"2026-10-0{i}", prof(basis="pasta", veg=100)) for i in range(5, 9)]
    texts = " ".join(s["tekst"] for s in analyze_week(week)["signalen"])
    assert "4x pasta" in texts and "vis" in texts and "groente" in texts


def test_suggest_prefers_variety_and_fish():
    planned = [{"recipe_id": 1, "profiel": prof(basis="pasta")}, {"recipe_id": 2, "profiel": prof(basis="pasta")}]
    cands = []
    for i, p in enumerate([prof(basis="pasta"), prof(eiwit="vis", basis="rijst", keuken="aziatisch"),
                           prof(eiwit="vega", basis="aardappel", keuken="hollands")], start=10):
        r = Recipe(name=f"r{i}"); r.id = i
        cands.append((r, p))
    out = suggest_week(planned, cands, ["2026-10-09", "2026-10-10"])
    assert [c["recipe_id"] for c in out] == [11, 12]  # vis/rijst en vega/aardappel, niet nog eens pasta


def test_clean_keeps_macros_and_bounds_them():
    p = _clean({"kcal": 600, "eiwit_g": "32.4", "koolhydraten_g": 999, "vet_g": -3})
    assert (p["eiwit_g"], p["koolhydraten_g"], p["vet_g"]) == (32, 300, 0)


def test_old_profile_without_macros_stays_valid():
    from app.nutrition import has_macros, nutrition_json

    old = prof()
    assert "eiwit_g" not in old and not has_macros(old)
    assert nutrition_json(old) == {"kcal": 600, "protein_g": None, "carbs_g": None, "fat_g": None}
    assert nutrition_json(None) is None
    new = _clean({"kcal": 550, "eiwit_g": 30, "koolhydraten_g": 60, "vet_g": 20})
    assert has_macros(new)
    assert nutrition_json(new) == {"kcal": 550, "protein_g": 30, "carbs_g": 60, "fat_g": 20}
