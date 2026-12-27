# local-ai-lab

**Turn a spare gaming PC into your own AI server, with Claude as your guide.**

[![YouTube: @kno2gether](https://img.shields.io/badge/YouTube-%40kno2gether-FF0000?logo=youtube&logoColor=white)](https://www.youtube.com/@kno2gether)
[![License: MIT](https://img.shields.io/badge/License-MIT-1240e0)](LICENSE)

This is a free skill for [Claude Code](https://claude.com/claude-code). It checks what your PC can run, helps you start a model, tests it fairly, and shows you what it really costs in electricity.

It comes from a real project on the **[Kno2gether YouTube channel](https://www.youtube.com/@kno2gether)**: a 2023 PC that sat unused went from 6 to about 100 tokens a second without one new part. **[Subscribe to @kno2gether](https://www.youtube.com/@kno2gether?sub_confirmation=1)** to follow the series.

![Benchmark scoreboard: the 4-bit sparse model on Strata passed 27 of 27 hard coding tasks at 104 tokens a second](docs/scoreboard.png)

*Our results on an RTX 3060 12 GB with 64 GB of RAM, on our own test suite. The skill includes a smaller benchmark, so your scores will not match these one to one.*

## What you get

- **A check of your PC.** Card, memory, disk, driver and Docker, with a suggestion of what to try first.
- **One address for all your apps.** They keep working when you change the model. It speaks the OpenAI chat format, and passes on Anthropic-style requests if your engine supports them.
- **A button for each model.** Press it and the lab unloads one and loads the other. Requests wait in the meantime.
- **A fair benchmark.** Writing speed, reading speed, power, and nine small tasks that are marked automatically.
- **An honest bill.** Electricity and the price of the PC, against the cheapest cloud price for the same tokens.

## Install

On the PC that has the graphics card:

```bash
git clone https://github.com/avijeett007/local-ai-lab
mkdir -p ~/.claude/skills
cp -r local-ai-lab/local-ai-lab ~/.claude/skills/
claude
```

Then say:

> Help me run a local model on this PC

**Prefer a zip?** Download `local-ai-lab.zip` from the [latest release](https://github.com/avijeett007/local-ai-lab/releases/latest) and unpack it:

```bash
mkdir -p ~/.claude/skills
unzip local-ai-lab.zip -d ~/.claude/skills/
```

## What you need

| | Minimum | For the sparse model we measured |
|---|---|---|
| System | Linux with a working NVIDIA driver | Same, driver 580 or newer |
| Video memory | About 6 GB for a small model (not measured by us) | 12 GB |
| RAM | 16 GB | 64 GB |
| Free disk | The size of your model | About 40 GB |
| Software | Python 3 and Claude Code | Also Docker and the NVIDIA Container Toolkit |

AMD and Intel cards, Macs and Windows are not covered.

## What is inside

The zip and the `local-ai-lab` folder hold the same seven files. The zip also has a copy of the licence.

```
local-ai-lab/
├── SKILL.md
├── lab.example.json
├── scripts/
│   ├── survey.py
│   ├── lab.py
│   ├── dashboard.html
│   └── bench.py
└── references/
    └── decisions.md
```

### `SKILL.md`: the guide Claude follows
Six steps: look at the PC, choose what to test, write the settings, start the lab, benchmark, decide. It also holds the rules. Claude asks before it installs anything, uses `sudo` or downloads more than 1 GB. It never wipes a disk, and it never makes up a result.

### `lab.example.json`: your settings
The models you want to switch between, your electricity price, what your PC cost, and the cloud price to compare with. It has an example of a sparse model on Strata and a dense model on llama.cpp. Claude fills in your own copy with you.

### `scripts/survey.py`: the PC check
Prints your card, memory, disk, driver and Docker status, and what kind of model to start with. It only reads and changes nothing.

### `scripts/lab.py`: the engine room
Runs the single address, the model switch and the power meter. It keeps one large model on the card at a time, lets running answers finish before a switch, and adds up tokens and watts.

### `scripts/dashboard.html`: the page with the buttons
Shows the loaded model, a button for each model, live power, temperature and video memory, your costs, and your benchmark table. Open it at `http://127.0.0.1:8090`.

### `scripts/bench.py`: the benchmark
Measures speed and power, then gives the model nine tasks: pulling data from text, following rules, arithmetic, logic, finding facts in a long log, exact instructions, and three coding tasks.

### `references/decisions.md`: what we learned
Dense and sparse models explained, our measurements, which settings mattered, the cost sums, and fixes for the errors you are most likely to meet.

## Use it without Claude

The scripts also work on their own:

```bash
cd ~/.claude/skills/local-ai-lab
python3 scripts/survey.py                    # what can this PC run?
mkdir -p ~/.local-ai-lab
cp lab.example.json ~/.local-ai-lab/lab.json # then edit it
python3 scripts/lab.py                       # start the lab and the dashboard
python3 scripts/lab.py switch sparse         # load another model
python3 scripts/bench.py --label "sparse"    # test the loaded model
```

`lab.py` keeps running, so use a second terminal for the last two lines.

## Your privacy and safety

- The dashboard answers on the PC itself only. Please do not put it on the open internet. The skill explains how to reach it from your laptop safely.
- The lab stores token counts and power readings, never the text of your chats.
- Code written by a model during the benchmark runs in a Docker container with no network and none of your files. Without Docker, those tasks are skipped.

## Will it save you money?

Probably not. On our PC, local AI costs more than the cheapest cloud price once you count electricity and the hardware. The good reasons are privacy, no usage limits, and learning how it all works. The meter covers the graphics card only, so the real power bill is a little higher.

## Status

Tested: the single address, the switch and the dashboard with stand-in engines, and the benchmark with a small real model on llama.cpp. The sparse model settings come from our own server. **A complete install on a fresh PC has not been tested yet.**

Tried it? Please [open an issue](https://github.com/avijeett007/local-ai-lab/issues) with your card, your RAM, the speed you got and anything that broke.

## Learn more with Kno2gether

We build with AI in the open and show what works, what breaks and what it costs.

**[Watch and subscribe: youtube.com/@kno2gether](https://www.youtube.com/@kno2gether?sub_confirmation=1)**

If this helped you, a star on this repo helps other people find it.

## License

[MIT](LICENSE) for the files in this repository. Models and engines have their own licences.
