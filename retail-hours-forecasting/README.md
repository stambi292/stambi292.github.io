# Retail Hours-of-Operation Forecasting & Profitability

**Question:** which opening hours does a retail store actually earn money in, and which ones should it cut or move?

I forecast daily and hourly revenue from **232,679 real transaction lines** (a French bakery, Jan 2021 – Sep 2022, 637 days). Then I used the forecasts to decide which open hours are profitable. A pharmacy or front-store team would face the same decision when it sets its opening hours.

## Approach
1. **Data cleaning:** I parsed the prices, removed returns and corrections, and built daily and hourly revenue series. Closed days and the midday break are kept as explicit zeros.
2. **Daily forecasting:** I compared three models on a 12-week holdout (Jul–Sep 2022, the summer peak):
   - seasonal-naive baseline (the same weekday last week)
   - Holt-Winters
   - gradient boosting using calendar features (day of week, month, French public holidays), weekly lags and rolling means
3. **Hourly forecasting:** I refined the baseline into an hour-level gradient-boosting model. It uses the hour, the weekday, same-hour lags, each hour's historical share of the day, and the daily forecast.
4. **Hours-of-operation decision:** for each weekday × hour, profit contribution = forecast revenue × gross margin − operating cost per hour.
5. **Sensitivity analysis:** I tested how the recommendation changes for costs of €20–60 per hour and margins of 50–70%.

## Results (12-week holdout; WAPE is the share of revenue the forecast got wrong, so lower is better)

| Model | Daily WAPE | Hourly WAPE |
|---|---|---|
| Seasonal naive (last week) | 21.7% | 37.1% |
| Holt-Winters | 38.6% | – |
| **Gradient boosting** | **17.7%** | **29.6%** |

- **The gradient-boosting model cut forecast error** by about 18% at daily level and about 20% at hourly level compared with the baseline.
- **Holt-Winters did poorly.** It could not handle the summer level shift because no summer peak existed in its training window, so I kept the feature-based model.
- **20 of 77 open hours per week lose money** under the base assumptions (60% margin, €25 per open hour). They are the 13:00 hour before the lunch break, the last hour at 19:00, the 7:00 opening on Tue–Thu, and a few 15:00 stragglers.
- **Cutting them would add about €375 per week** in contribution (about €19,500 a year), measured on actual holdout revenue.
- **The morning hours (8:00–12:00) are clearly profitable** under every cost scenario.

![Daily forecast](images/daily_forecast.png)
![Hours heatmap](images/hours_heatmap.png)
![Sensitivity](images/sensitivity.png)

## Assumptions and limits
- The gross margin and the hourly operating cost are assumptions. Change `GROSS_MARGIN` and `HOURLY_COST` at the top of the script to match a real store.
- Closing an hour may shift some demand to neighbouring hours rather than lose it. The estimate ignores this, so it is an upper bound.
- The data covers one store. A chain would add store-level features and train one model across all stores.

## Run it
```bash
pip install -r requirements.txt
python scripts/forecast_hours.py
```
Outputs: `results/summary.json`, `results/hours_decision.csv`, `results/sensitivity.csv`, `images/*.png`

**Data:** the public "French Bakery Daily Sales" dataset (Kaggle), via github.com/MarcoMazzaR/BakerySales.
**Tools:** Python, pandas, scikit-learn, statsmodels, matplotlib.
