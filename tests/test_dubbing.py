"""Translation and dubbing: paragraphs kept, saved as text, read by a voice for that language or said plainly why not."""

import asyncio
import wave

import pytest

from atlas import builtin, dubbing
from atlas.tools import ToolError


@pytest.fixture
def ws(tmp_path, monkeypatch):
    monkeypatch.setenv("ATLAS_WORKSPACE", str(tmp_path / "ws"))
    monkeypatch.setenv("ATLAS_DATA_DIR", str(tmp_path / "data"))
    (tmp_path / "ws").mkdir()
    return tmp_path / "ws"


async def fake_ai(system, text):
    assert "into Spanish" in system
    return "Here is the translation:\n" + text.replace("Good morning", "Buenos días").replace("The market", "El mercado")


def speak(text, out, voice="", rate=0):
    speak.calls.append((text, voice))
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(22050)
        w.writeframes(b"\0\0" * 22050)


def test_languages_chunks_and_voices():
    assert dubbing.language("spanish") == ("Spanish", "es-ES") and dubbing.language("pt") == ("Portuguese", "pt-BR")
    assert dubbing.language("Swahili") == ("Swahili", "")  # translated, but no voice code
    with pytest.raises(ToolError):
        dubbing.language("12")
    text = "\n\n".join(f"Paragraph {i} " + "word " * 100 for i in range(20))
    parts = dubbing.chunks(text, 1500)
    assert "".join(parts) == text and all(len(p) <= 1500 + 600 for p in parts) and len(parts) > 3
    vs = [("Microsoft David", "en-US"), ("Microsoft Sabina", "es-MX"), ("Microsoft Helena", "es-ES")]
    assert dubbing.voice_for("es-ES", vs) == "Microsoft Helena" and dubbing.voice_for("es-AR", vs) == "Microsoft Sabina"
    assert dubbing.voice_for("fr-FR", vs) is None and dubbing.voice_for("", vs) is None


def test_translated_saved_and_dubbed(ws):
    (ws / "Greeting.md").write_text("# The market\n\nGood morning, everyone.\n", encoding="utf-8")
    speak.calls = []
    tools = dubbing.build_dubbing_tools(fake_ai, lambda: [("Microsoft Helena", "es-ES")], speak)
    out = asyncio.run(tools["translate_doc"].run({"source": "Greeting.md", "language": "Spanish", "audio": True})).output
    saved = ws / "Studio" / "Translations" / "Greeting (Spanish).md"
    assert saved.read_text(encoding="utf-8") == "# El mercado\n\nBuenos días, everyone.\n"  # no "Here is..." line
    assert "Read aloud by Microsoft Helena" in out and (saved.with_suffix(".wav")).is_file()
    assert speak.calls[0][1] == "Microsoft Helena" and speak.calls[0][0].startswith("<speak")
    assert "have a fluent speaker check it" in out
    assert builtin.changes()[0]["path"].startswith("Studio/Translations/")  # undo knows about it


def test_no_voice_for_the_language_is_said_plainly(ws):
    tools = dubbing.build_dubbing_tools(fake_ai, lambda: [("Microsoft David", "en-US")], speak)
    out = asyncio.run(tools["translate_doc"].run({"text": "Good morning, Ana.", "language": "es", "audio": True})).output
    assert "Windows has no Spanish voice on this computer" in out
    assert (ws / "Studio" / "Translations" / "Translation (Spanish).txt").read_text(encoding="utf-8") == "Buenos días, Ana."


def test_native_names_words_in_the_wrong_place_and_false_as_text(ws):
    assert dubbing.language("español") == ("Spanish", "es-ES") and dubbing.language("Kreyòl") == ("Haitian Creole", "ht-HT")
    assert dubbing.language("Twi") == ("Twi", "")
    tools = dubbing.build_dubbing_tools(fake_ai, lambda: [("Microsoft Helena", "es-ES")], speak)
    speak.calls = []
    # what llama3.2 really sent: the sentence as "source", the language in Spanish, audio "false" as text
    out = asyncio.run(tools["translate_doc"].run({"source": "Good morning, my friend.", "language": "español",
                                                  "audio": "false"})).output
    assert "Saved the Spanish translation" in out and speak.calls == []  # "false" means no audio
    assert (ws / "Studio" / "Translations" / "Translation (Spanish).txt").read_text(encoding="utf-8") == "Buenos días, my friend."
