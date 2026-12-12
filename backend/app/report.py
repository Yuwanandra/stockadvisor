"""PDF export. Charts are drawn with matplotlib and every chart is followed by its plain-language explanation."""
from __future__ import annotations

import io
from datetime import datetime

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from reportlab.lib import colors  # noqa: E402
from reportlab.lib.pagesizes import A4  # noqa: E402
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet  # noqa: E402
from reportlab.lib.units import mm  # noqa: E402
from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table,  # noqa: E402
                                TableStyle)

from .explain import EXPLAIN, dynamic

INK, MUTED, ACCENT, GOOD, BAD = "#14213d", "#5c677d", "#2a9d8f", "#2a9d8f", "#d1495b"
PALETTE = ["#2a9d8f", "#e9a23b", "#5b6cff", "#d1495b", "#8d99ae", "#7b2cbf", "#43aa8b", "#f3722c"]
ACTION_COLOR = {"BUY_MORE": GOOD, "HOLD": "#8d99ae", "TRIM": "#e9a23b", "SELL": BAD}
ACTION_LABEL = {"BUY_MORE": "Buy more", "HOLD": "Hold", "TRIM": "Trim", "SELL": "Sell"}


def _fig(w=7.2, h=3.0):
    fig, ax = plt.subplots(figsize=(w, h), dpi=170)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color("#c9ced6")
    ax.tick_params(colors=MUTED, labelsize=7)
    ax.grid(axis="y", color="#e8ebf0", linewidth=0.6)
    return fig, ax


def _img(fig, width_mm=175):
    buf = io.BytesIO()
    fig.tight_layout()
    fig.savefig(buf, format="png")
    plt.close(fig)
    buf.seek(0)
    im = Image(buf)
    ratio = im.imageHeight / im.imageWidth
    im.drawWidth, im.drawHeight = width_mm * mm, width_mm * mm * ratio
    return im


def _chart_growth(s):
    fig, ax = _fig()
    x = np.arange(len(s["series"]["dates"]))
    ax.plot(x, s["series"]["portfolio"], color=ACCENT, lw=1.8, label="Your mix")
    ax.plot(x, s["series"]["benchmark"], color="#8d99ae", lw=1.3, ls="--", label=s["meta"]["benchmark"]["name"])
    ax.axhline(100, color="#c9ced6", lw=0.8)
    d = s["series"]["dates"]
    ticks = np.linspace(0, len(d) - 1, 6).astype(int)
    ax.set_xticks(ticks, [d[i][:7] for i in ticks])
    ax.legend(frameon=False, fontsize=7)
    return _img(fig)


def _chart_drawdown(s):
    fig, ax = _fig(7.2, 2.4)
    dd = np.array(s["series"]["drawdown"], dtype=float) * 100
    ax.fill_between(range(len(dd)), dd, 0, color=BAD, alpha=0.25)
    ax.plot(dd, color=BAD, lw=1.2)
    ax.set_ylabel("% below peak", fontsize=7, color=MUTED)
    d = s["series"]["dates"]
    ticks = np.linspace(0, len(d) - 1, 6).astype(int)
    ax.set_xticks(ticks, [d[i][:7] for i in ticks])
    return _img(fig)


def _chart_alloc(s):
    fig, axes = plt.subplots(1, 3, figsize=(7.2, 2.7), dpi=170)
    for ax, (k, t) in zip(axes, (("asset_class", "By asset type"), ("region", "By country"), ("currency", "By currency"))):
        a = s["allocation"][k]
        ax.pie([x["value"] for x in a], labels=[f"{x['name']}\n{x['weight']:.0%}" for x in a], colors=PALETTE,
               startangle=90, counterclock=False, wedgeprops=dict(width=0.45, edgecolor="white"),
               textprops=dict(fontsize=6.5, color=INK))
        ax.set_title(t, fontsize=8, color=INK)
    return _img(fig)


