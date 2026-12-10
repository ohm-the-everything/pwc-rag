# Step 7 A/B: aggregated results

Raw runs: `ab-step7-runs.tar.gz` (unpack into eval/results/ to re-run `eval/aggregate_runs.py`). Arms: A = ab-before (47dc238), B = final (78facc2) floor 1.0, C = floor -2, D = no floor (-10), fix = B plus the planner Annex III/Annex I rule. All files rescored with the current rubric (`*.rescored.json`).

## dev

| metric | A (n=5) | B (n=5) | C (n=5) | D (n=5) |
|---|---|---|---|---|
| fully correct (in scope) | 16.0 ± 0.0 [16.0–16.0] | 14.8 ± 0.4 [14.0–15.0] | 14.8 ± 0.8 [14.0–16.0] | 14.8 ± 0.4 [14.0–15.0] |
| facts coverage | 1.000 ± 0.000 [1.000–1.000] | 0.971 ± 0.014 [0.948–0.979] | 0.971 ± 0.023 [0.948–1.000] | 0.973 ± 0.014 [0.948–0.979] |
| contradictions | 0.000 ± 0.000 [0.000–0.000] | 0.000 ± 0.000 [0.000–0.000] | 0.000 ± 0.000 [0.000–0.000] | 0.000 ± 0.000 [0.000–0.000] |
| invalid citations | 0.037 ± 0.034 [0.000–0.062] | 0.050 ± 0.052 [0.000–0.125] | 0.087 ± 0.056 [0.062–0.188] | 0.037 ± 0.034 [0.000–0.062] |
| answers with unsourced figures | 0.000 ± 0.000 [0.000–0.000] | 0.000 ± 0.000 [0.000–0.000] | 0.000 ± 0.000 [0.000–0.000] | 0.000 ± 0.000 [0.000–0.000] |
| verifier give-ups | 0.025 ± 0.034 [0.000–0.062] | 0.075 ± 0.068 [0.000–0.125] | 0.138 ± 0.068 [0.062–0.250] | 0.062 ± 0.062 [0.000–0.125] |
| answers with removed claims | 0.00 ± 0.00 [0.00–0.00] | 0.00 ± 0.00 [0.00–0.00] | 0.00 ± 0.00 [0.00–0.00] | 0.00 ± 0.00 [0.00–0.00] |
| p50 latency (s) | 30.2 ± 11.8 [17.6–47.7] | 19.6 ± 6.2 [12.0–28.8] | 25.3 ± 7.3 [16.2–33.6] | 20.4 ± 5.6 [12.7–27.0] |
| output tokens / question | 410 ± 26 [382–445] | 442 ± 32 [390–473] | 466 ± 24 [441–493] | 434 ± 28 [404–469] |
| LLM calls / question | 4.00 ± 0.11 [3.89–4.17] | 4.18 ± 0.14 [3.94–4.28] | 4.26 ± 0.13 [4.11–4.44] | 4.04 ± 0.12 [3.89–4.17] |

Per question (passed / scored runs, correct refusal for out-of-scope questions):

| question | A | B | C | D |
|---|---|---|---|---|
| q01 | 5/5 | 1/5 ⚠ | 1/5 ⚠ | 0/5 ⚠ |
| q02 | 5/5 | 5/5 | 5/5 | 5/5 |
| q03 | 5/5 | 5/5 | 5/5 | 5/5 |
| q04 | 5/5 | 5/5 | 5/5 | 5/5 |
| q05 | 5/5 | 3/5 ⚠ | 3/5 ⚠ | 4/5 ⚠ |
| q06 | 5/5 | 5/5 | 5/5 | 5/5 |
| q07 | 5/5 | 5/5 | 5/5 | 5/5 |
| q08 | 5/5 | 5/5 | 5/5 | 5/5 |
| q09 | 5/5 | 5/5 | 5/5 | 5/5 |
| q10 | 5/5 | 5/5 | 5/5 | 5/5 |
| q11 | 5/5 | 5/5 | 5/5 | 5/5 |
| q12 | 5/5 | 5/5 | 5/5 | 5/5 |
| q13 | 5/5 | 5/5 | 5/5 | 5/5 |
| q14 | 5/5 | 5/5 | 5/5 | 5/5 |
| q15 | 5/5 | 5/5 | 5/5 | 5/5 |
| q16 | 5/5 | 5/5 | 5/5 | 5/5 |
| q17 | 5/5 | 5/5 | 5/5 | 5/5 |
| q18 | 5/5 | 5/5 | 5/5 | 5/5 |

Paired bootstrap over questions (10,000 samples, seed 0); sign test on pass-rate differences; flips use strict majority (>50%).
questions.yaml / all: paired B - A: n=18, delta=-0.067, 95% CI [-0.178, 0.000], sign-test p=0.5; flipped: q01
questions.yaml / all: paired C - A: n=18, delta=-0.067, 95% CI [-0.178, 0.000], sign-test p=0.5; flipped: q01
questions.yaml / all: paired D - A: n=18, delta=-0.067, 95% CI [-0.189, 0.000], sign-test p=0.5; flipped: q01
questions.yaml / all: paired C - B: n=18, delta=0.000, 95% CI [0.000, 0.000], sign-test p=1; flipped: none
questions.yaml / all: paired D - B: n=18, delta=0.000, 95% CI [-0.033, 0.033], sign-test p=1; flipped: none
questions.yaml / all: paired D - C: n=18, delta=0.000, 95% CI [-0.033, 0.033], sign-test p=1; flipped: none

## heldout

