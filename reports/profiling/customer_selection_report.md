# Customer Selection Report — Simulated Community Candidates

- **Generated (UTC):** 2026-12-07T16:53:33.721840+00:00
- **Total Customers Analyzed:** 370
- **Selected Candidates:** 311
- **Excluded Customers:** 59

## 1. Transparent Selection Rules

| Rule | Configured Threshold | Customers Passing |
| :--- | :--- | ---: |
| Maximum missing value fraction | `<= 0.02` | 370 |
| Maximum negative reading count | `<= 50` | 370 |
| Maximum infinite value count | `<= 0` | 370 |
| Active start cutoff (`first_nonzero_timestamp`) | `<= 2012-01-02 00:00:00` | 320 |
| Active end cutoff (`last_nonzero_timestamp`) | `>= 2026-05-01 00:00:00` | 368 |
| Active-span zero reading fraction | `<= 2.00%` | 327 |
| Max consecutive active-span zero intervals | `<= 96` (24h) | 330 |
| Minimum mean and std demand | `mean >= 0.1 kW`, `std >= 0.01 kW` | 370 |
| **All rules combined** | — | **311** |

## 2. Rationale

- Many UCI meters (`160` clients) start recording non-zero values on `2012-01-01` rather than `2011-01-01`. Setting the active start cutoff at `2012-01-02 00:00:00` captures both `2011`-onboarded and `2012`-onboarded clients over a complete, uniform multi-year `2012–2014` simulation window without inventing pre-creation demand.
- Pre-creation leading zeros are distinguished from active-span zeros (`first_nonzero_timestamp` to `last_nonzero_timestamp`), preventing late-onboarded clients from being misclassified as having missing data, while excluding clients with extended mid-series outages or permanent meter shutoff (e.g., `MT_223`, last active `2012-09-23`).

## 3. Selected Community Aggregate Profile

- **Sum of Selected Customer Mean Loads:** `205,792.54 kW`
- **Median Customer Mean Load:** `153.55 kW`
- **Selected Mean Load Range:** `2.33 kW` to `49,226.16 kW`

### Selected Customer IDs

