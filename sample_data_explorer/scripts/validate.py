"""Check the five CSVs against the rules in VEST Schema 0.5. Reads only the CSVs. Usage: python3 scripts/validate.py"""
import csv, json, sys
from collections import defaultdict, Counter
from pathlib import Path
ROOT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[2]      # the repository, or a folder laid out the same way
P, SUPPORT = ROOT / "sample_data", ROOT / "sample_data_explorer" / "supporting_data"
C, T, K, O, V = ([{k: v or None for k, v in r.items()} for r in csv.DictReader(open(P / f"{n}.csv", encoding="utf-8"))]
                 for n in ("CostAndUsage", "Telemetry", "Task", "Outcome", "Value"))
OBJECTIVE = {r["ObjectiveId"]: r for r in csv.DictReader(open(SUPPORT / "Objective.csv", encoding="utf-8"))}      # a helper, not a VEST dataset
REDUCE = ("Minutes", "Hours", "Agent Contacts", "Downtime Hours")
n = lambda v: float(v or 0); bad = []; count = 0
ASOF = "2026-12-21T00:00:00Z"
def check(name, fails):
    global count; count += 1; fails = list(fails)
    print(("PASS " if not fails else "FAIL ") + name + (f"  {len(fails)}, e.g. {fails[0]}" if fails else "")); bad.extend(fails[:1])
near = lambda a, b, tol=.011: abs(a - b) <= tol
RES = {"UNLINKED", "NON_PRODUCTION_OVERHEAD"}
def dup(rows, *cols): return [k for k, v in Counter(tuple(r[c] for c in cols) for r in rows).items() if v > 1]

NN = [("CostAndUsage", C, "ServiceProviderName BillingAccountId ServiceName ChargePeriodStart ChargePeriodEnd ChargeCategory BillingCurrency BilledCost EffectiveCost"),
 ("Telemetry", T, "TaskId OutcomeId WorkloadId ServiceProviderName BillingAccountId TelemetryPeriodStart TelemetryPeriodEnd ActivityWeight"),
 ("Task", K, "TaskId OutcomeId WorkloadId TaskPeriodStart TaskPeriodEnd TaskReportedDateTime TaskUpdatedDateTime TaskType TaskQualityBarMet TaskUnit AttemptedTaskCount QualifiedTaskCount ObservedTaskQuantity TaskFrictionQuantity TaskReworkPenaltyQuantity"),
 ("Outcome", O, "OutcomeId WorkloadId OutcomeEntryNumber OutcomePeriodStart OutcomePeriodEnd OutcomeStatus OutcomeReportedDateTime OutcomeUpdatedDateTime OutcomeType OutcomeQualityBarMet OutcomeUnit AttemptedOutcomeCount QualifiedOutcomeCount ObservedOutcomeQuantity OutcomeFrictionQuantity OutcomeReworkPenaltyQuantity NetOutcomeQuantity"),
 ("Value", V, "WorkloadId OutcomeId ValueClaimId ValuePeriodStart ValuePeriodEnd ValueStatus ValueReportedDateTime ValueUpdatedDateTime StakeholderRole ValueCategory ConversionMultiplier ValueUnit")]
for name, rows, cols in NN: check(f"{name}: required columns are filled", (c for r in rows for c in cols.split() if r[c] is None))
check("Telemetry: key is unique", dup(T, "ServiceProviderName", "SubAccountId", "BillingAccountId", "ServiceName", "ResourceId", "ModelId", "WorkloadId", "TaskId", "TelemetryPeriodStart"))
check("Task: key is unique", dup(K, "WorkloadId", "TaskId")); check("Outcome: key is unique", dup(O, "WorkloadId", "OutcomeId", "OutcomeEntryNumber"))
check("Value: key is unique", dup(V, "ValueClaimId"))