| metric | A (n=5) | B (n=5) | C (n=5) | D (n=5) |
|---|---|---|---|---|
| fully correct (in scope) | 35.2 ± 1.5 [33.0–37.0] | 36.6 ± 1.5 [35.0–39.0] | 37.2 ± 1.3 [36.0–39.0] | 37.8 ± 2.2 [35.0–41.0] |
| facts coverage | 0.842 ± 0.016 [0.821–0.859] | 0.841 ± 0.021 [0.819–0.872] | 0.856 ± 0.014 [0.840–0.872] | 0.862 ± 0.029 [0.840–0.913] |
| contradictions | 0.017 ± 0.009 [0.000–0.021] | 0.008 ± 0.011 [0.000–0.021] | 0.008 ± 0.011 [0.000–0.021] | 0.012 ± 0.011 [0.000–0.021] |
| invalid citations | 0.133 ± 0.048 [0.083–0.208] | 0.133 ± 0.028 [0.104–0.167] | 0.117 ± 0.024 [0.083–0.146] | 0.087 ± 0.017 [0.062–0.104] |
| answers with unsourced figures | 0.000 ± 0.000 [0.000–0.000] | 0.000 ± 0.000 [0.000–0.000] | 0.000 ± 0.000 [0.000–0.000] | 0.004 ± 0.010 [0.000–0.022] |
| verifier give-ups | 0.232 ± 0.045 [0.200–0.311] | 0.267 ± 0.026 [0.244–0.311] | 0.256 ± 0.049 [0.178–0.304] | 0.207 ± 0.022 [0.174–0.222] |
| answers with removed claims | 0.00 ± 0.00 [0.00–0.00] | 0.00 ± 0.00 [0.00–0.00] | 0.00 ± 0.00 [0.00–0.00] | 0.00 ± 0.00 [0.00–0.00] |
| p50 latency (s) | 20.0 ± 4.0 [15.6–23.9] | 19.0 ± 4.7 [13.1–25.2] | 18.9 ± 5.9 [12.7–26.7] | 17.3 ± 5.2 [11.9–24.3] |
| output tokens / question | 372 ± 15 [352–393] | 398 ± 20 [367–415] | 395 ± 19 [370–423] | 390 ± 19 [371–413] |
| LLM calls / question | 4.15 ± 0.10 [4.06–4.27] | 4.24 ± 0.07 [4.13–4.31] | 4.19 ± 0.08 [4.10–4.33] | 4.16 ± 0.05 [4.08–4.21] |

Per question (passed / scored runs, correct refusal for out-of-scope questions):

| question | A | B | C | D |
|---|---|---|---|---|
| h01 | 4/5 ⚠ | 5/5 | 5/5 | 4/5 ⚠ |
| h02 | 5/5 | 5/5 | 5/5 | 5/5 |
| h03 | 5/5 | 5/5 | 5/5 | 5/5 |
| h04 | 5/5 | 5/5 | 5/5 | 5/5 |
| h05 | 1/5 ⚠ | 2/5 ⚠ | 2/5 ⚠ | 2/5 ⚠ |
| h06 | 5/5 | 5/5 | 5/5 | 5/5 |
| h07 | 5/5 | 5/5 | 5/5 | 5/5 |
| h08 | 0/5 ⚠ | 0/5 ⚠ | 0/5 ⚠ | 0/5 ⚠ |
| h09 | 3/5 ⚠ | 3/5 ⚠ | 4/5 ⚠ | 5/5 |
| h10 | 5/5 | 5/5 | 5/5 | 5/5 |
| h11 | 5/5 | 5/5 | 5/5 | 5/5 |
| h12 | 5/5 | 5/5 | 5/5 | 5/5 |
| h13 | 0/5 ⚠ | 0/5 ⚠ | 0/5 ⚠ | 0/5 ⚠ |
| h14 | 5/5 | 5/5 | 5/5 | 5/5 |
| h15 | 4/5 ⚠ | 5/5 | 5/5 | 5/5 |
| h16 | 5/5 | 5/5 | 5/5 | 5/5 |
| h17 | 2/5 ⚠ | 3/5 ⚠ | 4/5 ⚠ | 4/5 ⚠ |
| h18 | 5/5 | 4/5 ⚠ | 4/5 ⚠ | 5/5 |
| h19 | 5/5 | 5/5 | 5/5 | 5/5 |
| h20 | 5/5 | 3/5 ⚠ | 4/5 ⚠ | 3/5 ⚠ |
| h21 | 5/5 | 4/5 ⚠ | 5/5 | 5/5 |
| h22 | 5/5 | 5/5 | 5/5 | 5/5 |
| h23 | 0/5 ⚠ | 1/5 ⚠ | 0/5 ⚠ | 2/5 ⚠ |
| h24 | 5/5 | 5/5 | 5/5 | 5/5 |
| h25 | 5/5 | 5/5 | 5/5 | 5/5 |
| h26 | 5/5 | 5/5 | 5/5 | 5/5 |
| h27 | 5/5 | 5/5 | 5/5 | 5/5 |
| h28 | 0/5 ⚠ | 0/5 ⚠ | 0/5 ⚠ | 0/5 ⚠ |
| h29 | 5/5 | 5/5 | 5/5 | 5/5 |
| h30 | 5/5 | 5/5 | 5/5 | 5/5 |
| h31 | 0/5 ⚠ | 4/5 ⚠ | 2/5 ⚠ | 3/5 ⚠ |
| h32 | 5/5 | 5/5 | 5/5 | 5/5 |
| h33 | 1/5 ⚠ | 5/5 | 5/5 | 5/5 |
| h34 | 1/5 ⚠ | 0/5 ⚠ | 0/5 ⚠ | 0/5 ⚠ |
| h35 | 5/5 | 5/5 | 5/5 | 5/5 |
| h36 | 5/5 | 5/5 | 5/5 | 5/5 |
| h37 | 5/5 | 5/5 | 5/5 | 5/5 |
| h38 | 0/5 ⚠ | 0/5 ⚠ | 0/5 ⚠ | 0/5 ⚠ |
| h39 | 0/5 ⚠ | 5/5 | 5/5 | 5/5 |
| h40 | 5/5 | 5/5 | 5/5 | 5/5 |
| h41 | 3/5 ⚠ | 0/5 ⚠ | 2/5 ⚠ | 2/5 ⚠ |
| h42 | 5/5 | 5/5 | 5/5 | 5/5 |
| h43 | 4/5 ⚠ | 5/5 | 5/5 | 5/5 |
| h44 | 1/5 ⚠ | 1/5 ⚠ | 4/5 ⚠ | 3/5 ⚠ |
| h45 | 5/5 | 5/5 | 5/5 | 5/5 |
| h46 | 3/5 ⚠ | 1/5 ⚠ | 0/5 ⚠ | 0/5 ⚠ |
| h47 | 5/5 | 5/5 | 5/5 | 5/5 |
| h48 | 5/5 | 5/5 | 5/5 | 5/5 |
| h49 | 5/5 | 5/5 | 5/5 | 5/5 |
| h50 | 5/5 | 5/5 | 5/5 | 5/5 |
| h51 | 5/5 | 5/5 | 5/5 | 5/5 |
| h52 | 4/5 ⚠ | 2/5 ⚠ | 0/5 ⚠ | 1/5 ⚠ |

