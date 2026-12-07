# Original Dataset Inspection Report (LD2011_2014.txt)

## 1. Format & Schema
- **File:** `data\raw\LD2011_2014.txt` (678.06 MB)
- **Format:** Semicolon-delimited (`;`), comma decimal separator (`,`), double-quoted (`"`), UTF-8
- **Measurement Units:** Power in `kW` at 15-minute intervals (`15 min` energy = `kW × 0.25 h` in `kWh`)
- **Dimensions:** `140,256` rows × `370` customers (`MT_001` to `MT_370`)
- **Coverage:** `2011-01-01 00:15:00` to `2015-01-01 00:00:00` (strict 15-minute cadence, `0` duplicate timestamps)

## 2. Raw Data Quality & Inactive Periods
- **Missing (NaN) cells:** `0`
- **Negative cells:** `0`
- **Zero cells:** `10,457,342` (`20.15%` — largely pre-onboarding zeros for meters added after 2011 and DST spring-forward 01:00–01:45 intervals)
- **Customers active ≥95% of 2011–2014:** `156 / 370`
- **DST Spring-Forward 01:00–01:45 Zero Share:** `{'2011-03-27': 57.84, '2012-03-25': 67.64, '2013-03-31': 65.2, '2014-03-30': 68.18}`

## 3. Temporal & Customer Statistical Patterns
- **Customer Mean Demand Range:** min `0.818 kW`, median `106.694 kW`, max `37607.988 kW`
- **Community Aggregate Mean / Max:** `195,556.94 kW` / `452,652.60 kW`
- **Weekday vs Weekend Mean:** `196,159.20 kW` vs `194,054.12 kW` (ratio `0.9893`)
- **Cross-Customer Correlation (active sample):** mean `0.7205`, median `0.7953`
