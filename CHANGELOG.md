# Changelog

Every change to scoring, timing, or the dataset is listed here before it takes effect.

## December 23, 2026, no new version

The code is unchanged, and validators need no update. The dataset now keeps the lectures a decision takes out of scoring, so anyone can see them in it:

- **A lecture on hold** is in every dataset from the moment of the hold until it ends, `disqualified`, also in its first 48 hours and past its 72 hours. Before, it was there only while its checks or its 72 hours ran.
- **A lecture Telureo removed, excluded, or stopped on air** is in every dataset for 90 days after the decision, `disqualified`.
- Their rows carry `live_minutes` as last read, and `paused_minutes` as the window has stood still by now. `status` is `final` once Telureo no longer asks YouTube about the lecture.
- **No weight changes.** A disqualified lecture counts for nothing, as before. A validator's log names more lectures a round, because it counts every row.

## 0.7.2, December 1, 2026

- The last good weights stand in for up to 72 hours, a lecture's scoring window, instead of 2 hours. Every lecture behind them could still be counting that long, and none can after it, so a validator burns only then.
- They survive a restart. After each good round, a validator saves them in `~/.edu/kept-weights-<network>-<netuid>-<hotkey>.json`, and reads them back when it starts. A dry run saves none.
- Scoring, timing, and the dataset are unchanged. **Update when you can.**

## 0.7.1, December 1, 2026

- A validator tries again before it gives up on a round. When it can't get Telureo's dataset, or the dataset is refused, it asks again with a freshly signed request, up to 3 tries a round, 10 and 30 seconds apart. Before, one failed request burned the round.
- When all 3 tries fail, it keeps the weights of its last good round, unchanged, for up to 2 hours. Each miner registration keeps its weight under its UID of now. What a registration that has left the subnet had goes to the subnet owner's UID, never to whoever holds its UID now. After 2 hours without a valid dataset, it burns as before until one arrives.
- Scoring, timing, and the dataset are unchanged. **Update when you can.**

## 0.7.0, December 1, 2026

- A lecture's minutes can count more or less than they are. Each lecture has a minute weight, in whole percent, and when a validator shares its weight among the miners, the lecture's live watch-minutes count at that weight. A lecture watched live for 600 minutes counts as 450 at 75%, as 900 at 150%, and not at all at 0%. So far every lecture counted at 100%.
- Telureo sets minute weights for an agency, a channel, or one lecture, each from 0% to 200%. When several apply to a lecture, they multiply. A lecture keeps the weight it had when it was taught. Only a weight for that one lecture can change it later.
- Rankings keep the minutes people really watched. A minute weight changes only the shares.
- The dataset policy is `edu-v4`: as `edu-v3`, and each lecture's row names its `minute_weight`, a whole number from 0 to 800. `edu-v3`, `edu-v2` and `edu-v1` are still read, with every lecture at 100%.
- Validators refuse a dataset whose minute weight is missing, isn't a whole number, or is outside 0 to 800.
- `ttedu validator score` shows each miner's weighted minutes beside its minutes.
- **Update before the switch.** Telureo serves `edu-v4` only once the validators run this version. A validator on an earlier version refuses an `edu-v4` dataset and burns its rounds until it updates.

## 0.6.0, December 1, 2026

- The burn rate is 0%. The miner emission is open 100%: a validator shares all of its weight among the miners by their scores. Before, it burned 70% and shared 30%.
- The rate is still `BURN_RATE` in `scoring.py`, and a change to it is listed here first. `ttedu validator run --burn-rate` shows it, but validators agree only at the same rate.
- With nothing to reward, a validator still burns everything.
- **Update now.** A validator on an earlier version keeps burning 70% until it updates.

## 0.5.0, November 30, 2026

- A hold stops a lecture's window instead of moving it. While Telureo has a lecture's reward on hold, the lecture doesn't count and its 72 hours stand still. When the hold is lifted they go on, so the lecture counts for its whole 72 hours however long the hold took. Before, a lifted hold moved the window's start to a later check, which gave the time back only while a check of the 7 days was left.
- The dataset policy is `edu-v3`. A lecture's row names the time its window stood still as `paused_minutes`: whole 30-minute steps, 30 days at most. A window's start no longer moves. `edu-v2` and `edu-v1` are still read.
- Validators refuse a dataset whose pause is no whole number of 30-minute steps, or is over 30 days.
- **Update before the switch.** Telureo serves `edu-v3` only once the validators run this version. A validator on an earlier version refuses an `edu-v3` dataset and burns its rounds until it updates.

## November 30, 2026, no new version

The code is unchanged, and validators need no update. Three things change in what Telureo's dataset can say:

- **A reward on hold.** When Telureo suspects spam, fake views, or reward farming in a lecture, it can put the lecture's reward on hold while it looks. The dataset lists such a lecture as `disqualified` until the hold ends.
- **A window can start later.** When a hold is lifted, the lecture counts again. Its window then starts later by the time the hold took, again at one of the lecture's own checks and never after the last check of the 7 days. A validator takes each dataset as it is and keeps no window from an earlier one, which this code has always done.
- **An agency can change its hotkey.** When Telureo approves an agency's request, the agency's registration becomes the new hotkey's, and its lectures count for the new hotkey from then on.

The guides say how each works: [incentive mechanism](docs/incentive_mechanism.md), [running an agency](docs/running_a_miner.md), and [the platform's API](docs/platform_api.md).

## 0.4.0, November 27, 2026

- The burn rate is 70%. TTedu is in its test phase, with few agencies so far. During it, a validator puts 70% of its weight on the subnet owner's UID, where it is burned, and shares the other 30% among the miners by their scores. Before, the miners shared all of it.
- The rate is `BURN_RATE` in `scoring.py`. `ttedu validator run --burn-rate` shows it and can set another one, but validators agree only at the same rate.
- With nothing to reward, a validator still burns everything.

## 0.3.0, November 27, 2026

- Each lecture's 72-hour scoring window opens at YouTube's first answer. Before, it was fixed from 48 to 120 hours after the lecture's end. Now every lecture gets the same 72 hours, however late YouTube answers.
- Checking starts 48 hours after a lecture ends and runs every 30 minutes, for up to 7 days. A lecture YouTube hasn't answered for by then is never counted.
- During the window, each reading replaces the last, so the score is always YouTube's latest value.
- The dataset policy is `edu-v2`, with `checking_from`, `checking_until`, and a window that is `null` until YouTube's first answer. `edu-v1` is still read.
- Validators refuse a dataset whose window opens anywhere but at one of the lecture's own checks.

## 0.2.0, November 24, 2026

- The command line is `ttedu`, with `ttedu --version`.
- `ttedu miner setup` sets up an agency step by step: its keys, its public name, and its account on telureo.com.
- Every command asks for a wallet, hotkey, or tutor left out, as btcli does, and says plainly what is wrong when a name or a password doesn't fit.
- `ttedu validator run` defaults to subnet 35 on finney.

## 0.1.0, November 23, 2026

- The first version: the incentive rules, the dataset format, signed requests, the validator with spot-checks against YouTube, and the agency commands.
