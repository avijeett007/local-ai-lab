# How to choose, and what we measured

All figures are from one PC: RTX 3060 12 GB capped at 135 W, Ryzen 5 4600G, 64 GB DDR4-3200, Ubuntu Server, October to
December 2026. Use them to know what to expect, not as a promise.

## Dense or sparse?

- **Dense**: every token uses every weight. The whole file should sit in video memory. If part of it spills into normal
  RAM, speed collapses.
- **Sparse (mixture of experts, MoE)**: each token uses a few experts out of many. The name tells you: `35B-A3B` is
  35 billion weights with about 3 billion active. Experts can wait in normal RAM while the busy ones sit on the card, so a
  model bigger than your card still runs fast. It needs plenty of RAM.

| Setup | File | Writes (tok/s) | Context | RAM used |
|---|---|---|---|---|
| Dense 27B, 4-bit, spills into RAM | 14.3 GB | 6.4 | 32K | 14.5 GB |
| Dense 27B, 3-bit, fits on the card | 10.9 GB | 19.6 | 32K | 2.5 GB |
| Sparse 35B-A3B, 4-bit, llama.cpp | 32.0 GB | about 49 | 128K | 21 GB |
| Same file, Strata engine | 32.0 GB | about 104 | 128K | 36 GB |

File sizes of the sparse model include an 11.5 GB n-gram table that lives in RAM.

## Starting points

| Video memory | RAM | Try first | Status |
|---|---|---|---|
| 12 GB or more | 64 GB | Qwen4 35B-A3B, 4-bit (`UD-IQ4_XS`) on Strata | measured |
| 12 GB | 16 to 32 GB | A dense model whose file is 1 to 1.5 GB smaller than your free video memory, on llama.cpp | measured at 12 GB |
| 6 to 10 GB | 16 GB or more | A small dense model (4B to 9B), or a small pack for a MoE engine | not measured by us |
| No NVIDIA card | any | Stop. These scripts do not cover it. AMD, Intel and Mac need other builds. | not covered |

## Settings that mattered

1. **Fit first.** For a dense model, going from 4-bit to 3-bit so that it fitted took us from 6.4 to about 20 tok/s and it
   passed as many tasks (14 of 15 against 12 of 15, within luck).
2. **Compress the conversation memory** (`--cache-type-k q8_0 --cache-type-v q8_0`): with a smaller safety margin, 32% faster
   when the model did not fully fit.
3. **Drafting (MTP)**: the model guesses a few tokens ahead and checks them. On the sparse model, 80 to about 105 tok/s. On a
   dense model that already filled the card it was slower, because the drafter needs memory too.
4. **Cap the thinking** (about 2,048 tokens). Without a cap one task looped for 23 minutes.
5. **Turn thinking on for hard work.** The sparse model went from 11 to 16 of 18 hard coding tasks.
6. **Power cap.** 170 W to 135 W cost 6% speed on the dense model and ran 6 °C cooler: `sudo nvidia-smi -pl 135`
   (check the allowed range first with `nvidia-smi -q -d POWER`; it resets at reboot).

## The cost sums

    energy per million tokens (kWh) = watts / 1000 x (1,000,000 / tokens per second) / 3600
    electricity cost                = kWh x price per kWh
    hardware share per day          = what you paid / months / 30.44
    net                             = cloud price of the same tokens - electricity - hardware share

- Card power comes from `nvidia-smi`, idle time included. The rest of the PC is **not** measured. A plug-in power meter gives
  the true figure.
- Compare with the cheapest host of the same model. We first compared with a premium-brand model and saw a saving of
  $1.94 for the day. With the cheapest equivalent it was $0.06.
- Benchmarks do not count as savings: nobody would have paid a cloud to run them.

## When something breaks

| You see | Cause | Do |
|---|---|---|
| `Driver/library version mismatch` | The driver was updated while the old one was loaded | Reboot. Then hold NVIDIA packages back from automatic updates |
| `cudaMalloc failed: out of memory` | Another model or a desktop holds the card | `nvidia-smi`, stop the other program, start again |
| Loads, then writes 1 to 2 tok/s | The model fell back to the processor | Check video memory in use; force full offload (`-ngl 999`) so it fails loudly |
| Speed drops after a longer prompt | The context no longer fits on the card | Smaller context, compressed cache, or a sparse model |
| Answer is empty, thinking is on | The token limit ended inside the thinking, or an engine bug | Raise `max_tokens`, cap the thinking, update the engine |
| Machine freezes under load | RAM is full and it is swapping | Fewer programs, smaller model, turn off cache spill to disk |
| First load takes minutes | Tens of GB are read from disk | Normal. Keep one model loaded |
