Rules before and after the messy-text signal, on the same labelled functions.

People: only 3 labels, too few to score.

Labels: Gemini, 118 functions, 10 suitable.

| Rules | Precision | Recall | F1 | TP / FP / FN / TN |
|---|---:|---:|---:|---|
| Before | 0.013 | 0.027 | 0.018 | 3 / 50 / 7 / 58 |
| After | 0.039 | 0.09 | 0.055 | 5 / 52 / 5 / 56 |

| Repository | Candidates before | Candidates after |
|---|---:|---:|
| dgtlmoon/changedetection.io | 100 | 111 |
| django-helpdesk/django-helpdesk | 11 | 17 |
| documenso/documenso | 346 | 362 |
| frappe/helpdesk | 19 | 23 |
| httpie/cli | 7 | 9 |
| invoice-x/invoice2data | 5 | 14 |
| mealie-recipes/mealie | 102 | 114 |
| paperless-ngx/paperless-ngx | 61 | 77 |
| spring-projects/spring-petclinic | 1 | 1 |

The signal was designed after reading the functions Gemini liked in this same sample, so the improvement is
optimistic. A fair test needs functions labelled after the rule was fixed.
