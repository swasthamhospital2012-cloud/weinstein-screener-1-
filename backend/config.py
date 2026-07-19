"""
Central configuration for the Weinstein Stage Analysis NSE screener.
All tunable thresholds live here so the strategy can be adjusted without
touching logic code.
"""
import os

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT_DIR, "data")
CACHE_DIR = os.path.join(DATA_DIR, "cache")
RESULTS_DIR = os.path.join(DATA_DIR, "results")
LOG_DIR = os.path.join(ROOT_DIR, "logs")

for _d in (DATA_DIR, CACHE_DIR, RESULTS_DIR, LOG_DIR):
    os.makedirs(_d, exist_ok=True)

# ---------------------------------------------------------------------------
# Universe source
# ---------------------------------------------------------------------------
# Official NSE full equity list (~2000+ symbols). Downloaded fresh each run;
# falls back to the last cached copy if NSE blocks the request (common —
# NSE's archive endpoints require browser-like headers / can rate-limit).
NSE_EQUITY_LIST_URL = "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv"
NSE_EQUITY_LIST_CACHE = os.path.join(DATA_DIR, "equity_list.csv")

# NSE sectoral index constituent files (published by NIFTY Indices).
# Used to build a Symbol -> Sector map for relative-strength-by-sector.
SECTOR_INDEX_FILES = {
    "Nifty Auto": "https://niftyindices.com/IndexConstituent/ind_niftyautolist.csv",
    "Nifty Bank": "https://niftyindices.com/IndexConstituent/ind_niftybanklist.csv",
    "Nifty Financial Services": "https://niftyindices.com/IndexConstituent/ind_niftyfinancelist.csv",
    "Nifty FMCG": "https://niftyindices.com/IndexConstituent/ind_niftyfmcglist.csv",
    "Nifty IT": "https://niftyindices.com/IndexConstituent/ind_niftyitlist.csv",
    "Nifty Media": "https://niftyindices.com/IndexConstituent/ind_niftymedialist.csv",
    "Nifty Metal": "https://niftyindices.com/IndexConstituent/ind_niftymetallist.csv",
    "Nifty Pharma": "https://niftyindices.com/IndexConstituent/ind_niftypharmalist.csv",
    "Nifty PSU Bank": "https://niftyindices.com/IndexConstituent/ind_niftypsubanklist.csv",
    "Nifty Realty": "https://niftyindices.com/IndexConstituent/ind_niftyrealtylist.csv",
    "Nifty Energy": "https://niftyindices.com/IndexConstituent/ind_niftyenergylist.csv",
    "Nifty Infrastructure": "https://niftyindices.com/IndexConstituent/ind_niftyinfralist.csv",
    "Nifty Consumer Durables": "https://niftyindices.com/IndexConstituent/ind_niftyconsumerdurableslist.csv",
    "Nifty Oil & Gas": "https://niftyindices.com/IndexConstituent/ind_niftyoilgaslist.csv",
    "Nifty Healthcare": "https://niftyindices.com/IndexConstituent/ind_niftyhealthcarelist.csv",
    "Nifty Chemicals": "https://niftyindices.com/IndexConstituent/ind_niftychemicalslist.csv",
}

# Yahoo Finance tickers for the corresponding sector indices, used to pull
# sector-index price history for relative-strength-of-sector calculations.
# (Falls back to an equal-weight average of the sector's constituent stocks
# if a given index ticker isn't available on Yahoo.)
SECTOR_INDEX_YF_TICKERS = {
    "Nifty Auto": "^CNXAUTO",
    "Nifty Bank": "^NSEBANK",
    "Nifty Financial Services": "NIFTY_FIN_SERVICE.NS",
    "Nifty FMCG": "^CNXFMCG",
    "Nifty IT": "^CNXIT",
    "Nifty Media": "^CNXMEDIA",
    "Nifty Metal": "^CNXMETAL",
    "Nifty Pharma": "^CNXPHARMA",
    "Nifty PSU Bank": "^CNXPSUBANK",
    "Nifty Realty": "^CNXREALTY",
    "Nifty Energy": "^CNXENERGY",
    "Nifty Infrastructure": "^CNXINFRA",
    "Nifty Consumer Durables": "NIFTY_CONSR_DURBL.NS",
    "Nifty Oil & Gas": "NIFTY_OIL_AND_GAS.NS",
    "Nifty Healthcare": "NIFTY_HEALTHCARE.NS",
    "Nifty Chemicals": "NIFTY_CHEMICALS.NS",
}

