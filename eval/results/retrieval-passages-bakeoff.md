| arm | floor | dev/planner writer / passages / kchars | dev/planner top@5 / evid / cand | dev/question top@5 / evid / cand | heldout/question top@5 / evid / cand | external/question top@5 / evid / cand |
|---|---|---|---|---|---|---|
| baseline | 1.00 | 0.675 / 5.0 / 5.3 | 0.749 / 0.689 / 0.898 | 0.594 / 0.500 / 0.797 | 0.708 / 0.333 / 0.818 | 0.850 / 0.850 / 0.950 |
| rr:none | -inf | 0.792 / 5.8 / 6.6 | 0.742 / 0.842 / 0.898 | 0.703 / 0.766 / 0.797 | 0.630 / 0.651 / 0.818 | 0.650 / 0.750 / 0.950 |
| rr:minilm-l12 | 1.70 | 0.733 / 5.1 / 5.4 | 0.762 / 0.733 / 0.898 | 0.656 / 0.562 / 0.797 | 0.745 / 0.312 / 0.818 | 0.875 / 0.875 / 0.950 |
| rr:bge-base | -0.89 | 0.728 / 4.8 / 5.4 | 0.755 / 0.733 / 0.898 | 0.719 / 0.625 / 0.797 | 0.714 / 0.370 / 0.818 | 0.900 / 0.900 / 0.950 |
| rr:bge-v2-m3 | -1.19 | 0.753 / 4.8 / 5.4 | 0.782 / 0.753 / 0.898 | 0.766 / 0.688 / 0.797 | 0.781 / 0.562 / 0.818 | 0.950 / 0.950 / 0.950 |
| rr:jina-tiny | 1.27 | 0.767 / 5.1 / 5.2 | 0.756 / 0.770 / 0.898 | 0.573 / 0.531 / 0.797 | 0.682 / 0.417 / 0.818 | 0.850 / 0.850 / 0.950 |
| rr:jina-turbo | 0.04 | 0.753 / 5.0 / 5.5 | 0.780 / 0.760 / 0.898 | 0.703 / 0.594 / 0.797 | 0.698 / 0.516 / 0.818 | 0.875 / 0.875 / 0.950 |
| emb:bge-small+instr | 1.00 | 0.675 / 5.0 / 5.3 | 0.747 / 0.689 / 0.899 | 0.594 / 0.500 / 0.797 | 0.708 / 0.333 / 0.818 | 0.850 / 0.850 / 0.950 |
| emb:bge-base+instr | 1.00 | 0.688 / 5.1 / 5.3 | 0.759 / 0.688 / 0.891 | 0.625 / 0.531 / 0.703 | 0.682 / 0.333 / 0.823 | 0.850 / 0.850 / 0.950 |
| emb:bge-large+instr | 1.00 | 0.683 / 5.1 / 5.4 | 0.733 / 0.698 / 0.909 | 0.594 / 0.500 / 0.797 | 0.688 / 0.333 / 0.818 | 0.850 / 0.850 / 0.950 |
| emb:arctic-m | 1.00 | 0.688 / 5.0 / 5.3 | 0.757 / 0.688 / 0.918 | 0.594 / 0.500 / 0.859 | 0.714 / 0.333 / 0.833 | 0.850 / 0.850 / 0.950 |
| emb:nomic-v1.5 | 1.00 | 0.687 / 5.0 / 5.2 | 0.764 / 0.687 / 0.907 | 0.594 / 0.500 / 0.766 | 0.698 / 0.333 / 0.839 | 0.800 / 0.800 / 0.900 |
| emb:granite-small-r2 | 1.00 | 0.689 / 5.0 / 5.2 | 0.747 / 0.689 / 0.912 | 0.656 / 0.562 / 0.844 | 0.714 / 0.333 / 0.865 | 0.800 / 0.800 / 0.900 |
| emb:gte-base | 1.00 | 0.688 / 5.1 / 5.3 | 0.759 / 0.688 / 0.904 | 0.625 / 0.469 / 0.703 | 0.661 / 0.333 / 0.781 | 0.800 / 0.800 / 0.900 |
| emb:mxbai-large | 1.00 | 0.674 / 5.0 / 5.3 | 0.743 / 0.688 / 0.905 | 0.594 / 0.500 / 0.766 | 0.698 / 0.333 / 0.839 | 0.850 / 0.850 / 0.950 |
| emb:qwen3-0.6b | 1.00 | 0.698 / 5.1 / 5.3 | 0.739 / 0.698 / 0.901 | 0.656 / 0.500 / 0.859 | 0.719 / 0.333 / 0.891 | 0.850 / 0.850 / 0.950 |

Paired vs baseline (mean delta [95% bootstrap CI], wins/losses over questions;
evidence on dev/planner, top@5 elsewhere):