def _chart_corr(s):
    c = s["correlation"]
    fig, ax = plt.subplots(figsize=(5.2, 4.4), dpi=170)
    m = np.array(c["matrix"], dtype=float)
    im = ax.imshow(m, cmap="RdBu_r", vmin=-1, vmax=1)
    n = len(c["labels"])
    ax.set_xticks(range(n), c["labels"], rotation=60, ha="right", fontsize=6.5)
    ax.set_yticks(range(n), c["labels"], fontsize=6.5)
    for i in range(n):
        for j in range(n):
            ax.text(j, i, f"{m[i, j]:.1f}", ha="center", va="center", fontsize=5.5, color="white" if abs(m[i, j]) > 0.6 else INK)
    fig.colorbar(im, ax=ax, fraction=0.04)
    return _img(fig, 125)


def _chart_riskcontrib(s):
    rc = s["risk_contrib"]
    fig, ax = _fig(7.2, 2.8)
    x = np.arange(len(rc))
    ax.bar(x - 0.2, [r["weight"] * 100 for r in rc], 0.38, color="#b8c4d6", label="Share of money")
    ax.bar(x + 0.2, [(r["risk_share"] or 0) * 100 for r in rc], 0.38, color=INK, label="Share of risk")
    ax.set_xticks(x, [r["ticker"] for r in rc], rotation=40, ha="right")
    ax.set_ylabel("%", fontsize=7, color=MUTED)
    ax.legend(frameon=False, fontsize=7)
    return _img(fig)


def _chart_frontier(s):
    f = s["frontier"]
    fig, ax = _fig(7.2, 3.0)
    sc = ax.scatter([p["vol"] * 100 for p in f["points"]], [p["ret"] * 100 for p in f["points"]],
                    c=[p["sharpe"] or 0 for p in f["points"]], cmap="viridis", s=7, alpha=0.7)
    ax.scatter([f["current"]["vol"] * 100], [f["current"]["ret"] * 100], marker="*", s=170, color=BAD, zorder=5, label="Your mix")
    ax.scatter([f["max_sharpe"]["vol"] * 100], [f["max_sharpe"]["ret"] * 100], marker="D", s=40, color="#e9a23b", zorder=5, label="Best return per risk")
    ax.scatter([f["min_vol"]["vol"] * 100], [f["min_vol"]["ret"] * 100], marker="s", s=40, color="#5b6cff", zorder=5, label="Lowest risk")
    ax.set_xlabel("Risk (annual volatility, %)", fontsize=7, color=MUTED)
    ax.set_ylabel("Historical return (annual, %)", fontsize=7, color=MUTED)
    ax.legend(frameon=False, fontsize=7)
    fig.colorbar(sc, ax=ax, label="return/risk", fraction=0.03)
    return _img(fig)


def _chart_stress(s):
    st = s["stress"]
    fig, ax = _fig(7.2, 2.4)
    names = [x["name"] for x in st]
    vals = [x["impact_pct"] * 100 for x in st]
    ax.barh(names, vals, color=[BAD if v < 0 else GOOD for v in vals])
    ax.invert_yaxis()
    ax.set_xlabel("Estimated change in portfolio value (%)", fontsize=7, color=MUTED)
    ax.tick_params(axis="y", labelsize=6.5)
    return _img(fig)


def _chart_flow(s):
    pf = s["money_flow"]["per_holding"]
    fig, ax = _fig(7.2, 2.6)
    v = [(p["cmf20"] or 0) for p in pf]
    ax.bar([p["ticker"] for p in pf], v, color=[GOOD if x >= 0 else BAD for x in v])
    ax.axhline(0, color=INK, lw=0.8)
    ax.axhline(0.1, color="#c9ced6", lw=0.6, ls=":")
    ax.axhline(-0.1, color="#c9ced6", lw=0.6, ls=":")
    plt.setp(ax.get_xticklabels(), rotation=40, ha="right")
    ax.set_ylabel("Money flow (CMF 20d)", fontsize=7, color=MUTED)
    return _img(fig)


