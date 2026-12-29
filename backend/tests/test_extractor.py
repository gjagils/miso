import json
from pathlib import Path

import pytest

from app.clients.extractor import _parse_json, normalize_recipe, parse_page, readable_page, request_headers


def test_parse_page_prefers_jsonld_recipe():
    recipe = {"@type": "Recipe", "name": "Pasta", "image": ["/img/pasta.jpg"], "recipeIngredient": ["200 g pasta"]}
    html = f'<html><script type="application/ld+json">{json.dumps({"@graph": [recipe]})}</script><body>noise</body></html>'
    text, image = parse_page(html, "https://example.com/r/pasta")
    assert "200 g pasta" in text and "noise" not in text
    assert image == "https://example.com/img/pasta.jpg"


def test_parse_page_falls_back_to_visible_text():
    html = '<html><meta property="og:image" content="https://x.nl/a.jpg"><nav>menu</nav><body><p>Kook de rijst</p></body></html>'
    text, image = parse_page(html, "https://x.nl/")
    assert "Kook de rijst" in text and "menu" not in text
    assert image == "https://x.nl/a.jpg"


def test_parse_json_strips_fences():
    assert _parse_json('```json\n{"a": 1}\n```') == {"a": 1}


def test_normalize_marks_unsearchable_ingredients_as_skipped():
    out = normalize_recipe({
        "name": "Soep",
        "ingredients": [{"text": "1 ui", "search": "ui"}, {"text": "water", "search": ""}, "2 tenen knoflook"],
        "instructions": ["Kook.", " "],
    })
    assert [i["skip"] for i in out["ingredients"]] == [False, True, True]
    assert out["instructions"] == ["Kook."]


def test_normalize_requires_name_and_ingredients():
    with pytest.raises(ValueError):
        normalize_recipe({"name": "", "ingredients": ["x"]})
    with pytest.raises(ValueError):
        normalize_recipe({"name": "x", "ingredients": []})


def test_response_text_skips_thinking_block():
    """Nieuwere Claude-modellen zetten een thinking-blok (zonder tekst) vóór het antwoord."""
    from types import SimpleNamespace

    from app.clients.extractor import _parse_json, _response_text

    message = SimpleNamespace(content=[
        SimpleNamespace(type="thinking", text=None, thinking=""),
        SimpleNamespace(type="text", text='{"name": "Stoof", '),
        SimpleNamespace(type="text", text='"ingredients": ["1 ui"]}'),
    ])
    assert _parse_json(_response_text(message)) == {"name": "Stoof", "ingredients": ["1 ui"]}


def test_response_text_without_text_block_gives_clear_error():
    from types import SimpleNamespace

    import pytest

    from app.clients.extractor import _parse_json, _response_text

    message = SimpleNamespace(content=[SimpleNamespace(type="thinking", text=None)])
    with pytest.raises(ValueError, match="geen geldig recept"):
        _parse_json(_response_text(message))


# --- Gedeelde ChatGPT-links -------------------------------------------------------------------------------------
# Gemeten op 29 dec 2026: zonder "Sec-Fetch-Dest: document" geeft chatgpt.com/s/... alleen dit voorbeeldkaartje
# (2,7 kB, zonder recept); mét die kop komt de volledige pagina, met het gesprek als JSON in een script-tag.

CHATGPT_URL = "https://chatgpt.com/s/t_00000000000000000000000000000000"
CHATGPT_PREVIEW_CARD = (
    '<!doctype html><html><head><meta charset="utf-8"><title>Bekijk deze chat</title>'
    '<meta property="og:title" content="Bekijk deze chat">'
    '<meta property="og:description" content="Iemand dacht dat je deze chat wel wilde zien.">'
    '<meta property="og:image" content="https://ogimg.chatgpt.com/?postId=t_0000">'
    f'</head><body><a href="{CHATGPT_URL}">Bekijk deze chat</a></body></html>'
)


def _chatgpt_share_page() -> str:
    return (Path(__file__).parent / "data" / "chatgpt_share.html").read_text(encoding="utf-8")


def test_parse_page_reads_shared_chatgpt_chat():
    text, image = parse_page(_chatgpt_share_page(), CHATGPT_URL)
    assert "Citroen-mascarponetoetje" in text and "250 gram mascarpone" in text
    assert "Rasp en pers de citroenen" in text
    assert "Aanmelden" not in text and "cookies" not in text  # geen aanmeldtekst van de pagina zelf
    assert image == ""  # og:image is het voorbeeldkaartje van ChatGPT, geen foto van het gerecht
    assert readable_page(text, image) == (text, image)


def test_shared_chatgpt_chat_prefers_markdown_and_skips_other_roles():
    rows = [
        {"frame": {"role": "user"}, "source": {"markdown": "Mag het ook zonder ei?"}},
        {"frame": {"role": "assistant"}, "source": {"markdown": "# Soep\n- 1 ui", "dil": {"fallbackMarkdown": "oud"}}},
        {"frame": {"role": "assistant"}, "source": {"markdown": "", "dil": {"fallbackMarkdown": "- 2 wortels"}}},
        "kapot",
        {"frame": "kapot", "source": {"markdown": "x"}},
        {"frame": {"role": "assistant"}, "source": "kapot"},
        {"frame": {"role": "assistant"}, "source": {"markdown": None, "dil": ["kapot"]}},
    ]
    html = f'<script id="octane-conversation-transcript" type="application/json">{json.dumps({"rows": rows})}</script>'
    text, _ = parse_page(html, CHATGPT_URL)
    assert text == "# Soep\n- 1 ui\n\n- 2 wortels"


def test_chatgpt_preview_card_gives_message_with_paste_alternative():
    with pytest.raises(ValueError) as err:
        readable_page(*parse_page(CHATGPT_PREVIEW_CARD, CHATGPT_URL))
    assert "niet lezen" in str(err.value) and "tekstvak" in str(err.value)


def test_chatgpt_page_without_chat_is_unreadable():
    """Verandert ChatGPT de opbouw, dan liever de melding dan een recept uit de aanmeldtekst."""
    html = _chatgpt_share_page().replace("octane-conversation-transcript", "iets-anders")
    with pytest.raises(ValueError):
        readable_page(*parse_page(html, CHATGPT_URL))
    for body in ("{geen json", "[1, 2]", '{"rows": "kapot"}', "null"):
        broken = f'<script id="octane-conversation-transcript" type="application/json">{body}</script>'
        with pytest.raises(ValueError):
            readable_page(*parse_page(broken, CHATGPT_URL))


def test_nearly_empty_page_is_unreadable_but_real_text_is_not():
    with pytest.raises(ValueError):
        readable_page(*parse_page("<html><body><p>Even geduld...</p></body></html>", "https://x.nl/r"))
    body = "<p>200 g rijst, 1 ui, 2 tenen knoflook</p>" + "<p>Fruit de ui en kook de rijst gaar in de bouillon.</p>" * 5
    text, _ = readable_page(*parse_page(f"<html><body>{body}</body></html>", "https://x.nl/r"))
    assert "200 g rijst" in text


def test_request_headers_ask_chatgpt_for_the_document_under_own_name():
    chatgpt = request_headers(CHATGPT_URL)
    assert chatgpt["Sec-Fetch-Dest"] == "document" and "Miso" in chatgpt["User-Agent"]
    other = request_headers("https://www.leukerecepten.nl/recepten/pasta/")
    assert "Sec-Fetch-Dest" not in other and other["User-Agent"] == chatgpt["User-Agent"]