- rr:none: dev/planner +0.153 [+0.046, +0.283] 12/1; dev/question +0.109 [-0.031, +0.281] 4/1; heldout/question -0.078 [-0.198, +0.036] 5/9; external/question -0.200 [-0.400, -0.050] 0/4
- rr:minilm-l12: dev/planner +0.044 [+0.003, +0.102] 5/2; dev/question +0.062 [+0.000, +0.188] 1/0; heldout/question +0.036 [-0.010, +0.104] 2/1; external/question +0.025 [+0.000, +0.075] 1/0
- rr:bge-base: dev/planner +0.044 [-0.108, +0.194] 8/3; dev/question +0.125 [+0.000, +0.281] 3/0; heldout/question +0.005 [-0.083, +0.099] 5/6; external/question +0.050 [+0.000, +0.150] 1/0
- rr:bge-v2-m3: dev/planner +0.064 [-0.066, +0.199] 5/3; dev/question +0.172 [+0.047, +0.328] 5/0; heldout/question +0.073 [+0.000, +0.156] 7/2; external/question +0.100 [+0.000, +0.250] 2/0
- rr:jina-tiny: dev/planner +0.081 [+0.007, +0.192] 5/3; dev/question -0.021 [-0.146, +0.094] 1/2; heldout/question -0.026 [-0.109, +0.052] 3/5; external/question +0.000 [+0.000, +0.000] 0/0
- rr:jina-turbo: dev/planner +0.071 [-0.004, +0.166] 4/2; dev/question +0.109 [+0.000, +0.266] 3/0; heldout/question -0.010 [-0.083, +0.062] 3/3; external/question +0.025 [+0.000, +0.075] 1/0
- emb:bge-small+instr: dev/planner +0.000 [+0.000, +0.000] 0/0; dev/question +0.000 [+0.000, +0.000] 0/0; heldout/question +0.000 [+0.000, +0.000] 0/0; external/question +0.000 [+0.000, +0.000] 0/0
- emb:bge-base+instr: dev/planner -0.001 [-0.004, +0.000] 0/1; dev/question +0.031 [-0.094, +0.188] 1/1; heldout/question -0.026 [-0.078, +0.010] 1/2; external/question +0.000 [+0.000, +0.000] 0/0
- emb:bge-large+instr: dev/planner +0.009 [-0.004, +0.030] 1/1; dev/question +0.000 [+0.000, +0.000] 0/0; heldout/question -0.021 [-0.062, +0.000] 0/1; external/question +0.000 [+0.000, +0.000] 0/0
- emb:arctic-m: dev/planner -0.001 [-0.005, +0.001] 1/2; dev/question +0.000 [+0.000, +0.000] 0/0; heldout/question +0.005 [+0.000, +0.016] 1/0; external/question +0.000 [+0.000, +0.000] 0/0
- emb:nomic-v1.5: dev/planner -0.002 [-0.005, +0.000] 0/2; dev/question +0.000 [+0.000, +0.000] 0/0; heldout/question -0.010 [-0.073, +0.052] 1/2; external/question -0.050 [-0.150, +0.000] 0/1
- emb:granite-small-r2: dev/planner +0.000 [+0.000, +0.000] 0/0; dev/question +0.062 [+0.000, +0.188] 1/0; heldout/question +0.005 [-0.057, +0.068] 2/1; external/question -0.050 [-0.150, +0.000] 0/1
- emb:gte-base: dev/planner -0.001 [-0.004, +0.000] 0/1; dev/question +0.031 [-0.094, +0.188] 1/1; heldout/question -0.047 [-0.135, +0.031] 2/4; external/question -0.050 [-0.150, +0.000] 0/1
- emb:mxbai-large: dev/planner -0.001 [-0.004, +0.000] 0/1; dev/question +0.000 [+0.000, +0.000] 0/0; heldout/question -0.010 [-0.073, +0.052] 1/2; external/question +0.000 [+0.000, +0.000] 0/0
- emb:qwen3-0.6b: dev/planner +0.009 [+0.000, +0.028] 1/0; dev/question +0.062 [+0.000, +0.188] 1/0; heldout/question +0.010 [-0.062, +0.083] 2/2; external/question +0.000 [+0.000, +0.000] 0/0

Baseline misses (dev/planner evidence < 1; held-out and external top@5 < 1):

