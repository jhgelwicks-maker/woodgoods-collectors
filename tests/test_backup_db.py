"""tools/backup_db.py pull(): the lacrosse-only download the weekly badges job uses. No network."""
import json, os, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import backup_db as B  # noqa: E402

ROWS = {"event_history": [{"id": "1", "sport": "lacrosse"}, {"id": "2", "sport": "baseball"}, {"id": "3", "sport": "Lacrosse (girls)"}],
        "venues": [{"id": "v1"}, {"id": "v2"}]}


def _fake(filters):
    calls = []
    def get(url, key, **p):
        calls.append(p)
        if not p.get("table"):
            return {"tables": [{"name": n, "rows": len(r)} for n, r in ROWS.items()]}
        rows = ROWS[p["table"]]
        if filters and p.get("sport"): rows = [r for r in rows if B.of_sport(r, p["sport"])]
        return {"rows": rows, "next_after": None}
    return get, calls


def _pull(tmp_path, monkeypatch, filters):
    get, calls = _fake(filters)
    monkeypatch.setattr(B, "settings", lambda: ("u", "k"))
    monkeypatch.setattr(B, "get", get)
    B.pull(["event_history", "venues"], str(tmp_path), "lacrosse")
    read = lambda n: [json.loads(l)["id"] for l in open(tmp_path / f"{n}.jsonl")]
    return read("event_history"), read("venues"), calls


def test_lacrosse_only_whether_or_not_the_app_filters(tmp_path, monkeypatch):
    for filters in (True, False):            # 2026-12-01: the app accepts ?sport= but still sends every sport
        hist, ven, calls = _pull(tmp_path, monkeypatch, filters)
        assert hist == ["1", "3"] and ven == ["v1", "v2"]          # venues have no sport: all of them
        assert {c.get("table"): c.get("sport") for c in calls if c.get("table")} == {"event_history": "lacrosse", "venues": None}
