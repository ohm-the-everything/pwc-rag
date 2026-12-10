| arm | floor | dev/planner writer / passages / kchars | dev/planner top@5 / evid / cand | dev/question top@5 / evid / cand | heldout/question top@5 / evid / cand | external/question top@5 / evid / cand |
|---|---|---|---|---|---|---|
| baseline | 1.00 | 0.660 / 5.0 / 5.3 | 0.741 / 0.673 / 0.897 | 0.594 / 0.500 / 0.797 | 0.708 / 0.333 / 0.818 | 0.850 / 0.850 / 0.950 |
| floor:0.5 | 0.50 | 0.724 / 5.2 / 5.5 | 0.741 / 0.737 / 0.897 | 0.594 / 0.531 / 0.797 | 0.708 / 0.354 / 0.818 | 0.850 / 0.850 / 0.950 |
| floor:0 | 0.00 | 0.724 / 5.4 / 5.7 | 0.741 / 0.737 / 0.897 | 0.594 / 0.531 / 0.797 | 0.708 / 0.354 / 0.818 | 0.850 / 0.850 / 0.950 |
| floor:-2 | -2.00 | 0.747 / 5.8 / 6.2 | 0.741 / 0.760 / 0.897 | 0.594 / 0.625 / 0.797 | 0.708 / 0.531 / 0.818 | 0.850 / 0.850 / 0.950 |
| floor:off | -inf | 0.765 / 5.9 / 6.3 | 0.741 / 0.778 / 0.897 | 0.594 / 0.656 / 0.797 | 0.708 / 0.734 / 0.818 | 0.850 / 0.850 / 0.950 |
| rr:minilm-l12+floor:off | -inf | 0.776 / 5.9 / 6.4 | 0.752 / 0.791 / 0.897 | 0.656 / 0.719 / 0.797 | 0.745 / 0.771 / 0.818 | 0.875 / 0.875 / 0.950 |

Paired vs baseline (mean delta [95% bootstrap CI], wins/losses over questions;
evidence on dev/planner, top@5 elsewhere):

- floor:0.5: dev/planner +0.063 [+0.000, +0.169] 3/0; dev/question +0.000 [+0.000, +0.000] 0/0; heldout/question +0.000 [+0.000, +0.000] 0/0; external/question +0.000 [+0.000, +0.000] 0/0
- floor:0: dev/planner +0.063 [+0.001, +0.170] 4/0; dev/question +0.000 [+0.000, +0.000] 0/0; heldout/question +0.000 [+0.000, +0.000] 0/0; external/question +0.000 [+0.000, +0.000] 0/0
- floor:-2: dev/planner +0.086 [+0.004, +0.208] 5/0; dev/question +0.000 [+0.000, +0.000] 0/0; heldout/question +0.000 [+0.000, +0.000] 0/0; external/question +0.000 [+0.000, +0.000] 0/0
- floor:off: dev/planner +0.104 [+0.010, +0.231] 8/0; dev/question +0.000 [+0.000, +0.000] 0/0; heldout/question +0.000 [+0.000, +0.000] 0/0; external/question +0.000 [+0.000, +0.000] 0/0
- rr:minilm-l12+floor:off: dev/planner +0.118 [+0.027, +0.241] 8/1; dev/question +0.062 [+0.000, +0.188] 1/0; heldout/question +0.036 [-0.010, +0.104] 2/1; external/question +0.025 [+0.000, +0.075] 1/0

Baseline misses (dev/planner evidence < 1; held-out and external top@5 < 1):

- dev/planner q01: evidence 0.24, top@5 0.24, cand 0.70, gold AI Act Annex III(4), AI Act Article 6(2), Omnibus Art. 1(40), AI Act Article 99(4)
- dev/planner q03: evidence 0.65, top@5 0.69, cand 1.00, gold AI Act Article 99(3), AI Act Article 99(6)
- dev/planner q04: evidence 0.97, top@5 0.98, cand 0.98, gold AI Act Article 99(4), Omnibus Art. 1(38)
- dev/planner q05: evidence 0.65, top@5 0.68, cand 0.69, gold Omnibus Art. 1(38)
- dev/planner q06: evidence 0.32, top@5 0.11, cand 0.50, gold AI Act Article 6(1), Omnibus Art. 1(40)
- dev/planner q08: evidence 0.20, top@5 1.00, cand 1.00, gold AI Act Article 111(3)
- dev/planner q09: evidence 0.98, top@5 0.98, cand 1.00, gold AI Act Article 50(1)
- dev/planner q10: evidence 0.67, top@5 0.67, cand 1.00, gold AI Act Annex III(5)(b)
- dev/planner q11: evidence 0.49, top@5 0.49, cand 0.50, gold Omnibus Art. 1(7), Omnibus Art. 1(40)
- dev/planner q12: evidence 0.93, top@5 0.93, cand 1.00, gold AI Act Article 26(2)
- dev/planner q13: evidence 0.98, top@5 0.98, cand 1.00, gold AI Act Article 27(1)
- dev/planner q14: evidence 0.30, top@5 0.85, cand 1.00, gold AI Act Article 50(2), Omnibus Art. 1(39)
- dev/planner q16: evidence 0.42, top@5 0.62, cand 0.98, gold AI Act Article 99(3), AI Act Article 99(4)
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