- dev/planner q01: evidence 0.24, top@5 0.25, cand 0.72, gold AI Act Annex III(4), AI Act Article 6(2), Omnibus Art. 1(40), AI Act Article 99(4)
- dev/planner q02: evidence 1.00, top@5 0.99, cand 1.00, gold 3 of 8 [AI Act Article 5(1)(a) ...]
- dev/planner q03: evidence 0.74, top@5 0.76, cand 1.00, gold AI Act Article 99(3), AI Act Article 99(6)
- dev/planner q04: evidence 0.98, top@5 0.98, cand 0.99, gold AI Act Article 99(4), Omnibus Art. 1(38)
- dev/planner q05: evidence 0.66, top@5 0.68, cand 0.68, gold Omnibus Art. 1(38)
- dev/planner q06: evidence 0.30, top@5 0.07, cand 0.50, gold AI Act Article 6(1), Omnibus Art. 1(40)
- dev/planner q07: evidence 1.00, top@5 0.63, cand 1.00, gold AI Act Article 4, Omnibus Art. 1(5)
- dev/planner q08: evidence 0.19, top@5 1.00, cand 1.00, gold AI Act Article 111(3)
- dev/planner q09: evidence 0.99, top@5 0.99, cand 1.00, gold AI Act Article 50(1)
- dev/planner q10: evidence 0.74, top@5 0.74, cand 1.00, gold AI Act Annex III(5)(b)
- dev/planner q11: evidence 0.49, top@5 0.49, cand 0.50, gold Omnibus Art. 1(7), Omnibus Art. 1(40)
- dev/planner q12: evidence 0.96, top@5 0.96, cand 1.00, gold AI Act Article 26(2)
- dev/planner q13: evidence 0.99, top@5 0.99, cand 1.00, gold AI Act Article 27(1)
- dev/planner q14: evidence 0.34, top@5 0.87, cand 1.00, gold AI Act Article 50(2), Omnibus Art. 1(39)
- dev/planner q15: evidence 1.00, top@5 1.00, cand 1.00, gold AI Act Article 101(1)
- dev/planner q16: evidence 0.42, top@5 0.60, cand 0.99, gold AI Act Article 99(3), AI Act Article 99(4)
- heldout/question h01: evidence 0.00, top@5 0.00, cand 0.50, gold AI Act Annex III(4)(a), AI Act Article 6(2), Omnibus Art. 1(40)(b)(i), AI Act Article 99(4)(a)
- heldout/question h03: evidence 0.00, top@5 0.50, cand 0.50, gold AI Act Article 99(4)(e), Omnibus Art. 1(38)(c)
- heldout/question h04: evidence 0.00, top@5 0.00, cand 0.00, gold Omnibus Art. 1(40)(b)(ii), AI Act Annex I Section A(11)
- heldout/question h07: evidence 0.00, top@5 0.00, cand 0.00, gold AI Act Article 50(1)
- heldout/question h08: evidence 0.00, top@5 0.00, cand 0.00, gold AI Act Annex III(5)(b)
- heldout/question h09: evidence 0.00, top@5 0.00, cand 1.00, gold AI Act Article 26(2)
- heldout/question h10: evidence 0.50, top@5 0.50, cand 0.50, gold AI Act Article 27(1), AI Act Article 27(2)
- heldout/question h11: evidence 0.00, top@5 0.00, cand 1.00, gold AI Act Article 50(2), Omnibus Art. 1(39)(b)
- heldout/question h16: evidence 0.00, top@5 0.50, cand 0.50, gold AI Act Article 50(3), AI Act Article 50(5)
- heldout/question h19: evidence 0.50, top@5 0.50, cand 1.00, gold AI Act Article 53(1)(c), AI Act Article 53(2)
- heldout/question h26: evidence 0.00, top@5 0.50, cand 1.00, gold AI Act Article 16(c), AI Act Article 26(4)
- heldout/question h28: evidence 0.00, top@5 0.00, cand 0.00, gold AI Act Article 26(7)
- heldout/question h37: evidence 0.00, top@5 0.00, cand 1.00, gold AI Act Article 58(2)(d)
- heldout/question h41: evidence 0.00, top@5 0.00, cand 0.00, gold AI Act Article 113 (second paragraph)
- heldout/question h44: evidence 0.00, top@5 0.50, cand 0.50, gold AI Act Article 99(5), Omnibus Art. 1(38)(c)
- heldout/question h46: evidence 0.00, top@5 0.00, cand 0.00, gold AI Act Article 111(3)
- heldout/question h51: evidence 0.00, top@5 0.25, cand 1.00, gold Omnibus Art. 1(4)(b), inserting AI Act Article 3(14b), Omnibus Art. 1(12)(b), revising AI Act Article 25(4), Omnibus Art. 1(38)(b), AI Act Article 99(4)
- heldout/question h52: evidence 0.00, top@5 0.75, cand 0.75, gold AI Act Article 5(1)(e), AI Act Article 99(3), AI Act Article 99(6), Omnibus Art. 1(38)(c), inserting AI Act Article 99(6a)
- external/question x13: evidence 0.00, top@5 0.00, cand 1.00, gold AI Act Article 70(9), AI Act Article 74(9)
- external/question x14: evidence 0.00, top@5 0.00, cand 0.00, gold Omnibus Art. 1(40)(b)
- external/question x20: evidence 0.00, top@5 0.00, cand 1.00, gold AI Act Article 9(2)
