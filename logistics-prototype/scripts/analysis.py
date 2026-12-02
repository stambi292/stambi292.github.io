"""
Finished Goods Logistics Prototype - analysis
Public DataCo supply-chain dataset (180,519 order lines, 2015-2018).
Outputs aggregated JSON for the interactive page: report cube, data validations,
lead-time simulation inputs and late-order exception list.
"""
import json
from pathlib import Path
import numpy as np, pandas as pd

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "DataCoSupplyChainDataset.csv"
OUT = ROOT / "results"; OUT.mkdir(exist_ok=True)

df = pd.read_csv(SRC, encoding="latin-1")
df["order_dt"] = pd.to_datetime(df["order date (DateOrders)"])
df["ship_dt"] = pd.to_datetime(df["shipping date (DateOrders)"])
n_raw = len(df)

# ------------------------------------------------------------ validations
checks = []
def check(name, failed, total, note):
    checks.append({"check": name, "failed": int(failed), "total": int(total),
                   "pass": bool(failed == 0), "note": note})

check("No duplicate order lines", df["Order Item Id"].duplicated().sum(), n_raw, "Order Item Id is unique")
check("Shipping date not before order date", (df.ship_dt < df.order_dt).sum(), n_raw, "")
real_calc = (df.ship_dt.dt.normalize() - df.order_dt.dt.normalize()).dt.days
check("Shipping days match the two dates", (real_calc != df["Days for shipping (real)"]).sum(), n_raw,
      "real shipping days = shipping date - order date")
nc = df[df["Delivery Status"] != "Shipping canceled"]
late_calc = (nc["Days for shipping (real)"] > nc["Days for shipment (scheduled)"]).astype(int)
check("Late flag matches real vs. scheduled days", (late_calc != nc.Late_delivery_risk).sum(), len(nc),
      "canceled shipments are excluded: they are never flagged late")
status_late = (df["Delivery Status"] == "Late delivery").astype(int)
check("Delivery status matches late flag", (status_late != df.Late_delivery_risk).sum(), n_raw, "")
check("Sales = price x quantity",
      (np.abs(df["Order Item Product Price"] * df["Order Item Quantity"] - df.Sales) > 0.05).sum(), n_raw, "")
check("Order total = sales - discount",
      (np.abs(df.Sales - df["Order Item Discount"] - df["Order Item Total"]) > 0.05).sum(), n_raw, "")
sched = df.groupby("Shipping Mode")["Days for shipment (scheduled)"].nunique()
check("One scheduled lead time per shipping mode", (sched > 1).sum(), len(sched), "master data")
check("No negative quantities or prices",
      ((df["Order Item Quantity"] <= 0) | (df["Order Item Product Price"] < 0)).sum(), n_raw, "")
ym = df[(df.order_dt >= "2015-01-01") & (df.order_dt < "2017-10-01")]
cov = ym.groupby([ym.order_dt.dt.to_period("M"), "Market"]).size().unstack(fill_value=0)
check("Every market reports every month", int((cov == 0).sum().sum()), int(cov.size),
      "markets drop in and out of the data: compare markets only over the same months")
fc = df[df["Shipping Mode"] == "First Class"]
check("Promised lead time is achievable",
      (fc["Days for shipping (real)"] > fc["Days for shipment (scheduled)"]).sum(), len(fc),
      "First Class promises 1 day but every shipment takes 2")

# ------------------------------------------------------------ report cube
d = df[(df["Delivery Status"] != "Shipping canceled") &
       (df.order_dt >= "2015-01-01") & (df.order_dt < "2017-10-01")].copy()
d["month"] = d.order_dt.dt.strftime("%Y-%m")
d["delay"] = (d["Days for shipping (real)"] - d["Days for shipment (scheduled)"]).clip(lower=0)
cube = (d.groupby(["Market", "Shipping Mode", "month"])
          .agg(lines=("Order Item Id", "size"), late=("Late_delivery_risk", "sum"),
               delay=("delay", "sum"), sales=("Sales", "sum"), profit=("Order Profit Per Order", "sum"))
          .reset_index())
cube[["sales", "profit"]] = cube[["sales", "profit"]].round(0)

# ------------------------------------------------------------ simulation inputs
# empirical distribution of real shipping days per mode (what the network actually delivers)
dist = {m: g["Days for shipping (real)"].value_counts(normalize=True).sort_index().round(4).to_dict()
        for m, g in d.groupby("Shipping Mode")}
promise = d.groupby("Shipping Mode")["Days for shipment (scheduled)"].first().to_dict()
mix = d["Shipping Mode"].value_counts(normalize=True).round(4).to_dict()

# ------------------------------------------------------------ exception list (automation)
open_st = ["PENDING", "PROCESSING", "PENDING_PAYMENT", "ON_HOLD"]
risk = d.groupby(["Shipping Mode", "Market"]).Late_delivery_risk.mean()
ex = (df[df["Order Status"].isin(open_st) & (df["Delivery Status"] != "Shipping canceled")]
        .groupby("Order Id").agg(date=("order_dt", "max"), market=("Market", "first"),
                                 mode=("Shipping Mode", "first"), status=("Order Status", "first"),
                                 value=("Order Item Total", "sum"))
        .reset_index().sort_values("date", ascending=False).head(400))
ex["risk"] = [round(float(risk.get((m, k), np.nan)), 3) for m, k in zip(ex["mode"], ex.market)]
ex["date"] = ex.date.dt.strftime("%Y-%m-%d"); ex["value"] = ex.value.round(2)

summary = {
    "lines": int(n_raw), "orders": int(df["Order Id"].nunique()),
    "period": "Jan 2015 - Sep 2017 (report)", "late_rate": round(float(d.Late_delivery_risk.mean()), 4),
    "late_by_mode": d.groupby("Shipping Mode").Late_delivery_risk.mean().round(4).to_dict(),
    "promise": promise, "dist": dist, "mix": mix,
}
page = {"summary": summary, "checks": checks,
        "cube": cube.rename(columns={"Market": "mk", "Shipping Mode": "mode", "month": "m"}).to_dict("records"),
        "exceptions": ex.to_dict("records")}
(OUT / "page_data.json").write_text(json.dumps(page, default=lambda o: o.item() if hasattr(o, "item") else str(o)))
(OUT / "validations.json").write_text(json.dumps(checks, indent=2))
print(json.dumps(summary, indent=1)[:1500])
for c in checks: print(("PASS " if c["pass"] else "FAIL ") + c["check"], c["failed"])
print("cube rows", len(cube), "exceptions", len(ex))
