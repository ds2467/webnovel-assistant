"""Pure world-emergence domain tests: parsing and stable ledger deltas."""

from app.domain.emergence import (
    apply_ledger_delta,
    extract_json_object,
    parse_collision,
    parse_write,
)
from app.models import EmergenceLedgerDelta, EmergenceLedgerEntry


def test_extract_json_object_handles_fences_and_surrounding_text():
    raw = '说明\n```json\n{"title":"第13章","prose":"正文"}\n```\n'
    assert extract_json_object(raw) == {"title": "第13章", "prose": "正文"}
    assert parse_write(raw) == ("第13章", "正文")
    assert extract_json_object('前缀 {"a": "含 } 的字符串"} 后缀') == {"a": "含 } 的字符串"}


def test_apply_ledger_delta_add_update_settle_with_stable_ids():
    existing = [
        EmergenceLedgerEntry(entry_id="led-aaa", subject="陆沉", counterparty="夜市管理处",
                             kind="debt", description="管理费欠款", amount="八百", chapter=13)
    ]
    deltas = [
        EmergenceLedgerDelta(op="update", entry_id="led-aaa", subject="陆沉",
                             counterparty="夜市管理处", description="还三百后剩余", amount="五百"),
        EmergenceLedgerDelta(op="add", subject="陆沉", counterparty="孙老头", kind="favor",
                             description="透露消息欠下人情", chapter=15),
        EmergenceLedgerDelta(op="settle", entry_id="led-aaa", keyword="五百", chapter=16),
    ]
    ledger, applied = apply_ledger_delta(existing, deltas, 16)
    assert existing[0].amount == "八百"  # inputs are never mutated
    assert len(ledger) == 2
    assert ledger[0].entry_id == "led-aaa"
    assert ledger[0].description == "还三百后剩余"
    assert ledger[0].amount == "五百"
    assert ledger[0].status == "已了"
    assert ledger[1].entry_id.startswith("led-")
    assert ledger[1].kind == "favor"
    assert [item.op for item in applied] == ["update", "add", "settle"]


def test_unknown_explicit_ledger_id_never_fuzzy_matches_existing_entry():
    existing = [EmergenceLedgerEntry(
        entry_id="led-real",
        subject="陆沉",
        counterparty="夜市管理处",
        kind="debt",
        description="管理费欠款",
        amount="八百",
        chapter=13,
    )]
    delta = EmergenceLedgerDelta(
        op="settle",
        entry_id="led-missing",
        subject="陆沉",
        counterparty="夜市管理处",
        keyword="管理费",
    )

    ledger, applied = apply_ledger_delta(existing, [delta], 14)

    assert ledger[0].entry_id == "led-real"
    assert ledger[0].status == "已记"
    assert applied == []


def test_parse_collision_extracts_deltas_and_rejects_missing_events():
    collision = parse_collision(
        '{"events":["碰撞一"],"winners":["甲"],"losers":["乙"],'
        '"ledger_delta":[{"op":"add","subject":"甲","counterparty":"乙",'
        '"kind":"debt","description":"欠账","amount":"十两","chapter":2}]}',
        2,
    )
    assert collision.events == ["碰撞一"]
    assert collision.ledger_delta[0].kind == "debt"
    assert collision.ledger_delta[0].chapter == 2

    try:
        parse_collision('{"events":[]}', 2)
    except ValueError:
        pass
    else:
        raise AssertionError("empty events must be rejected")