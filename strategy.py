"""The trading rule: BAND BREAKOUT at the US-open hours (BTC and ETH, long and short).

Decision times (New York clock):  profile C+ : 11:00 only.   profile D+ : 09:00, 10:00 and 11:00.
(= 60 minutes after the start of the big hours 10 (C+) or 8, 9, 10 (D+): wait for the hour to finish, then look.)
At a decision time, take the last FINISHED 15-minute candle (its close is the price right now) and the previous 200 closes (50 hours):
    band = average of the 200 closes +/- 2.5 x their standard deviation (population SD, same as the backtest)
    close above the upper band  -> LONG at market      close below the lower band -> SHORT at market
Exit: exactly 12 hours after entry (time exit). Safety net not in the backtest: a stop STOP_PCT away from the entry (default 5%).
One trade at a time per coin; signals that appear while a trade is open are ignored (as in the backtest).
VWAP and EMA filters were tested and are NOT used: whenever the band breaks at these hours, price is already on the
same side of the 50-hour average and the session VWAP (100% of 307 cases), so they never change a decision.
Same maths as the backtest (bollinger/bb_lead.py, trades2), written in plain Python.
"""
import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
BAR = 900                    # seconds in a candle
N_BB = 200                   # closes in the band (200 x 15 min = 50 hours)
K_BB = 2.5
HOLD_BARS = 48               # 12 hours
COST_SIDE = 0.00075          # shadow ledger only: 0.075% per side, same as the backtest
PROFILES = {
    "C": dict(title="C+ · hour 10 only", hours=(10,)),
    "D": dict(title="D+ · hours 8, 9, 10", hours=(8, 9, 10)),
}


@dataclass(frozen=True)
class Strategy:
    key: str          # name in the state file (never change after trading)
    label: str
    instrument: str
    prefix: str       # start of every order label (never change after trading)

    @property
    def linear(self):
        return "_USDC" in self.instrument or "_USDT" in self.instrument


def strategies(profile):
    p = profile.lower()
    return [Strategy("btc", f"{profile}+ · BTC", "BTC-PERPETUAL", f"bb{p}btc"),
            Strategy("eth", f"{profile}+ · ETH", "ETH_USDC-PERPETUAL", f"bb{p}eth")]


def decision_hours(profile):
    return tuple(h + 1 for h in PROFILES[profile]["hours"])       # NY clock hour of each decision


def is_decision(bar_start, profile):
    """True if the candle that starts at bar_start finishes exactly on a decision time."""
    t = (bar_start + timedelta(seconds=BAR)).astimezone(NY)
    return t.minute == 0 and t.hour in decision_hours(profile)


def band(bars, i):
    """(mean, sd, lower, upper) of the 200 closes ending at candle i, or None (not enough data / a hole in the data)."""
    if i < N_BB - 1:
        return None
    w = bars[i - N_BB + 1:i + 1]
    if (w[-1][0] - w[0][0]).total_seconds() != (N_BB - 1) * BAR:
        return None
    c = [b[4] for b in w]
    m = sum(c) / N_BB
    sd = math.sqrt(sum((x - m) ** 2 for x in c) / N_BB)
    return m, sd, m - K_BB * sd, m + K_BB * sd


def side_at(bars, i):
    """+1 long, -1 short, 0 nothing, judged on the close of candle i."""
    b = band(bars, i)
    if b is None or b[1] <= 0:
        return 0
    close = bars[i][4]
    return 1 if close > b[3] else -1 if close < b[2] else 0


def secs(bars, i):
    return bars[i][0].timestamp()


def scan(bars, profile, stop_pct=None, first=None):
    """Replay the rule over history. Returns finished trades: entry = open of the candle after the decision candle,
    exit = open 48 candles later (or the stop). Costs included (shadow ledger and parity test)."""
    n, out, i = len(bars), [], max(N_BB - 1, first or 0)
    nxt = 0
    while i < n - HOLD_BARS - 2:
        if i < nxt or not is_decision(bars[i][0], profile):
            i += 1
            continue
        s = side_at(bars, i)
        e, x = i + 1, i + 1 + HOLD_BARS
        if s == 0 or secs(bars, e) - secs(bars, i) != BAR or secs(bars, x) - secs(bars, e) != HOLD_BARS * BAR:
            i += 1
            continue
        entry = bars[e][1]
        px_, xi, why = bars[x][1], x, "time exit"
        if stop_pct:
            stop = entry * (1 - s * stop_pct)
            for j in range(e, x):
                o, h, l = bars[j][1], bars[j][2], bars[j][3]
                if (s > 0 and l <= stop) or (s < 0 and h >= stop):
                    px_, xi, why = (min(o, stop) if s > 0 else max(o, stop)) if j > e else stop, j, "stop"
                    break
        out.append(dict(sig=i, side=s, entry_time=bars[e][0], exit_time=bars[xi][0], entry=entry, exit=px_, reason=why,
                        pnl=s * (px_ / entry - 1.0) - 2 * COST_SIDE))
        nxt = i + HOLD_BARS
        i += 1
    return out


def last_finished(now):
    """Start time of the most recent candle that has finished."""
    t = int(now.timestamp()) // BAR * BAR - BAR
    return datetime.fromtimestamp(t, timezone.utc)


def events(bars, now, after, delay_min, profile):
    """Decision candles that are new (start > after), finished and with a breakout. Oldest first.
    Returns (usable, late): usable are not older than delay_min. Each: dict(start, side, close, upper, lower, mean, sd)."""
    if len(bars) < N_BB + 5:
        return None, None
    usable, late = [], []
    for i in range(len(bars) - 1, max(len(bars) - 40, N_BB), -1):
        start = bars[i][0]
        if after and start <= after:
            break
        if not is_decision(start, profile):
            continue
        s = side_at(bars, i)
        if not s:
            continue
        m, sd, lo, up = band(bars, i)
        ev = dict(start=start, side=s, close=bars[i][4], upper=up, lower=lo, mean=m, sd=sd)
        age = (now - (start + timedelta(seconds=BAR))).total_seconds() / 60
        (usable if age <= delay_min else late).append(ev)
    return usable[::-1], late[::-1]


def next_decision(now, profile):
    """Next decision time (UTC datetime) after now."""
    t = now.astimezone(NY).replace(minute=0, second=0, microsecond=0)
    for k in range(0, 48):
        c = t + timedelta(hours=k)
        if c.hour in decision_hours(profile) and c.astimezone(timezone.utc) > now:
            return c.astimezone(timezone.utc)


def stop_level(entry, side, stop_pct):
    return entry * (1 - side * stop_pct)