def scope(r, model): return (r["ServiceProviderName"], r["ResourceId"]) if r["ResourceId"] else (r["ServiceProviderName"], r["SubAccountId"] or r["BillingAccountId"], r["ServiceName"], model)
cost, wt, weights = defaultdict(float), defaultdict(float), []
for r in C: cost[scope(r, json.loads(r["SkuPriceDetails"]).get("ModelId")), r["ChargePeriodStart"]] += n(r["EffectiveCost"])
for r in T: wt[scope(r, r["ModelId"]), r["TelemetryPeriodStart"]] += n(r["ActivityWeight"])
check("Every charge scope and day has telemetry, and the reverse", set(cost) ^ set(wt))
alloc = sum(cost[k] * n(r["ActivityWeight"]) / wt[k] for r in T for k in [(scope(r, r["ModelId"]), r["TelemetryPeriodStart"])])
check("Allocated cost equals billed cost", [] if near(alloc, sum(cost.values()), 1e-6) else [(alloc, sum(cost.values()))])
check("CostAndUsage: price times quantity equals cost", (r["SkuId"] for r in C if not near(n(r["PricingQuantity"]) * n(r["ListUnitPrice"]), n(r["EffectiveCost"]), 1e-8)))
check("Telemetry: cache tokens are within input tokens", (r["TaskId"] for r in T if n(r["CacheReadTokenCount"]) + n(r["CacheWriteTokenCount"]) > n(r["InputTokenCount"])))
check("Telemetry: ActivityUnit is set with ActivityQuantity", (r["TaskId"] for r in T if (r["ActivityQuantity"] is None) != (r["ActivityUnit"] is None)))

tk = {(r["WorkloadId"], r["TaskId"]): r for r in K}; oe = defaultdict(list)
for r in O: oe[r["WorkloadId"], r["OutcomeId"]].append(r)
orphans = {(r["WorkloadId"], r["TaskId"]) for r in T if r["TaskId"] not in RES} - set(tk)
check("Telemetry: only the five running tasks match no Task", [] if len(orphans) == 5 else [orphans])
check("Telemetry: OutcomeId agrees with its Task", (r["TaskId"] for r in T if (t := tk.get((r["WorkloadId"], r["TaskId"]))) and t["OutcomeId"] != r["OutcomeId"]))
groups = {(r["WorkloadId"], r["ParentTaskId"]) for r in K if r["ParentTaskId"]}
check("Task: every task has telemetry, parent tasks aside", (k for k in tk if k not in groups and k not in {(r["WorkloadId"], r["TaskId"]) for r in T}))
check("Task: telemetry days fall inside the task period", (r["TaskId"] for r in T if (t := tk.get((r["WorkloadId"], r["TaskId"]))) and not (t["TaskPeriodStart"][:10] <= r["TelemetryPeriodStart"][:10] <= t["TaskPeriodEnd"][:10])))
check("Task: OutcomeId exists", (r["TaskId"] for r in K if (r["WorkloadId"], r["OutcomeId"]) not in oe))
check("Task: ParentTaskId exists in the same workload", (r["TaskId"] for r in K if r["ParentTaskId"] and (r["WorkloadId"], r["ParentTaskId"]) not in tk))
check("Task: UpstreamOutcomeId exists and came first", (r["TaskId"] for r in K if r["UpstreamOutcomeId"] and not any(o["OutcomeId"] == r["UpstreamOutcomeId"] and o["OutcomePeriodEnd"] <= r["TaskPeriodStart"] for o in O)))
check("Outcome: each OutcomeId belongs to one workload", (i for i in {r["OutcomeId"] for r in O} - {"UNLINKED"} if len({r["WorkloadId"] for r in O if r["OutcomeId"] == i}) > 1))
credit = Counter(r["ParentTaskId"] or r["TaskId"] for r in K if r["WorkloadId"] == "support_bot" and n(r["BaselineTaskQuantity"]) > 0)
check("Task: a retried support ticket credits one baseline", (i for i, c in credit.items() if c > 1))
based = {(r["WorkloadId"], r["TaskId"]) for r in K if n(r["BaselineTaskQuantity"]) > 0}
check("Task: a parent and its children never both carry a baseline", (r["TaskId"] for r in K if r["ParentTaskId"] and (r["WorkloadId"], r["TaskId"]) in based and (r["WorkloadId"], r["ParentTaskId"]) in based))
check("UNLINKED rows use UNLINKED for type and unit", (r["WorkloadId"] for p, rows in (("Task", K), ("Outcome", O)) for r in rows if r[p + "Id"] == "UNLINKED" and (r[p + "Type"], r[p + "Unit"]) != ("UNLINKED", "UNLINKED")))
check("Outcome: every outcome has a task", (k for k in oe if k not in {(r["WorkloadId"], r["OutcomeId"]) for r in K}))
for name, rows, p in (("Task", K, "Task"), ("Outcome", O, "Outcome")):
    b, ob, f, w, nt = (f"Baseline{p}Quantity", f"Observed{p}Quantity", f"{p}FrictionQuantity", f"{p}ReworkPenaltyQuantity", f"Net{p}Quantity")
    less = lambda r: r[p + "Unit"] in REDUCE
    want = lambda r: None if less(r) and r[b] is None else (n(r[b]) - n(r[ob]) if less(r) else n(r[ob])) - n(r[f]) - n(r[w])
    check(f"{name}: net quantity follows the stated rule", (r[p + "Id"] for r in rows if (want(r) is None) != (r[nt] is None) or (want(r) is not None and not near(want(r), n(r[nt])))))
    check(f"{name}: counts carry no baseline" + (", and something to reduce always has one" if p == "Outcome" else ""), (r[p + "Id"] for r in rows if r[p + "Id"] != "UNLINKED" and ((not less(r) and r[b] is not None) or (p == "Outcome" and less(r) and r[b] is None))))
    check(f"{name}: period, reported, and updated are in order", (r[p + "Id"] for r in rows if not (r[p + "PeriodStart"] < r[p + "PeriodEnd"] and r[p + "ReportedDateTime"] <= r[p + "UpdatedDateTime"] <= ASOF)))
    u = [r for r in rows if r[p + "Id"] == "UNLINKED"]
    check(f"{name}: UNLINKED rows hold the set values", (r["WorkloadId"] for r in u if r[p + "QualityBarMet"] != "FALSE" or any(n(r[c]) for c in (f"Attempted{p}Count", f"Qualified{p}Count", b, ob, f, w, nt))))
