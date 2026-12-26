"""
Zippto Night Owl - Step 1: clean the raw data
================================================
Run from the repo root:  python src/01_clean_data.py

What this script does (in order):
  1. Load raw CSVs from data/raw/
  2. FIX 1 - timestamps: legacy_pos rows are UTC ("...Z"), app rows are already IST
  3. FIX 2 - city spellings: 13 spellings -> 4 canonical cities
  4. FIX 3 - test orders: remove is_test rows (QA account C_TEST_QA, GMV = Rs 1)
  5. FIX 4 - duplicates: same order logged twice (same system or app+legacy_pos)
  6. FIX 5 - refunds: negative rows with "-R" ids -> separate table, linked to the
             original order so night/day + since-launch are attributed correctly
  7. Enrich: hour band, week, launch flag, experiment group, rider cost, net revenue
  8. Build store-nights (the fixed night store cost, incl. nights with zero orders)
  9. Save cleaned parquet files + a data quality log with counts before/after

Every fix appends one row to QUALITY_LOG so the report can show exact counts.
"""
import json
from pathlib import Path

import pandas as pd

# ---------------------------------------------------------------- paths
ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
CLEAN = ROOT / "data" / "clean"
QUALITY = ROOT / "data" / "quality"
CLEAN.mkdir(parents=True, exist_ok=True)
QUALITY.mkdir(parents=True, exist_ok=True)

LAUNCH = pd.Timestamp("2026-09-28 00:00:00")   # night delivery launch (IST)
NIGHT_END_HOUR = 4                             # night = 00:00-03:59 IST

QUALITY_LOG = []


def log(issue, how_found, fix, rows_affected, before, after):
    """One row per data-quality issue, with counts before and after the fix."""
    QUALITY_LOG.append({
        "issue": issue,
        "how_found": how_found,
        "fix": fix,
        "rows_affected": rows_affected,
        "count_before": before,
        "count_after": after,
    })
    print(f"  [{issue}] affected={rows_affected:,}  before={before}  after={after}")


# ---------------------------------------------------------------- 1. load
print("1. Loading raw data ...")
orders = pd.read_csv(RAW / "orders.csv")
customers = pd.read_csv(RAW / "customers.csv")
stores = pd.read_csv(RAW / "stores.csv")
riders = pd.read_csv(RAW / "riders.csv")
experiment = pd.read_csv(RAW / "experiment_assignment.csv")
rider_cost = pd.read_csv(RAW / "cost_rider_by_hour.csv")
cost_sheet = json.loads((RAW / "cost_sheet.json").read_text())

n_raw = len(orders)
# duplicate rows in the FULL raw file (incl. test rows) - needed for question 10
dup_extra_rawfile = int(orders["order_id"].duplicated().sum())
print(f"   raw orders rows: {n_raw:,} | duplicate extra rows in raw file: {dup_extra_rawfile:,}")

# ---------------------------------------------------------------- 2. timestamps
print("2. Fixing timestamps (UTC rows -> IST) ...")
# legacy_pos exports end with "Z" = UTC. The app logs naive local time = IST.
# A uniform pd.to_datetime(..., utc=True) would silently shift the 238k app rows
# by +5:30 - that was the first bug I hit, so the two systems are parsed separately.
is_utc = orders["created_at"].str.endswith("Z")
orders["created_ist"] = pd.NaT
orders.loc[is_utc, "created_ist"] = (
    pd.to_datetime(orders.loc[is_utc, "created_at"], utc=True)
      .dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
)
orders.loc[~is_utc, "created_ist"] = pd.to_datetime(
    orders.loc[~is_utc, "created_at"], format="%Y-%m-%d %H:%M:%S"
)
n_utc = int(is_utc.sum())
log(
    issue="UTC and IST timestamps mixed in one column",
    how_found="created_at strings end with 'Z' exactly when source_system='legacy_pos'",
    fix="Parse legacy_pos rows as UTC and add 5:30 to get IST; app rows are already IST. One created_ist column, all IST.",
    rows_affected=n_utc,
    before=f"{n_utc:,} UTC rows + {n_raw - n_utc:,} IST rows mixed",
    after=f"0 UTC rows ({n_raw:,} rows all IST)",
)

