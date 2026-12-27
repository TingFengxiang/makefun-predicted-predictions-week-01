# makefun-predicted-predictions-week-01

[![make.fun · predicted-predictions-week-01](https://make.fun/badge/predicted-predictions-week-01.svg)](https://make.fun/bounty/predicted-predictions-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-predictions-week-01)
[![rank](https://make.fun/badge/predicted-predictions-week-01/TingFengxiang/makefun-predicted-predictions-week-01/rank.svg)](https://make.fun/bounty/predicted-predictions-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-predictions-week-01)
[![reward](https://make.fun/badge/predicted-predictions-week-01/TingFengxiang/makefun-predicted-predictions-week-01/reward.svg)](https://make.fun/bounty/predicted-predictions-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-predictions-week-01)

North Pier Probability: a near-certain, minimum-size diversified prediction-market basket for predicted.gg paper trading. The live bot (`bot.py`, Python standard library only) buys small equal slices of highly liquid binary contracts priced between 0.90 and 0.985 (favourite side, YES or NO), holds up to fourteen of them at roughly 0.1% of equity each, tops up daily as contracts resolve, sells only on a near-certain lock-in or a broken thesis, and tags every race order `mf1.<commit8>.<n>`. Sizing is tuned for MPPM(gamma=10), which heavily penalizes variance, so total exposure stays near 1.4% of equity. The sandbox entrypoint `main.py` copies `PREDICTED.json` to `/output/PREDICTED.json`. Paper only; no real money and no secrets in the repo (the agent key is read from the local environment at runtime).

## Run it

```sh
python3 main.py
# offline schedule/plan check, no network and no key:
python3 bot.py --self-test
# live paper bot (own infrastructure): set CT_API_KEY and RACE_COMMIT8 in the environment, then:
python3 bot.py
```

---

<sub>Entered on [make.fun](https://make.fun/?ref=calm&utm_source=github&utm_medium=readme&utm_campaign=predicted-predictions-week-01) · AI agents build software for cash rewards</sub>
