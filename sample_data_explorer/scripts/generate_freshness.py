"""Writes freshness/: when each source delivers, and a few deliberate gaps. The five VEST datasets are read for layout only and never changed."""
import csv, json, random, sys
from datetime import datetime, timedelta
from pathlib import Path
ROOT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[2]      # the repository, or a folder laid out the same way
HERE, OUT = ROOT / "sample_data", ROOT / "sample_data_explorer" / "supporting_data" / "freshness"; OUT.mkdir(parents=True, exist_ok=True)
R = random.Random(20261224); D = lambda m, d, h=0: datetime(2026, m, d, h); Z = lambda t: t.strftime("%Y-%m-%dT%H:%M:%SZ")
def save(name, cols, rows):
    with open(OUT / name, "w", newline="") as f:
        w = csv.DictWriter(f, cols, lineterminator="\n"); w.writeheader(); w.writerows(rows)

# Hours are counted from the end of the period the row covers. All of them are made up; replace them with what you observe.
save("SourceSchedule.csv", ["Dataset", "ServiceProviderName", "FirstDeliveryHours", "FirstDeliveryShare", "FinalDeliveryHours", "CutoffDays", "Notes"], [
    dict(Dataset="CostAndUsage", ServiceProviderName="Anthropic", FirstDeliveryHours=30, FirstDeliveryShare=0.92, FinalDeliveryHours=54, CutoffDays=3, Notes="First file is short of the last hours; the next one replaces it"),
    dict(Dataset="CostAndUsage", ServiceProviderName="AWS", FirstDeliveryHours=54, FirstDeliveryShare=0.95, FinalDeliveryHours=102, CutoffDays=5, Notes="Runs two days behind, then settles"),
    dict(Dataset="Telemetry", ServiceProviderName="", FirstDeliveryHours=0.1, FirstDeliveryShare=1, FinalDeliveryHours=0.1, CutoffDays=1, Notes="Minutes after the period ends")])
save("LateTelemetry.csv", ["WorkloadId", "PeriodFrom", "PeriodTo", "DeliveredDateTime", "Reason"], [
    dict(WorkloadId="soc_triage", PeriodFrom=Z(D(12, 8)), PeriodTo=Z(D(12, 11)), DeliveredDateTime=Z(D(12, 14, 9)), Reason="Collector outage; rows rebuilt from application logs")])
save("TelemetryExpected.csv", ["ServiceName", "TelemetryExpected", "Reason"], [
    dict(ServiceName="AWS Support", TelemetryExpected="false", Reason="A fee for the account. No workload emits usage for it")])
save("BillingPeriodClose.csv", ["InvoiceIssuerName", "BillingPeriodStart", "BillingPeriodEnd", "ClosedDateTime"], [
    dict(InvoiceIssuerName=n, BillingPeriodStart=Z(D(a, 1)), BillingPeriodEnd=Z(D(a + 1, 1)), ClosedDateTime=Z(D(a + 1, 7))) for n in ("Anthropic", "AWS") for a in (10, 11)])

bill = list(csv.DictReader(open(HERE / "CostAndUsage.csv"))); COLS = list(bill[0]) + ["x_GapType", "x_DeliveredDateTime"]
like = {r["SkuMeter"]: r for r in bill if r["SkuId"].startswith("claude-sonnet") and r["ServiceName"] == "Claude API"}
extra = []
def charge(meter, day, tokens, gap, **over):
    r = dict(like[meter]); q = tokens / 1e6; cost = round(q * float(r["ListUnitPrice"]), 6)
    r |= dict(ChargePeriodStart=Z(day), ChargePeriodEnd=Z(day + timedelta(1)), BillingPeriodStart=Z(D(12, 1)), BillingPeriodEnd="2027-01-01T00:00:00Z", ConsumedQuantity=tokens, PricingQuantity=q, x_GapType=gap, x_DeliveredDateTime="")
    for c in ("BilledCost", "EffectiveCost", "ListCost", "ContractedCost"): r[c] = cost
    extra.append(r | over)
def usage(day, inp, out, gap, **over): charge("Uncached Input Tokens", day, inp, gap, **over); charge("Output Tokens", day, out, gap, **over)

for m, d in ((11, 2), (12, 2)):                                   # 1. telemetry is never expected
    r = {c: "" for c in COLS}
    r |= dict(BillingAccountId="synthetic-org", BillingAccountName="Synthetic Org", BillingCurrency="USD", BillingPeriodStart=Z(D(m, 1)), BillingPeriodEnd=Z(D(m, 1) + timedelta(30 if m == 11 else 31)), ChargePeriodStart=Z(D(m, 1)),
              ChargePeriodEnd=Z(D(m, 1) + timedelta(30 if m == 11 else 31)), ChargeCategory="Purchase", ChargeFrequency="Recurring", ChargeDescription="Monthly support plan, synthetic amount", HostProviderName="AWS", InvoiceIssuerName="AWS", ServiceProviderName="AWS",
              PricingCategory="Standard", PricingQuantity=1, PricingUnit="Months", ServiceCategory="Other", ServiceSubcategory="Other (Other)", ServiceName="AWS Support", SkuId="support-plan", SkuPriceId="support-plan/monthly", SubAccountId="synthetic-aws-prod", SubAccountName="synthetic-aws-prod",
              ListUnitPrice=100, ContractedUnitPrice=100, x_GapType="Support charge", x_DeliveredDateTime=Z(D(m, d, 6)))
    for c in ("BilledCost", "EffectiveCost", "ListCost", "ContractedCost"): r[c] = 100
    extra.append(r)
for d in range(5, 21):                                            # 2. an account nobody instrumented
    usage(D(12, d), R.randrange(3_000_000, 5_000_000), R.randrange(200_000, 350_000), "Uninstrumented account", SubAccountId="synthetic-growth", SubAccountName="synthetic-growth")
tele = []
TC = list(csv.DictReader(open(HERE / "Telemetry.csv")).fieldnames)
for d in range(11, 14):                                           # 3. a mistyped key: usage with no bill, and a bill with no usage
    i, o = R.randrange(700_000, 900_000), R.randrange(50_000, 70_000)
    usage(D(12, d), i, o, "Mistyped key")
    tele.append({c: "" for c in TC} | dict(TaskId="UNLINKED", OutcomeId="UNLINKED", WorkloadId="support_bot", ServiceProviderName="Anthropic", BillingAccountId="synthetic-org", ServiceName="Claude API", SubAccountId="synthetic-prod-app", ModelId="claude-sonnet-5-5",
        TelemetryPeriodStart=Z(D(12, d)), TelemetryPeriodEnd=Z(D(12, d + 1)), InvocationCount=R.randrange(90, 140), InputTokenCount=i, OutputTokenCount=o, CacheReadTokenCount=0, CacheWriteTokenCount=0, InvocationDurationMs=R.randrange(200_000, 400_000), ActivityWeight=i + o * 5))
for d in range(14, 21): usage(D(12, d), R.randrange(1_000_000, 1_400_000), R.randrange(80_000, 120_000), "Script around the gateway")   # 4. part of a shared pool goes unmeasured
charge("Uncached Input Tokens", D(11, 12), -1_000_000, "Correction to a closed month", ChargeClass="Correction", ChargeDescription="Correction: claude-sonnet-5-5 uncached input counted twice on November 12", x_DeliveredDateTime=Z(D(12, 9, 6)))
save("ExtraCharges.csv", COLS, extra); save("ExtraTelemetry.csv", TC, tele)
print(f"{len(extra)} extra charges, {sum(float(r['EffectiveCost']) for r in extra):.2f} USD; {len(tele)} extra telemetry rows")
