---
name: local-ai-lab
description: Turn a spare gaming PC (Linux, NVIDIA card) into a local AI server - check what the machine can run, start a dense or sparse (mixture-of-experts) model, benchmark models on speed, quality and energy, switch between them with one button, and see on a dashboard what each one really costs in electricity. Use when someone wants to run AI models at home, asks which model fits their graphics card, wants to compare local models, or asks whether local AI saves money.
---

# Local AI lab

Guide the person from "I have an old PC" to a model they chose by measuring, with a dashboard and an honest cost figure.
Everything lives in `~/.local-ai-lab` (override with `LAB_HOME`). Scripts use the Python standard library only.
`SKILL` below means the folder that holds this file.

## Rules

- Explain each step in one or two plain sentences before running it. The person may be new to Linux.
- Ask before you install anything, use sudo, download more than 1 GB, or stop a program that is using the graphics card.
  Never wipe a disk, change the bootloader or replace an operating system for them.
- Never invent a result. If a test did not run, say so. Numbers in `references/decisions.md` come from one PC, not theirs.
- The lab listens on this computer only. For access from another device use `ssh -L 8090:127.0.0.1:8090 user@pc` or
  `tailscale serve`. Do not put it on the open internet.
- One large model on the card at a time. Never start a second one beside it.

## 1. Look at the machine

    python3 SKILL/scripts/survey.py

Read-only. It prints the card, memory, disk, driver, Docker and a suggestion. Then:

- No working `nvidia-smi`: help them install the driver for their distribution, reboot, and run the survey again.
- A desktop or another program holding video memory: tell them how much it holds. A server without a desktop frees it.
- Docker cannot see the card: they need the NVIDIA Container Toolkit.

## 2. Choose what to test

Read `references/decisions.md`. Pick at most three candidates, always including one that fits **completely** in video
memory, so there is a fair baseline. Tell the person the download size of each and get a yes.

Model names, engines and versions change every month. Search for the current ones before you recommend any, and prefer
the original publisher or a well-known quantiser. Check the licence.

## 3. Write the config

    mkdir -p ~/.local-ai-lab && cp SKILL/lab.example.json ~/.local-ai-lab/lab.json

Edit it with them:

- `models`: the candidates. `kind` is `docker`, `process` (a llama-server command) or `external` (already running).
- `tariff_per_kwh`: from their electricity bill, in their currency.
- `hardware_cost` and `hardware_months`: what they paid, spread over the months they expect to use it.
- `cloud`: price per million tokens of the **same model on the cheapest host**, looked up today, in their currency.
  Not a premium model: that makes the saving look bigger than it is.

Delete the models they do not have. Paths in the example are placeholders.

## 4. Start the lab

    python3 SKILL/scripts/lab.py

Run it in the background. Open http://127.0.0.1:8090 : status, one button per model, live card readings, benchmark
results and the cost figures. Apps use `http://127.0.0.1:8090/v1` (OpenAI style) and keep working after a switch.

The first start of a model may download tens of GB. Follow `docker logs -f lab-<model id>` or
`~/.local-ai-lab/<model id>.log`, and tell the person what is happening every few minutes.

Offer to make it start with the computer (a systemd user unit) only after everything works.

## 5. Benchmark

For each candidate, switch to it on the dashboard (or `python3 SKILL/scripts/lab.py switch <id>`), wait for "ready", then:

    python3 SKILL/scripts/bench.py --label "<id>"
    python3 SKILL/scripts/bench.py --label "<id>, thinking" --think

It measures writing speed, reading speed, card power, energy per million tokens, and small graded tasks. Model-written
code runs only inside a Docker container with no network; without Docker those tasks are skipped.

Rules for a fair result:

- Same prompts, same settings, nothing else on the card.
- Compare thinking with thinking, and no thinking with no thinking.
- A gap of one or two tasks is luck. Repeat with `--rounds 3` before calling a winner.
- Finish with five real tasks of the person's own. They matter more than any score here.

## 6. Decide and explain

Show one small table: speed, tasks passed, video memory, RAM, energy per million tokens. Recommend one default and say
what it is worse at. Then read the cost panel aloud honestly:

- cloud value of the tokens they really used (benchmarks are not counted)
- minus electricity
- minus the hardware share

If the answer is negative, say so plainly. Privacy, no usage limits, always being available and learning are good
reasons to run AI at home. "It is free" is not true.

## When something breaks

See the table at the end of `references/decisions.md`.
