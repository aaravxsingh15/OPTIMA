# Methodology

## Time

Events are ordered by start within each case.

- **Waiting** before an event = max(0, start - latest end of all earlier events in the case)
- **Active time** of a case = length of the union of its event intervals, so overlaps count once
- **Cycle time** = last end - first start = active time + waiting

All times are elapsed calendar hours. The directly-follows graph links each event to the next one to start, so parallel activities can appear in either order.

## Rework

If `rework_flag` is supplied, it defines rework. Otherwise any second or later occurrence of an activity in a case counts.

## Bottleneck score

Nine metrics are min-max normalised across activities, multiplied by weights that sum to 100%, and added.

| Metric | Default weight |
|---|---|
| Median waiting time | 20% |
| 95th percentile waiting time | 15% |
| Average queue (total waiting / observation window) | 15% |
| Median processing duration | 10% |
| Utilisation of the people doing it | 10% |
| Rework share | 10% |
| Share of cases where it contributes most time (critical-path proxy) | 10% |
| SLA breach rate of cases passing through | 5% |
| Events per case | 5% |

High starts at 60 and medium at 35. Activities with fewer than 10 events are not rated. Metrics missing from the data are removed and the weights rescaled. The score ranks activities within one process; it cannot compare processes and does not prove cause.

## Cost

Event cost = `processing_cost`, or `hourly_resource_cost` x duration where it is missing. The two are never added. Waiting has no cost unless you enter a rate. Unused capacity is shown as opportunity value, outside direct cost.

- Net annual benefit = annual savings - recurring cost
- First-year net benefit = net annual benefit - one-time cost
- ROI (first year) = first-year net benefit / (one-time + recurring cost). Undefined without an investment.
- Payback = one-time cost / net annual benefit. "Not repaid" if the benefit is zero or negative.

## Anomaly detection

Isolation Forest (150 trees, fixed seed) on robust z-scores of log duration, waiting, cost and resource consumption, computed within each activity. Each flag lists the values that differ most from the activity's median. The number of flags follows the contamination setting. It is not an estimate of how many real problems exist. At least 200 events are required.

## Prediction

Each completed event gives one sample: the case as it looked at that moment. Features include elapsed time, events and repeats so far, last activity, SLA budget left, case attributes, calendar and number of open cases.

- **Leakage control**: only completed events are used. A test alters everything after a moment and checks that its features stay the same.
- **Split**: training cases ended before the cut-off and test cases started after it. Cases spanning the cut-off are dropped. Because only finished cases are used for training, the longest cases near the cut-off are slightly under-represented.
- **Models**: Random Forest regressor and classifier (100 trees, at least 8 samples per leaf).
- **Baselines**: training mean, mean by last activity, majority class.
- **Breach model**: evaluated only while the SLA has not yet been breached, since later the answer is known.
- **Refusal**: no training below 200 cases, 40 test cases or 20 breaching training cases.
- **Confidence**: remaining time is "good" with at least 15% lower error than the best baseline and R² of 0.5. The breach model needs ROC-AUC of 0.8 and F1 of 0.6.

## Optimisation

```
minimise    sum_d c_d*H*n_d + sum_d m*c_d*o_d
subject to  sum_d e_da*x_da >= demand_a * growth        every activity
            sum_a x_da <= u*H*n_d + o_d                 SLA capacity headroom
            o_d <= p*H*n_d                              overtime limit
            min_d <= n_d <= max_d, n_d integer          staffing
            total cost <= budget                        optional
```

`x` is hours, `n` headcount, `o` overtime, `e` efficiency, `H` hours per person in the period and `u` the target utilisation. Solved by HiGHS through `scipy.optimize.milp`. "Optimal" is shown only when the solver proves it. Infeasible and unbounded problems return no allocation. The model looks at totals for the period, so short peaks inside it are not captured.

## Simulation

The model compares "do nothing" with the scenario at the same volume and pay rates. Savings come from automation, shorter processing and less rework, then are multiplied by the realised share. Conservative and optimistic scenarios use the low and high ends of your ranges. Monte Carlo draws each uncertain input independently (triangular, normal, uniform, lognormal or fixed) with a fixed seed. Real inputs may be correlated, which would widen the range.

## Recommendations

Rules fire on measured thresholds. Saving = annualised addressable direct cost x reduction assumption x realised share. Spend already addressed by one recommendation is removed before the next one is calculated. The default percentages (for example 40% automation of approval steps, 50% realised) are illustrative, not benchmarks. Edit them on the Recommendations page. Implementation costs are never assumed.

## Synthetic data

`backend/datasets/generate_datasets.py` simulates cases arriving through 2024 and queueing for a limited number of employees on a working calendar. It adds lognormal durations, parallel steps, rework loops, monthly demand changes and about 1.2% injected anomalies, recorded in `datasets/ground_truth/`. Seeds are fixed. Because the data is simulated, model accuracy on it says little about accuracy on real logs.
