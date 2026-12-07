"""Serialize mutually-crossed retrofit orders that share each other's panes.

东楼 E13/E14 互为对照：E13 的改造单以 E14 为空白对照，E14 的改造单以 E13
为对照。两张单可以同时登记，但两张单不能同时“占用”对方作为对照评估槽位：

- 每张互为对照的单在 ``control_queue_items`` 中按登记顺序获得一个轮转位置；
- 位置最靠前且尚未签署的单为 ``active``（持有对照占用），其余为 ``waiting``；
- 一张单签署复勘后变为 ``completed``，同一配对的下一张单自动轮到（``active``），
  轮转时重新核查其对照窗当前是否已被改造，并把结果落为事件与快照；
- 已签署报告通过 ``followup_reports.control_pane/control_snapshot`` 冻结
  签字时的对照与配对日，之后排队或对照状态变化都不回改报告。

所有状态都可通过 ``GET /retrofits/{code}/queue``、``/track`` 与
``GET /buildings/{code}/control-queue`` 回查，事件表保留排队原因的演变。
"""
from datetime import date, datetime, timezone
from typing import Any

from psycopg.types.json import Jsonb

from core.errors import DomainError

STATE_WAITING = "waiting"
STATE_ACTIVE = "active"
STATE_COMPLETED = "completed"

REASON_WAITING = "waiting_peer_turn"
REASON_ACTIVE_UNTREATED = "turn_active_control_untreated"
REASON_ACTIVE_RETROFITTED = "turn_active_control_retrofitted"
REASON_COMPLETED = "signed_completed"
REASON_INDEPENDENT = "not_in_mutual_pair"

_PEER_STATE_LABEL = {
    "planned": "已登记、待施工",
    "installed": "已登记施工回执、待签署复勘",
    "certified": "已签署复勘",
}


def iso(value: Any) -> Any:
    """Serialize date/datetime values for JSON views; leave other values alone."""
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


def _order_state(row) -> str:
    signed_at = row.get("report_signed_at")
    if signed_at is None:
        signed_at = row.get("signed_at")
    if signed_at is not None or row.get("state") == "certified":
        return "certified"
    if row.get("installed_on") is not None or row.get("state") == "installed":
        return "installed"
    return "planned"


def recheck_control(conn, building_code: str, control_pane: str) -> dict:
    """Re-check the current retrofit state of a control pane at its turn.

    The control pane is itself the target of (at least) one retrofit order in
    the mutual pair; the latest order targeting it tells whether the blank
    control has already been transformed when the queued order gets its turn.
    """
    row = conn.execute(
        "SELECT r.code, r.installed_on, r.installed_by, r.opened_at, "
        "f.signed_at, f.disposition "
        "FROM retrofit_orders r "
        "LEFT JOIN followup_reports f ON f.order_code = r.code "
        "WHERE r.building_code = %s AND r.target_pane = %s "
        "ORDER BY r.opened_at DESC, r.code DESC LIMIT 1",
        (building_code, control_pane),
    ).fetchone()
    checked_at = datetime.now(timezone.utc).isoformat()
    if row is None:
        return {
            "control_pane": control_pane,
            "retrofitted": False,
            "retrofit_order_code": None,
            "installed_on": None,
            "installed_by": None,
            "certified": False,
            "disposition": None,
            "checked_at": checked_at,
        }
    certified = row["signed_at"] is not None
    return {
        "control_pane": control_pane,
        "retrofitted": row["installed_on"] is not None,
        "retrofit_order_code": row["code"],
        "installed_on": iso(row["installed_on"]),
        "installed_by": row["installed_by"],
        "certified": certified,
        "disposition": row["disposition"],
        "signed_at": iso(row["signed_at"]),
        "checked_at": checked_at,
    }


def control_pane_view(conn, building_code: str, pane_code: str) -> dict:
    """Current control pane catalog data plus its live retrofit status."""
    pane_row = conn.execute(
        "SELECT * FROM facade_panes WHERE building_code = %s AND code = %s",
        (building_code, pane_code),
    ).fetchone()
    if pane_row is None:
        raise DomainError(404, f"Control pane {pane_code} not found")
    recheck = recheck_control(conn, building_code, pane_code)
    if recheck["certified"]:
        retrofit_status = "certified"
    elif recheck["retrofitted"]:
        retrofit_status = "installed"
    else:
        retrofit_status = "untreated"
    return {
        **pane_row,
        "retrofit_status": retrofit_status,
        "retrofit_order_code": recheck["retrofit_order_code"],
        "installed_on": recheck["installed_on"],
        "certified": recheck["certified"],
    }


