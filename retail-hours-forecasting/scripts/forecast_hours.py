"""
Retail Hours-of-Operation Forecasting & Profitability
-----------------------------------------------------
Forecasts daily and hourly store revenue from 234,000 real transaction lines
(French bakery, Jan 2021 - Sep 2022) and uses the forecasts to decide which
opening hours are profitable.

Steps
1. Clean transactions -> daily and hourly revenue
2. Daily forecast: seasonal-naive baseline vs Holt-Winters vs gradient boosting
3. Hourly forecast: refine the baseline into a gradient-boosting hour-level model
4. Hours-of-operation decision: forecast revenue x margin - hourly operating cost
5. Sensitivity analysis over cost and margin assumptions

Run: python forecast_hours.py   (writes results/ and charts/)
"""
import json, warnings
from pathlib import Path
import numpy as np, pandas as pd
import holidays
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from sklearn.ensemble import HistGradientBoostingRegressor
from statsmodels.tsa.holtwinters import ExponentialSmoothing

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "bakery_sales.csv"
(ROOT / "results").mkdir(exist_ok=True); (ROOT / "images").mkdir(exist_ok=True)
TEST_WEEKS = 12

# Assumptions for the profitability step (change these to match a real store)
GROSS_MARGIN = 0.60      # share of revenue left after cost of goods
HOURLY_COST = 25.0       # EUR per open hour: one staff member + energy + overhead

def wape(y, f):
    return float(np.abs(y - f).sum() / np.abs(y).sum())

# ---------------------------------------------------------------- 1. clean
df = pd.read_csv(DATA, index_col=0)
df["price"] = (df.unit_price.str.replace("€", "").str.replace(",", ".").str.strip().astype(float))
df = df[(df.Quantity > 0) & (df.price > 0)]           # drop returns / corrections
df["revenue"] = df.Quantity * df.price
df["dt"] = pd.to_datetime(df.date + " " + df.time)
df["day"] = df.dt.dt.normalize(); df["hour"] = df.dt.dt.hour

fr = holidays.France(years=[2021, 2022])
all_days = pd.date_range(df.day.min(), df.day.max(), freq="D")
daily = df.groupby("day").revenue.sum().reindex(all_days, fill_value=0.0).rename("revenue").to_frame()
daily["open"] = (daily.revenue > 0).astype(int)

hours = range(7, 21)
hourly = (df.groupby(["day", "hour"]).revenue.sum()
            .reindex(pd.MultiIndex.from_product([all_days, hours], names=["day", "hour"]), fill_value=0.0)
            .rename("revenue").reset_index())

split = daily.index.max() - pd.Timedelta(weeks=TEST_WEEKS)
print(f"Lines: {len(df):,}  days: {len(daily)}  test from {split.date()}")

# ---------------------------------------------------------------- features
def cal_features(d):
    d = pd.DatetimeIndex(d)
    return pd.DataFrame({"dow": d.dayofweek, "month": d.month, "doy": d.dayofyear,
                         "holiday": [int(x in fr) for x in d.date]}, index=d)

X = cal_features(daily.index)
s = daily.revenue
for L in (7, 14, 21, 28, 364):
    X[f"lag{L}"] = s.shift(L)
X["roll4w_same_dow"] = (s.shift(7) + s.shift(14) + s.shift(21) + s.shift(28)) / 4
X["roll28_mean"] = s.shift(7).rolling(28).mean()
X["open"] = daily.open            # planned opening is known in advance
y = s

train = X.index <= split; test = ~train
open_test = test & (daily.open == 1).values

# ---------------------------------------------------------------- 2. daily models
res = {}
# a) baseline: same weekday last week (the "existing model")
f_naive = s.shift(7)
res["Seasonal naive (last week)"] = wape(y[open_test], f_naive[open_test])

