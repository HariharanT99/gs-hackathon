"""Tests for agent_firewall.guards.pii_masker."""

from agent_firewall.guards.pii_masker import (
    PIIMasker,
    scan_payload_for_pii,
    mask_payload_pii,
    mask_pii,
    unmask_pii,
    reset_pii_masker,
    get_pii_mapping,
)


class TestPIIMasker:
    def test_mask_email(self):
        m = PIIMasker()
        result = m.mask("Contact me at alice@example.com please.")
        assert "alice@example.com" not in result
        assert "[REDACTED_EMAIL_1]" in result

    def test_unmask_restores_original(self):
        m = PIIMasker()
        original = "My email is bob@test.org and my SSN is 123-45-6789."
        masked = m.mask(original)
        assert "bob@test.org" not in masked
        restored = m.unmask(masked)
        assert "bob@test.org" in restored

    def test_mask_phone(self):
        m = PIIMasker()
        result = m.mask("Call me at (555) 123-4567.")
        assert "(555) 123-4567" not in result
        assert "[REDACTED_PHONE_1]" in result

    def test_mask_credit_card(self):
        m = PIIMasker()
        result = m.mask("Card: 4111 1111 1111 1111")
        assert "4111 1111 1111 1111" not in result
        assert "[REDACTED_CREDIT_CARD_1]" in result

    def test_mask_ipv4(self):
        m = PIIMasker()
        result = m.mask("Server at 192.168.1.100 is down.")
        assert "192.168.1.100" not in result
        assert "[REDACTED_IPV4_1]" in result

    def test_same_value_gets_same_token(self):
        m = PIIMasker()
        text = "Email: alice@example.com, again alice@example.com"
        result = m.mask(text)
        assert result.count("[REDACTED_EMAIL_1]") == 2
        assert len(m.get_mapping()) == 1

    def test_multiple_types(self):
        m = PIIMasker()
        text = "Email: a@b.com, Phone: (555) 999-0000"
        result = m.mask(text)
        assert "a@b.com" not in result
        assert "(555) 999-0000" not in result
        assert "EMAIL" in m.get_detected_types()
        assert "PHONE" in m.get_detected_types()

    def test_has_pii_property(self):
        m = PIIMasker()
        assert m.has_pii is False
        m.mask("test@test.com")
        assert m.has_pii is True

    def test_reset_clears_state(self):
        m = PIIMasker()
        m.mask("test@test.com")
        assert m.has_pii
        m.reset()
        assert not m.has_pii
        assert m.get_mapping() == {}

    def test_no_pii_returns_unchanged(self):
        m = PIIMasker()
        text = "This is a safe text with no personal information."
        assert m.mask(text) == text
        assert not m.has_pii


class TestScanPayloadForPii:
    def test_detects_email_in_field(self):
        payload = {"body": "Send to alice@example.com", "amount": 500}
        result = scan_payload_for_pii(payload)
        assert "body" in result
        assert "EMAIL" in result["body"]

    def test_respects_fields_filter(self):
        payload = {
            "body": "alice@example.com",
            "to": "bob@example.com",
        }
        result = scan_payload_for_pii(payload, fields=["to"])
        assert "to" in result
        assert "body" not in result

    def test_respects_types_filter(self):
        payload = {"body": "alice@example.com and 192.168.1.1"}
        result = scan_payload_for_pii(payload, types_to_detect=["IPV4"])
        assert "body" in result
        assert "IPV4" in result["body"]
        assert "EMAIL" not in result["body"]

    def test_returns_empty_when_no_pii(self):
        payload = {"message": "Hello world", "count": 5}
        assert scan_payload_for_pii(payload) == {}


class TestMaskPayloadPii:
    def test_masks_string_fields(self):
        payload = {"to": "alice@example.com", "amount": 500}
        masked = mask_payload_pii(payload)
        assert "alice@example.com" not in masked["to"]
        assert masked["amount"] == 500  # non-string untouched

    def test_does_not_mutate_original(self):
        payload = {"to": "alice@example.com"}
        _ = mask_payload_pii(payload)
        assert payload["to"] == "alice@example.com"

    def test_respects_fields_filter(self):
        payload = {"to": "alice@example.com", "body": "bob@test.com"}
        masked = mask_payload_pii(payload, fields=["to"])
        assert "alice@example.com" not in masked["to"]
        assert masked["body"] == "bob@test.com"  # not masked


class TestContextVarConvenience:
    def test_mask_and_unmask_round_trip(self):
        reset_pii_masker()
        original = "Contact alice@example.com"
        masked = mask_pii(original)
        assert "alice@example.com" not in masked
        restored = unmask_pii(masked)
        assert "alice@example.com" in restored

    def test_get_mapping(self):
        reset_pii_masker()
        mask_pii("alice@example.com")
        mapping = get_pii_mapping()
        assert len(mapping) >= 1
        assert any("alice@example.com" in v for v in mapping.values())
