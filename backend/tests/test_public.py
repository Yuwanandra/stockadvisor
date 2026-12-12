"""Two visitors on a public deployment must never see each other's data. Runs in a subprocess so SA_PUBLIC is set at import."""
import os
import subprocess
import sys
import tempfile
import textwrap

SCRIPT = textwrap.dedent('''
    from fastapi.testclient import TestClient
    from app.main import app
    A = {"X-Session": "visitor-aaaaaaaaaaaaaaaa"}
    B = {"X-Session": "visitor-bbbbbbbbbbbbbbbb"}
    with TestClient(app) as c:
        assert c.get("/api/holdings").status_code == 400                      # no session id -> refused
        assert c.get("/api/holdings", headers={"X-Session": "short"}).status_code == 400
        assert c.post("/api/holdings/sample", headers=A).status_code == 200
        assert len(c.get("/api/holdings", headers=A).json()) == 10
        assert c.get("/api/holdings", headers=B).json() == []                   # B sees nothing of A
        assert c.post("/api/holdings", json={"ticker": "AAPL", "qty": 1, "avg_cost": 100}, headers=B).status_code == 200
        assert [h["ticker"] for h in c.get("/api/holdings", headers=B).json()] == ["AAPL"]
        hid = c.get("/api/holdings", headers=A).json()[0]["id"]
        c.delete(f"/api/holdings/{hid}", headers=B)                             # B cannot delete A's row
        assert len(c.get("/api/holdings", headers=A).json()) == 10
        s = c.get("/api/status", headers=A).json()
        assert s["public"] is True and s["synthetic_prices"] is True and s["holdings"] == 10
        r = c.post("/api/snapshot", json={}, headers=A)
        assert r.status_code == 200 and r.json()["summary"]["n_holdings"] == 10
        for _ in range(9):                                                      # heavy endpoints are rate limited
            last = c.post("/api/advice", json={"use_llm": False}, headers=A)
        assert last.status_code == 429, last.status_code
    print("ISOLATION_OK")
''')


def test_two_visitors_are_isolated():
    env = dict(os.environ, SA_PUBLIC="1", SA_DEMO="always", SA_DATA_DIR=tempfile.mkdtemp(), SA_RATE_HEAVY="8")
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out = subprocess.run([sys.executable, "-c", SCRIPT], cwd=root, env=env, capture_output=True, text=True, timeout=300)
    assert "ISOLATION_OK" in out.stdout, out.stdout[-800:] + out.stderr[-1500:]