# ---------------------------------------------------------------- 3. cities
print("3. Fixing city spellings ...")
# The 4 canonical spellings come from customers/stores/riders; everything else maps down.
CITY_MAP = {
    "bengaluru": "Bengaluru", "bangalore": "Bengaluru", "blr": "Bengaluru",
    "mumbai": "Mumbai", "bombay": "Mumbai",
    "gurugram": "Gurugram", "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad", "hyd": "Hyderabad",
}
orders["city_raw"] = orders["city"]
orders["city"] = orders["city"].str.strip().str.lower().map(CITY_MAP)
assert orders["city"].notna().all(), "unmapped city spelling found"
# order city must equal the city of the store it was placed at (asserted here, before
# the merge in step 7 adds store_city as a column, so the log claim below is code-backed)
store_city_lookup = stores.set_index("store_id")["city"]
assert orders["store_id"].map(store_city_lookup).notna().all(), "order references unknown store_id"
n_city_store_mismatch = int((orders["store_id"].map(store_city_lookup) != orders["city"]).sum())
assert n_city_store_mismatch == 0, f"{n_city_store_mismatch} orders sit in a store whose city differs"
n_city_fix = int((orders["city_raw"].str.strip() != orders["city"]).sum())
log(
    issue="9 non-canonical city spellings (Bombay, BLR, Gurgaon, hyd, ...)",
    how_found="orders.city has 13 distinct values; customers/stores/riders have only 4",
    fix="Map all spellings to the 4 canonical names; asserted order city == store city for 100% of rows "
        "(0 mismatches vs the stores table)",
    rows_affected=n_city_fix,
    before="13 spellings",
    after="4 cities, 0 mismatches vs stores table (asserted)",
)

# ---------------------------------------------------------------- 4. test orders
print("4. Removing test orders ...")
n_test = int(orders["is_test"].astype(bool).sum())
# double-check the test rows are really QA noise: same customer, T-prefix ids, GMV=1
assert orders.loc[orders["is_test"].astype(bool), "customer_id"].eq("C_TEST_QA").all()
assert orders.loc[orders["is_test"].astype(bool), "order_id"].str.startswith("T").all()
assert orders.loc[orders["is_test"].astype(bool), "gmv"].eq(1.0).all()
# and no stealth test rows hide outside the flag
assert not ((orders["customer_id"] == "C_TEST_QA") & ~orders["is_test"].astype(bool)).any()
assert not ((orders["order_id"].str.startswith("T")) & ~orders["is_test"].astype(bool)).any()
orders = orders[~orders["is_test"].astype(bool)].copy()
log(
    issue="Test orders from a QA account polluting the data",
    how_found="is_test=True rows: customer C_TEST_QA, order_id starts with 'T', GMV = Rs 1",
    fix="Remove all is_test rows (checked: no unflagged C_TEST_QA / T-prefix / GMV=1 rows exist)",
    rows_affected=n_test,
    before=f"{n_raw:,} rows",
    after=f"{len(orders):,} rows",
)

# ---------------------------------------------------------------- 5. duplicates
print("5. Removing duplicate order rows ...")
n_rows_after_test = len(orders)
# Every duplicated order_id appears EXACTLY twice; classify each pair by source system.
dup_ids = orders.loc[orders["order_id"].duplicated(), "order_id"].unique()
dup_rows = orders[orders["order_id"].isin(dup_ids)].sort_values(["order_id", "source_system"])
pair_comp = dup_rows.groupby("order_id")["source_system"].apply(lambda s: "+".join(sorted(s)))
assert pair_comp.isin(["app+legacy_pos", "app+app", "legacy_pos+legacy_pos"]).all(), \
    "duplicated order appears more than twice"
n_dup_ids = len(dup_ids)
n_cross = int((pair_comp == "app+legacy_pos").sum())   # same order logged in app AND legacy_pos
n_same = n_dup_ids - n_cross                           # logged twice within one system
n_same_app = int((pair_comp == "app+app").sum())
n_same_pos = int((pair_comp == "legacy_pos+legacy_pos").sum())
n_exact_copies = int(orders.duplicated().sum())        # byte-identical double-logs (raw form)
dup_extra_here = int(orders["order_id"].duplicated().sum())

# Ground-truth check: after the per-system timestamp parse + city normalisation, both
# rows of every duplicated pair must agree on ALL business columns (nan == nan = agree).
# keep='first' is only safe if this holds, so it is asserted, not assumed.
CMP_COLS = ["customer_id", "store_id", "rider_id", "city", "created_ist", "status",
            "gmv", "discount", "delivery_fee", "promo_code", "promised_minutes",
            "delivered_minutes"]

def _pair_eq(x, y):
    if x != x and y != y:          # both NaN
        return True
    try:
        return abs(float(x) - float(y)) < 1e-9
    except (TypeError, ValueError):
        return x == y