MARKET_BENCHMARK_YF_TICKER = "^CRSLDX"  # Nifty 500
MARKET_BENCHMARK_FALLBACK_YF_TICKER = "^NSEI"  # Nifty 50, used if Nifty500 fetch fails

# ---------------------------------------------------------------------------
# Data fetch
# ---------------------------------------------------------------------------
HISTORY_PERIOD = "5y"          # how far back to pull weekly history
WEEKLY_INTERVAL = "1wk"
BATCH_SIZE = 100                # tickers per yf.download batch call
CACHE_MAX_AGE_HOURS = 20        # re-use same-day cache within a daily run cadence

# ---------------------------------------------------------------------------
# Stage Analysis thresholds
# ---------------------------------------------------------------------------
EMA_SPAN_WEEKS = 30
MA_SLOPE_LOOKBACK_WEEKS = 4      # compare EMA now vs EMA this many weeks ago
MA_RISING_THRESHOLD = 0.0025     # >0.25% rise over lookback counts as "rising"
MA_FALLING_THRESHOLD = -0.0025   # <-0.25% counts as "falling"
STAGE2_MIN_WEEKS_ABOVE_MA = 3     # weeks price must hold above MA to confirm Stage 2
PRIOR_ADVANCE_LOOKBACK_WEEKS = 52  # window to detect "was there a big prior advance" (Stage3 context)

# ---------------------------------------------------------------------------
# Base / consolidation detection
# ---------------------------------------------------------------------------
BASE_MIN_WEEKS = 7                 # minimum weeks to call something a base
BASE_MAX_LOOKBACK_WEEKS = 52       # don't look further back than this for base start
BASE_MAX_RANGE_PCT = 0.35          # (high-low)/low over the base window must be tighter than this
VOLUME_CONTRACTION_RATIO = 0.85    # base-period avg volume must be < this * pre-base avg volume
VCP_MIN_CONTRACTIONS = 2           # number of shrinking swings required to call it a VCP

# ---------------------------------------------------------------------------
# Breakout / volume confirmation
# ---------------------------------------------------------------------------
BREAKOUT_BUFFER_PCT = 0.0          # price must close this % above resistance to count as breakout
VOLUME_EXPANSION_MULTIPLE = 1.5    # breakout week volume must be >= this * avg base volume
RESISTANCE_NEARBY_PCT = 0.06       # discard candidate if a prior swing high sits within this % above CMP
                                     # and that high is NOT the base resistance itself (step 4 of THE PROCESS)

# ---------------------------------------------------------------------------
# Relative strength
# ---------------------------------------------------------------------------
RS_LOOKBACKS_WEEKS = {"13w": 13, "26w": 26, "52w": 52}
RS_WEIGHTS = {"13w": 0.5, "26w": 0.3, "52w": 0.2}  # recent performance weighted higher
RS_TOP_PERCENTILE = 0.30            # keep stocks in the top X percentile of RS score
SECTOR_TOP_N = 5                    # how many strongest sectors to carry into step 3

# ---------------------------------------------------------------------------
# Risk management
# ---------------------------------------------------------------------------
STOP_LOSS_MIN_PCT = 0.08
STOP_LOSS_MAX_PCT = 0.15
STOP_LOSS_DEFAULT_PCT = 0.10