def get_queue_item(conn, order_code: str):
    return conn.execute(
        "SELECT * FROM control_queue_items WHERE order_code = %s", (order_code,)
    ).fetchone()


def _event(conn, pair_id: int, order_code: str | None, event: str,
           reason_code: str | None = None, detail: dict | None = None,
           actor: str | None = None) -> None:
    conn.execute(
        "INSERT INTO control_queue_events "
        "(pair_id, order_code, event, reason_code, detail, actor) "
        "VALUES (%s, %s, %s, %s, %s, %s)",
        (pair_id, order_code, event, reason_code, Jsonb(detail or {}), actor),
    )


def _reason_for(state: str, *, order_code: str, control_pane: str,
                peer_code: str, peer_state: str, signed_at=None,
                recheck: dict | None = None) -> tuple[str, str]:
    if state == STATE_COMPLETED:
        when = iso(signed_at) if signed_at else ""
        return REASON_COMPLETED, (
            f"本单复勘已于 {when} 签署；签字时使用的对照窗 {control_pane} "
            "与配对巡查日已冻结在复勘报告快照中，后续排队或对照改造不影响本报告。"
        )
    if state == STATE_WAITING:
        label = _PEER_STATE_LABEL.get(peer_state, peer_state)
        return REASON_WAITING, (
            f"两张单互为对照，按登记顺序串行占用对方：配对单 {peer_code} "
            f"（当前{label}）正持有对照轮转，本单 {order_code} 排队等待；"
            f"待 {peer_code} 签完复勘后轮到本单，届时将重新核查对照窗 "
            f"{control_pane} 是否已改造。"
        )
    assert state == STATE_ACTIVE
    if recheck and recheck.get("retrofitted"):
        return REASON_ACTIVE_RETROFITTED, (
            f"已轮到本单 {order_code}；轮到时重查对照：对照窗 {control_pane} "
            f"已由改造单 {recheck['retrofit_order_code']} 于 "
            f"{recheck['installed_on']} 完成施工"
            + ("并已签署复勘。" if recheck.get("certified") else "，复勘尚未签署。")
            + "签署时将把这一对照状态与配对日一并冻结。"
        )
    return REASON_ACTIVE_UNTREATED, (
        f"已轮到本单 {order_code}；重查对照窗 {control_pane} 目前尚未登记改造，"
        "可继续录入施工回执并完成施工前后配对巡查与复勘签署。"
    )


def _pair_groups(conn, building_code: str) -> list[dict]:
    rows = conn.execute(
        "SELECT r1.code AS order_code, r1.target_pane AS target_pane, "
        "r1.control_pane AS control_pane, r1.opened_at AS opened_at "
        "FROM retrofit_orders r1 "
        "JOIN retrofit_orders r2 "
        "  ON r2.building_code = r1.building_code "
        " AND r2.target_pane = r1.control_pane "
        " AND r2.control_pane = r1.target_pane "
        " AND r2.code <> r1.code "
        "WHERE r1.building_code = %s",
        (building_code,),
    ).fetchall()
    grouped: dict[tuple[str, str], dict[str, dict]] = {}
    for row in rows:
        panes = tuple(sorted((row["target_pane"], row["control_pane"])))
        grouped.setdefault(panes, {})[row["order_code"]] = row
    return [
        {"panes": panes, "members": list(members.values())}
        for panes, members in grouped.items()
        if len(members) == 2
    ]