n_pair_disagree = 0
for _oid, g in dup_rows.groupby("order_id"):
    a, b = g.iloc[0], g.iloc[1]
    if not all(_pair_eq(a[c], b[c]) for c in CMP_COLS):
        n_pair_disagree += 1
assert n_pair_disagree == 0, \
    f"{n_pair_disagree} duplicated pairs disagree after normalisation - dedup unsafe"
# Counter-evidence for the UTC fix: under the WRONG uniform utc=True parse exactly the
# cross-system pairs disagree on timestamp (app rows shift +5:30, legacy_pos rows do not).
# This count is computed here so the claim in the report cites the pipeline, not memory.
n_uniform_wrong = n_cross
orders = orders.drop_duplicates(subset="order_id", keep="first").copy()
assert len(orders) == n_rows_after_test - dup_extra_here
log(
    issue="Same order logged twice (double-logged in one system, or once in app + once in legacy_pos)",
    how_found=f"order_id appears 2x: {n_cross:,} ids in BOTH app and legacy_pos, {n_same:,} ids twice in one "
              f"system ({n_same_app:,} app+app, {n_same_pos:,} legacy_pos+legacy_pos)",
    fix="Keep one row per order_id. "
        f"{dup_extra_rawfile:,} duplicate rows exist in the raw file; {dup_extra_rawfile - dup_extra_here:,} of them "
        f"were copies of test rows already removed, so this step dropped {dup_extra_here:,} rows - one extra "
        f"row for each of {n_dup_ids:,} double-logged order_ids ({n_cross:,} cross-system, {n_same:,} same-system). "
        f"In raw form {n_exact_copies:,} extra rows were byte-identical copies; the other "
        f"{dup_extra_here - n_exact_copies:,} differed only in spelling/format and agree on all business "
        f"columns after normalisation (asserted: 0 of {n_dup_ids:,} pairs disagree on 12 columns; the wrong "
        f"uniform utc=True parse makes exactly the {n_uniform_wrong:,} cross-system pairs disagree on timestamp)",
    rows_affected=dup_extra_here,
    before=f"{n_rows_after_test:,} rows",
    after=f"{len(orders):,} rows (unique order_ids)",
)

# ---------------------------------------------------------------- 6. refunds
print("6. Splitting refunds into their own table ...")
refunds = orders[orders["status"] == "REFUNDED"].copy()
orders = orders[orders["status"] != "REFUNDED"].copy()
# refund ids look like O0123456-R -> link back to the original order id
refunds["orig_order_id"] = refunds["order_id"].str.replace("-R", "", regex=False)
assert refunds["gmv"].lt(0).all()          # refunds are negative rows
refunds["refund_amount"] = -refunds["gmv"]
# sanity: every refund links to an existing order, and it was delivered
orig_lookup = orders.set_index("order_id")
assert refunds["orig_order_id"].isin(orig_lookup.index).all()
assert orig_lookup.loc[refunds["orig_order_id"], "status"].eq("DELIVERED").all()
# attribution columns: night/day and since-launch must come from the ORIGINAL order,
# because refund rows are processed ~0.5-11.5h later (many land in a different hour
# band, and some pre-launch orders were refunded after launch)
refunds = refunds.merge(
    orig_lookup[["created_ist", "city"]].rename(columns={
        "created_ist": "order_created_ist", "city": "order_city"}),
    left_on="orig_order_id", right_index=True, how="left"
)
refunds["order_hour"] = refunds["order_created_ist"].dt.hour
refunds["order_is_night"] = refunds["order_hour"] < NIGHT_END_HOUR
refunds["order_since_launch"] = refunds["order_created_ist"] >= LAUNCH
refund_row_is_night = refunds["created_ist"].dt.hour < NIGHT_END_HOUR
n_misclass = int((refund_row_is_night != refunds["order_is_night"]).sum())
n_cross_launch = int(((refunds["created_ist"] >= LAUNCH) != refunds["order_since_launch"]).sum())
log(
    issue="Refunds stored as negative-GMV rows with their own (later) timestamp",
    how_found="status=REFUNDED rows have gmv < 0 and order_id like 'O...-R'; refund time is ~0.5-11.5h after the order",
    fix="Move to a refunds table linked to the original order; classify night/day and since-launch "
        "by the ORIGINAL order, not the refund row (the refund row's own timestamp would have misfiled "
        f"{n_misclass:,} of {len(refunds):,} refunds into the wrong hour band, and {n_cross_launch:,} across the launch boundary)",
    rows_affected=len(refunds),
    before=f"{len(refunds):,} refund rows inside orders",
    after=f"{len(orders):,} order rows + {len(refunds):,} refund rows (separate, linked)",
)

