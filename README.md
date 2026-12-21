# Capitulation Wave Recycler

Paper-trading bot for the make.fun `solana-bars-1h` template. When four or
more of the seven symbols wash out together, it buys the high-beta four
(FARTCOIN, POPCAT, RAY, WIF) near the 25% weight cap, sells at +2.9% over
cost, -4%, or 12 bars, then waits 7 bars per symbol so the next capitulation
wave is the re-entry. While no wave is open, idle engines trade low-beta
names stretched below their 14h mean and, in a rising tape, the two
strongest 24h names; both stand down when breadth builds. A bar-48 fallback
basket covers the 8-trade guardrail in a flat window.

Causal only: every decision uses bars already seen. No schedule, no
lookahead, deterministic.

[![make.fun · u-bryanphan-solana-1h-bar-paper-1071b92d](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-1071b92d.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-1071b92d?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-solana-1h-bar-paper-1071b92d)
[![rank](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-1071b92d/Unicatsolana/solana-1h-bar-1071b92d-e2/rank.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-1071b92d/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-solana-1h-bar-paper-1071b92d)
[![reward](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-1071b92d/Unicatsolana/solana-1h-bar-1071b92d-e2/reward.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-1071b92d?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-solana-1h-bar-paper-1071b92d)

Bounty: https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-1071b92d
