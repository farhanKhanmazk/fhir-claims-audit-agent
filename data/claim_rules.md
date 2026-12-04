> These rules are illustrative and invented for demo purposes. They do not reflect the policy of any real payer, regulator or jurisdiction.

# Rule CLM-001: Prior Authorization for High-Cost Line Items
Severity: HIGH. Any claim item with `net.value` greater than 1000 must be covered by a prior-authorization reference. The reference is read from `insurance.preAuthRef` (which covers every item on the claim) or from an `item.extension` whose url is `http://example.org/fhir/StructureDefinition/prior-authorization-ref` (`valueString`). Extensions with any other url do not count. The reference must match the pattern `PA-DEMO-` followed by six digits (for example `PA-DEMO-000123`). A missing or malformed reference is reported with rejection code `PA-001`.

# Rule CLM-002: Provider and Insurer Identification
Severity: HIGH. The claim must identify both the billing provider and the insurer. `provider.identifier.value` and `insurer.identifier.value` must both be present and non-empty. A missing provider or insurer identifier is reported with rejection code `ID-002`.

# Rule CLM-003: Diagnosis Required
Severity: HIGH. Every claim must contain at least one entry in `diagnosis`, and each entry must have a `sequence` and a `diagnosisCodeableConcept.coding.code`. A claim with no coded diagnosis is reported with rejection code `DX-003`.

# Rule CLM-004: Line Item Net Amount Arithmetic
Severity: MEDIUM. For every claim item, `net.value` must equal `quantity.value` multiplied by `unitPrice.value` (and by `factor` when a factor is present), within a tolerance of 0.01. A line whose net amount does not match is reported with rejection code `AMT-004`. The corrective patch should set `net.value` to the recalculated amount.

# Rule CLM-005: Claim Total Consistency
Severity: MEDIUM. When `total.value` is present it must equal the sum of `net.value` across all claim items, within a tolerance of 0.01. A mismatched claim total is reported with rejection code `AMT-005`.

# Rule CLM-006: Service Dates Within Billable Period
Severity: MEDIUM. Each item's `servicedDate` must fall on or between `billablePeriod.start` and `billablePeriod.end`. The billable period end must not be earlier than its start. A service date outside the billable period is reported with rejection code `DT-006`.

# Rule CLM-007: Duplicate Line Items
Severity: MEDIUM. Two or more claim items with the same `productOrService.coding.code`, the same `servicedDate` and the same `unitPrice.value` are treated as probable duplicates. Each duplicate after the first is reported with rejection code `DUP-007`, and the corrective patch should remove it or merge it by increasing `quantity.value`.

# Rule CLM-008: Diagnosis Must Support the Procedure Category
Severity: MEDIUM. Every claim item must reference at least one existing `diagnosis.sequence` through `item.diagnosisSequence`. Imaging procedures (codes starting with `IMG-`) cannot be supported only by a general examination diagnosis (ICD-10 codes starting with `Z00`). An unsupported procedure is reported with rejection code `DX-008`.

# Rule CLM-009: Currency Present and Consistent
Severity: LOW. Every monetary amount on the claim (`item.unitPrice`, `item.net` and `total`) must include a `currency`, and all amounts on a single claim must use the same currency. A missing or mixed currency is reported with rejection code `CUR-009`.

# Rule CLM-010: Line Item Sequence Numbers
Severity: LOW. Each claim item must have a positive integer `sequence`, and sequences must be unique within the claim. A missing, zero or repeated item sequence is reported with rejection code `SEQ-010`.
