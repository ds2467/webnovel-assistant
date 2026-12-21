"""Pure world-emergence logic: prompts, JSON parsing and ledger delta application.

The author's information asymmetry is preserved: stage 2 only sends one
character's own want/plan/secret and the public ledger; stage 3 and stage 4
receive actions without hidden motives.
"""

from __future__ import annotations

from uuid import uuid4

from app.models import (
    EmergenceAction,
    EmergenceCharacterState,
    EmergenceCollision,
    EmergenceLedgerDelta,
    EmergenceLedgerEntry,
    EmergenceCharacterState as CharacterState,
)


EMERGENCE_ADOPT_CONFIRMATION = "采纳本章"
ALLOWED_KINDS = {"debt", "holding", "favor", "event"}
ALLOWED_OPS = {"add", "update", "settle"}


def ledger_text(entries: list[EmergenceLedgerEntry]) -> str:
    if not entries:
        return "（账本为空）"
    lines: list[str] = []
    for entry in entries:
        ident = f"[{entry.entry_id}] " if entry.entry_id else ""
        amount = f"，{entry.amount}" if entry.amount else ""
        status = "" if entry.status == "已记" else f"，状态：{entry.status}"
        lines.append(
            f"- {ident}{entry.subject or '（未定）'} 对 {entry.counterparty or '（未定）'}"
            f"（{entry.kind}）：{entry.description}{amount}（第{entry.chapter}章{status}）"
        )
    return "\n".join(lines)


def build_action_messages(
    character: EmergenceCharacterState,
    chapter_no: int,
    chapter_title: str,
    ledger: list[EmergenceLedgerEntry],
    hint: str = "",
) -> list[dict]:
    system = (
        "你在模拟一本小说里的一个角色。你只知道自己想要什么、这一章打算怎么做、"
        "以及只有你知道的秘密。你不知道别的角色心里在想什么，也不知道作者给主角"
        "安排了什么后手或结局。请完全站在「我」的立场做决定，不要替别人考虑，"
        "也不要让着主角。只输出 JSON。"
    )
    user = (
        f"【角色：{character.name}】\n"
        f"定位：{character.role or '未填写'}\n"
        f"我想要：{character.want or '未填写'}\n"
        f"这一章我打算：{character.plan or '未填写'}\n"
        f"只有我知道：{character.secret or '（无）'}\n\n"
        f"公开的账本（所有人都能看到）：\n{ledger_text(ledger)}\n\n"
        f"现在是第 {chapter_no} 章，章节标题：{chapter_title or '未定'}\n"
        f"作者给本章的提示：{hint or '（无，你自己看着办）'}\n\n"
        "请输出 JSON："
        '{"action":"我这一章实际做了什么","hidden_motive":"我这么做真正的、'
        '别人不知道的动因"}'
    )
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def build_collision_messages(
    chapter_no: int,
    chapter_title: str,
    actions: list[EmergenceAction],
    ledger: list[EmergenceLedgerEntry],
) -> list[dict]:
    system = (
        "你是小说世界的裁决者。每个角色已经按自己的目标出手，彼此信息不对称。"
        "请判定这些行动撞在一起会发生什么：谁占上风、谁吃亏、产生了什么事实，"
        "以及哪些东西要记进账本（谁欠谁、钱物在谁手里）。要保持「对手不会让着主角」"
        "和「发生过的就算数」。只输出 JSON。"
    )
    action_lines = "\n".join(
        f"- {item.character_name}：{item.action}" for item in actions
    )
    user = (
        f"第 {chapter_no} 章（{chapter_title or '未定'}），各角色出手如下"
        f"（这只是他们各自的行动，彼此并不知情）：\n{action_lines}\n\n"
        f"当前账本：\n{ledger_text(ledger)}\n\n"
        "请输出 JSON：\n"
        '{"events":["碰出来的情节点1","情节点2"],'
        '"winners":["占上风的人"],"losers":["吃亏的人"],'
        '"ledger_delta":[{"op":"add|update|settle","entry_id":"更新/结清时必须填写账本中的条目ID",'
        '"subject":"谁","counterparty":"对谁","kind":"debt|holding|favor|event",'
        '"description":"记什么","amount":"多少","chapter":13}]}'
    )
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def build_write_messages(
    chapter_no: int,
    chapter_title: str,
    characters: list[EmergenceCharacterState],
    actions: list[EmergenceAction],
    collision: EmergenceCollision,
    ledger: list[EmergenceLedgerEntry],
) -> list[dict]:
    system = (
        "你是网文写手。根据已经碰出来的情节事实写这一章正文，"
        "不要改写法：对手不让着主角，发生过的就算数。写具体的人和对话，"
        "不要总结式陈述。先给一个章标题，再写正文。只输出 JSON。"
    )
    action_lines = "\n".join(f"- {item.character_name}：{item.action}" for item in actions)
    event_lines = "\n".join(f"- {event}" for event in collision.events)
    names = "、".join(character.name for character in characters)
    user = (
        f"第 {chapter_no} 章，原章节标题：{chapter_title or '未定'}，出场人物：{names}\n\n"
        f"本章已经碰出来的事实（必须照此写，不要推翻）：\n{event_lines}\n\n"
        f"各角色出手：\n{action_lines}\n\n"
        f"账本：\n{ledger_text(ledger)}\n\n"
        "请输出 JSON：{\"title\":\"章标题\",\"prose\":\"正文，段落用\\n分隔\"}"
    )
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def extract_json_object(text: str) -> dict:
    """Extract the first balanced JSON object from a model reply."""

    raw = (text or "").strip()
    if not raw:
        raise ValueError("empty model output")
    start = raw.find("{")
    if start < 0:
        raise ValueError("no JSON object in model output")
    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(raw)):
        char = raw[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                import json

                parsed = json.loads(raw[start:index + 1])
                if not isinstance(parsed, dict):
                    raise ValueError("JSON root is not an object")
                return parsed
    raise ValueError("unterminated JSON object")


def parse_action(raw: str, character: EmergenceCharacterState) -> EmergenceAction:
    obj = extract_json_object(raw)
    action = str(obj.get("action", "")).strip()
    if not action:
        raise ValueError("missing action")
    return EmergenceAction(
        character_id=character.entry_id or character.name,
        character_name=character.name,
        action=action[:4000],
        hidden_motive=str(obj.get("hidden_motive", "")).strip()[:4000],
    )


def _text_list(value) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip()[:500] for item in value if str(item).strip()][:30]


