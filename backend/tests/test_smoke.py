import os
import tempfile

os.environ["SA_DEMO"] = "always"
os.environ["SA_DATA_DIR"] = tempfile.mkdtemp()

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app import portfolio  # noqa: E402


def test_parse_csv_formats():
    csv = b"Kode Saham;Lot;Avg Price\nBBCA;10;9.200,50\nTLKM;5;3.400\n"
    items, warns = portfolio.parse_upload(csv, "x.csv", "stockbit")
    assert items[0]["ticker"] == "BBCA.JK" and items[0]["qty"] == 1000 and items[0]["avg_cost"] == 9200.5
    assert any("lots" in w for w in warns)


def test_parse_missing_columns():
    try:
        portfolio.parse_upload(b"a,b\n1,2\n", "x.csv")
        assert False
    except ValueError as e:
        assert "Could not find" in str(e)


def test_full_flow():
    with TestClient(app) as c:
        assert c.post("/api/snapshot", json={}).status_code == 400  # empty portfolio
        assert c.post("/api/holdings/sample").json()["n"] == 10
        s = c.post("/api/snapshot", json={}).json()
        assert not s["empty"] and s["meta"]["demo"] is True
        assert abs(sum(h["weight"] for h in s["holdings"]) - 1) < 1e-3  # weights are rounded to 4 decimals
        assert 0 <= s["metrics"]["health_score"] <= 100
        # filtering
        f = c.post("/api/snapshot", json={"filters": {"regions": ["ID"]}}).json()
        assert {h["region"] for h in f["holdings"]} == {"ID"}
        assert c.post("/api/snapshot", json={"filters": {"regions": ["JP"]}}).status_code == 422
        # evidence + advice (rules engine; no Ollama here)
        assert c.post("/api/evidence/demo").json()["added"] > 0
        a = c.post("/api/advice", json={"use_llm": False}).json()
        assert len(a["decisions"]) == 10 and all(d["action"] in ("BUY_MORE", "HOLD", "TRIM", "SELL") for d in a["decisions"])
        assert a["decisions"][0]["evidence"]
        # PDF
        r = c.post("/api/report.pdf", json={"use_llm": False})
        assert r.status_code == 200 and r.content[:4] == b"%PDF" and len(r.content) > 20000
        open(os.path.join(os.environ["SA_DATA_DIR"], "reports", "test.pdf"), "wb").write(r.content)
        assert c.get("/api/explanations").json()["growth"]["what"]
        assert c.post("/api/explanations/personal", json={}).json()["growth"]
