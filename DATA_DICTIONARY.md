# Data dictionary

One row per executed activity. Formats: CSV or XLSX (first sheet), up to 4 MB and 60,000 rows on the hosted version.

| Field | Required | Description |
|---|---|---|
| `case_id` | yes | Identifier of a process instance (required). Whitespace/case variants are normalised and reported. |
| `activity` | yes | Name of the executed activity (required). |
| `start_timestamp` | yes | When the activity started (required). Naive values are treated as UTC. |
| `end_timestamp` | yes | When the activity ended (required). Must not precede the start. |
| `department` | no | Organisational unit performing the activity. |
| `employee_id` | no | Person performing the activity (used for headcount and utilisation). |
| `resource_id` | no | System/machine used (informational). |
| `processing_cost` | no | All-in direct cost of the event in the chosen currency (not added to hourly cost x duration). |
| `hourly_resource_cost` | no | Resource cost per hour; used for capacity and optimisation, and for cost when processing_cost is absent. |
| `priority` | no | Case priority label. |
| `status` | no | Case outcome/state label. |
| `sla_hours` | no | Maximum allowed case cycle time in hours (case-level; first value per case is used). |
| `transaction_value` | no | Business value of the case (informational). |
| `rework_flag` | no | True if the event is rework. If absent, rework is derived from repeated activities within a case. |
| `customer_segment` | no | Customer/product segment label. |
| `duration_h` | derived | DERIVED: (end_timestamp - start_timestamp) in hours. |

## Accepted values

- Timestamps: ISO 8601 is recommended, for example `2024-03-01 09:00:00` or `2024-03-01T09:00:00+05:30`. Values without an offset are read as UTC. Write day-first dates in ISO form to avoid misreading.
- `rework_flag`: true/false, yes/no, 1/0.
- Amounts: plain numbers in one currency. No conversion is applied.

## What is excluded

Rows without a case, activity or valid start and end; rows that end before they start; exact duplicates. Each exclusion is counted in the data quality report. Nothing is repaired or imputed.

## What needs which field

| Feature | Fields |
|---|---|
| Process map, variants, waiting | the four required fields |
| SLA compliance, breach prediction | `sla_hours` |
| Cost, savings, scenarios | `processing_cost` or `hourly_resource_cost` |
| Utilisation | `employee_id` or `resource_id` |
| Resource optimisation | `department`, `employee_id` or `resource_id`, `hourly_resource_cost` |