Paired bootstrap over questions (10,000 samples, seed 0); sign test on pass-rate differences; flips use strict majority (>50%).
heldout.yaml / all: paired B - A: n=52, delta=0.027, 95% CI [-0.038, 0.100], sign-test p=0.80362; flipped: h17, h31, h33, h39, h41, h46, h52
heldout.yaml / novel: paired B - A: n=38, delta=0.037, 95% CI [-0.047, 0.137], sign-test p=1; flipped: h17, h31, h33, h39, h41, h46
heldout.yaml / paraphrase: paired B - A: n=14, delta=-0.000, 95% CI [-0.071, 0.057], sign-test p=1; flipped: h52
heldout.yaml / all: paired C - A: n=52, delta=0.038, 95% CI [-0.031, 0.112], sign-test p=0.4545; flipped: h17, h33, h39, h41, h44, h46, h52
heldout.yaml / novel: paired C - A: n=38, delta=0.058, 95% CI [-0.021, 0.153], sign-test p=0.77441; flipped: h17, h33, h39, h41, h44, h46
heldout.yaml / paraphrase: paired C - A: n=14, delta=-0.014, 95% CI [-0.157, 0.086], sign-test p=0.625; flipped: h52
heldout.yaml / all: paired D - A: n=52, delta=0.050, 95% CI [-0.019, 0.123], sign-test p=0.30176; flipped: h17, h31, h33, h39, h41, h44, h46, h52
heldout.yaml / novel: paired D - A: n=38, delta=0.068, 95% CI [-0.016, 0.163], sign-test p=0.3877; flipped: h17, h31, h33, h39, h41, h44, h46
heldout.yaml / paraphrase: paired D - A: n=14, delta=-0.000, 95% CI [-0.114, 0.100], sign-test p=1; flipped: h52
heldout.yaml / all: paired C - B: n=52, delta=0.012, 95% CI [-0.027, 0.054], sign-test p=0.75391; flipped: h31, h44
heldout.yaml / novel: paired C - B: n=38, delta=0.021, 95% CI [-0.026, 0.068], sign-test p=0.72656; flipped: h31, h44
heldout.yaml / paraphrase: paired C - B: n=14, delta=-0.014, 95% CI [-0.086, 0.043], sign-test p=1; flipped: none
heldout.yaml / all: paired D - B: n=52, delta=0.023, 95% CI [-0.008, 0.058], sign-test p=0.54883; flipped: h44
heldout.yaml / novel: paired D - B: n=38, delta=0.032, 95% CI [-0.005, 0.068], sign-test p=0.28906; flipped: h44
heldout.yaml / paraphrase: paired D - B: n=14, delta=0.000, 95% CI [-0.057, 0.071], sign-test p=1; flipped: none
heldout.yaml / all: paired D - C: n=52, delta=0.012, 95% CI [-0.012, 0.038], sign-test p=0.72656; flipped: h31
heldout.yaml / novel: paired D - C: n=38, delta=0.011, 95% CI [-0.016, 0.042], sign-test p=1; flipped: h31
heldout.yaml / paraphrase: paired D - C: n=14, delta=0.014, 95% CI [-0.029, 0.057], sign-test p=1; flipped: none

## external

| metric | A (n=5) | B (n=5) | C (n=5) | D (n=5) |
|---|---|---|---|---|
| fully correct (in scope) | 14.4 ± 1.5 [13.0–16.0] | 12.6 ± 1.5 [11.0–14.0] | 12.8 ± 0.8 [12.0–14.0] | 12.8 ± 0.4 [12.0–13.0] |
| facts coverage | 0.793 ± 0.055 [0.723–0.853] | 0.807 ± 0.042 [0.763–0.855] | 0.817 ± 0.041 [0.772–0.863] | 0.820 ± 0.022 [0.788–0.838] |
| contradictions | 0.000 ± 0.000 [0.000–0.000] | 0.000 ± 0.000 [0.000–0.000] | 0.000 ± 0.000 [0.000–0.000] | 0.000 ± 0.000 [0.000–0.000] |
| invalid citations | 0.190 ± 0.022 [0.150–0.200] | 0.140 ± 0.042 [0.100–0.200] | 0.170 ± 0.057 [0.100–0.250] | 0.160 ± 0.022 [0.150–0.200] |
| answers with unsourced figures | 0.000 ± 0.000 [0.000–0.000] | 0.000 ± 0.000 [0.000–0.000] | 0.000 ± 0.000 [0.000–0.000] | 0.000 ± 0.000 [0.000–0.000] |
| verifier give-ups | 0.191 ± 0.046 [0.158–0.263] | 0.232 ± 0.047 [0.158–0.263] | 0.263 ± 0.037 [0.211–0.316] | 0.200 ± 0.044 [0.158–0.263] |
| answers with removed claims | 0.00 ± 0.00 [0.00–0.00] | 0.00 ± 0.00 [0.00–0.00] | 0.00 ± 0.00 [0.00–0.00] | 0.00 ± 0.00 [0.00–0.00] |
| p50 latency (s) | 16.1 ± 5.2 [10.9–23.4] | 17.4 ± 5.4 [11.7–25.1] | 17.1 ± 4.5 [12.6–22.9] | 17.2 ± 4.7 [12.3–23.6] |
| output tokens / question | 315 ± 16 [287–323] | 364 ± 23 [335–385] | 397 ± 25 [359–421] | 372 ± 20 [353–400] |
| LLM calls / question | 4.37 ± 0.11 [4.20–4.50] | 4.50 ± 0.15 [4.25–4.65] | 4.60 ± 0.10 [4.45–4.70] | 4.47 ± 0.12 [4.35–4.60] |