def _chart_flow_trend(s):
    t = s["money_flow"]["portfolio_cmf"]
    fig, ax = _fig(7.2, 2.3)
    y = np.array([v if v is not None else np.nan for v in t["values"]], dtype=float)
    ax.fill_between(range(len(y)), y, 0, where=y >= 0, color=GOOD, alpha=0.3)
    ax.fill_between(range(len(y)), y, 0, where=y < 0, color=BAD, alpha=0.3)
    ax.plot(y, color=INK, lw=1)
    ticks = np.linspace(0, len(t["dates"]) - 1, 6).astype(int)
    ax.set_xticks(ticks, [t["dates"][i][:7] for i in ticks])
    return _img(fig)


def _fmt_money(v, ccy):
    return f"{ccy} {v:,.0f}"


def build_pdf(snap: dict, advice: dict | None) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=16 * mm, bottomMargin=16 * mm,
                            title="Portfolio review", author="StockAdvisor")
    ss = getSampleStyleSheet()
    H1 = ParagraphStyle("H1", parent=ss["Title"], fontName="Helvetica-Bold", fontSize=24, textColor=colors.HexColor(INK), alignment=0, spaceAfter=4)
    H2 = ParagraphStyle("H2", parent=ss["Heading2"], fontName="Helvetica-Bold", fontSize=14, textColor=colors.HexColor(INK), spaceBefore=10, spaceAfter=4)
    H3 = ParagraphStyle("H3", parent=ss["Heading3"], fontName="Helvetica-Bold", fontSize=10.5, textColor=colors.HexColor(INK), spaceBefore=6, spaceAfter=2)
    B = ParagraphStyle("B", parent=ss["BodyText"], fontName="Helvetica", fontSize=9, leading=13, textColor=colors.HexColor("#25304a"))
    SM = ParagraphStyle("SM", parent=B, fontSize=7.5, leading=10, textColor=colors.HexColor(MUTED))
    story = []
    meta, summ, m = snap["meta"], snap["summary"], snap["metrics"]
    ccy = meta["base_ccy"]

    story += [Paragraph("Portfolio review", H1),
              Paragraph(f"Prepared {datetime.now():%d %b %Y, %H:%M} &middot; Values in {ccy} &middot; Period: {meta['period']} &middot; Benchmark: {meta['benchmark']['name']}", SM)]
    if meta.get("demo"):
        story += [Spacer(1, 3 * mm), Paragraph("<b>Sample data notice.</b> Some prices in this report are synthetic demo data because live market data was unavailable. Do not use this report for real decisions.", B)]
    story.append(Spacer(1, 4 * mm))

    kpi = [["Portfolio value", "Profit / loss", "Health score", "Risk (volatility)", "Worst fall"],
           [_fmt_money(summ["total_value"], ccy), f"{summ['pnl_pct']:+.1%}" if summ["pnl_pct"] is not None else "n/a", f"{m['health_score']}/100",
            f"{m['ann_vol']:.0%}" if m["ann_vol"] is not None else "n/a", f"{m['max_drawdown']:.0%}" if m["max_drawdown"] is not None else "n/a"]]
    t = Table(kpi, colWidths=[40 * mm] * 5)
    t.setStyle(TableStyle([("FONTNAME", (0, 0), (-1, 0), "Helvetica"), ("FONTSIZE", (0, 0), (-1, 0), 7.5), ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor(MUTED)),
                           ("FONTNAME", (0, 1), (-1, 1), "Helvetica-Bold"), ("FONTSIZE", (0, 1), (-1, 1), 12), ("TEXTCOLOR", (0, 1), (-1, 1), colors.HexColor(INK)),
                           ("LINEBELOW", (0, 1), (-1, 1), 0.6, colors.HexColor("#c9ced6")), ("TOPPADDING", (0, 0), (-1, -1), 3)]))
    story.append(t)

    # ---------- decisions
    if advice:
        story += [Paragraph("Recommendations", H2),
                  Paragraph(f"Engine: <b>{advice['engine']}</b>. Risk tolerance: {advice['prefs']['risk']}, horizon: {advice['prefs']['horizon']}, "
                            f"max single position: {advice['prefs']['max_pos']:.0%}.", SM)]
        for n in advice.get("portfolio_notes", []):
            story.append(Paragraph(f"&bull; {n}", B))
        story.append(Spacer(1, 3 * mm))
        for d in advice["decisions"]:
            col = ACTION_COLOR.get(d["action"], INK)
            head = Paragraph(f"<font color='{col}'><b>{ACTION_LABEL.get(d['action'], d['action'])}</b></font> &nbsp; <b>{d['ticker']}</b> "
                             f"<font color='{MUTED}'>({d['name']}) &middot; now {d['weight']:.1%} &rarr; target {d['target_weight']:.1%} &middot; confidence {d['confidence']:.0%}</font>", B)
            body = [head, Paragraph(d["summary"], B)]
            for rtxt in d["reasoning"]:
                body.append(Paragraph(f"&bull; {rtxt}", B))
            if d["risks"]:
                body.append(Paragraph("<b>What could go wrong:</b> " + "; ".join(d["risks"]), B))
            if d["evidence"]:
                body.append(Paragraph("Sources: " + " &middot; ".join(f"[{e['n']}] {e['source']} ({e['tier']})" for e in d["evidence"]), SM))
            body.append(Spacer(1, 3 * mm))
            story.append(KeepTogether(body))
        story.append(Paragraph(advice["disclaimer"], SM))
    story.append(PageBreak())

    # ---------- charts with explanations
    dyn = dynamic(snap)
    story.append(Paragraph("The charts, explained", H2))
    charts = [("growth", _chart_growth), ("drawdown", _chart_drawdown), ("allocation", _chart_alloc), ("correlation", _chart_corr),
              ("riskcontrib", _chart_riskcontrib), ("frontier", _chart_frontier), ("stress", _chart_stress),
              ("flow_bars", _chart_flow), ("flow_trend", _chart_flow_trend)]
    for key, fn in charts:
        e = EXPLAIN[key]
        try:
            img = fn(snap)
        except Exception:  # noqa: BLE001
            continue
        block = [Paragraph(e["title"], H3), img,
                 Paragraph(f"<b>What you are seeing.</b> {e['what']}", B), Paragraph(f"<b>How to read it.</b> {e['how']}", B),
                 Paragraph(f"<b>Why it matters.</b> {e['why']}", B)]
        if key in dyn:
            block.append(Paragraph(f"<b>{dyn[key]}</b>", B))
        block.append(Spacer(1, 4 * mm))
        story.append(KeepTogether(block))

    # ---------- holdings table
    story += [PageBreak(), Paragraph("Holdings detail", H2)]
    rows = [["Ticker", "Weight", "Value", "P&L", "Vol.", "Trend", "Money flow", "Score"]]
    for r in snap["holdings"]:
        rows.append([r["ticker"], f"{r['weight']:.1%}", f"{r['value']:,.0f}", f"{r['pnl_pct']:+.0%}" if r["pnl_pct"] is not None else "-",
                     f"{r['vol']:.0%}" if r["vol"] is not None else "-", f"{r['vs_ma200']:+.0%}" if r["vs_ma200"] is not None else "-",
                     f"{r['cmf20']:+.2f}" if r["cmf20"] is not None else "-", f"{r['signal_score']:+.1f}"])
    tb = Table(rows, repeatRows=1)
    tb.setStyle(TableStyle([("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, -1), 8), ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor(MUTED)),
                            ("LINEBELOW", (0, 0), (-1, 0), 0.8, colors.HexColor(INK)), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f5f7fa")]),
                            ("ALIGN", (1, 0), (-1, -1), "RIGHT")]))
    story += [tb, Spacer(1, 4 * mm),
              Paragraph("Vol. = annualised volatility (how much the price swings). Trend = distance from the 200-day average. "
                        "Money flow = Chaikin Money Flow, 20 days. Score = technical score from -5 to +5.", SM)]
    doc.build(story)
    return buf.getvalue()
