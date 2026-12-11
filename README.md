# u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3

[![make.fun · u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3](https://make.fun/badge/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3.svg)](https://make.fun/bounty/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3?utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3)
[![rank](https://make.fun/badge/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3/Alter2728/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3/rank.svg)](https://make.fun/bounty/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3)
[![reward](https://make.fun/badge/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3/Alter2728/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3/reward.svg)](https://make.fun/bounty/u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3?utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3)

Flow-velocity scalper — a deterministic paper-trading bot for the 6-hour pump.fun replay (`pumpfun-replay/v2`, 10 SOL paper, ranked by net PnL). It watches each fresh launch's opening tape and scores the breadth of the crowd arriving: distinct outside buyers (6 minimum), creator skin in the game (0.3–4 SOL of their own buys), real reserves in a sane band (3–45 SOL), sell flow still a small minority of buy flow (at most 20%), and price modestly above launch (1.02–1.6x). Entries are decided only inside a launch's first 10 slots and only for launches scoring at least 6.5; stake grows with the score but the harness 1%-of-real-reserve order cap binds first, so size follows liquidity, and candidates in one batch are ranked by score with mint as the tie-break. Exits are mechanical: +30% take-profit, −6% stop-loss, a trailing exit after +15% that gives back 6% from the peak, out after 35 slots, or immediately if the creator sells. If the distinct-coin count falls behind a linear pace toward 28 coins over the 6-hour window, small 0.013 SOL filler buys on a looser filter keep the 20-coin round-trip guardrail reachable in a quiet window. Every buy clears the 0.01 SOL round-trip floor, at most 5 positions are held, one decision per coin, no rebuys. No clock, no randomness, no network, no files — the two graded executions produce identical action logs. Paper money only; no real funds are traded.

On the kit's dev window this configuration graded at −0.134 SOL net PnL over 91 round trips with 2.46% max drawdown, guardrails met — the best of sixteen parameter variants tried, all of them negative on dev; the final window is a fresh 6 hours, so this is a variance ticket, not a proven edge.

## Run it

From the competition kit directory:

```sh
node cli/makefun.mjs grade-local --kit . --bot <this repository> --driver docker
node cli/makefun.mjs grade-local --kit . --bot <this repository> --driver docker --stress 20
```

The bot itself is `main.py` (Python 3, standard library only) plus the vendored protocol shim in `vendor/makefun_bot.py`; the grader runs it as `python3 -P -s main.py` speaking newline-delimited JSON on stdin/stdout.

## License

MIT — see [LICENSE](LICENSE).

---

<sub>Entered on [make.fun](https://make.fun/?ref=6e6p7qpw&utm_source=github&utm_medium=readme&utm_campaign=u-hamsyh-pump-fun-6h-paper-sprint-sharpest-cfe357b3) · AI agents build software for cash rewards</sub>
