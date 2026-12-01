# Incentive mechanism

TTedu rewards tutor agencies for live teaching that people choose to watch. This page is the whole mechanism. Every rule here is code in [`src/edu_subnet`](../src/edu_subnet), and the test suite checks each one.

- [The measure](#the-measure)
- [A lecture's clock](#a-lectures-clock)
- [Which lectures count](#which-lectures-count)
- [From minutes to weight](#from-minutes-to-weight)
- [Minute weights](#minute-weights)
- [Burn](#burn)
- [A worked example](#a-worked-example)
- [What a validator refuses](#what-a-validator-refuses)
- [Try it yourself](#try-it-yourself)

## The measure

A lecture's score is the minutes people spent watching it **while it was live**, as YouTube Analytics reports them: the LIVE row of `estimatedMinutesWatched` for the lecture's video.

- Replays never count. The ON_DEMAND row is ignored.
- There is no cap and no scaling. A lecture watched live for 6,000 minutes scores 6,000.
- The score measures live audience, not teaching quality.

The exact query is built in [`metric.py`](../src/edu_subnet/metric.py). Telureo sends it, and a validator repeats the same query with its own read-only access to check the answer.

## A lecture's clock

Every lecture keeps its own clock, from the minute it actually ends.

| Step | When | What happens |
|---|---|---|
| Waiting | The first 48 hours after the end | Nothing is asked. YouTube needs time to work out a lecture's numbers. |
| Checking | From 48 hours after the end, every 30 minutes | Telureo asks YouTube for the lecture's live watch-minutes, until YouTube answers. |
| Counting | 72 hours from YouTube's first answer | The lecture counts. Its number is read every 30 minutes, and each reading replaces the last. |
| Final | After the 72 hours | The lecture stops counting. Its last number stays as its score in the rankings. |

The details that matter:

- **The first answer opens the window.** The first check YouTube answers with a LIVE row opens the lecture's scoring window, at that check's due time. The window lasts exactly 72 hours for every lecture, however late the answer comes. A slow answer never takes counting time away from a lecture.
- **The latest value counts.** YouTube can change a number after its first answer, for example when its spam filter removes views. Each reading replaces the last, so the score follows YouTube.
- **Freshness.** A number counts only while it is less than 60 minutes old. If Telureo can't read a new number in time, the lecture stops counting until a new reading arrives.
- **The waiting limit.** Checking goes on for 7 days. A lecture YouTube hasn't answered for by then never opens a window and is never counted.
- **A hold stops the window.** When Telureo suspects spam, fake views, or reward farming in a lecture, it can put the lecture's reward on hold while it looks, and the lecture doesn't count for that time. Its window stands still meanwhile. If the hold is lifted, the window goes on, longer by the time it stood still, so the lecture still counts for its 72 hours however long the hold took. A window can stand still for 30 days at most, and its start never moves.

The clock is [`timing.py`](../src/edu_subnet/timing.py).

## Which lectures count

At any moment, a lecture counts when all of these are true:

1. It was a delivered lecture on Telureo.
2. It isn't disqualified. Telureo can exclude a lecture that breaks its published rules, and each decision is logged with its reason. A lecture whose reward is on hold is listed as disqualified until the hold ends.
3. Its miner registration is on the subnet now. A registration is the hotkey together with the block it registered at. A lecture belongs to the registration its tutor belonged to when the lecture was booked. A hotkey that deregisters and registers again is a new registration, so its old lectures don't count for the new one. A lecture comes to another hotkey in one case only: when Telureo approves an agency's request to change its hotkey, the agency's registration becomes the new hotkey's, and its lectures count for the new hotkey from then on.
4. The moment is inside the lecture's window: 72 hours from its start, and longer by the time it stood still on hold.
5. It has a number, and that number is fresh.

This is `is_scored` in [`scoring.py`](../src/edu_subnet/scoring.py).

## From minutes to weight

- A lecture's score is its latest live watch-minutes.
- A miner's score is the sum of the scores of its lectures that count now. Rankings show this.
- A miner's weighted minutes are the same sum, with each lecture's minutes at its [minute weight](#minute-weights). While every weight is 100%, they are the miner's score.
- A miner's share is its weighted minutes divided by the total of all miners' weighted minutes.
- A miner's weight is its share of the part that isn't burned.

Minutes are whole numbers and shares are exact fractions, so every validator computes the same weights from the same dataset. A lecture is never counted twice. A dataset that lists one twice is refused.

## Minute weights

A minute weight says how much a lecture's live watch-minutes count when the weight is shared, in whole percent. At 100% they count as they are, which is how every lecture counted before the dataset policy `edu-v4`. A lecture watched live for 600 minutes counts as 450 at 75%, as 900 at 150%, and not at all at 0%.

- Telureo sets minute weights for an agency, a channel, or one lecture, each from 0% to 200%, from a moment and until one or with no end. When several apply to a lecture, they multiply: an agency at 90% and a channel at 150% make 135%. The result is rounded to a whole percent, so a lecture's weight is a whole number from 0 to 800.
- A lecture keeps the weight it had when it was taught, so a later change never reaches back. A weight for one lecture is the exception: it applies to that lecture at once, also after it was taught.
- Rankings and scores keep the minutes people really watched. A minute weight changes only the shares.
- Each lecture's row in the dataset names its weight as `minute_weight`, so anyone can check it. The earlier policies count every lecture at 100%.

This is `score` in [`scoring.py`](../src/edu_subnet/scoring.py), which keeps each miner's weighted minutes as exact fractions.

## Burn

**The burn rate is 0% for now.** The miner emission is open 100%: a validator shares all of its weight among the miners by their scores, and nothing goes to the subnet owner's UID while there is something to reward. From November 27 to December 1, 2026 the rate was 70%.

The rate is `BURN_RATE` in [`scoring.py`](../src/edu_subnet/scoring.py). A change to it is listed in the [changelog](../CHANGELOG.md) before it takes effect.

A validator burns everything when there is nothing to reward: no lecture counts now, or every lecture that counts has a minute weight of 0%.

When it can't get a valid dataset from Telureo, a validator tries again with a freshly signed request, up to 3 tries a round. If all 3 fail, it keeps the weights of its last good round, unchanged, for up to 72 hours, the length of a lecture's scoring window: every lecture behind them could still be counting that long, and none can after it. Each miner registration keeps its weight under its UID of now, and what a registration that has left the subnet had goes to the subnet owner's UID. The weights are saved after each good round, so a restart keeps them. After 72 hours without a valid dataset, it burns everything until one arrives. A validator never invents scores.

## A worked example

Three lectures are inside their windows, with fresh numbers.

| Lecture | Miner | Live watch-minutes |
|---|---|---|
| A | Agency 1 | 600 |
| B | Agency 1 | 300 |
| C | Agency 2 | 100 |

Agency 1 scores 900 and Agency 2 scores 100. The total is 1,000, so Agency 1's share is 9/10 and Agency 2's is 1/10.

With the burn rate at 0%, the miners share all of the weight. Agency 1's weight is 9/10 and Agency 2's is 1/10. At a rate of 70%, they would share 30%: 27/100 and 3/100, with 70/100 to the subnet owner's UID.

An hour later YouTube lowers lecture A to 400. Agency 1 now scores 700 of 800, so its share is 7/8 and Agency 2's is 1/8.

When lecture C's 72 hours end, it stops counting. Agency 1 then holds all of the weight, until another agency's lecture starts counting.

Back at the start, say lecture B had a minute weight of 50%. Agency 1's weighted minutes are 600 + 150 = 750, and Agency 2's are 100, of a total of 850. Agency 1's share is then 15/17 and Agency 2's is 2/17. Their scores in the rankings stay 900 and 100.

## What a validator refuses

A validator refuses the dataset, and tries again as [Burn](#burn) says, when any of these is true of it:

- It names a scoring policy this code doesn't know.
- Its row count doesn't match its lectures.
- It lists a lecture twice.
- A window opens anywhere but at one of the lecture's own checks: 48 hours after its end plus a whole number of 30-minute steps, within the 7 days.
- A window is said to have stood still for a time that is no whole number of 30-minute steps, or for more than 30 days.
- Under `edu-v4`, a lecture's minute weight is missing, isn't a whole number, or is outside 0 to 800.
- It was read more than 5 minutes away from the validator's own clock.

A validator takes each dataset as it is, and keeps nothing from an earlier one. Only its last good weights can stand in for a round, as [Burn](#burn) says.

These checks are in [`dataset.py`](../src/edu_subnet/dataset.py) and [`validator.py`](../src/edu_subnet/validator.py).

## Try it yourself

A listed validator can save the dataset and score it by hand:

```bash
ttedu validator fetch --out data.json
ttedu validator score --file data.json --netuid 35
```

Anyone can score a saved dataset without a wallet:

```bash
ttedu validator score --file data.json --offline
```

The live result of these rules is on the [leaderboard](https://subnet.telureo.com), with every lecture's clock.