def sync_building_queue(conn, building_code: str, actor: str | None = None) -> list[dict]:
    """Reconcile every mutual-control pair at a building with order lifecycle.

    Safe to call inside an open transaction; callers already take the building
    row lock for writes, and this function takes it too so concurrent
    registrations/signings serialize on the same building.
    """
    conn.execute("SELECT code FROM buildings WHERE code = %s FOR UPDATE", (building_code,))
    synced: list[dict] = []
    for group in _pair_groups(conn, building_code):
        pane_a, pane_b = group["panes"]
        pair_key = f"{building_code}:{pane_a}~{pane_b}"
        pair = conn.execute(
            "INSERT INTO control_queue_pairs (building_code, pair_key, pane_a, pane_b) "
            "VALUES (%s, %s, %s, %s) "
            "ON CONFLICT (pair_key) DO UPDATE SET updated_at = now() "
            "RETURNING id",
            (building_code, pair_key, pane_a, pane_b),
        ).fetchone()
        pair_id = pair["id"]

        members = sorted(group["members"], key=lambda r: (r["opened_at"], r["order_code"]))
        full: dict[str, dict] = {}
        for member in members:
            full[member["order_code"]] = conn.execute(
                "SELECT r.*, f.signed_at AS report_signed_at, f.disposition AS report_disposition "
                "FROM retrofit_orders r "
                "LEFT JOIN followup_reports f ON f.order_code = r.code "
                "WHERE r.code = %s",
                (member["order_code"],),
            ).fetchone()

        turn_assigned = False
        plans: list[dict] = []
        for position, member in enumerate(members, start=1):
            code = member["order_code"]
            order_row = full[code]
            completed = order_row["report_signed_at"] is not None
            if completed:
                state = STATE_COMPLETED
            elif not turn_assigned:
                state = STATE_ACTIVE
                turn_assigned = True
            else:
                state = STATE_WAITING
            peer_code = next(m["order_code"] for m in members if m["order_code"] != code)
            peer_state = _order_state(full[peer_code])
            recheck = recheck_control(conn, building_code, order_row["control_pane"])
            reason_code, reason = _reason_for(
                state,
                order_code=code,
                control_pane=order_row["control_pane"],
                peer_code=peer_code,
                peer_state=peer_state,
                signed_at=order_row["report_signed_at"],
                recheck=recheck,
            )
            plans.append({
                "code": code, "position": position, "state": state,
                "reason_code": reason_code, "reason": reason,
                "peer_code": peer_code, "order_row": order_row, "recheck": recheck,
            })

        for plan in plans:
            code = plan["code"]
            old = get_queue_item(conn, code)
            installed_on_param = (
                date.fromisoformat(plan["recheck"]["installed_on"])
                if plan["recheck"].get("installed_on") else None
            )
            conn.execute(
                "INSERT INTO control_queue_items ("
                "order_code, pair_id, position, queue_state, reason_code, reason, "
                "peer_order_code, control_pane, activated_at, completed_at, "
                "last_rechecked_at, control_retrofitted, control_retrofit_order, "
                "control_installed_on, recheck_detail"
                ") VALUES (%s,%s,%s,%s,%s,%s,%s,%s,"
                "CASE WHEN %s = 'active' THEN now() ELSE NULL END,"
                "CASE WHEN %s = 'completed' THEN now() ELSE NULL END,"
                "now(), %s, %s, %s, %s"
                ") "
                "ON CONFLICT (order_code) DO UPDATE SET "
                "pair_id = EXCLUDED.pair_id, position = EXCLUDED.position, "
                "queue_state = EXCLUDED.queue_state, reason_code = EXCLUDED.reason_code, "
                "reason = EXCLUDED.reason, peer_order_code = EXCLUDED.peer_order_code, "
                "control_pane = EXCLUDED.control_pane, "
                "activated_at = COALESCE(control_queue_items.activated_at, "
                "  CASE WHEN EXCLUDED.queue_state = 'active' THEN now() END), "
                "completed_at = COALESCE(control_queue_items.completed_at, "
                "  CASE WHEN EXCLUDED.queue_state = 'completed' THEN now() END), "
                "last_rechecked_at = now(), "
                "control_retrofitted = EXCLUDED.control_retrofitted, "
                "control_retrofit_order = EXCLUDED.control_retrofit_order, "
                "control_installed_on = EXCLUDED.control_installed_on, "
                "recheck_detail = EXCLUDED.recheck_detail, updated_at = now()",
                (
                    code, pair_id, plan["position"], plan["state"],
                    plan["reason_code"], plan["reason"], plan["peer_code"],
                    plan["order_row"]["control_pane"],
                    plan["state"], plan["state"],
                    plan["recheck"]["retrofitted"],
                    plan["recheck"]["retrofit_order_code"],
                    installed_on_param,
                    Jsonb(plan["recheck"]),
                ),
            )

            if old is None:
                _event(conn, pair_id, code, "registered", detail={
                    "position": plan["position"], "pair_key": pair_key,
                    "target_pane": plan["order_row"]["target_pane"],
                    "control_pane": plan["order_row"]["control_pane"],
                }, actor=actor)
                if plan["state"] == STATE_WAITING:
                    _event(conn, pair_id, code, "queued", reason_code=plan["reason_code"],
                           detail={"peer_order_code": plan["peer_code"]}, actor=actor)
                elif plan["state"] == STATE_ACTIVE:
                    _event(conn, pair_id, code, "turn_activated",
                           reason_code=plan["reason_code"], actor=actor)
                    _event(conn, pair_id, code, "control_rechecked",
                           reason_code=plan["reason_code"], detail=plan["recheck"], actor=actor)
                    if plan["recheck"]["retrofitted"]:
                        _event(conn, pair_id, code, "control_retrofitted",
                               detail=plan["recheck"], actor=actor)
                elif plan["state"] == STATE_COMPLETED:
                    _event(conn, pair_id, code, "report_signed",
                           detail={"disposition": plan["order_row"]["report_disposition"]},
                           actor=actor)
                continue

            old_state = old["queue_state"]
            if old_state != plan["state"]:
                if old_state == STATE_WAITING and plan["state"] == STATE_ACTIVE:
                    _event(conn, pair_id, code, "turn_activated",
                           reason_code=plan["reason_code"], actor=actor)
                    _event(conn, pair_id, code, "control_rechecked",
                           reason_code=plan["reason_code"], detail=plan["recheck"], actor=actor)
                    if plan["recheck"]["retrofitted"]:
                        _event(conn, pair_id, code, "control_retrofitted",
                               detail=plan["recheck"], actor=actor)
                    _event(conn, pair_id, plan["peer_code"], "queue_advanced",
                           detail={"next_order_code": code}, actor=actor)
                elif plan["state"] == STATE_COMPLETED:
                    _event(conn, pair_id, code, "report_signed",
                           detail={"disposition": plan["order_row"]["report_disposition"],
                                   "effect": None}, actor=actor)
            elif bool(old["control_retrofitted"]) != bool(plan["recheck"]["retrofitted"]):
                _event(conn, pair_id, code, "control_rechecked",
                       detail=plan["recheck"], actor=actor)
                if plan["recheck"]["retrofitted"]:
                    _event(conn, pair_id, code, "control_retrofitted",
                           detail=plan["recheck"], actor=actor)
            synced.append(code)
    return synced


