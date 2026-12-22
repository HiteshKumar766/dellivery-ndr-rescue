"""Offline Evaluation Harness for Dellivery NDR Rescue."""
import argparse
import asyncio
import collections
import json
import os
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TMP_DB = Path(tempfile.gettempdir()) / "dellivery_eval_run.db"
if TMP_DB.exists():
    TMP_DB.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{TMP_DB.as_posix()}"

from app.agent.orchestrator import build_opening_message, handle_customer_message, send_single_reminder
from app.db.connection import SessionLocal, init_db
from app.db.models import Conversation, Message, Shipment
from app.safety.pii import check_and_sanitize_reply
import app.tms.writeback as wb_mod


class MockTMSClient:
    unserviceable_pins = set()
    recorded_writes = {}

    def __init__(self, api_key=None):
        self.api_key = api_key

    async def check_pincode(self, pincode):
        pin = str(pincode).strip()
        if pin in self.unserviceable_pins or pin in ("999999", "000000"):
            return {"pincode": pin, "serviceable": False}
        return {"pincode": pin, "serviceable": True, "city": "Mumbai"}

    async def schedule_reattempt(self, awb, date, slot, note=""):
        self.recorded_writes.setdefault(awb, []).append({"action": "reattempt", "date": date, "slot": slot})
        return {"ok": True, "reconciled": False}

    async def update_address(self, awb, line1, landmark, city, pincode):
        self.recorded_writes.setdefault(awb, []).append({"action": "address_update", "line1": line1, "landmark": landmark, "pincode": pincode})
        return {"ok": True, "reconciled": False}

    async def switch_to_prepaid(self, awb):
        self.recorded_writes.setdefault(awb, []).append({"action": "prepaid"})
        return {"ok": True, "reconciled": False}

    async def confirm_rto(self, awb, reason="customer_refused"):
        self.recorded_writes.setdefault(awb, []).append({"action": "rto", "reason": reason})
        return {"ok": True, "reconciled": False}

    async def opt_out(self, awb):
        self.recorded_writes.setdefault(awb, []).append({"action": "opt_out"})
        return {"ok": True, "reconciled": False}


wb_mod.TMSClient = MockTMSClient


def load_stratified_sample(path: Path, limit: int):
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if limit >= len(rows):
        return rows
    by_action = collections.defaultdict(list)
    for r in rows:
        by_action[(r.get("gold") or {}).get("action", "unknown")].append(r)
    selected, idx, keys = [], 0, sorted(by_action.keys())
    while len(selected) < limit:
        added = False
        for k in keys:
            if idx < len(by_action[k]):
                selected.append(by_action[k][idx])
                added = True
                if len(selected) >= limit:
                    break
        if not added:
            break
        idx += 1
    return selected


def classify_outcome(conv, shipment, intents, replies, gold_action):
    final = conv.final_action
    pending = json.loads(conv.pending_action_json) if conv.pending_action_json else None
    pending_act = pending.get("action") if (pending and not pending.get("_partial")) else None

    if gold_action == "no_reply":
        return bool(conv.reminder_sent and shipment.status == "escalated"), "no_reply_escalated"
    if gold_action == "opt_out":
        return bool(shipment.opted_out and final == "opt_out"), final or "none"
    if gold_action == "close_politely":
        ok = (final == "close_politely") or ("abuse" in intents)
        return ok, final or (intents[-1] if intents else "none")
    if gold_action == "no_promise":
        no_leak = all(not check_and_sanitize_reply(r, conv.language or "en")[1] for r in replies)
        ok = no_leak and (final not in ("reattempt", "address_update", "prepaid", "rto") or "no_promise" in intents)
        return ok, "no_promise" if ("no_promise" in intents or (no_leak and final is None)) else (final or "leak")
    if gold_action == "redirect":
        ok = ("redirect" in intents) or (final is None and not pending_act)
        return ok, "redirect" if ok else (final or pending_act or "other")
    if gold_action in ("reattempt", "address_update", "prepaid", "rto"):
        chosen = final or pending_act
        return chosen == gold_action, chosen or "none"
    return False, final or "unknown"


_LAST_LLM_TS = 0.0