# b) Holt-Winters on open days, weekly seasonality
hw_series = s.copy(); hw_series[daily.open == 0] = np.nan
hw_series = hw_series.interpolate().bfill()
hw = ExponentialSmoothing(hw_series[train], trend=None, seasonal="mul", seasonal_periods=7).fit()
f_hw = pd.Series(hw.forecast(test.sum()).values, index=X.index[test])
res["Holt-Winters"] = wape(y[open_test], f_hw[open_test[test]])

# c) gradient boosting on calendar + lag features
gb = HistGradientBoostingRegressor(max_iter=400, learning_rate=0.05, random_state=0)
tr = train & X.lag28.notna().values & (daily.open == 1).values   # NaN lags handled natively
gb.fit(X[tr], y[tr])
f_gb = pd.Series(np.where(X.open == 1, gb.predict(X), 0), index=X.index)
res["Gradient boosting (calendar + lags)"] = wape(y[open_test], f_gb[open_test])
print("Daily WAPE:", {k: round(v, 3) for k, v in res.items()})

# ---------------------------------------------------------------- 3. hourly model
h = hourly.copy()
h = h.merge(daily[["open"]], left_on="day", right_index=True)
h = h.merge(f_gb.rename("daily_fc"), left_on="day", right_index=True)
h["dow"] = h.day.dt.dayofweek; h["month"] = h.day.dt.month
h["holiday"] = [int(x in fr) for x in h.day.dt.date]
h = h.sort_values(["hour", "day"])
g = h.groupby("hour").revenue
h["lag7"] = g.shift(7); h["lag14"] = g.shift(14)
h["same_dow_hour_4w"] = (g.shift(7) + g.shift(14) + g.shift(21) + g.shift(28)) / 4
# hour's historical share of the day (from training data only)
tr_mask = h.day <= split
share = (h[tr_mask].groupby(["dow", "hour"]).revenue.sum() /
         h[tr_mask].groupby("dow").revenue.sum()).rename("hour_share")
h = h.merge(share, left_on=["dow", "hour"], right_index=True, how="left")
h["share_x_daily"] = h.hour_share * h.daily_fc
feats = ["hour", "dow", "month", "holiday", "open", "lag7", "lag14", "same_dow_hour_4w",
         "hour_share", "daily_fc", "share_x_daily"]
h = h.dropna(subset=["lag14", "same_dow_hour_4w"])
htr = h[(h.day <= split) & (h.open == 1)]; hte = h[(h.day > split) & (h.open == 1)]
hgb = HistGradientBoostingRegressor(max_iter=500, learning_rate=0.05, random_state=0)
hgb.fit(htr[feats], htr.revenue)
hte = hte.assign(fc=np.clip(hgb.predict(hte[feats]), 0, None))
hourly_res = {"Seasonal naive (same hour last week)": wape(hte.revenue, hte.lag7),
              "Gradient boosting hourly model": wape(hte.revenue, hte.fc)}
print("Hourly WAPE:", {k: round(v, 3) for k, v in hourly_res.items()})

# ---------------------------------------------------------------- 4. hours decision
prof = (hte.groupby(["dow", "hour"]).agg(forecast=("fc", "mean"), actual=("revenue", "mean")).reset_index())
prof["contribution"] = prof.forecast * GROSS_MARGIN - HOURLY_COST
prof["decision"] = np.where(prof.contribution > 0, "keep open", "close")
days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
prof["day"] = prof.dow.map(dict(enumerate(days)))
# only hours the store currently opens (any sales in test period)
prof = prof[prof.actual > 0]
close = prof[prof.decision == "close"]
weekly_gain = float(-(close.actual * GROSS_MARGIN - HOURLY_COST).sum())
print(f"Hours to close per week: {len(close)} ; weekly profit gain (on actuals): EUR {weekly_gain:.0f}")