def _event_view(row) -> dict:
    return {
        "id": row["id"],
        "event": row["event"],
        "reason_code": row["reason_code"],
        "detail": row["detail"],
        "actor": row["actor"],
        "happened_at": iso(row["happened_at"]),
    }


def queue_item_view(conn, order_code: str) -> dict:
    """Full traceable queue view for one order: reason, current control, events."""
    from domain.retrofits import order

    order_row = order(conn, order_code)
    item = get_queue_item(conn, order_code)
    if item is None:
        return {
            "mutual": False,
            "order_code": order_code,
            "queue_state": "independent",
            "reason_code": REASON_INDEPENDENT,
            "reason": "该改造单没有与另一张单互为对照，不进入对照串行排队。",
            "queue_reason": "该改造单没有与另一张单互为对照，不进入对照串行排队。",
            "current_control": control_pane_view(
                conn, order_row["building_code"], order_row["control_pane"]),
            "control_recheck": recheck_control(
                conn, order_row["building_code"], order_row["control_pane"]),
            "events": [],
        }

    pair = conn.execute(
        "SELECT * FROM control_queue_pairs WHERE id = %s", (item["pair_id"],)
    ).fetchone()
    peer = conn.execute(
        "SELECT r.code, r.target_pane, r.control_pane, r.opened_at, "
        "r.installed_on, f.signed_at, f.disposition "
        "FROM retrofit_orders r LEFT JOIN followup_reports f ON f.order_code = r.code "
        "WHERE r.code = %s",
        (item["peer_order_code"],),
    ).fetchone()
    peer_state = _order_state(peer)
    event_rows = conn.execute(
        "SELECT id, event, reason_code, detail, actor, happened_at "
        "FROM control_queue_events WHERE order_code = %s ORDER BY id DESC LIMIT 50",
        (order_code,),
    ).fetchall()
    queue_size = conn.execute(
        "SELECT count(*) AS n FROM control_queue_items WHERE pair_id = %s",
        (item["pair_id"],),
    ).fetchone()["n"]
    recheck_detail = item["recheck_detail"] or {}
    return {
        "mutual": True,
        "order_code": order_code,
        "pair_id": item["pair_id"],
        "pair_key": pair["pair_key"],
        "panes": [pair["pane_a"], pair["pane_b"]],
        "position": item["position"],
        "queue_size": queue_size,
        "queue_state": item["queue_state"],
        "reason_code": item["reason_code"],
        "reason": item["reason"],
        "queue_reason": item["reason"],
        "queue_reason_code": item["reason_code"],
        "peer_order_code": item["peer_order_code"],
        "peer": {
            "order_code": peer["code"],
            "target_pane": peer["target_pane"],
            "control_pane": peer["control_pane"],
            "state": peer_state,
            "installed_on": iso(peer["installed_on"]),
            "signed_at": iso(peer["signed_at"]),
            "disposition": peer["disposition"],
        },
        "control_pane": item["control_pane"],
        "current_control": control_pane_view(
            conn, order_row["building_code"], item["control_pane"]),
        "control_recheck": recheck_detail,
        "control_retrofitted": item["control_retrofitted"],
        "control_retrofit_order": item["control_retrofit_order"],
        "control_installed_on": iso(item["control_installed_on"]),
        "activated_at": iso(item["activated_at"]),
        "completed_at": iso(item["completed_at"]),
        "last_rechecked_at": iso(item["last_rechecked_at"]),
        "events": [_event_view(row) for row in event_rows],
    }