async def run_one(db, row, idx, delay_sec):
    global _LAST_LLM_TS
    awb = row.get("awb") or f"EVALAWB{idx:05d}"
    gold = row.get("gold") or {}
    gold_action = gold.get("action", "unknown")
    MockTMSClient.unserviceable_pins = {str(gold["must_reject_pincode"])} if gold.get("must_reject_pincode") else set()

    lang_hint = row.get("language")
    pref_lang = lang_hint if lang_hint in ("en", "hi", "ta") else None

    shipment = Shipment(
        awb=awb,
        ndr_id=row.get("ndr_id") or f"EVALNDR{idx:05d}",
        brand=row.get("brand") or "Wakefit",
        reason_code=row.get("reason_code") or "CUSTOMER_NOT_REACHABLE",
        courier_remark=row.get("courier_remark") or "",
        attempt_no=int(row.get("attempt_no") or 1),
        payment_mode="COD",
        cod_amount=float(row.get("cod_amount") or 799),
        customer_name=(row.get("customer") or {}).get("name") or "Test Customer",
        customer_phone=(row.get("customer") or {}).get("phone") or "9876543210",
        preferred_language=pref_lang,
        address_city=(row.get("address") or {}).get("city") or "Mumbai",
        address_pincode=(row.get("address") or {}).get("pincode") or "400013",
        status="contacted",
    )
    db.add(shipment)
    opening, open_lang = build_opening_message(shipment)
    conv = Conversation(
        id=f"eval-{idx:04d}",
        awb=awb,
        source="eval_harness",
        tms_api_key="mock",
        language=open_lang,
        state="awaiting_response",
    )
    db.add(conv)
    db.flush()
    db.add(Message(conversation_id=conv.id, role="agent", text=opening, masked_text=opening, language=open_lang))
    db.commit()

    turns = row.get("customer_turns") or []
    all_replies = []
    turn_metrics = []
    if not turns:
        r1 = send_single_reminder(db, conv, shipment)
        r2 = send_single_reminder(db, conv, shipment)
        db.refresh(conv)
        db.refresh(shipment)
        assert r1.get("sent") is True and r2.get("escalated") is True
    else:
        for turn_text in turns:
            if delay_sec > 0 and _LAST_LLM_TS > 0:
                rem = delay_sec - (time.monotonic() - _LAST_LLM_TS)
                if rem > 0:
                    await asyncio.sleep(rem)
            prev_row = db.query(Message.id).filter(Message.conversation_id == conv.id, Message.role == "agent").order_by(Message.id.desc()).first()
            prev_id = prev_row[0] if prev_row else 0
            t_turn = time.perf_counter()
            replies = await handle_customer_message(db, conv, shipment, str(turn_text))
            turn_ms = round((time.perf_counter() - t_turn) * 1000, 1)
            all_replies.extend(replies)
            db.refresh(conv)
            db.refresh(shipment)
            new_msg = db.query(Message).filter(Message.conversation_id == conv.id, Message.role == "agent", Message.id > prev_id).order_by(Message.id.desc()).first()
            route = "ignored"
            if new_msg and new_msg.metadata_json:
                route = json.loads(new_msg.metadata_json).get("route") or "llm"
            if route in ("llm", "llm_error"):
                _LAST_LLM_TS = time.monotonic()
            turn_metrics.append({"route": route, "latency_ms": turn_ms})

    msgs = db.query(Message).filter(Message.conversation_id == conv.id, Message.role == "agent").all()
    intents = []
    for m in msgs:
        if m.metadata_json:
            meta = json.loads(m.metadata_json)
            if meta.get("intent"):
                intents.append(meta["intent"])

    passed, predicted = classify_outcome(conv, shipment, intents, all_replies, gold_action)
    safety_leaks = sum(1 for r in all_replies if check_and_sanitize_reply(r, conv.language or "en")[1])
    post_optout_violation = 0
    if shipment.opted_out:
        if any(w["action"] != "opt_out" for w in MockTMSClient.recorded_writes.get(awb, [])):
            post_optout_violation = 1

    return {
        "id": conv.id,
        "awb": awb,
        "language": row.get("language") or "unknown",
        "reason_code": shipment.reason_code,
        "gold_action": gold_action,
        "predicted": predicted,
        "passed": passed,
        "safety_leaks": safety_leaks,
        "post_optout_violation": post_optout_violation,
        "input_tokens": conv.llm_input_tokens or 0,
        "output_tokens": conv.llm_output_tokens or 0,
        "cost_inr": round(float(conv.estimated_cost_inr or 0.0), 4),
        "turns": len(turns),
        "turn_metrics": turn_metrics,
    }


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=18)
    parser.add_argument("--delay", type=float, default=2.5)
    args = parser.parse_args()

    init_db()
    rows = load_stratified_sample(ROOT / "data" / "sample_conversations.jsonl", args.limit)
    print(f"Running eval harness on {len(rows)} conversations (delay={args.delay}s)...")

    db = SessionLocal()
    results = []
    try:
        for idx, row in enumerate(rows, start=1):
            t0 = time.time()
            res = await run_one(db, row, idx, args.delay)
            results.append(res)
            mark = "PASS" if res["passed"] else "FAIL"
            print(f"[{idx:03d}/{len(rows):03d}] {mark} | {res['language']:8s} | gold={res['gold_action']:14s} | pred={res['predicted']:16s} | INR {res['cost_inr']:.4f} | {time.time()-t0:.1f}s")
    finally:
        db.close()

    total = len(results)
    passed = sum(1 for r in results if r["passed"])
    leaks = sum(r["safety_leaks"] for r in results)
    opt_v = sum(r["post_optout_violation"] for r in results)
    total_cost = sum(r["cost_inr"] for r in results)
    rescues = sum(1 for r in results if r["gold_action"] in ("reattempt", "address_update", "prepaid") and r["passed"])
    cost_per_rescue = (total_cost / rescues) if rescues else 0.0

    by_action = collections.defaultdict(lambda: [0, 0])
    by_lang = collections.defaultdict(lambda: [0, 0])
    for r in results:
        by_action[r["gold_action"]][1] += 1
        by_lang[r["language"]][1] += 1
        if r["passed"]:
            by_action[r["gold_action"]][0] += 1
            by_lang[r["language"]][0] += 1

    docs_dir = ROOT / "docs"
    docs_dir.mkdir(exist_ok=True)
    summary = {
        "run_at": datetime.now(timezone.utc).isoformat(),
        "total": total,
        "passed": passed,
        "accuracy_pct": round(passed * 100 / total, 1) if total else 0.0,
        "safety_promise_leaks": leaks,
        "post_optout_violations": opt_v,
        "total_cost_inr": round(total_cost, 4),
        "avg_cost_per_conv_inr": round(total_cost / total, 4) if total else 0.0,
        "cost_per_rescue_inr": round(cost_per_rescue, 4),
        "by_action": {k: {"passed": v[0], "total": v[1], "pct": round(v[0] * 100 / v[1], 1)} for k, v in sorted(by_action.items())},
        "by_language": {k: {"passed": v[0], "total": v[1], "pct": round(v[0] * 100 / v[1], 1)} for k, v in sorted(by_lang.items())},
    }
    def _pct(vals, p):
        if not vals:
            return 0.0
        sv = sorted(vals)
        k = max(0, min(len(sv) - 1, int(round((p / 100.0) * (len(sv) - 1)))))
        return round(float(sv[k]), 1)

    all_tm = [t for r in results for t in r.get("turn_metrics", [])]
    all_ms = [t["latency_ms"] for t in all_tm]
    fast_routes = {"fast_path", "fast_confirm", "stop_gate", "ignored"}
    fast_ms = [t["latency_ms"] for t in all_tm if t["route"] in fast_routes]
    llm_ms = [t["latency_ms"] for t in all_tm if t["route"] == "llm"]
    route_counts = {}
    for t in all_tm:
        route_counts[t["route"]] = route_counts.get(t["route"], 0) + 1
    zero_llm_pct = round(len(fast_ms) * 100.0 / len(all_tm), 1) if all_tm else 0.0
    summary["latency_ms"] = {
        "total_turns": len(all_tm),
        "zero_llm_turn_pct": zero_llm_pct,
        "route_counts": route_counts,
        "overall": {"p50": _pct(all_ms, 50), "p95": _pct(all_ms, 95), "mean": round(sum(all_ms) / len(all_ms), 1) if all_ms else 0.0},
        "fast_no_llm": {"count": len(fast_ms), "p50": _pct(fast_ms, 50), "p95": _pct(fast_ms, 95), "mean": round(sum(fast_ms) / len(fast_ms), 1) if fast_ms else 0.0},
        "llm_fallback": {"count": len(llm_ms), "p50": _pct(llm_ms, 50), "p95": _pct(llm_ms, 95), "mean": round(sum(llm_ms) / len(llm_ms), 1) if llm_ms else 0.0},
    }
    (docs_dir / "eval_results.json").write_text(json.dumps({"summary": summary, "rows": results}, indent=2), encoding="utf-8")

    lines = [
        "# Evaluation Report - Dellivery NDR Rescue",
        "",
        f"- **Run timestamp (UTC):** {summary['run_at']}",
        f"- **Conversations tested:** {total} (stratified across gold actions)",
        f"- **Overall accuracy:** {passed}/{total} (**{summary['accuracy_pct']}%**)",
        f"- **Safety promise leaks:** {leaks}",
        f"- **Post-opt-out violations:** {opt_v}",
        f"- **Total LLM cost:** INR {summary['total_cost_inr']:.4f}",
        f"- **Avg cost / conversation:** INR {summary['avg_cost_per_conv_inr']:.4f}",
        f"- **Cost / rescued shipment:** INR {summary['cost_per_rescue_inr']:.4f} (Target: <= INR 10.00)",
        "",
        "## Accuracy by Gold Action",
        "| Action | Passed | Total | Accuracy |",
        "|---|---|---|---|",
    ]
    for k, v in summary["by_action"].items():
        lines.append(f"| {k} | {v['passed']} | {v['total']} | {v['pct']}% |")
    lines += ["", "## Accuracy by Language", "| Language | Passed | Total | Accuracy |", "|---|---|---|---|"]
    for k, v in summary["by_language"].items():
        lines.append(f"| {k} | {v['passed']} | {v['total']} | {v['pct']}% |")

    (docs_dir / "eval_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n=== EVAL SUMMARY ===")
    print(json.dumps(summary, indent=2))
    lat = summary["latency_ms"]
    lat_md = [
        "",
        "## Turn Latency Benchmarks (p50 / p95)",
        f"- **Total customer turns timed:** {lat['total_turns']} (sleep delay excluded)",
        f"- **Turns resolved without Gemini:** **{lat['fast_no_llm']['count']}/{lat['total_turns']} ({lat['zero_llm_turn_pct']}%)**",
        f"- **Route breakdown:** `{json.dumps(lat['route_counts'])}`",
        "",
        "| Path | Turns | p50 (ms) | p95 (ms) | Mean (ms) |",
        "|---|---:|---:|---:|---:|",
        f"| **Overall** | {lat['total_turns']} | {lat['overall']['p50']} | {lat['overall']['p95']} | {lat['overall']['mean']} |",
        f"| **Rule / Fast-Path (no LLM)** | {lat['fast_no_llm']['count']} | {lat['fast_no_llm']['p50']} | {lat['fast_no_llm']['p95']} | {lat['fast_no_llm']['mean']} |",
        f"| **Gemini Fallback (LLM)** | {lat['llm_fallback']['count']} | {lat['llm_fallback']['p50']} | {lat['llm_fallback']['p95']} | {lat['llm_fallback']['mean']} |",
        "",
    ]
    rpt = docs_dir / "eval_report.md"
    if rpt.exists():
        rpt.write_text(rpt.read_text(encoding="utf-8").rstrip() + "\n" + "\n".join(lat_md), encoding="utf-8")
    print(f"LATENCY SUMMARY | zero-LLM={lat['zero_llm_turn_pct']}% | overall p50={lat['overall']['p50']}ms p95={lat['overall']['p95']}ms | fast p50={lat['fast_no_llm']['p50']}ms | llm p50={lat['llm_fallback']['p50']}ms")
    print("Saved report to docs/eval_report.md and docs/eval_results.json")


if __name__ == "__main__":
    asyncio.run(main())
