# CFO Memo — Zippto Night Owl: Stop Blanket Free Delivery & Right-Size Night Stores

**To:** CFO, Zippto  |  **From:** Data Analytics  |  **Date:** 27 Dec 2026  |  **Period:** Post-Launch W9–W16 (28 Sep–22 Nov 2026 IST)

---

## 1. Decision
**Verdict: End blanket free night delivery; keep Bengaluru at ₹25 fee; keep Mumbai on watch; consolidate or pause Hyderabad & Gurugram.**

Night orders lose `₹21.52/order` on actuals, and free delivery's `+36.6%` launch lift vanished by Week 16 (`0.0%`) while cutting night variable margin per user `−31%`. Under a conservative `−7%` volume adjustment for removing free delivery (pooled ITT), Bengaluru stays above break-even (`~41.8` vs. `37.1` orders/store-night) while Mumbai drops to `~37.3` (marginal break-even) — note this is a **₹25-fee scenario**, as both cities lose money on blended actuals.

1. **End blanket free night delivery immediately.** Free delivery erodes variable margin by `−₹24.73/order` (`−₹12.48/user`) while its order lift decayed to `0.0%` by Week 16. **Crucially, even the ₹25 control group loses `₹8.31/night order`** — ending free delivery alone will not make nights profitable, proving Hyderabad and Gurugram must also be consolidated or paused.
2. **Keep Bengaluru at the ₹25 delivery fee; keep Mumbai on watch at ₹25.** Unadjusted ₹25-fee scenarios sit at `+₹10.67` and `+₹4.52/order`; after a `−7%` volume adjustment, Bengaluru stays safely above break-even (`~41.8`) while Mumbai sits right at break-even (`~37.3`).
3. **Consolidate or pause night operations in Hyderabad & Gurugram** (cut from 4 to 2 night dark stores/city—or pause entirely), since `22.6` and `23.4` orders/store-night sit ~40% below `37.1`, losing `₹38.52` and `₹37.26/order` even with the `₹25` fee.

## 2. Three Pieces of Evidence
- **Unit Economics & City Bifurcation:** Blended night contribution margin is **`-₹21.52/order`** (`-₹24.36` refund-adjusted) vs **`+₹97.17` day**, driven by `₹70.23/order` in fixed night store cost (`₹2,060,800` across `896` store-nights). At the `₹25` fee, variable margin is **`+₹61.99/order`** (break-even = **`37.1` orders/store-night**); at `₹0`, it drops to **`+₹37.26`** (break-even = **`61.7`**). Only **1 of 16** night stores (`SBEN01`, `+₹0.25`) is positive under the blended experiment.
- **Experiment Readout & Novelty Decay:** Free delivery lifted night orders/user **`+14.85%`** (`0.7467` vs `0.6501`, `p = 1.66e-10`) with **no conversion lift** (`p = 0.377`) or **AOV lift** (`p = 0.707`), while cutting night variable margin/user **`-30.96%`** (`-₹12.48`, `p = 5.50e-48`). Worse, the lift collapsed linearly (**`-4.26%/wk`, `p = 0.0022`**) from `+36.57%` in W9 to **`-0.03%` in W16 (`p = 0.994`)**.
- **Causal Daytime Halo (DiD) & 4-Week Forecast:** Customer-clustered DiD (parallel trends `p = 0.121`) finds a modest **`+₹7.18/user`** daytime variable margin lift (`p = 0.0143`), which fails to offset the `-₹12.48` night loss (net **`-₹7.47/user`** total variable margin, `p = 0.020`). Damped Holt-Winters forecast (holdout `MAPE 3.12%`) confirms W17–W20 demand stays bifurcated: **Bengaluru (`42.9`)** & **Mumbai (`39.1`)** remain above `37.1`; **Gurugram (`22.7`)** & **Hyderabad (`21.7`)** stay deeply below.

| City | Avg Orders / Store-Night | W17–W20 Forecast | CM/Ord at ₹25 Fee | CM/Ord at ₹0 Fee | Action |
|---|---:|---:|---:|---:|---|
| **Bengaluru** | 45.0 | 42.9 | **+₹10.67** | −₹12.79 | Keep @ ₹25 fee (~41.8 adj.) |
| **Mumbai** | 40.1 | 39.1 | **+₹4.52** | −₹20.95 | Watch @ ₹25 fee (~37.3 adj.) |
| **Gurugram** | 23.4 | 22.7 | −₹37.26 | −₹61.85 | Cut 4→2 or pause |
| **Hyderabad** | 22.6 | 21.7 | −₹38.52 | −₹64.49 | Cut 4→2 or pause |

## 3. Risks
1. **Habitual night-user churn (`85.72%` repeat rate)** when removing `₹0` delivery — mitigate via a **`₹600+` minimum order value (MOV)** fee waiver rather than blanket free delivery.
2. **Higher night refund rate (`2.72%` vs `1.81%` day)** adding `-₹2.84/order` margin drag — audit night picking/packing quality before expanding.
3. **Longer delivery radii** if consolidating Hyderabad/Gurugram dark stores — track night on-time SLA (`80.31%` baseline) weekly during rollout.

## 4. Next Actions
1. **Revert night delivery fee to `₹25` (test `₹600+` MOV waiver)** — recovers **~₹2.09 lakh/month** in foregone fees (with minimal volume loss given W16 lift = `-0.03%`).
2. **Consolidate Hyderabad & Gurugram night dark stores from 4→2 per city** — saves **₹2.76 lakh/month** in fixed store costs immediately (re-evaluate pause if consolidated stores miss `37.1` orders/night after 4 weeks).
3. **Launch night fulfillment QA sprint to align refund rate to day (`1.81%`)** — protects **~₹15.0k/month** in direct margin drag (plus reduces customer churn).