def pair_views(conn, building_code: str) -> list[dict]:
    pairs = conn.execute(
        "SELECT * FROM control_queue_pairs WHERE building_code = %s ORDER BY id",
        (building_code,),
    ).fetchall()
    result = []
    for pair in pairs:
        item_codes = [
            row["order_code"]
            for row in conn.execute(
                "SELECT order_code FROM control_queue_items WHERE pair_id = %s "
                "ORDER BY position", (pair["id"],)
            ).fetchall()
        ]
        result.append({
            "pair_id": pair["id"],
            "pair_key": pair["pair_key"],
            "building_code": pair["building_code"],
            "panes": [pair["pane_a"], pair["pane_b"]],
            "created_at": iso(pair["created_at"]),
            "updated_at": iso(pair["updated_at"]),
            "items": [queue_item_view(conn, code) for code in item_codes],
        })
    return result


def follow_up_summary(report_row) -> dict | None:
    if report_row is None:
        return None
    paired_days = [
        {
            "before_round": item.get("before_round"),
            "after_round": item.get("after_round"),
            "before_day": item.get("before_day"),
            "after_day": item.get("after_day"),
            "band": item.get("band"),
            "weather": item.get("weather"),
        }
        for item in (report_row["paired_rounds"] or [])
    ]
    return {
        "order_code": report_row["order_code"],
        "disposition": report_row["disposition"],
        "observed_effect": report_row["observed_effect"],
        "signed_by": report_row["signed_by"],
        "signed_at": iso(report_row["signed_at"]),
        "control_pane": report_row.get("control_pane"),
        "control_snapshot": report_row.get("control_snapshot"),
        "paired_days": paired_days,
        "paired_round_count": len(paired_days),
        "metrics": report_row["metrics"],
    }


def track_view(conn, order_code: str) -> dict:
    """One-shot 回查 view: order state + queue reason + current control + result."""
    from domain.retrofits import order

    order_row = order(conn, order_code)
    queue = queue_item_view(conn, order_code)
    report_row = conn.execute(
        "SELECT * FROM followup_reports WHERE order_code = %s", (order_code,)
    ).fetchone()
    return {
        "order": order_row,
        "order_code": order_code,
        "order_state": order_row["state"],
        "mutual_control": queue["mutual"],
        "queue": queue,
        "queue_state": queue["queue_state"],
        "queue_reason": queue.get("reason"),
        "current_control": queue.get("current_control"),
        "follow_up": follow_up_summary(report_row),
        "follow_up_result": follow_up_summary(report_row),
    }


def ensure_turn_for_signing(conn, order_code: str) -> None:
    """Block signing while an earlier pair member still holds the turn."""
    item = get_queue_item(conn, order_code)
    if item is None:
        return
    if item["queue_state"] == STATE_WAITING:
        raise DomainError(
            409,
            "两张互为对照的改造单按登记顺序串行签署，本单仍在排队：" + item["reason"],
        )
