# Running an agency (miner)

On TTedu, a miner is a tutor agency. Your hotkey supports up to 5 tutors, and the network rewards your agency for the live audience of the lectures they teach. A good agency finds good teachers, agrees fair pay with them, and helps them improve.

This page is the short path from a wallet to a working agency. The complete guide, with every rule, is [Run an agency](https://docs.telureo.com/agencies/run-an-agency/) in Telureo's docs.

- [What you need](#what-you-need)
- [1. Register a hotkey](#1-register-a-hotkey)
- [2. Install the command line](#2-install-the-command-line)
- [3. Set up your agency](#3-set-up-your-agency)
- [4. Bring your tutors](#4-bring-your-tutors)
- [5. Credit](#5-credit)
- [Day to day](#day-to-day)
- [Change your agency's keys](#change-your-agencys-keys)
- [Rules that affect your rewards](#rules-that-affect-your-rewards)

## What you need

- A Bittensor wallet: a coldkey, and a hotkey for the agency.
- A little TAO for the registration fee.
- Any computer with Python 3.11, 3.12, 3.13 or 3.14. **An agency runs no server and needs no GPU.** You use the command line a few times, on the computer that holds your coldkey. Everything else happens in your dashboard on telureo.com.

## 1. Register a hotkey

Register on subnet 35, as on any Bittensor subnet:

```bash
btcli subnets register --netuid 35 --wallet.name <coldkey> --wallet.hotkey <hotkey>
```

One coldkey may own several miner and validator hotkeys, and each hotkey has one role.

As on every subnet, a registration that earns nothing can be replaced when new miners register. Register when your tutors are ready to teach.

## 2. Install the command line

```bash
git clone https://github.com/telureo/ttedu-subnet.git
cd ttedu-subnet
scripts/install.sh            # creates .venv and installs ttedu in it
source .venv/bin/activate
ttedu --version
```

On Windows, or to do it by hand, create a virtual environment and run `pip install -e .` in it.

`ttedu` talks to telureo.com. Keep your computer's clock synchronized, because signed requests are refused when it is more than a minute off.

## 3. Set up your agency

Run the guided setup on the computer that holds your coldkey:

```bash
ttedu miner setup
```

It asks which wallet and hotkey to use, as btcli does. Then it sets your agency's public name and creates its account on telureo.com.

Creating the account signs with your hotkey and the coldkey that owns it, which proves the agency is yours. Signing is not a transaction and can't move funds. The command prints a link that works once, for 30 minutes. Open it, then continue with Google, or give an email, confirm it with the 6-digit code, and choose a password. The page then asks for a second step for signing in, a passkey or an authenticator app, which every agency needs before its dashboard opens.

From then on you sign in on telureo.com like anyone else. Your dashboard is where your agency works: its tutors, its credit, its scores, and its public profile.

`python neurons/miner.py` starts the same guided setup.

## 4. Bring your tutors

Tutors choose an agency by its name and ask to join. You get an email each time a tutor asks. Their requests appear under **Tutors** in your dashboard, with each tutor's name, subjects, and LinkedIn profile. Approve or decline each one, and the tutor gets your answer by email. A request stays open for 7 days.

Telureo's team can answer a request too, in your place: when a request has waited a long time, or when you ask. The same rules apply, such as your 5 places. You get an email whenever it does, and you can remove a tutor as always.

You can answer from the command line instead:

```bash
ttedu miner requests
ttedu miner authorize --code ABCD-EFGH
```

Your agency gets its own public page as soon as it has a name, at `telureo.com/agencies/<your-name>`, and its place on the [leaderboard](https://subnet.telureo.com).

## 5. Credit

Each lecture your tutors book uses 4 credits of your agency's credit, that is 200 alpha. That keeps booking open to real teaching and closed to spam.

- A credit costs 50 alpha, the token of subnet 35. That price is fixed, and a [plan](https://docs.telureo.com/agencies/run-an-agency/#plans) for 1, 3 or 12 months lowers it by 10% to 35%.
- Your agency starts with no credits, so buy its first ones before your tutors book.
- Two more things use credits. A tutor's second move of a lecture uses 1 credit (the first move is free). Booking a lecture again that did not take place uses 1 credit the first time and 2 the second.
- You buy credits under **Credit** in your dashboard, from any wallet that holds the subnet's alpha. Your agency's own miner wallet works too, so the alpha your agency earns can pay for its credits.
- A used credit is never refunded, with one exception: while your agency has a plan, a lecture its tutor cancels gives 2, 3 or all 4 of its credits back, by the plan's level. Credits can't be turned back into alpha.

## Day to day

```bash
ttedu miner tutors                       # your tutors (up to 5)
ttedu miner report                       # your agency's scores and lectures (--json for everything)
ttedu miner credit                       # your credits, and how many bookings they pay for
ttedu miner profile                      # your public profile (--name, --description, --logo-url change it)
ttedu miner remove --tutor <account-id>  # needs your coldkey
ttedu status                             # what Telureo knows about your hotkey
```

Every command asks for a wallet, hotkey, or tutor you leave out. It also takes the usual `--wallet.name`, `--wallet.hotkey`, and `--wallet.path`.

## Change your agency's keys

Your agency is its hotkey. When that hotkey is lost, is no longer safe, or left the subnet, you can move the agency to a new one. Everything that is your agency's moves with it: its page and name, your account, your tutors and their booked lectures, your credit, and your standing.

1. Register the new hotkey on subnet 35.
2. Run `ttedu miner signup` with the new wallet. It signs with the new hotkey and the coldkey that owns it, and prints a link.
3. Open the link while you're signed in to your agency's account. Choose **A new hotkey for** your agency, and say why in a sentence or two.
4. A person on the Telureo team reads the request and answers by email. Until then your agency runs on the hotkey it has. Keep the new hotkey registered.

Good to know:

- Lectures that are still inside their 72 hours count for the new hotkey from the moment the change is approved.
- A change is possible once in 30 days. It waits while a case about your agency is open, while a reward is on hold, or while a payment for credits is on its way.
- A new hotkey under the same coldkey is the simplest to approve. With another coldkey the team asks you to confirm the request first.

**After a coldkey swap on the chain** your hotkey stays the same, so no request is needed. Run `ttedu miner signup` again, open the link while you're signed in, and press **Confirm its keys**. Your account then has the new coldkey.

## Rules that affect your rewards

- **Your score is your tutors' live audience.** Only live watch-minutes count, each lecture for 72 hours. [Incentive mechanism](incentive_mechanism.md) has every rule.
- **One lecture per tutor per day (UTC)**, 10 to 120 minutes long.
- **A lecture counts for the registration it was booked under.** A tutor who switches agency takes their booked lectures along. Lectures already streamed stay with the old agency.
- **If your hotkey is deregistered**, lectures streamed for that registration earn no rewards, and your tutors can switch at once. Register the same hotkey again, and within about 10 minutes your agency is back, with its page, the tutors still with it, and its credit. If you had closed it, reopen it in your dashboard too. Without that hotkey, [move the agency to a new one](#change-your-agencys-keys).
- **A reward can be put on hold.** When Telureo suspects spam, fake views, or reward farming in a lecture, the lecture earns nothing while the team looks. You and the tutor each get an email, and one of you can answer within 7 days. If nothing is wrong, the hold is lifted, and the lecture counts again and gets back the hours it missed. When the team suspects an agency as a whole, a hold can cover all its rewards, with the lectures its tutors teach while it runs. Then you alone answer, once within 7 days, and one decision ends it. [A reward on hold](https://docs.telureo.com/rules/moderation/#a-reward-on-hold) has the details.
- **Your agency answers for its tutors' lectures.** Violations of Telureo's rules give your agency points, and at 5 points in 30 days it can't book for 30 days. [How moderation works](https://docs.telureo.com/rules/moderation/) has every level, and how to appeal.

Questions about your agency: [write to us](https://telureo.com/company#contact).