check("Outcome: confirmation columns match the status", (r["OutcomeId"] for r in O if (r["OutcomeStatus"] == "Confirmed") != all(r[c] for c in ("OutcomeConfirmedDateTime", "OutcomeConfirmedById", "OutcomeConfirmedByRole"))))
check("Outcome: a due date on every original entry, and never on an amendment or UNLINKED", (r["OutcomeId"] for r in O if (r["OutcomeConfirmationDueDateTime"] is not None) != (r["OutcomeEntryNumber"] == "1" and r["OutcomeId"] != "UNLINKED")))
check("Outcome: due after the period ends, and never confirmed before it is due", (r["OutcomeId"] for r in O if r["OutcomeConfirmationDueDateTime"] and not (r["OutcomePeriodEnd"] < r["OutcomeConfirmationDueDateTime"] <= (r["OutcomeConfirmedDateTime"] or "9"))))
check("Outcome: no agent confirms its own work", (r["OutcomeId"] for r in O if r["OutcomeConfirmedByRole"] == "Agent"))
check("Outcome: amendments follow a confirmed entry 1", (k for k, e in oe.items() if [int(x["OutcomeEntryNumber"]) for x in e] != list(range(1, len(e) + 1)) or (len(e) > 1 and e[0]["OutcomeStatus"] != "Confirmed")))
check("Outcome: ObjectiveId exists in the Objective list and is the same on every entry", (r["OutcomeId"] for r in O if (r["ObjectiveId"] and r["ObjectiveId"] not in OBJECTIVE) or r["ObjectiveId"] != oe[r["WorkloadId"], r["OutcomeId"]][0]["ObjectiveId"]))
check("Outcome: planned results are recorded before the work starts", (r["OutcomeId"] for r in O if r["OutcomeEntryNumber"] == "1" and r["OutcomeId"] != "UNLINKED" and r["OutcomeType"] != "Breach Contained" and r["OutcomeReportedDateTime"] >= r["OutcomePeriodStart"]))
check("Outcome: few enough for people to judge each one", [] if len(oe) <= 30 else [len(oe)])
check("Outcome: WorkloadName is constant", [w for w in {r["WorkloadId"] for r in O} if len({r["WorkloadName"] for r in O if r["WorkloadId"] == w}) > 1])
for r in O:
    if r["OutcomeUnit"] == "Hours" and r["WorkloadId"] in ("contract_review",) and r["OutcomeEntryNumber"] == "1" and r["OutcomeId"] != "UNLINKED":
        ks = [k for k in K if (k["WorkloadId"], k["OutcomeId"]) == (r["WorkloadId"], r["OutcomeId"])]
        if not near(sum(n(k["TaskFrictionQuantity"]) for k in ks), n(r["OutcomeFrictionQuantity"])): bad.append(r["OutcomeId"]); print("FAIL friction roll-up", r["OutcomeId"])

