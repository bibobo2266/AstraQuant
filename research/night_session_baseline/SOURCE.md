# 1130-E13 — Night-session baseline source inventory

Round 1 only; 2026-11-30. No production changes, no historical run.

## Provenance

- Public baseline snapshot: AstraQuant main at 8d6b993de6c8f78d9e9170ef1dd1698743d7cbd4.
- [Public output](../../out/night_session.md) is a daily market snapshot, not the historical regression dataset.
- [Mirror workflow](../../.github/workflows/night_session_public.yaml) checks out the private upstream read-only with MINERVINI_READ_TOKEN, waits for the current date and calls [mirror script](../../scripts/night_session_public.py). The mirror intentionally removes historical research statistics and opening-reference paragraphs.
- Upstream repository: bibobo2266/minervini_picks, main snapshot 90e9c98ec96fe19a7f1c7d0eabd498d31702b17a (read-only). Source paths: scripts/night_session.py (daily rendering and historical constants), scripts/build_futures.py (data ingestion), .github/workflows/night_session.yaml (daily orchestration). Original daily renderer introduced in c8bfcd3761794c454f59102372695e7552f759d4; current source is the pinned snapshot above, not that old commit.
- Required history: data/futures/futures_tx.parquet (FinMind TaiwanFuturesDaily, TX), data/futures/index_taiex.parquet (FinMind TaiwanStockPrice, TAIEX). TMF is optional daily context, not historical regression input; total return index is not the price index. Current-day TAIFEX fallback is not historical model input. No need to download new data or alter upstream.

## Verified daily definitions

- Reuse upstream load(path): require date, close, open, max, min, volume, contract_date, trading_session; exclude slash-containing spread contracts; normalize date; choose highest-volume row per date and trading_session using original sort/group/tail; position = day, after_market = night.
- For trading date D, after_market is the overnight session ending 05:00 Taiwan time on D. Match to D opening, no shift. Night return is (night close D - latest strictly earlier position close) / that earlier position close. Preserve history across year boundaries before grouping.
- Original renderer uses fixed slope, residual standard deviation, R-squared and three direction-hit buckets plus a no-direction bucket. It displays center = night return × fixed slope and center ± one residual standard deviation, not a confidence interval. Use original constants and exact half-open thresholds from the private source at runtime; do not publish additional private research values.
- Upstream comments describe original historical verification during 2017-05 through 2026-09. Original exact sample endpoint and original regression-fitting implementation are not established by the daily renderer. It does not fit a model, calculate historical direction hits or return original training rows.
- Consequently exact intercept convention, residual SD degrees of freedom, zero-direction handling, original exclusions and the historical opening-gap computation must be recovered or verified by reproducing the frozen full-sample reference before treating any annual fit as like-for-like. Do not assume a zero-intercept fit merely because the display omits an intercept. Do not invent a hit rate for the no-direction bucket (not reported by the original renderer).
- DST comparison: Taiwan TX night close remains 05:00 in both seasons; US regular close moves between 04:00 and 05:00 Taiwan time. Classify by America/New_York timezone at the corresponding overnight session end instant (Asia/Taipei 05:00 on D), not fixed calendar months. This is a new grouping, not a change to the model.
- Baseline cutoff: last completed eligible observation before 2026-12-07; 2026 partial-year explicitly labelled. Annual rows and DST rows must include sample counts and each of four bucket counts, missing/undefined statistics explicitly marked. Preserve the original report unchanged. Historical results should be restricted to private/local or access-controlled delivery; do not commit proprietary history/results to this public repository.

## Search and open issues

Read the complete main trees of AstraQuant and minervini_picks, both untruncated; inspected mirror, upstream renderer, upstream workflow and data builder. Default-branch code search for night_session and frozen slope returned no matches; commit search for night session regression returned none; Chinese night-session commit search identified the daily renderer and data-ingestion history. These searches identify the daily source chain, but do not establish that the original fit script is absent from all branches. Branch listings were inspected (first page only; remaining branches and related repository search not completed). Original fitting source remains pending verification; do not silently substitute a different model.

## Round gates

Round 2 tests: date alignment (including year boundary), original contract selection, bucket edges, DST conversion, missing/zero and insufficient samples; full-sample reference parity before annual/DST reporting. Round 3 run.py; round 4 manual workflow and Ready PR, never merge. No production output writes or upstream writes; no historical execution this round. Python compilation and tests not executed (documentation-only round).