Per question (passed / scored runs, correct refusal for out-of-scope questions):

| question | A | B | C | D |
|---|---|---|---|---|
| x01 | 5/5 | 5/5 | 5/5 | 5/5 |
| x02 | 5/5 | 5/5 | 5/5 | 5/5 |
| x03 | 4/5 ⚠ | 0/5 ⚠ | 0/5 ⚠ | 0/5 ⚠ |
| x04 | 5/5 | 1/5 ⚠ | 2/5 ⚠ | 3/5 ⚠ |
| x05 | 5/5 | 5/5 | 5/5 | 5/5 |
| x06 | 0/5 ⚠ | 0/5 ⚠ | 0/5 ⚠ | 0/5 ⚠ |
| x07 | 4/5 ⚠ | 1/5 ⚠ | 0/5 ⚠ | 0/5 ⚠ |
| x08 | 3/5 ⚠ | 5/5 | 5/5 | 5/5 |
| x09 | 5/5 | 5/5 | 5/5 | 5/5 |
| x10 | 0/5 ⚠ | 1/5 ⚠ | 1/5 ⚠ | 0/5 ⚠ |
| x11 | 5/5 | 5/5 | 5/5 | 5/5 |
| x12 | 1/5 ⚠ | 0/5 ⚠ | 0/5 ⚠ | 0/5 ⚠ |
| x13 | 5/5 | 4/5 ⚠ | 4/5 ⚠ | 4/5 ⚠ |
| x14 | 5/5 | 5/5 | 5/5 | 5/5 |
| x15 | 5/5 | 2/5 ⚠ | 2/5 ⚠ | 2/5 ⚠ |
| x16 | 3/5 ⚠ | 4/5 ⚠ | 5/5 | 5/5 |
| x17 | 0/5 ⚠ | 0/5 ⚠ | 0/5 ⚠ | 0/5 ⚠ |
| x18 | 5/5 | 5/5 | 5/5 | 5/5 |
| x19 | 3/5 ⚠ | 5/5 | 5/5 | 5/5 |
| x20 | 4/5 ⚠ | 5/5 | 5/5 | 5/5 |

Paired bootstrap over questions (10,000 samples, seed 0); sign test on pass-rate differences; flips use strict majority (>50%).
external.yaml / all: paired B - A: n=20, delta=-0.090, 95% CI [-0.250, 0.050], sign-test p=1; flipped: x03, x04, x07, x15
external.yaml / all: paired C - A: n=20, delta=-0.080, 95% CI [-0.240, 0.070], sign-test p=1; flipped: x03, x04, x07, x15
external.yaml / all: paired D - A: n=20, delta=-0.080, 95% CI [-0.230, 0.060], sign-test p=0.75391; flipped: x03, x07, x15
external.yaml / all: paired C - B: n=20, delta=0.010, 95% CI [-0.020, 0.040], sign-test p=1; flipped: none
external.yaml / all: paired D - B: n=20, delta=0.010, 95% CI [-0.040, 0.070], sign-test p=1; flipped: x04
external.yaml / all: paired D - C: n=20, delta=-0.000, 95% CI [-0.030, 0.030], sign-test p=1; flipped: x04

## grounded

| metric | A (n=3) | B (n=3) | C (n=3) | D (n=3) |
|---|---|---|---|---|
| fully correct (in scope) | 32.0 ± 1.0 [31.0–33.0] | 34.3 ± 0.6 [34.0–35.0] | 34.3 ± 1.2 [33.0–35.0] | 34.3 ± 0.6 [34.0–35.0] |
| facts coverage | 0.817 ± 0.018 [0.798–0.833] | 0.822 ± 0.013 [0.813–0.837] | 0.832 ± 0.021 [0.808–0.849] | 0.829 ± 0.006 [0.822–0.833] |
| contradictions | 0.007 ± 0.012 [0.000–0.021] | 0.000 ± 0.000 [0.000–0.000] | 0.007 ± 0.012 [0.000–0.021] | 0.000 ± 0.000 [0.000–0.000] |
| invalid citations | 0.028 ± 0.012 [0.021–0.042] | 0.000 ± 0.000 [0.000–0.000] | 0.000 ± 0.000 [0.000–0.000] | 0.000 ± 0.000 [0.000–0.000] |
| answers with unsourced figures | 0.007 ± 0.013 [0.000–0.022] | 0.000 ± 0.000 [0.000–0.000] | 0.007 ± 0.013 [0.000–0.022] | 0.000 ± 0.000 [0.000–0.000] |
| verifier give-ups | 0.159 ± 0.045 [0.109–0.196] | 0.206 ± 0.046 [0.156–0.244] | 0.212 ± 0.034 [0.174–0.239] | 0.199 ± 0.060 [0.130–0.244] |
| answers with removed claims | 0.33 ± 0.58 [0.00–1.00] | 4.00 ± 1.00 [3.00–5.00] | 4.00 ± 1.00 [3.00–5.00] | 4.67 ± 0.58 [4.00–5.00] |
| p50 latency (s) | 15.4 ± 0.7 [14.8–16.2] | 15.8 ± 0.6 [15.2–16.4] | 18.7 ± 2.1 [16.9–21.0] | 18.8 ± 5.6 [15.2–25.2] |
| output tokens / question | 669 ± 95 [605–778] | 687 ± 36 [663–728] | 696 ± 30 [671–729] | 712 ± 63 [670–784] |
| LLM calls / question | 4.13 ± 0.04 [4.10–4.17] | 4.20 ± 0.11 [4.12–4.33] | 4.13 ± 0.04 [4.08–4.15] | 4.15 ± 0.06 [4.08–4.19] |

