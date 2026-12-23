Labels: llm (gemini-3.5-flash) on 118 functions, 10 judged suitable. Scores show **agreement with an LLM, not accuracy**. Each repository was predicted by a model trained only on the others.

| Method | Precision | Recall | F1 | TP / FP / FN / TN |
|---|---:|---:|---:|---|
| Rules (score >= 4) | 0.013 | 0.027 | 0.018 | 3 / 50 / 7 / 58 |
| Logistic regression | 0.033 | 0.089 | 0.048 | 4 / 30 / 6 / 78 |
| Random forest | 0.0 | 0.0 | 0.0 | 0 / 2 / 10 / 106 |

Model: trained but NOT used: F1 0.048 (needs at least 0.5 and better than the rules).
