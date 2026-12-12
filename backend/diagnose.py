"""Prints, for every holding, whether usable price data came back. Run from the backend folder:  python diagnose.py"""
import pandas as pd
from app import db, market, portfolio
from app.config import BASE_CCY, DEMO_MODE

db.init()
hs = portfolio.list_all()
print(f"SA_DEMO={DEMO_MODE}  base={BASE_CCY}  holdings={len(hs)}\n")
for h in hs:
    t = h["ticker"]
    try:
        df, src = market.fetch_ohlcv(t)
        c = df["Close"]
        meta = market.get_meta(t)
        ccy = meta["currency"]
        fx, fsrc = market.fetch_fx(ccy, BASE_CCY)
        fxn = "none" if fx is None else f"{len(fx)} rows, {int(fx.isna().sum())} NaN, {fsrc}"
        print(f"{t:12} src={src:9} rows={len(c):4} NaN={int(c.isna().sum()):3} "
              f"last={c.iloc[-1] if len(c) else 'n/a'}  ccy={ccy}  fx: {fxn}")
    except Exception as e:  # noqa: BLE001
        print(f"{t:12} FAILED: {type(e).__name__}: {e}")