def _int(value, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def parse_collision(raw: str, chapter_no: int) -> EmergenceCollision:
    obj = extract_json_object(raw)
    delta_rows = obj.get("ledger_delta", [])
    deltas: list[EmergenceLedgerDelta] = []
    if isinstance(delta_rows, list):
        for row in delta_rows[:40]:
            if not isinstance(row, dict):
                continue
            op = str(row.get("op", "add")).strip().lower()
            if op not in ALLOWED_OPS:
                op = "add"
            kind = str(row.get("kind", "event")).strip().lower()
            if kind not in ALLOWED_KINDS:
                kind = "event"
            deltas.append(EmergenceLedgerDelta(
                op=op,
                entry_id=str(row.get("entry_id", "")).strip()[:64],
                subject=str(row.get("subject", "")).strip()[:100],
                counterparty=str(row.get("counterparty", "")).strip()[:100],
                kind=kind,
                description=str(row.get("description", "")).strip()[:500],
                amount=str(row.get("amount", "")).strip()[:100],
                chapter=_int(row.get("chapter"), chapter_no),
                keyword=str(row.get("keyword", "")).strip()[:100],
            ))
    events = _text_list(obj.get("events", []))
    if not events:
        raise ValueError("missing collision events")
    return EmergenceCollision(
        events=events,
        winners=_text_list(obj.get("winners", [])),
        losers=_text_list(obj.get("losers", [])),
        ledger_delta=deltas,
    )


def parse_write(raw: str) -> tuple[str, str]:
    obj = extract_json_object(raw)
    title = str(obj.get("title", "")).strip()[:200]
    prose = str(obj.get("prose", "")).strip()
    if not prose:
        raise ValueError("missing prose")
    return title, prose[:190_000]


def _new_entry_id() -> str:
    return f"led-{uuid4().hex}"


def _find_entry_index(delta: EmergenceLedgerDelta, entries: list[EmergenceLedgerEntry]) -> int | None:
    if delta.entry_id:
        for index, entry in enumerate(entries):
            if entry.entry_id == delta.entry_id:
                return index
    candidates = [
        index for index, entry in enumerate(entries)
        if (not delta.subject or entry.subject == delta.subject)
        and (not delta.counterparty or entry.counterparty == delta.counterparty)
        and (not delta.keyword or delta.keyword in entry.description)
    ]
    if len(candidates) == 1:
        return candidates[0]
    if delta.description:
        exact = [
            index for index, entry in enumerate(entries)
            if entry.description == delta.description
            and (not delta.subject or entry.subject == delta.subject)
        ]
        if len(exact) == 1:
            return exact[0]
    return None


def apply_ledger_delta(
    entries: list[EmergenceLedgerEntry],
    deltas: list[EmergenceLedgerDelta],
    chapter_no: int,
) -> tuple[list[EmergenceLedgerEntry], list[EmergenceLedgerDelta]]:
    """Return (new ledger, normalized applied deltas) without mutating inputs."""

    result = [entry.model_copy(deep=True) for entry in entries]
    for entry in result:
        if not entry.entry_id:
            entry.entry_id = _new_entry_id()
    used_ids = {entry.entry_id for entry in result}
    normalized: list[EmergenceLedgerDelta] = []

    for delta in deltas:
        if delta.op in ("update", "settle"):
            index = _find_entry_index(delta, result)
            if index is None:
                if delta.op == "update" and delta.description:
                    # The model forgot the id and no unique fallback matched: keep the fact as a new row.
                    entry_id = delta.entry_id if delta.entry_id and delta.entry_id not in used_ids else _new_entry_id()
                    used_ids.add(entry_id)
                    result.append(EmergenceLedgerEntry(
                        entry_id=entry_id,
                        subject=delta.subject,
                        counterparty=delta.counterparty,
                        kind=delta.kind,
                        description=delta.description,
                        amount=delta.amount,
                        chapter=delta.chapter or chapter_no,
                        status="已记",
                    ))
                    normalized.append(delta.model_copy(update={
                        "op": "add", "entry_id": entry_id, "chapter": delta.chapter or chapter_no,
                    }))
                elif delta.op == "update" and delta.entry_id:
                    # Unknown id with no description: skip rather than corrupt another row.
                    continue
                continue
            entry = result[index]
            if delta.op == "settle":
                entry.status = "已了"
                normalized.append(delta.model_copy(update={
                    "entry_id": entry.entry_id,
                    "subject": entry.subject,
                    "counterparty": entry.counterparty,
                    "kind": entry.kind,
                    "description": entry.description,
                    "amount": entry.amount,
                    "chapter": delta.chapter or chapter_no,
                }))
            else:
                if delta.subject:
                    entry.subject = delta.subject
                if delta.counterparty:
                    entry.counterparty = delta.counterparty
                if delta.kind:
                    entry.kind = delta.kind
                if delta.description:
                    entry.description = delta.description
                if delta.amount:
                    entry.amount = delta.amount
                if delta.chapter:
                    entry.chapter = delta.chapter
                normalized.append(delta.model_copy(update={
                    "entry_id": entry.entry_id,
                    "subject": entry.subject,
                    "counterparty": entry.counterparty,
                    "kind": entry.kind,
                    "description": entry.description,
                    "amount": entry.amount,
                    "chapter": delta.chapter or entry.chapter,
                }))
            continue

        # add
        entry_id = delta.entry_id if delta.entry_id and delta.entry_id not in used_ids else _new_entry_id()
        used_ids.add(entry_id)
        row = EmergenceLedgerEntry(
            entry_id=entry_id,
            subject=delta.subject,
            counterparty=delta.counterparty,
            kind=delta.kind if delta.kind in ALLOWED_KINDS else "event",
            description=delta.description,
            amount=delta.amount,
            chapter=delta.chapter or chapter_no,
            status="已记",
        )
        result.append(row)
        normalized.append(delta.model_copy(update={
            "op": "add",
            "entry_id": entry_id,
            "kind": row.kind,
            "chapter": row.chapter,
        }))

    return result, normalized