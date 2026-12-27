# North Pier Probability

This bot trades prediction contracts on the predicted.gg paper account only.
Supply credentials through the environment. Keep secrets out of source, state
and logs. The sandbox copies the bind receipt unchanged.

## Risk budget

Annualized MPPM with gamma 10 penalizes volatile UTC daily returns, especially
downside. High-priced favourites can still lose nearly the entire stake.
Size each purchase at 0.1% of equity rounded to cents, with a $50 floor.
At $100,000 that is $100 each, or roughly $1,400 (1.4%) for 14 positions.
Skip buys when reported long market value exceeds 2% of equity.

## Selection and exits

Scan up to 1,000 active Polymarket markets in descending order of 24-hour
volume. Request 100 markets per Gamma page at offsets 0 through 900 and
stop after processing the first short page. Match both sides to open,
tradable, non-close-only prediction symbols. Buy one side per slug with
18 hours to 21 days remaining. Skip held and cooling symbols.

Count existing holdings and distinct picks toward the target of 14.
Within each tier, rank by price capped at 0.97, then by 24-hour volume,
both descending. Price ranges include both endpoints.

| Tier | When to use it | Price | Minimum 24-hour volume |
| --- | --- | --- | --- |
| Primary | First | 0.90–0.985 | $20,000 |
| Relaxed | Below 14 after primary | 0.85–0.99 | $2,000 |
| Fallback | Below 14 after primary and relaxed | 0.80–0.995 | $1,000 |

Start with up to 14 holdings. Wait at least 20 hours between buy batches,
adding at most six per top-up. A refused buy cools down for six hours.
Check exits every cycle. Sell the full quantity at 0.995 or above, or at
0.75 or below. A fallback buy at 0.995 already meets the sell threshold
if the price holds through the next check. With positions and equity
below $99,500, sell all and permanently disable buys. Otherwise keep
open positions at mark through
the deadline to avoid a final spread. Orders stop at 23:30 UTC on January 2,
2027. The process exits at 00:10 UTC on January 3.

## Race gates

The plan calls for 14 tagged opening buys if enough markets qualify.
Four can go unfilled and still leave ten prediction fills. Acceptance alone
does not guarantee a fill. Every buy and sell uses `mf1.<commit8>.<n>`, so
14 of 14 accepted buys would give 100% tagging against the 80% minimum.
The bind order is excluded from the accepted count. Target zero
out-of-class fills.