Per question (passed / scored runs, correct refusal for out-of-scope questions):

| question | A | B | C | D |
|---|---|---|---|---|
| h01 | 0/3 ⚠ | 3/3 | 3/3 | 3/3 |
| h02 | 3/3 | 3/3 | 3/3 | 3/3 |
| h03 | 3/3 | 3/3 | 3/3 | 3/3 |
| h04 | 3/3 | 3/3 | 3/3 | 3/3 |
| h05 | 3/3 | 1/3 ⚠ | 2/3 ⚠ | 1/3 ⚠ |
| h06 | 3/3 | 3/3 | 3/3 | 3/3 |
| h07 | 3/3 | 3/3 | 3/3 | 3/3 |
| h08 | 3/3 | 3/3 | 3/3 | 2/3 ⚠ |
| h09 | 3/3 | 3/3 | 3/3 | 3/3 |
| h10 | 3/3 | 3/3 | 3/3 | 3/3 |
| h11 | 3/3 | 3/3 | 3/3 | 3/3 |
| h12 | 3/3 | 3/3 | 3/3 | 3/3 |
| h13 | 0/3 ⚠ | 0/3 ⚠ | 0/3 ⚠ | 0/3 ⚠ |
| h14 | 3/3 | 3/3 | 3/3 | 3/3 |
| h15 | 0/3 ⚠ | 3/3 | 3/3 | 2/3 ⚠ |
| h16 | 3/3 | 3/3 | 3/3 | 3/3 |
| h17 | 0/3 ⚠ | 3/3 | 3/3 | 3/3 |
| h18 | 2/3 ⚠ | 3/3 | 2/3 ⚠ | 2/3 ⚠ |
| h19 | 1/3 ⚠ | 2/3 ⚠ | 1/3 ⚠ | 1/3 ⚠ |
| h20 | 3/3 | 2/3 ⚠ | 2/3 ⚠ | 3/3 |
| h21 | 3/3 | 3/3 | 3/3 | 3/3 |
| h22 | 3/3 | 3/3 | 3/3 | 3/3 |
| h23 | 0/3 ⚠ | 0/3 ⚠ | 0/3 ⚠ | 0/3 ⚠ |
| h24 | 3/3 | 3/3 | 3/3 | 3/3 |
| h25 | 3/3 | 3/3 | 3/3 | 3/3 |
| h26 | 3/3 | 3/3 | 3/3 | 2/3 ⚠ |
| h27 | 3/3 | 3/3 | 3/3 | 3/3 |
| h28 | 0/3 ⚠ | 0/3 ⚠ | 0/3 ⚠ | 0/3 ⚠ |
| h29 | 3/3 | 3/3 | 3/3 | 3/3 |
| h30 | 1/3 ⚠ | 0/3 ⚠ | 0/3 ⚠ | 0/3 ⚠ |
| h31 | 0/3 ⚠ | 1/3 ⚠ | 2/3 ⚠ | 2/3 ⚠ |
| h32 | 3/3 | 3/3 | 3/3 | 3/3 |
| h33 | 1/3 ⚠ | 3/3 | 3/3 | 3/3 |
| h34 | 0/3 ⚠ | 0/3 ⚠ | 0/3 ⚠ | 0/3 ⚠ |
| h35 | 1/3 ⚠ | 3/3 | 3/3 | 3/3 |
| h36 | 3/3 | 3/3 | 3/3 | 3/3 |
| h37 | 3/3 | 3/3 | 3/3 | 3/3 |
| h38 | 0/3 ⚠ | 0/3 ⚠ | 0/3 ⚠ | 0/3 ⚠ |
| h39 | 0/3 ⚠ | 3/3 | 2/3 ⚠ | 3/3 |
| h40 | 3/3 | 3/3 | 3/3 | 3/3 |
| h41 | 2/3 ⚠ | 0/3 ⚠ | 0/3 ⚠ | 2/3 ⚠ |
| h42 | 3/3 | 3/3 | 3/3 | 3/3 |
| h43 | 2/3 ⚠ | 0/3 ⚠ | 0/3 ⚠ | 0/3 ⚠ |
| h44 | 1/3 ⚠ | 0/3 ⚠ | 1/3 ⚠ | 1/3 ⚠ |
| h45 | 1/3 ⚠ | 0/3 ⚠ | 0/3 ⚠ | 1/3 ⚠ |
| h46 | 0/3 ⚠ | 0/3 ⚠ | 0/3 ⚠ | 0/3 ⚠ |
| h47 | 3/3 | 3/3 | 3/3 | 3/3 |
| h48 | 3/3 | 3/3 | 3/3 | 3/3 |
| h49 | 3/3 | 3/3 | 3/3 | 3/3 |
| h50 | 3/3 | 3/3 | 3/3 | 3/3 |
| h51 | 3/3 | 3/3 | 3/3 | 3/3 |
| h52 | 3/3 | 1/3 ⚠ | 1/3 ⚠ | 0/3 ⚠ |