adj = lambda r: r["OriginalValueClaimId"] is not None
ids = {r["ValueClaimId"]: r for r in V}
check("Value: OutcomeId exists", (r["ValueClaimId"] for r in V if (r["WorkloadId"], r["OutcomeId"]) not in oe))
check("Value: Booked claims carry every required column", (r["ValueClaimId"] for r in V if r["ValueStatus"] == "Booked" and not all(r[c] for c in ("ValueReportedById", "ValueAttestedDateTime", "ValueAttestedById", "ValueAttestedByRole", "ValueOutcomeCutoffDateTime", "ValueBookedDestination", "EvidenceSystemName", "EvidenceId"))))
check("Value: nobody attests a claim they reported or own", (r["ValueClaimId"] for r in V if r["ValueAttestedById"] and (r["ValueAttestedById"] == r["ValueReportedById"] or r["ValueAttestedByRole"] == r["StakeholderRole"])))
check("Value: pending outcomes have no RealizedValue; confirmed ones do", (r["ValueClaimId"] for r in V if (oe[r["WorkloadId"], r["OutcomeId"]][0]["OutcomeStatus"] == "Confirmed") != (r["RealizedValue"] is not None)))
check("Value: RealizedValue is net outcome at the cutoff times the multiplier", (r["ValueClaimId"] for r in V if r["RealizedValue"] is not None and not adj(r) and not near(
    sum(n(o["NetOutcomeQuantity"]) for o in oe[r["WorkloadId"], r["OutcomeId"]] if o["OutcomeUpdatedDateTime"] <= r["ValueOutcomeCutoffDateTime"]) * n(r["ConversionMultiplier"]), n(r["RealizedValue"]))))
check("Value: every adjusting claim names an original claim", (r["ValueClaimId"] for r in V if adj(r) and (r["OriginalValueClaimId"] not in ids or adj(ids[r["OriginalValueClaimId"]]))))
check("Value: an adjusting claim matches the claim it adjusts", (r["ValueClaimId"] for r in V if adj(r) and any(r[c] != ids[r["OriginalValueClaimId"]][c] for c in ("WorkloadId", "OutcomeId", "StakeholderRole", "ValueCategory", "ValueUnit"))))
check("Value: timestamps are in order and before the snapshot", (r["ValueClaimId"] for r in V if not (r["ValueReportedDateTime"] <= r["ValueUpdatedDateTime"] <= ASOF and (r["ValueAttestedDateTime"] or r["ValueReportedDateTime"]) >= r["ValueReportedDateTime"])))
check("Value: catalog_enrichment has no claim", (r["ValueClaimId"] for r in V if r["WorkloadId"] == "catalog_enrichment"))
check("No personal data: no @ anywhere", (r for rows in (C, T, K, O, V) for r in rows if any("@" in (v or "") for v in r.values())))
br=[t for t in K if "PolicyBreach" in (t["TaskMetrics"] or "")]
check("Policy breaches fail their gate", (t["TaskId"] for t in br if t["TaskQualityBarMet"] != "FALSE"))
print(f"\n{count} checks, {len(bad)} failed; {len(br)} policy breaches; billed {sum(cost.values()):.2f} USD"); sys.exit(bool(bad))