`MT_002`, `MT_003`, `MT_004`, `MT_005`, `MT_006`, `MT_007`, `MT_008`, `MT_009`, `MT_010`, `MT_011`, `MT_013`, `MT_014`, `MT_016`, `MT_017`, `MT_018`, `MT_019`, `MT_020`, `MT_021`, `MT_022`, `MT_023`, `MT_025`, `MT_026`, `MT_027`, `MT_028`, `MT_029`, `MT_031`, `MT_034`, `MT_035`, `MT_036`, `MT_037`, `MT_038`, `MT_040`, `MT_042`, `MT_043`, `MT_044`, `MT_045`, `MT_046`, `MT_047`, `MT_048`, `MT_049`, `MT_050`, `MT_051`, `MT_052`, `MT_053`, `MT_054`, `MT_055`, `MT_056`, `MT_057`, `MT_058`, `MT_059`, `MT_060`, `MT_061`, `MT_062`, `MT_063`, `MT_064`, `MT_065`, `MT_067`, `MT_068`, `MT_069`, `MT_070`, `MT_071`, `MT_072`, `MT_073`, `MT_074`, `MT_075`, `MT_076`, `MT_077`, `MT_078`, `MT_079`, `MT_080`, `MT_081`, `MT_082`, `MT_083`, `MT_084`, `MT_085`, `MT_086`, `MT_087`, `MT_088`, `MT_089`, `MT_090`, `MT_091`, `MT_093`, `MT_094`, `MT_095`, `MT_096`, `MT_097`, `MT_098`, `MT_099`, `MT_100`, `MT_101`, `MT_102`, `MT_103`, `MT_104`, `MT_105`, `MT_114`, `MT_118`, `MT_119`, `MT_123`, `MT_124`, `MT_125`, `MT_126`, `MT_128`, `MT_129`, `MT_135`, `MT_136`, `MT_137`, `MT_138`, `MT_139`, `MT_140`, `MT_141`, `MT_142`, `MT_143`, `MT_145`, `MT_147`, `MT_148`, `MT_149`, `MT_150`, `MT_151`, `MT_153`, `MT_154`, `MT_155`, `MT_156`, `MT_157`, `MT_158`, `MT_159`, `MT_161`, `MT_162`, `MT_163`, `MT_164`, `MT_166`, `MT_168`, `MT_169`, `MT_171`, `MT_172`, `MT_174`, `MT_175`, `MT_176`, `MT_180`, `MT_182`, `MT_183`, `MT_187`, `MT_188`, `MT_189`, `MT_190`, `MT_191`, `MT_192`, `MT_193`, `MT_194`, `MT_195`, `MT_196`, `MT_197`, `MT_198`, `MT_199`, `MT_200`, `MT_201`, `MT_202`, `MT_203`, `MT_204`, `MT_205`, `MT_206`, `MT_207`, `MT_208`, `MT_209`, `MT_210`, `MT_211`, `MT_212`, `MT_213`, `MT_214`, `MT_215`, `MT_216`, `MT_217`, `MT_218`, `MT_219`, `MT_220`, `MT_221`, `MT_222`, `MT_225`, `MT_226`, `MT_227`, `MT_228`, `MT_229`, `MT_230`, `MT_231`, `MT_232`, `MT_233`, `MT_234`, `MT_235`, `MT_236`, `MT_237`, `MT_238`, `MT_239`, `MT_240`, `MT_241`, `MT_242`, `MT_243`, `MT_244`, `MT_245`, `MT_246`, `MT_247`, `MT_248`, `MT_249`, `MT_250`, `MT_251`, `MT_252`, `MT_253`, `MT_254`, `MT_256`, `MT_257`, `MT_258`, `MT_259`, `MT_260`, `MT_261`, `MT_262`, `MT_263`, `MT_264`, `MT_265`, `MT_266`, `MT_267`, `MT_268`, `MT_269`, `MT_270`, `MT_271`, `MT_272`, `MT_273`, `MT_274`, `MT_275`, `MT_276`, `MT_277`, `MT_278`, `MT_279`, `MT_280`, `MT_281`, `MT_282`, `MT_283`, `MT_284`, `MT_285`, `MT_286`, `MT_287`, `MT_290`, `MT_291`, `MT_292`, `MT_293`, `MT_294`, `MT_295`, `MT_296`, `MT_297`, `MT_298`, `MT_299`, `MT_300`, `MT_301`, `MT_302`, `MT_303`, `MT_304`, `MT_306`, `MT_307`, `MT_309`, `MT_310`, `MT_311`, `MT_312`, `MT_313`, `MT_314`, `MT_315`, `MT_316`, `MT_317`, `MT_318`, `MT_319`, `MT_320`, `MT_321`, `MT_323`, `MT_324`, `MT_325`, `MT_326`, `MT_327`, `MT_328`, `MT_329`, `MT_330`, `MT_331`, `MT_333`, `MT_334`, `MT_335`, `MT_336`, `MT_338`, `MT_339`, `MT_340`, `MT_341`, `MT_342`, `MT_343`, `MT_344`, `MT_345`, `MT_346`, `MT_349`, `MT_350`, `MT_351`, `MT_352`, `MT_353`, `MT_354`, `MT_355`, `MT_356`, `MT_357`, `MT_358`, `MT_359`, `MT_360`, `MT_361`, `MT_362`, `MT_363`, `MT_364`, `MT_365`, `MT_366`, `MT_367`, `MT_368`, `MT_369`

## 4. Excluded Customers Summary

| Rejection Reason(s) | Customer Count |
| :--- | ---: |
| `first_nonzero_after_cutoff|active_zero_fraction_exceeded|consecutive_zero_streak_exceeded` | 33 |
| `first_nonzero_after_cutoff` | 14 |
| `active_zero_fraction_exceeded|consecutive_zero_streak_exceeded` | 5 |
| `active_zero_fraction_exceeded` | 3 |
| `first_nonzero_after_cutoff|active_zero_fraction_exceeded` | 1 |
| `first_nonzero_after_cutoff|inactive_before_end_cutoff|active_zero_fraction_exceeded|consecutive_zero_streak_exceeded` | 1 |
| `inactive_before_end_cutoff` | 1 |
| `first_nonzero_after_cutoff|consecutive_zero_streak_exceeded` | 1 |