Paired bootstrap over questions (10,000 samples, seed 0); sign test on pass-rate differences; flips use strict majority (>50%).
heldout.yaml / all: paired B - A: n=52, delta=0.045, 95% CI [-0.051, 0.154], sign-test p=1; flipped: h01, h05, h15, h17, h19, h33, h35, h39, h41, h43, h52
heldout.yaml / novel: paired B - A: n=38, delta=0.070, 95% CI [-0.044, 0.193], sign-test p=0.79053; flipped: h15, h17, h19, h33, h35, h39, h41, h43
heldout.yaml / paraphrase: paired B - A: n=14, delta=-0.024, 95% CI [-0.190, 0.167], sign-test p=1; flipped: h01, h05, h52
heldout.yaml / all: paired C - A: n=52, delta=0.045, 95% CI [-0.045, 0.147], sign-test p=1; flipped: h01, h15, h17, h31, h33, h35, h39, h41, h43, h52
heldout.yaml / novel: paired C - A: n=38, delta=0.061, 95% CI [-0.053, 0.175], sign-test p=1; flipped: h15, h17, h31, h33, h35, h39, h41, h43
heldout.yaml / paraphrase: paired C - A: n=14, delta=-0.000, 95% CI [-0.167, 0.190], sign-test p=1; flipped: h01, h52
heldout.yaml / all: paired D - A: n=52, delta=0.045, 95% CI [-0.051, 0.147], sign-test p=1; flipped: h01, h05, h15, h17, h31, h33, h35, h39, h43, h52
heldout.yaml / novel: paired D - A: n=38, delta=0.088, 95% CI [-0.009, 0.193], sign-test p=0.50781; flipped: h15, h17, h31, h33, h35, h39, h43
heldout.yaml / paraphrase: paired D - A: n=14, delta=-0.071, 95% CI [-0.286, 0.167], sign-test p=0.625; flipped: h01, h05, h52
heldout.yaml / all: paired C - B: n=52, delta=-0.000, 95% CI [-0.032, 0.032], sign-test p=1; flipped: h05, h19, h31
heldout.yaml / novel: paired C - B: n=38, delta=-0.009, 95% CI [-0.044, 0.026], sign-test p=1; flipped: h19, h31
heldout.yaml / paraphrase: paired C - B: n=14, delta=0.024, 95% CI [0.000, 0.071], sign-test p=1; flipped: h05
heldout.yaml / all: paired D - B: n=52, delta=-0.000, 95% CI [-0.045, 0.045], sign-test p=1; flipped: h19, h31, h41
heldout.yaml / novel: paired D - B: n=38, delta=0.018, 95% CI [-0.035, 0.079], sign-test p=1; flipped: h19, h31, h41
heldout.yaml / paraphrase: paired D - B: n=14, delta=-0.048, 95% CI [-0.119, 0.000], sign-test p=0.5; flipped: none
heldout.yaml / all: paired D - C: n=52, delta=-0.000, 95% CI [-0.038, 0.045], sign-test p=1; flipped: h05, h41
heldout.yaml / novel: paired D - C: n=38, delta=0.026, 95% CI [-0.018, 0.079], sign-test p=0.6875; flipped: h41
heldout.yaml / paraphrase: paired D - C: n=14, delta=-0.071, 95% CI [-0.143, 0.000], sign-test p=0.25; flipped: h05

## fix vs A and B: dev

| metric | A (n=5) | B (n=5) | fix (n=3) |
|---|---|---|---|
| fully correct (in scope) | 16.0 ± 0.0 [16.0–16.0] | 14.8 ± 0.4 [14.0–15.0] | 15.7 ± 0.6 [15.0–16.0] |
| facts coverage | 1.000 ± 0.000 [1.000–1.000] | 0.971 ± 0.014 [0.948–0.979] | 0.990 ± 0.018 [0.969–1.000] |
| contradictions | 0.000 ± 0.000 [0.000–0.000] | 0.000 ± 0.000 [0.000–0.000] | 0.000 ± 0.000 [0.000–0.000] |
| invalid citations | 0.037 ± 0.034 [0.000–0.062] | 0.050 ± 0.052 [0.000–0.125] | 0.021 ± 0.036 [0.000–0.062] |
| answers with unsourced figures | 0.000 ± 0.000 [0.000–0.000] | 0.000 ± 0.000 [0.000–0.000] | 0.000 ± 0.000 [0.000–0.000] |
| verifier give-ups | 0.025 ± 0.034 [0.000–0.062] | 0.075 ± 0.068 [0.000–0.125] | 0.021 ± 0.036 [0.000–0.062] |
| answers with removed claims | 0.00 ± 0.00 [0.00–0.00] | 0.00 ± 0.00 [0.00–0.00] | 0.00 ± 0.00 [0.00–0.00] |
| p50 latency (s) | 30.2 ± 11.8 [17.6–47.7] | 19.6 ± 6.2 [12.0–28.8] | 12.0 ± 1.2 [11.0–13.3] |
| output tokens / question | 410 ± 26 [382–445] | 442 ± 32 [390–473] | 449 ± 31 [417–479] |
| LLM calls / question | 4.00 ± 0.11 [3.89–4.17] | 4.18 ± 0.14 [3.94–4.28] | 4.28 ± 0.17 [4.11–4.44] |

Per question (passed / scored runs, correct refusal for out-of-scope questions):

| question | A | B | fix |
|---|---|---|---|
| q01 | 5/5 | 1/5 ⚠ | 3/3 |
| q02 | 5/5 | 5/5 | 3/3 |
| q03 | 5/5 | 5/5 | 3/3 |
| q04 | 5/5 | 5/5 | 3/3 |
| q05 | 5/5 | 3/5 ⚠ | 2/3 ⚠ |
| q06 | 5/5 | 5/5 | 3/3 |
| q07 | 5/5 | 5/5 | 3/3 |
| q08 | 5/5 | 5/5 | 3/3 |
| q09 | 5/5 | 5/5 | 3/3 |
| q10 | 5/5 | 5/5 | 3/3 |
| q11 | 5/5 | 5/5 | 3/3 |
| q12 | 5/5 | 5/5 | 3/3 |
| q13 | 5/5 | 5/5 | 3/3 |
| q14 | 5/5 | 5/5 | 3/3 |
| q15 | 5/5 | 5/5 | 3/3 |
| q16 | 5/5 | 5/5 | 3/3 |
| q17 | 5/5 | 5/5 | 3/3 |
| q18 | 5/5 | 5/5 | 3/3 |

Paired bootstrap over questions (10,000 samples, seed 0); sign test on pass-rate differences; flips use strict majority (>50%).
questions.yaml / all: paired B - A: n=18, delta=-0.067, 95% CI [-0.178, 0.000], sign-test p=0.5; flipped: q01
questions.yaml / all: paired fix - A: n=18, delta=-0.019, 95% CI [-0.056, 0.000], sign-test p=1; flipped: none
questions.yaml / all: paired fix - B: n=18, delta=0.048, 95% CI [0.000, 0.141], sign-test p=0.5; flipped: q01

