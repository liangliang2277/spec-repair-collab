## Experiment Summary (Overall)

| Mode | Runs | Visible Pass | Held-out Pass | Avg Latency (s) | Avg Tokens | Est. Cost (USD) | Role Participation* |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `simple_oneshot` | 39 | 36/39 (92.3%) | 36/39 (92.3%) | 13.24 ± 4.18 | 32505.03 ± 8137.78 | $0.01552 | N/A |
| `single` | 39 | 39/39 (100.0%) | 39/39 (100.0%) | 13.73 ± 7.23 | 47683.23 ± 30418.33 | $0.02277 | N/A |
| `spec_repair` | 39 | 39/39 (100.0%) | 39/39 (100.0%) | 35.81 ± 8.79 | 110635.79 ± 37863.32 | $0.05283 | 39/39 (100.0%) |

* `adherent` in the historical JSON records whether the workflow reported all required roles. It does not establish OpenCollab Adherence or read-only isolation. Costs use an assumed 75/25 input/output token split and fixed local prices.

## Per-Task Breakdown

| Task | Mode | Held-out Pass | Mean Latency (s) | Mean Tokens | Mean Repair Rounds |
| --- | --- | ---: | ---: | ---: | ---: |
| `01_interval_scheduler` | `simple_oneshot` | 3/3 | 8.14 ± 2.71 | 23778.33 ± 1675.05 | 0.00 |
| `01_interval_scheduler` | `single` | 3/3 | 7.39 ± 3.80 | 18619.67 ± 12416.49 | 0.00 |
| `01_interval_scheduler` | `spec_repair` | 3/3 | 28.67 ± 3.24 | 81416.33 ± 14947.53 | 0.00 |
| `02_lru_ttl_cache` | `simple_oneshot` | 3/3 | 12.02 ± 2.00 | 29278.00 ± 8715.78 | 0.00 |
| `02_lru_ttl_cache` | `single` | 3/3 | 10.24 ± 3.93 | 35690.33 ± 22662.13 | 0.00 |
| `02_lru_ttl_cache` | `spec_repair` | 3/3 | 30.75 ± 1.94 | 86715.67 ± 1246.22 | 0.00 |
| `03_expr_evaluator` | `simple_oneshot` | 1/3 | 13.80 ± 2.58 | 35984.33 ± 8422.32 | 0.00 |
| `03_expr_evaluator` | `single` | 3/3 | 9.07 ± 1.94 | 24491.00 ± 9645.83 | 0.00 |
| `03_expr_evaluator` | `spec_repair` | 3/3 | 38.48 ± 7.40 | 105108.67 ± 31729.02 | 0.67 |
| `04_mini_orm_query` | `simple_oneshot` | 3/3 | 7.49 ± 1.99 | 24552.67 ± 2881.74 | 0.00 |
| `04_mini_orm_query` | `single` | 3/3 | 4.44 ± 1.37 | 12038.67 ± 26.58 | 0.00 |
| `04_mini_orm_query` | `spec_repair` | 3/3 | 27.15 ± 1.70 | 82518.00 ± 5728.66 | 0.00 |
| `05_rate_limiter` | `simple_oneshot` | 3/3 | 10.45 ± 3.86 | 25432.00 ± 691.81 | 0.00 |
| `05_rate_limiter` | `single` | 3/3 | 7.94 ± 2.42 | 29430.67 ± 12285.17 | 0.00 |
| `05_rate_limiter` | `spec_repair` | 3/3 | 30.40 ± 1.33 | 77592.33 ± 10234.18 | 0.00 |
| `06_dep_resolver` | `simple_oneshot` | 3/3 | 15.39 ± 3.14 | 33805.00 ± 6202.96 | 0.00 |
| `06_dep_resolver` | `single` | 3/3 | 8.17 ± 1.66 | 29331.33 ± 8295.01 | 0.00 |
| `06_dep_resolver` | `spec_repair` | 3/3 | 33.34 ± 3.66 | 85052.00 ± 7224.30 | 0.00 |
| `07_multi_file_billing_ledger` | `simple_oneshot` | 2/3 | 16.09 ± 3.66 | 40041.33 ± 8171.48 | 0.00 |
| `07_multi_file_billing_ledger` | `single` | 3/3 | 11.94 ± 5.72 | 36880.33 ± 13261.31 | 0.00 |
| `07_multi_file_billing_ledger` | `spec_repair` | 3/3 | 27.40 ± 2.65 | 97338.33 ± 20673.07 | 0.33 |
| `08_multi_file_workflow_dag` | `simple_oneshot` | 3/3 | 17.74 ± 4.35 | 36516.00 ± 7815.20 | 0.00 |
| `08_multi_file_workflow_dag` | `single` | 3/3 | 13.82 ± 2.04 | 55202.00 ± 15949.58 | 0.00 |
| `08_multi_file_workflow_dag` | `spec_repair` | 3/3 | 29.58 ± 1.96 | 85002.00 ± 4527.23 | 0.00 |
| `09_symptom_auth_session` | `simple_oneshot` | 3/3 | 15.31 ± 5.77 | 44865.67 ± 4042.11 | 0.00 |
| `09_symptom_auth_session` | `single` | 3/3 | 20.89 ± 2.93 | 86844.33 ± 19714.60 | 0.00 |
| `09_symptom_auth_session` | `spec_repair` | 3/3 | 30.39 ± 3.00 | 85062.00 ± 1102.93 | 0.00 |
| `10_symptom_order_book` | `simple_oneshot` | 3/3 | 12.79 ± 3.57 | 38391.33 ± 4491.52 | 0.00 |
| `10_symptom_order_book` | `single` | 3/3 | 26.26 ± 1.75 | 101748.67 ± 26303.90 | 0.00 |
| `10_symptom_order_book` | `spec_repair` | 3/3 | 49.17 ± 1.56 | 159387.00 ± 3263.61 | 0.00 |
| `11_symptom_config_loader` | `simple_oneshot` | 3/3 | 10.84 ± 1.35 | 36024.67 ± 6636.22 | 0.00 |
| `11_symptom_config_loader` | `single` | 3/3 | 21.28 ± 3.13 | 76579.00 ± 14466.89 | 0.00 |
| `11_symptom_config_loader` | `spec_repair` | 3/3 | 44.36 ± 1.60 | 160792.33 ± 914.16 | 0.00 |
| `12_url_ssrf_validator` | `simple_oneshot` | 3/3 | 15.78 ± 2.76 | 28405.33 ± 4018.18 | 0.00 |
| `12_url_ssrf_validator` | `single` | 3/3 | 22.06 ± 5.93 | 72434.33 ± 21846.42 | 0.00 |
| `12_url_ssrf_validator` | `spec_repair` | 3/3 | 48.45 ± 4.86 | 166849.00 ± 22997.13 | 0.33 |
| `13_csv_formula_exporter` | `simple_oneshot` | 3/3 | 16.29 ± 2.32 | 25490.67 ± 2865.57 | 0.00 |
| `13_csv_formula_exporter` | `single` | 3/3 | 15.01 ± 2.82 | 40591.67 ± 3218.14 | 0.00 |
| `13_csv_formula_exporter` | `spec_repair` | 3/3 | 47.39 ± 3.60 | 165431.67 ± 4859.78 | 0.00 |