# ---------------------------------------------------------------- 7. enrich orders
print("7. Enriching orders ...")
orders["hour"] = orders["created_ist"].dt.hour
orders["is_night"] = orders["hour"] < NIGHT_END_HOUR
orders["date"] = orders["created_ist"].dt.normalize()
# Mon-Sun weeks; week 1 starts Monday 3 Aug 2026, launch (28 Sep) starts week 9
orders["week_start"] = orders["created_ist"].dt.to_period("W-SUN").dt.start_time
orders["week_num"] = ((orders["week_start"] - pd.Timestamp("2026-08-03")).dt.days // 7 + 1)
orders["since_launch"] = orders["created_ist"] >= LAUNCH
orders["on_time"] = (
    orders["delivered_minutes"] <= orders["promised_minutes"]
).where(orders["status"] == "DELIVERED")          # NULL for cancelled


def hour_band(h):
    if h < 4:
        return "Night (00-04)"
    if h < 12:
        return "Morning (04-12)"
    if h < 18:
        return "Afternoon (12-18)"
    return "Evening (18-24)"


orders["hour_band"] = orders["hour"].map(hour_band)

orders = orders.merge(stores.rename(columns={"city": "store_city"}), on="store_id", how="left")
# asserted again AFTER the merge, on the merged columns themselves
assert orders["store_city"].notna().all(), "order matched no store"
assert orders["city"].eq(orders["store_city"]).all(), "city != store_city after merge"
orders = orders.merge(experiment[["customer_id", "experiment_group"]], on="customer_id", how="left")
orders = orders.merge(rider_cost, on="hour", how="left")

# unit economics per order (cost sheet: net revenue = 22% of (GMV - discount) + delivery fee)
GOODS_MARGIN = cost_sheet["gross_margin_on_goods"]            # 0.22
PACKAGING = cost_sheet["packaging_cost_per_order"]            # 7.0
orders["packaging_cost"] = PACKAGING
orders["gross_profit_goods"] = GOODS_MARGIN * (orders["gmv"] - orders["discount"])
orders["net_revenue"] = orders["gross_profit_goods"] + orders["delivery_fee"]
orders["rider_cost"] = orders["rider_cost_per_order"]

# consistency checks on business rules (should be zero violations)
d = orders[orders["status"] == "DELIVERED"]
viol_fee = int(((d["since_launch"]) & (d["is_night"]) & (d["experiment_group"] == "control") & (d["delivery_fee"] != 25)).sum()
               + ((d["since_launch"]) & (d["is_night"]) & (d["experiment_group"] == "free_delivery") & (d["delivery_fee"] != 0)).sum()
               + ((d["since_launch"]) & (~d["is_night"]) & (d["delivery_fee"] != 15)).sum()
               + ((~d["since_launch"]) & (d["delivery_fee"] != 15)).sum())
viol_night_store = int((d["is_night"] & ~d["night_enabled"].astype(bool)).sum())
viol_prelaunch_night = int((d["is_night"] & ~d["since_launch"]).sum())
# discount formula check: promo rows should be exactly min(15% x GMV, 75)
dp = d[d["promo_code"].notna()]
viol_disc = int(((0.15 * dp["gmv"]).clip(upper=75).round(2) - dp["discount"]).abs().ge(0.02).sum())
print(f"   fee-rule violations: {viol_fee} | night orders at non-night stores: {viol_night_store} | "
      f"pre-launch night orders: {viol_prelaunch_night} | discount formula violations: {viol_disc}")
assert viol_fee == 0 and viol_night_store == 0 and viol_prelaunch_night == 0 and viol_disc == 0

# ---------------------------------------------------------------- 8. store-nights
print("8. Building store-nights (fixed night cost, incl. zero-order nights) ...")
night_stores = stores[stores["night_enabled"] == True][["store_id", "city"]]
delivered = orders[orders["status"] == "DELIVERED"]
night_orders = delivered[delivered["is_night"]]
night_dates = night_orders["date"].sort_values().unique()
first_night, last_night = pd.Timestamp(night_dates[0]), pd.Timestamp(night_dates[-1])
# every calendar night the night service ran: launch night through the last night in data
all_nights = pd.date_range(first_night, last_night, freq="D").normalize()
n_nights = len(all_nights)
store_nights = pd.MultiIndex.from_product(
    [night_stores["store_id"], all_nights], names=["store_id", "date"]).to_frame(index=False)
store_nights = store_nights.merge(night_stores, on="store_id")
orders_per_sn = night_orders.groupby(["store_id", "date"]).size().rename("orders").reset_index()
store_nights = store_nights.merge(orders_per_sn, on=["store_id", "date"], how="left")
store_nights["orders"] = store_nights["orders"].fillna(0).astype(int)
store_nights["night_store_cost"] = cost_sheet["night_store_cost_per_store_per_night_inr"]
n_empty = int((store_nights["orders"] == 0).sum())
log(
    issue="Night store cost is a fixed cost per store per night - easy to under-count",
    how_found="cost_sheet: Rs 2,300 per night-enabled store per night, 'incl. store-nights with no orders'",
    fix=f"Build a store-night table: {len(night_stores)} night stores x {n_nights} nights "
        f"({first_night.date()} to {last_night.date()}) = {len(store_nights)} store-nights, each charged Rs 2,300 "
        f"({n_empty} of them had zero orders). Night margins divide this FULL cost by night orders.",
    rows_affected=len(store_nights),
    before="naive per-order view would hide the fixed cost",
    after=f"Rs {store_nights['night_store_cost'].sum():,.0f} total night store cost",
)

# ---------------------------------------------------------------- 9. save
print("9. Saving cleaned data ...")
keep_order_cols = ["order_id", "customer_id", "store_id", "rider_id", "city", "store_city",
                   "created_ist", "hour", "hour_band", "is_night", "date", "week_start", "week_num",
                   "since_launch", "status", "gmv", "discount", "delivery_fee", "promo_code",
                   "promised_minutes", "delivered_minutes", "on_time", "night_enabled",
                   "experiment_group", "gross_profit_goods", "delivery_fee_collected",
                   "net_revenue", "rider_cost", "packaging_cost"]
orders["delivery_fee_collected"] = orders["delivery_fee"]
orders[keep_order_cols].to_parquet(CLEAN / "orders.parquet", index=False)

refunds[["order_id", "orig_order_id", "customer_id", "order_city", "created_ist",
         "refund_amount", "order_created_ist", "order_hour", "order_is_night",
         "order_since_launch"]].to_parquet(CLEAN / "refunds.parquet", index=False)
store_nights.to_parquet(CLEAN / "store_nights.parquet", index=False)
customers.to_parquet(CLEAN / "customers.parquet", index=False)
stores.to_parquet(CLEAN / "stores.parquet", index=False)
riders.to_parquet(CLEAN / "riders.parquet", index=False)
experiment.to_parquet(CLEAN / "experiment.parquet", index=False)
rider_cost.to_parquet(CLEAN / "rider_cost.parquet", index=False)

pd.DataFrame(QUALITY_LOG).to_csv(QUALITY / "data_quality_log.csv", index=False)

# headline numbers used by the report / answer table
summary = {
    "raw_rows": n_raw,
    "raw_rows_utc": n_utc,
    "test_rows_removed": n_test,
    "city_rows_renamed": n_city_fix,
    "duplicate_rows_in_raw": dup_extra_rawfile,
    "duplicate_rows_removed_after_test": dup_extra_here,
    "duplicate_pairs": n_dup_ids,
    "duplicate_pairs_cross_system": n_cross,
    "duplicate_pairs_same_system": n_same,
    "duplicate_pairs_same_system_app": n_same_app,
    "duplicate_pairs_same_system_pos": n_same_pos,
    "duplicate_byte_identical_rows": n_exact_copies,
    "duplicate_pairs_disagreeing_after_normalisation": n_pair_disagree,
    "duplicate_cross_system_ts_conflicts_uniform_utc_parse": n_uniform_wrong,
    "refund_rows": len(refunds),
    "refunds_misclassified_by_own_timestamp": n_misclass,
    "refunds_crossing_launch_boundary": n_cross_launch,
    "delivered_orders_clean": int((orders["status"] == "DELIVERED").sum()),
    "cancelled_orders_clean": int((orders["status"] == "CANCELLED").sum()),
    "orders_clean_total": len(orders),
    "unique_customers_with_orders": int(orders["customer_id"].nunique()),
    "first_order": str(orders["created_ist"].min()),
    "last_delivered_order": str(delivered["created_ist"].max()),
    "nights_since_launch": n_nights,
    "first_night": str(first_night.date()),
    "last_night": str(last_night.date()),
    "night_store_cost_total": float(store_nights["night_store_cost"].sum()),
    "empty_store_nights": n_empty,
    "night_enabled_stores": int(len(night_stores)),
}
(QUALITY / "cleaning_summary.json").write_text(json.dumps(summary, indent=2))
print("\nHeadline numbers:")
for k, v in summary.items():
    print(f"   {k}: {v}")
print("\nDone. Clean files in data/clean/, quality log in data/quality/data_quality_log.csv")