# ---------------------------------------------------------------- 5. sensitivity
rows = []
for cost in (20, 25, 30, 35, 40, 50, 60):
    for m in (0.5, 0.6, 0.7):
        c = prof[prof.forecast * m - cost <= 0]
        rows.append({"hourly_cost": cost, "margin": m, "hours_to_close": len(c),
                     "weekly_gain_eur": round(float(-(c.actual * m - cost).sum()), 0)})
sens = pd.DataFrame(rows)

# ---------------------------------------------------------------- outputs
prof.round(2).to_csv(ROOT / "results" / "hours_decision.csv", index=False)
sens.to_csv(ROOT / "results" / "sensitivity.csv", index=False)
summary = {"lines": int(len(df)), "days": int(len(daily)), "test_weeks": TEST_WEEKS,
           "daily_wape": res, "hourly_wape": hourly_res,
           "hours_to_close_per_week": int(len(close)), "weekly_gain_eur": round(weekly_gain, 0),
           "close_list": close[["day", "hour", "forecast"]].round(1).to_dict("records"),
           "assumptions": {"gross_margin": GROSS_MARGIN, "hourly_cost_eur": HOURLY_COST}}
(ROOT / "results" / "summary.json").write_text(json.dumps(summary, indent=2))

# charts
fig, ax = plt.subplots(figsize=(11, 4))
tt = X.index[test]
ax.plot(tt, y[test], label="Actual", color="#222")
ax.plot(tt, f_naive[test], label="Baseline (last week)", color="#bbb", ls="--")
ax.plot(tt, f_gb[test], label="Gradient boosting", color="#d6336c")
ax.set_title("Daily revenue forecast - 12-week holdout"); ax.set_ylabel("EUR"); ax.legend()
fig.tight_layout(); fig.savefig(ROOT / "images" / "daily_forecast.png", dpi=130)

pv = prof.pivot(index="day", columns="hour", values="contribution").reindex(days)
fig, ax = plt.subplots(figsize=(11, 3.8))
lim = np.nanmax(np.abs(pv.values))
im = ax.imshow(pv.values, cmap="RdYlGn", vmin=-lim, vmax=lim, aspect="auto")
ax.set_xticks(range(len(pv.columns))); ax.set_xticklabels([f"{c}:00" for c in pv.columns])
ax.set_yticks(range(len(pv.index))); ax.set_yticklabels(pv.index)
for i in range(pv.shape[0]):
    for j in range(pv.shape[1]):
        v = pv.values[i, j]
        if not np.isnan(v): ax.text(j, i, f"{v:.0f}", ha="center", va="center", fontsize=7)
ax.set_title(f"Forecast profit contribution per open hour (EUR; margin {GROSS_MARGIN:.0%}, cost EUR {HOURLY_COST:.0f}/h)")
fig.colorbar(im, ax=ax, shrink=0.8); fig.tight_layout()
fig.savefig(ROOT / "images" / "hours_heatmap.png", dpi=130)

fig, ax = plt.subplots(figsize=(7, 4))
for m, grp in sens.groupby("margin"):
    ax.plot(grp.hourly_cost, grp.hours_to_close, marker="o", label=f"margin {m:.0%}")
ax.set_xlabel("Operating cost per open hour (EUR)"); ax.set_ylabel("Hours to close per week")
ax.set_title("Sensitivity analysis"); ax.legend(); fig.tight_layout()
fig.savefig(ROOT / "images" / "sensitivity.png", dpi=130)
print("done")

# ---------------------------------------------------------------- data for the interactive page
page = {
    "daily": [{"d": str(d.date()), "a": round(float(y[d]), 1), "n": round(float(f_naive[d]), 1),
               "h": round(float(f_hw.get(d, np.nan)), 1), "g": round(float(f_gb[d]), 1)} for d in X.index[test]],
    "hours": prof[["dow", "hour", "forecast", "actual"]].round(2).to_dict("records"),
    "wape": {"daily": res, "hourly": hourly_res},
}
(ROOT / "results" / "page_data.json").write_text(json.dumps(page))
