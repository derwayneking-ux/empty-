"""Private-detail scanner (no model, no network)."""

from atlas_core import privacy
from atlas_core.security import Redactor

SAMPLE = ("Pay with card 4111 1111 1111 1111 please. Order 1234567890123 is not a card. "
          "Email kerry@example.com or call +1 868 555 0142. IBAN GB82 WEST 1234 5698 7654 32. SSN 123-45-6789.")


def test_scan_finds_each_kind_and_skips_numbers_that_fail_their_checksum():
    kinds = [h["kind"] for h in privacy.scan(SAMPLE)]
    assert kinds.count("card") == 1 and "email" in kinds and "phone" in kinds and "iban" in kinds and "ssn" in kinds
    assert all("1111 1111" not in h["preview"] for h in privacy.scan(SAMPLE))  # previews never repeat the secret


def test_redact_removes_them_all():
    clean, hits = privacy.redact(SAMPLE)
    for secret in ("4111 1111 1111 1111", "kerry@example.com", "555 0142", "GB82 WEST", "123-45-6789"):
        assert secret not in clean
    assert "1234567890123" in clean and len(hits) == 5
    assert privacy.scan(clean) == []


def test_audit_redactor_also_removes_card_numbers():
    assert "4111" not in Redactor([])("card 4111-1111-1111-1111 ok")
    assert Redactor([])("invoice 1234567890123") == "invoice 1234567890123"


async def test_tools(tmp_path):
    import pytest
    from atlas_core.config import Settings
    from atlas_core.tools import ToolError
    from atlas_core.tools.insight import build_insight_tools
    ws = tmp_path / "ws"
    ws.mkdir()
    s = Settings.from_env({"ASSISTANT_DATA_DIR": str(tmp_path / "data"), "ASSISTANT_WORKSPACE": str(ws),
                           "ASSISTANT_READ_ROOTS": str(tmp_path)})
    tools = build_insight_tools(s)
    tmp_path = ws
    f = ws / "statement.txt"
    f.write_text(SAMPLE)
    out = await tools["privacy_scan"].run({"path": str(f)})
    assert out.ok and "payment card number" in out.output and "4111 1111" not in out.output
    made = await tools["privacy_redact_copy"].run({"path": str(f)})
    copy = tmp_path / "statement (redacted).txt"
    assert made.ok and copy.exists() and "kerry@" not in copy.read_text() and f.read_text() == SAMPLE
    with pytest.raises(ToolError, match="already exists"):  # never overwrites
        await tools["privacy_redact_copy"].run({"path": str(f)})