## fix vs A and B: heldout

| metric | A (n=5) | B (n=5) | fix (n=3) |
|---|---|---|---|
| fully correct (in scope) | 35.2 ± 1.5 [33.0–37.0] | 36.6 ± 1.5 [35.0–39.0] | 38.0 ± 1.7 [36.0–39.0] |
| facts coverage | 0.842 ± 0.016 [0.821–0.859] | 0.841 ± 0.021 [0.819–0.872] | 0.870 ± 0.026 [0.840–0.887] |
| contradictions | 0.017 ± 0.009 [0.000–0.021] | 0.008 ± 0.011 [0.000–0.021] | 0.000 ± 0.000 [0.000–0.000] |
| invalid citations | 0.133 ± 0.048 [0.083–0.208] | 0.133 ± 0.028 [0.104–0.167] | 0.090 ± 0.032 [0.062–0.125] |
| answers with unsourced figures | 0.000 ± 0.000 [0.000–0.000] | 0.000 ± 0.000 [0.000–0.000] | 0.000 ± 0.000 [0.000–0.000] |
| verifier give-ups | 0.232 ± 0.045 [0.200–0.311] | 0.267 ± 0.026 [0.244–0.311] | 0.182 ± 0.032 [0.156–0.217] |
| answers with removed claims | 0.00 ± 0.00 [0.00–0.00] | 0.00 ± 0.00 [0.00–0.00] | 0.00 ± 0.00 [0.00–0.00] |
| p50 latency (s) | 20.0 ± 4.0 [15.6–23.9] | 19.0 ± 4.7 [13.1–25.2] | 12.0 ± 0.2 [11.8–12.1] |
| output tokens / question | 372 ± 15 [352–393] | 398 ± 20 [367–415] | 366 ± 9 [356–372] |
| LLM calls / question | 4.15 ± 0.10 [4.06–4.27] | 4.24 ± 0.07 [4.13–4.31] | 4.12 ± 0.07 [4.04–4.17] |

Per question (passed / scored runs, correct refusal for out-of-scope questions):

| question | A | B | fix |
|---|---|---|---|
| h01 | 4/5 ⚠ | 5/5 | 3/3 |
| h02 | 5/5 | 5/5 | 3/3 |
| h03 | 5/5 | 5/5 | 3/3 |
| h04 | 5/5 | 5/5 | 3/3 |
| h05 | 1/5 ⚠ | 2/5 ⚠ | 1/3 ⚠ |
| h06 | 5/5 | 5/5 | 3/3 |
| h07 | 5/5 | 5/5 | 3/3 |
| h08 | 0/5 ⚠ | 0/5 ⚠ | 0/3 ⚠ |
| h09 | 3/5 ⚠ | 3/5 ⚠ | 3/3 |
| h10 | 5/5 | 5/5 | 3/3 |
| h11 | 5/5 | 5/5 | 3/3 |
| h12 | 5/5 | 5/5 | 3/3 |
| h13 | 0/5 ⚠ | 0/5 ⚠ | 0/3 ⚠ |
| h14 | 5/5 | 5/5 | 3/3 |
| h15 | 4/5 ⚠ | 5/5 | 3/3 |
| h16 | 5/5 | 5/5 | 3/3 |
| h17 | 2/5 ⚠ | 3/5 ⚠ | 2/3 ⚠ |
| h18 | 5/5 | 4/5 ⚠ | 3/3 |
| h19 | 5/5 | 5/5 | 3/3 |
| h20 | 5/5 | 3/5 ⚠ | 3/3 |
| h21 | 5/5 | 4/5 ⚠ | 3/3 |
| h22 | 5/5 | 5/5 | 3/3 |
| h23 | 0/5 ⚠ | 1/5 ⚠ | 2/3 ⚠ |
| h24 | 5/5 | 5/5 | 3/3 |
| h25 | 5/5 | 5/5 | 3/3 |
| h26 | 5/5 | 5/5 | 3/3 |
| h27 | 5/5 | 5/5 | 3/3 |
| h28 | 0/5 ⚠ | 0/5 ⚠ | 0/3 ⚠ |
| h29 | 5/5 | 5/5 | 3/3 |
| h30 | 5/5 | 5/5 | 3/3 |
| h31 | 0/5 ⚠ | 4/5 ⚠ | 3/3 |
| h32 | 5/5 | 5/5 | 3/3 |
| h33 | 1/5 ⚠ | 5/5 | 3/3 |
| h34 | 1/5 ⚠ | 0/5 ⚠ | 0/3 ⚠ |
| h35 | 5/5 | 5/5 | 0/3 ⚠ |
| h36 | 5/5 | 5/5 | 3/3 |
| h37 | 5/5 | 5/5 | 3/3 |
| h38 | 0/5 ⚠ | 0/5 ⚠ | 0/3 ⚠ |
| h39 | 0/5 ⚠ | 5/5 | 3/3 |
| h40 | 5/5 | 5/5 | 3/3 |
| h41 | 3/5 ⚠ | 0/5 ⚠ | 3/3 |
| h42 | 5/5 | 5/5 | 3/3 |
| h43 | 4/5 ⚠ | 5/5 | 1/3 ⚠ |
| h44 | 1/5 ⚠ | 1/5 ⚠ | 1/3 ⚠ |
| h45 | 5/5 | 5/5 | 3/3 |
| h46 | 3/5 ⚠ | 1/5 ⚠ | 0/3 ⚠ |
| h47 | 5/5 | 5/5 | 3/3 |
| h48 | 5/5 | 5/5 | 3/3 |
| h49 | 5/5 | 5/5 | 3/3 |
| h50 | 5/5 | 5/5 | 3/3 |
| h51 | 5/5 | 5/5 | 3/3 |
| h52 | 4/5 ⚠ | 2/5 ⚠ | 2/3 ⚠ |

Paired bootstrap over questions (10,000 samples, seed 0); sign test on pass-rate differences; flips use strict majority (>50%).
heldout.yaml / all: paired B - A: n=52, delta=0.027, 95% CI [-0.038, 0.100], sign-test p=0.80362; flipped: h17, h31, h33, h39, h41, h46, h52
heldout.yaml / novel: paired B - A: n=38, delta=0.037, 95% CI [-0.047, 0.137], sign-test p=1; flipped: h17, h31, h33, h39, h41, h46
heldout.yaml / paraphrase: paired B - A: n=14, delta=-0.000, 95% CI [-0.071, 0.057], sign-test p=1; flipped: h52
heldout.yaml / all: paired fix - A: n=52, delta=0.054, 95% CI [-0.028, 0.141], sign-test p=0.21011; flipped: h17, h23, h31, h33, h35, h39, h43, h46
heldout.yaml / novel: paired fix - A: n=38, delta=0.058, 95% CI [-0.054, 0.174], sign-test p=0.3877; flipped: h17, h23, h31, h33, h35, h39, h43, h46
heldout.yaml / paraphrase: paired fix - A: n=14, delta=0.043, 95% CI [-0.010, 0.114], sign-test p=0.625; flipped: none
heldout.yaml / all: paired fix - B: n=52, delta=0.027, 95% CI [-0.042, 0.095], sign-test p=0.17957; flipped: h23, h35, h41, h43, h52
heldout.yaml / novel: paired fix - B: n=38, delta=0.021, 95% CI [-0.068, 0.107], sign-test p=0.22656; flipped: h23, h35, h41, h43
heldout.yaml / paraphrase: paired fix - B: n=14, delta=0.043, 95% CI [-0.010, 0.114], sign-test p=1; flipped: h52

## fix vs A and B: external

| metric | A (n=5) | B (n=5) | fix (n=3) |
|---|---|---|---|
| fully correct (in scope) | 14.4 ± 1.5 [13.0–16.0] | 12.6 ± 1.5 [11.0–14.0] | 11.7 ± 0.6 [11.0–12.0] |
| facts coverage | 0.793 ± 0.055 [0.723–0.853] | 0.807 ± 0.042 [0.763–0.855] | 0.818 ± 0.036 [0.776–0.838] |
| contradictions | 0.000 ± 0.000 [0.000–0.000] | 0.000 ± 0.000 [0.000–0.000] | 0.000 ± 0.000 [0.000–0.000] |
| invalid citations | 0.190 ± 0.022 [0.150–0.200] | 0.140 ± 0.042 [0.100–0.200] | 0.117 ± 0.029 [0.100–0.150] |
| answers with unsourced figures | 0.000 ± 0.000 [0.000–0.000] | 0.000 ± 0.000 [0.000–0.000] | 0.000 ± 0.000 [0.000–0.000] |
| verifier give-ups | 0.191 ± 0.046 [0.158–0.263] | 0.232 ± 0.047 [0.158–0.263] | 0.211 ± 0.000 [0.211–0.211] |
| answers with removed claims | 0.00 ± 0.00 [0.00–0.00] | 0.00 ± 0.00 [0.00–0.00] | 0.00 ± 0.00 [0.00–0.00] |
| p50 latency (s) | 16.1 ± 5.2 [10.9–23.4] | 17.4 ± 5.4 [11.7–25.1] | 11.6 ± 0.7 [10.9–12.3] |
| output tokens / question | 315 ± 16 [287–323] | 364 ± 23 [335–385] | 358 ± 23 [336–382] |
| LLM calls / question | 4.37 ± 0.11 [4.20–4.50] | 4.50 ± 0.15 [4.25–4.65] | 4.58 ± 0.16 [4.40–4.70] |

Per question (passed / scored runs, correct refusal for out-of-scope questions):

| question | A | B | fix |
|---|---|---|---|
| x01 | 5/5 | 5/5 | 3/3 |
| x02 | 5/5 | 5/5 | 3/3 |
| x03 | 4/5 ⚠ | 0/5 ⚠ | 0/3 ⚠ |
| x04 | 5/5 | 1/5 ⚠ | 3/3 |
| x05 | 5/5 | 5/5 | 3/3 |
| x06 | 0/5 ⚠ | 0/5 ⚠ | 0/3 ⚠ |
| x07 | 4/5 ⚠ | 1/5 ⚠ | 0/3 ⚠ |
| x08 | 3/5 ⚠ | 5/5 | 3/3 |
| x09 | 5/5 | 5/5 | 3/3 |
| x10 | 0/5 ⚠ | 1/5 ⚠ | 2/3 ⚠ |
| x11 | 5/5 | 5/5 | 3/3 |
| x12 | 1/5 ⚠ | 0/5 ⚠ | 0/3 ⚠ |
| x13 | 5/5 | 4/5 ⚠ | 1/3 ⚠ |
| x14 | 5/5 | 5/5 | 3/3 |
| x15 | 5/5 | 2/5 ⚠ | 0/3 ⚠ |
| x16 | 3/5 ⚠ | 4/5 ⚠ | 1/3 ⚠ |
| x17 | 0/5 ⚠ | 0/5 ⚠ | 0/3 ⚠ |
| x18 | 5/5 | 5/5 | 3/3 |
| x19 | 3/5 ⚠ | 5/5 | 3/3 |
| x20 | 4/5 ⚠ | 5/5 | 1/3 ⚠ |

Paired bootstrap over questions (10,000 samples, seed 0); sign test on pass-rate differences; flips use strict majority (>50%).
external.yaml / all: paired B - A: n=20, delta=-0.090, 95% CI [-0.250, 0.050], sign-test p=1; flipped: x03, x04, x07, x15
external.yaml / all: paired fix - A: n=20, delta=-0.137, 95% CI [-0.320, 0.037], sign-test p=0.34375; flipped: x03, x07, x10, x13, x15, x16, x20
external.yaml / all: paired fix - B: n=20, delta=-0.047, 95% CI [-0.180, 0.093], sign-test p=0.45312; flipped: x04, x10, x13, x16, x20
