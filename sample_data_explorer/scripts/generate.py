"""Generate a synthetic, end-to-end VEST Schema 0.5 sample (five datasets, nine workloads).

Every organization, person, ticket, quantity, and value rate is made up. Only the unit
prices are real list prices (see sample_data/README.md). Standard library only; the seed is fixed,
so the output is identical on every run.   Usage: python3 scripts/generate.py
"""
import csv, json, random, sys
from collections import defaultdict
from datetime import datetime, timedelta as td
from pathlib import Path

ROOT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[2]      # the repository, or a folder laid out the same way
DATA_DIR, SUPPORT_DIR = ROOT / "sample_data", ROOT / "sample_data_explorer" / "supporting_data"
for d in (DATA_DIR, SUPPORT_DIR): d.mkdir(parents=True, exist_ok=True)
R = random.Random(20261223)
ASOF = datetime(2026, 12, 21)               # nothing is reported after this instant
D = lambda m, d, h=0, mi=0: datetime(2026, m, d, h, mi)
iso = lambda t: t.strftime("%Y-%m-%dT%H:%M:%SZ") if isinstance(t, datetime) else t
day0 = lambda t: t.replace(hour=0, minute=0, second=0)
ACCT, SUB = "synthetic-org", "synthetic-prod-apps"
UNL, NPO = "UNLINKED", "NON_PRODUCTION_OVERHEAD"

# USD per million tokens: uncached input, cache write 5m, cache write 1h, cache read, output
RATE = {"claude-opus-5-5": (4, 5, 8, .2, 20), "claude-sonnet-5-5": (2, 2.5, 4, .1, 10),
        "claude-haiku-5-5": (.1, .125, .2, .01, .5)}   # haiku: prompts up to 100,000 tokens
OPUS, SONNET, HAIKU = RATE
GPU_HOUR = 0.9776                           # AWS g6.2xlarge, us-east-1, Linux, on demand
GPUS = ["i-0synthetic00000a1", "i-0synthetic00000b2"]
GPU_MODEL = "Qwen/Qwen3-8B"
API = lambda m: ("Anthropic", ACCT, SUB, "Claude API", None, m)
CODE = lambda m: ("Anthropic", ACCT, None, "Claude Code", None, m)
CHAT = lambda m: ("Anthropic", ACCT, None, "Claude Chat", None, m)

tel, usage = {}, defaultdict(lambda: [0, 0, 0, 0])   # usage: fresh, write, read, output
tasks, outcomes, values = [], [], []

# ---------------------------------------------------------------- builders
def add_tel(scope, w, task, outcome, day, calls=None, fresh=0, write=0, read=0, out=0,
            ms=None, logs_only=False):
    fresh, write, read, out = map(int, (fresh, write, read, out))
    model = scope[5]; r = RATE[model]; w1h = scope[3] != "Claude API"
    k = (scope, w, task, day)
    row = tel.setdefault(k, dict(o=outcome, n=None, i=None, out=None, cr=None, cw=None, ms=None,
                                 aq=None, au=None, wt=0.0))
    add = lambda c, v: row.__setitem__(c, (row[c] or 0) + v) if v is not None else None
    if logs_only:                            # one total from the application's own logs
        add("aq", fresh + out); row["au"] = "Tokens"
        row["wt"] += (fresh + out) * 1.8     # stated mix: 80% input at 1, 20% output at 5
    else:
        add("n", calls); add("i", fresh + write + read); add("out", out)
        add("cr", read); add("cw", write); add("ms", int(ms) if ms is not None else None)
        row["wt"] += fresh + write * r[2 if w1h else 1] / r[0] + read * r[3] / r[0] + out * r[4] / r[0]
    u = usage[(scope, day)]
    for j, v in enumerate((fresh, write, read, out)): u[j] += v

def spread(scope, w, task, outcome, start, end, **kw):
    days = [day0(start) + td(i) for i in range((day0(end) - day0(start)).days + 1)]
    days = [d for d in days if d < ASOF]
    for d in days: add_tel(scope, w, task, outcome, d, **{k: v / len(days) for k, v in kw.items()})

TO_REDUCE = {"Minutes", "Hours", "Agent Contacts", "Downtime Hours"}     # every other unit in this sample counts results
def net(unit, base, obs, fr, rw):
    """Something to reduce: baseline - observed - friction - rework, or None without a baseline. A count: observed - friction - rework."""
    if unit in TO_REDUCE and base is None: return None
    return round((base - obs if unit in TO_REDUCE else obs) - fr - rw, 2)

def add_task(w, tid, oid, start, end, ttype, ok, unit, obs, fr=0, rw=0, base=None, name=None,
             judge=None, metrics=None, parent=None, upstream=None, att=1, qual=None, updated=None):
    rep = min(end + td(minutes=5), ASOF)
    tasks.append(dict(TaskId=tid, TaskName=name, OutcomeId=oid, WorkloadId=w, UpstreamOutcomeId=upstream, ParentTaskId=parent,
        TaskPeriodStart=start, TaskPeriodEnd=end, TaskReportedDateTime=rep, TaskUpdatedDateTime=max(rep, updated or rep),
        TaskJudgedById=judge and judge[0], TaskJudgedByRole=judge and judge[1], TaskType=ttype,
        TaskQualityBarMet=ok, TaskUnit=unit, AttemptedTaskCount=att, QualifiedTaskCount=int(ok) if qual is None else qual,
        BaselineTaskQuantity=base, ObservedTaskQuantity=obs, TaskFrictionQuantity=fr, TaskReworkPenaltyQuantity=rw,
        NetTaskQuantity=net(unit, base, obs, fr, rw), TaskMetrics=json.dumps(metrics) if metrics else None))
    return tasks[-1]

SUPPORT, ORDERS, SAFE, TIME = (f"okr_{x}_2026" for x in ("support_cost", "online_orders", "safe_store", "team_time"))
NAMES = dict(support_bot="Customer Support Chatbot", workforce_assistant="Workforce Chat Assistant",
    coding_agent="AI Feature Dev Agent", soc_triage="Autonomous Alert Investigator",
    sales_outreach_agent="Sales Outreach Agent", contract_review="Contract Review Agent",
    catalog_enrichment="Catalog Enrichment API", checkout_fraud="Checkout Fraud API", product_search="Product Search API")

# How long each kind of change must hold, in days. The line of business sets it for each OutcomeType.
WINDOW = {"Support Cost Reduction": 7, "Employee Time Returned": 7, "Online Order Growth": 7, "Fewer Agent Contacts": 14, "Less Downtime": 14, "Analyst Time Returned": 14, "Breach Contained": 14,
          "Pipeline Growth": 14, "Legal Review Time Reduction": 30, "New Product Orders": 14, "Good Orders Recovered": 30, "Search Order Growth": 14}
def due(r): return None if r["OutcomeEntryNumber"] > 1 or r["OutcomeType"] == UNL else r["OutcomePeriodEnd"] + td(WINDOW[r["OutcomeType"]])   # set last, once every period is final

def add_outcome(w, oid, start, end, otype, unit, ok, obs, fr=0, rw=0, base=None, att=1, qual=None, n=1,
                confirmed=None, by=None, name=None, notes=None, metrics=None, reported=None, updated=None, objective=None):
    if confirmed and confirmed > ASOF: confirmed = None
    rep = reported or min(end + td(minutes=10), ASOF)
    outcomes.append(dict(OutcomeId=oid, OutcomeName=name, WorkloadId=w, WorkloadName=NAMES[w], OutcomeEntryNumber=n, OutcomePeriodStart=start, OutcomePeriodEnd=end,
        OutcomeStatus="Confirmed" if confirmed else "Pending", OutcomeReportedDateTime=rep,
        OutcomeUpdatedDateTime=confirmed or max(rep, updated or rep), OutcomeConfirmationDueDateTime=None, OutcomeConfirmedDateTime=confirmed,
        OutcomeConfirmedById=by[0] if confirmed else None, OutcomeConfirmedByRole=by[1] if confirmed else None, OutcomeType=otype,
        ObjectiveId=objective, OutcomeEntryNotes=notes, OutcomeQualityBarMet=ok, OutcomeUnit=unit,
        AttemptedOutcomeCount=att, QualifiedOutcomeCount=int(ok) if qual is None else qual, BaselineOutcomeQuantity=base,
        ObservedOutcomeQuantity=obs, OutcomeFrictionQuantity=round(fr, 2), OutcomeReworkPenaltyQuantity=round(rw, 2),
        NetOutcomeQuantity=net(unit, base, obs, fr, rw), OutcomeMetrics=json.dumps(metrics) if metrics else None))
    return outcomes[-1]

def add_value(o, cid, role, cat, mult, unit="USD", planned=None, est=None, real=None, reported=None, by=None,
              period=None, booked=None, cutoff=None):
    """booked = (attested_at, attested_by, attested_type, destination, evidence_system, evidence_id)"""
    b = booked or (None,) * 6
    rep = reported or o["OutcomeConfirmedDateTime"] or o["OutcomeUpdatedDateTime"]
    s, e = period or (o["OutcomePeriodStart"], o["OutcomePeriodEnd"])
    f = lambda v: None if v is None else round(v, 2) + 0.0
    values.append(dict(WorkloadId=o["WorkloadId"], OutcomeId=o["OutcomeId"], ValueClaimId=cid, OriginalValueClaimId=cid.split("_adj")[0] if "_adj" in cid else None, ValuePeriodStart=s, ValuePeriodEnd=e,
        ValueStatus="Booked" if booked else "Reported", ValueReportedDateTime=rep, ValueReportedById=by,
        ValueUpdatedDateTime=max(rep, b[0] or rep), ValueAttestedDateTime=b[0], ValueAttestedById=b[1], ValueAttestedByRole=b[2],
        StakeholderRole=role, ValueCategory=cat, ValueOutcomeCutoffDateTime=cutoff or o["OutcomeConfirmedDateTime"],
        ConversionMultiplier=mult, ValueBookedDestination=b[3], EvidenceSystemName=b[4], EvidenceId=b[5], ValueUnit=unit,
        PlannedValue=f(planned), EstimatedValue=f(est), RealizedValue=f(real)))

def standard_claim(o, suffix, role, cat, mult, planned, by, unit="USD", **kw):
    est = o["NetOutcomeQuantity"] * mult
    add_value(o, f"val_{o['OutcomeId']}_{suffix}", role, cat, mult, unit, planned, est,
              est if o["OutcomeStatus"] == "Confirmed" else None, by=by, **kw)

month = lambda t: (t.replace(day=1, hour=0, minute=0, second=0),
                   datetime(t.year + t.month // 12, t.month % 12 + 1, 1))
workdays = lambda a, b: [a + td(i) for i in range((b - a).days + 1) if (a + td(i)).weekday() < 5]
alldays = lambda a, b: [a + td(i) for i in range((b - a).days + 1)]
LAST = D(12, 20)

# ---------------------------------------------------------------- 1. support_bot: customer chat sessions, Atomic
def support_bot():
    w, sid, tk = "support_bot", 7000, 8000
    types = {"Billing Question": 12, "Refund Request": 16, "Account Access": 9}
    amend = 3
    def session(task, ticket, st, turns):
        ms = turns * R.randint(2500, 5200)
        add_tel(API(SONNET), w, task, ticket, day0(st), turns * 2, turns * R.randint(700, 1800), R.randint(9000, 16000),
                turns * R.randint(14000, 26000), turns * R.randint(260, 620), ms)
        add_tel(API(HAIKU), w, task, ticket, day0(st), turns, turns * R.randint(500, 900), 0, 0, turns * 40, turns * 350)
    for d in alldays(D(11, 1), LAST):
        for _ in range(R.randint(9, 14)):
            tk += 1; ticket = f"ticket_{tk}"; ttype = R.choice(list(types)); base = types[ttype]
            st = d + td(hours=R.randint(8, 18), minutes=R.randint(0, 59)); first = st; attempt = []
            for a in (1, 2):
                sid += 1; turns = R.randint(3, 11); mins = turns * R.randint(1, 2) + 1; en = st + td(minutes=mins)
                breach = sid in (7061, 7244)
                ok = R.random() < .82 and not breach
                rate = R.random() < .55
                attempt.append([f"sess_{sid}", st, en, ok, turns, mins, rate, breach]); session(f"sess_{sid}", ticket, st, turns)
                if ok or R.random() < .6: break
                st = en + td(minutes=R.randint(15, 60))
            for i, (t, s, e, ok, turns, mins, rate, breach) in enumerate(attempt):
                last = i == len(attempt) - 1
                m = {"TurnCount": turns}
                if rate: m |= {"UserRating": int(ok or R.random() < .1), "UserRatingScale": "0-1"}
                if breach: m["x_PolicyBreach"] = True
                add_task(w, t, ticket, s, e, ttype, ok, "Minutes", mins, 1 if ok and R.random() < .15 else 0,
                         0 if ok else (base + R.randint(1, 5) if last else 2), base if last else 0,
                         judge=("svc_handoff_rule", "System"), metrics=m)
            end, ok = attempt[-1][2], attempt[-1][3]
            settle = end + td(7)
            reopen = ok and R.random() < .06
            reopened_at = end + td(hours=R.randint(20, 150))
            known = reopen and reopened_at <= ASOF
            metrics = None
            if ok and not known and end + td(2) <= ASOF and R.random() < .3:
                metrics = {"UserRating": R.choice([3, 4, 4, 5, 5, 5]), "UserRatingScale": "1-5"}
            o = add_outcome(w, ticket, first, end, "Issue Resolved Without Recontact", "Resolved Issues", ok and not known,
                int(ok), 0, int(known), confirmed=settle, by=("svc_reopen_rule", "System"), metrics=metrics,
                notes="Ticket reopened inside the window" if known else None if ok else "Handed to a human agent",
                updated=reopened_at if known else end + td(2) if metrics else None)
            # claims: November confirmations that met the bar are booked; the rest are reported
            confirmed = o["OutcomeConfirmedDateTime"]
            bk = confirmed and confirmed <= D(12, 1) and o["OutcomeQualityBarMet"]
            pack = (D(12, 4, 3), "emp_2004", "FP&A", "CC-402 BPO Support OpEx", "Audit File Share", "attest_support_bot_2026_11_v1")
            standard_claim(o, "cco", "CCO", "Cost Reduction", 8.5, 6.8, "emp_1101",
                           reported=D(12, 2, 1) if bk else None, cutoff=D(12, 1) if bk else None, booked=pack if bk else None)
            rework = sum(x["TaskReworkPenaltyQuantity"] for x in tasks[-len(attempt):])
            if confirmed and rework:          # human minutes cannot be netted from a count, so they adjust the claim
                add_value(o, f"val_{ticket}_cco_adj1", "CCO", "Cost Reduction", .7, real=-rework * .7, by="emp_1101",
                          period=month(confirmed))
            if bk and amend and R.random() < .03:   # reopened after confirmation: ledger entry 2, then an adjusting claim
                amend -= 1; at = D(12, 13 + amend, 4)
                add_outcome(w, ticket, first, end, "Issue Resolved Without Recontact", "Resolved Issues", False, 0, 0, 1,
                    att=0, qual=-1, n=2, confirmed=at + td(hours=20), by=("emp_1102", "Support Operations"), reported=at,
                    notes="Ticket reopened after confirmation")
                add_value(o, f"val_{ticket}_cco_adj1", "CCO", "Cost Reduction", 8.5, real=-8.5, by="emp_1101", period=month(at),
                    reported=D(12, 16, 1), cutoff=D(12, 16), booked=(D(12, 17, 3), *pack[1:5], "attest_support_bot_2026_12_adj_v1"))
        for _ in range(R.choice([0, 1, 1, 2])):      # customers who left; no Task was ever recorded
            session(UNL, UNL, d, R.randint(1, 4))
    for d in [D(11, 6), D(11, 13), D(11, 20), D(11, 27), D(12, 4), D(12, 11), D(12, 18)]:   # offline evals
        add_tel(API(SONNET), w, NPO, NPO, d, 400, 480000, 14000, 5200000, 150000, 1500000)

# ---------------------------------------------------------------- 2. workforce_assistant: employee chat sessions, Cohort
def workforce_assistant():
    w = "workforce_assistant"; cid = lambda d: f"{w}_2026_{d.month:02d}"
    for d in alldays(D(11, 1), LAST):
        f = (1 if d.weekday() < 5 else .12) * R.uniform(.85, 1.15)
        for m, s in ((OPUS, 1), (SONNET, 1.6)):
            add_tel(CHAT(m), w, cid(d), cid(d), d, 520 * s * f // 1, 900000 * s * f, 1300000 * s * f, 21000000 * s * f, 420000 * s * f, 4.1e6 * s * f)
    for mo, a, q, b, obs, fr, rw, att, qual, done in ((11, 6180, 5712, 1490, 902, 141, 47, 180, 151, D(12, 8, 2)),
                                                   (12, 4015, 3728, 988, 604, 88, 27, 183, 149, None)):
        s, e = D(mo, 1), month(D(mo, 1))[1]; c = cid(s)
        rep = min(e, ASOF)
        t = add_task(w, c, c, s, e, "Employee Chat Session", True, "Hours", obs, fr, rw, b, att=a, qual=q)
        o = add_outcome(w, c, s, e, "Employee Time Returned", "Hours", True, obs, fr, rw, b, att, qual, confirmed=done, objective=TIME, name=f"Employees get time back, {s:%B}",
            by=("emp_1201", "Workforce Analytics"), reported=rep, notes="Counts are active users in the cohort; hours come from a time survey"
            if done else "Cohort window still open; month to date")
        standard_claim(o, "coo", "COO", "Productivity Capacity", 62, 27900, "emp_1202")
        standard_claim(o, "chro", "CHRO", "Employee Time Returned", 1, 450, "emp_1203", unit="Hours")

# ---------------------------------------------------------------- 3. coding_agent: agentic, tickets grouping pull requests, Atomic
def coding_agent(incidents):
    w = "coding_agent"; tn, prn = 300, 500; ci = ("svc_ci_suite", "System"); qa = ("emp_1301", "Engineering")
    titles = ["Fix refund rounding", "Add invoice export", "Paginate order history", "Cache price lookup", "Rotate webhook secret",
              "Migrate address table", "Retry failed payouts", "Add audit log filter", "Trim image payloads", "Validate tax codes"]
    def run(task, oid, s, e, size):
        spread(CODE(OPUS), w, task, oid, s, e, calls=int(60 * size), fresh=22000 * size, write=190000 * size, read=3400000 * size, out=34000 * size, ms=900000 * size)
        spread(CODE(HAIKU), w, task, oid, s, e, calls=int(20 * size), fresh=60000 * size, out=4000 * size, ms=20000 * size)
    rels = [("rel_2026_11_a", D(11, 2), D(11, 10, 5), "ok"), ("rel_2026_11_b", D(11, 9), D(11, 17, 5), "rollback"),
            ("rel_2026_11_c", D(11, 16), D(11, 24, 5), "amended"), ("rel_2026_12_a", D(11, 24), D(12, 3, 5), "ok"),
            ("rel_2026_12_b", D(12, 3), D(12, 12, 5), "pending"), (UNL, D(12, 12), None, "building")]
    links = {"rel_2026_12_a": incidents[0], "rel_2026_12_b": incidents[1]}
    FIXES = {incidents[0][0]: "Close exposed admin endpoint", incidents[1][0]: "Revoke leaked service token"}
    for rel, s0, ship, kind in rels:
        first = len(tasks); n = R.randint(5, 7) if ship else 4
        for k in range(n):
            tn += 1; ticket = f"DEV-{tn}"; prs = []; dropped = rel == "rel_2026_11_c" and k == 0
            oid = UNL if dropped else rel
            up = links.get(rel) if k == 1 else None
            s = s0 + td(days=R.randint(0, 2), hours=R.randint(8, 12))
            if up: s = max(s, up[1] + td(hours=2))
            cur = s + td(hours=1)
            for _ in range(R.randint(1, 3)):
                while True:
                    prn += 1; size = R.uniform(.5, 2.2); e = cur + td(hours=R.randint(3, 20)); ok = R.random() < .74 and not dropped
                    b = R.randint(5, 13)
                    run(f"pr_{prn}", oid, cur, e, size)
                    add_task(w, f"pr_{prn}", oid, cur, e, "Pull Request", ok, "Hours", round(b * R.uniform(.25, .5), 2),
                        round(R.uniform(.3, 1.4), 2), 0 if ok else round(R.uniform(.8, 3), 2), b if ok else 0, judge=ci, parent=ticket, updated=ship)
                    cur = e + td(minutes=30)
                    if ok or dropped: break
            e = cur + td(hours=2)
            run(ticket, oid, cur, e, .4)     # the ticket's own integration work, not its children's
            kids = [t for t in tasks[first:] if t["ParentTaskId"] == ticket]; whole = 2 + sum(t["BaselineTaskQuantity"] for t in kids)
            for t in kids:                   # one baseline per ticket: the parent carries it, the pull requests carry 0
                t["BaselineTaskQuantity"] = 0; t["NetTaskQuantity"] = net("Hours", 0, t["ObservedTaskQuantity"], t["TaskFrictionQuantity"], t["TaskReworkPenaltyQuantity"])
            add_task(w, ticket, oid, s, e, "Development Ticket", not dropped, "Hours", round(R.uniform(.5, 1.2), 2), .5, 2.5 if dropped else 0,
                0 if dropped else whole, name=(R.choice(titles), FIXES.get(up and up[0]))[bool(up)], judge=qa, upstream=up and up[0], updated=ship)
        if not ship: continue
        mine = [t for t in tasks[first:] if t["OutcomeId"] == rel]
        assert max(t["TaskPeriodEnd"] for t in mine) <= ship, (rel, max(t["TaskPeriodEnd"] for t in mine))
        S = lambda c: round(sum(t[c] for t in mine), 2)
        b, obs, fr, rw = S("BaselineTaskQuantity"), S("ObservedTaskQuantity"), S("TaskFrictionQuantity"), S("TaskReworkPenaltyQuantity")
        bad = kind == "rollback"
        o = add_outcome(w, rel, min(t["TaskPeriodStart"] for t in mine), ship, "Production Release", "Hours", not bad, obs, fr,
            rw + (b + 18 if bad else 0), b, confirmed=ship + td(14), by=("emp_1302", "Product Operations"),
            notes="Release rolled back three days after shipping" if bad else None, updated=ship + td(3) if bad else None)
        standard_claim(o, "cto", "CTO", "Engineering Capacity", 95, 3800, "emp_1303")
        if rel == "rel_2026_11_a":
            standard_claim(o, "cfo", "CFO", "Cost Reduction", 55, 2200, "emp_1304", reported=D(12, 2, 2), cutoff=D(12, 1),
                booked=(D(12, 5, 2), "emp_2001", "Controller", "CC-118 Contractor Engineering OpEx", "ERP", "je_2026_11_0418_v1"))
        if kind == "amended":
            back = o["NetOutcomeQuantity"] + 16; at = D(12, 14, 6)
            add_outcome(w, rel, o["OutcomePeriodStart"], ship, "Production Release", "Hours", False, 0, 0, back, 0, 0, -1, 2,
                confirmed=at + td(1), by=("emp_1302", "Product Operations"), reported=at, notes="Latent defect; release rolled back after confirmation")
            add_value(o, f"val_{rel}_cto_adj1", "CTO", "Engineering Capacity", 95, real=-back * 95, by="emp_1303", period=month(at),
                reported=at + td(2), cutoff=at + td(2))
    for t, s in (("pr_9001", D(12, 18, 9)), ("pr_9002", D(12, 19, 9))): run(t, UNL, s, LAST + td(hours=12), 1.3)   # still running: no Task row yet
    for d in workdays(D(11, 2), LAST):       # sessions that never produced a pull request
        if R.random() < .5: run(UNL, UNL, d, d, R.uniform(.3, 1.4))

# ---------------------------------------------------------------- 4. soc_triage: autonomous multi-agent, Atomic, three value lenses
def soc_triage():
    w, n, alerts = "soc_triage", 3300, []
    def inv(t, o, d, size):
        add_tel(API(SONNET), w, t, o, d, int(26 * size), 60000 * size, 90000 * size, 900000 * size, 14000 * size, 170000 * size)
        add_tel(API(HAIKU), w, t, o, d, int(40 * size), 900000 * size, 0, 0, 24000 * size, 60000 * size)
    for d in alldays(D(11, 1), LAST):        # each alert is a Task
        for k in range(R.randint(5, 8)):
            n += 1; tid = f"alert_{n}"
            inc = k == 0 and d in (D(11, 23), D(12, 2)); st = d + td(hours=R.randint(0, 21), minutes=R.randint(0, 59))
            ok = inc or R.random() < .89; mins = R.randint(6, 24); en = st + td(minutes=mins); size = R.uniform(.5, 1.6) * (2.5 if inc else 1)
            inv(tid, None, d, size)
            t = add_task(w, tid, None, st, en, "Alert Investigation", ok, "Minutes", mins, R.choice([0, 2, 3, 5]), 0 if ok else 38, 35,
                judge=("agt_independent_evaluator", "Agent"), name="Confirmed breach contained" if inc else None)
            recur = ok and not inc and R.random() < .03 and en + td(6) <= ASOF
            alerts.append((t, inc, recur))
        if R.random() < .35: inv(UNL, UNL, d, R.uniform(.2, .8))
    # Each incident is an Outcome. Related alerts are grouped into one; a lone false alarm is an incident of one alert.
    G = random.Random(20261225); alerts.sort(key=lambda a: a[0]["TaskPeriodStart"]); groups, i = [], 0
    ids = {a[0]["TaskId"]: f"alert_{j}" for j, a in enumerate(alerts, 3301)}      # number alerts in the order they fired
    for a in alerts: a[0]["TaskId"] = ids[a[0]["TaskId"]]
    moved = {(k[0], k[1], ids.get(k[2], k[2]) if k[1] == w else k[2], k[3]): v for k, v in tel.items()}; tel.clear(); tel.update(moved)
    breach = [j for j, a in enumerate(alerts) if a[1]]
    while i < len(alerts):
        size = G.choices([1, 2, 3, 4, 5], [40, 22, 17, 13, 8])[0]
        for b in breach:                     # a confirmed breach closes its incident, after three earlier alerts
            if i <= b - 3 < i + size: size = b - 3 - i or 4
        g = [alerts[i]]
        for a in alerts[i + 1:i + size]:
            if a[0]["TaskPeriodStart"] - g[-1][0]["TaskPeriodStart"] > td(hours=12): break
            g.append(a)
        groups.append(g); i += len(g)
    titles = ["Suspicious sign-ins", "Phishing campaign", "Malware on a laptop", "Unusual data transfer", "Port scan", "Privilege change", "Impossible travel", "Expired certificate use"]
    linked = []
    for num, g in enumerate(groups, 501):
        oid = f"inc_{num}"; members = {a[0]["TaskId"] for a in g}; breached = any(a[1] for a in g); recur = any(a[2] for a in g)
        for a in g: a[0]["OutcomeId"] = oid
        for k, v in tel.items():
            if k[1] == w and k[2] in members: v["o"] = oid
        st, en = min(a[0]["TaskPeriodStart"] for a in g), max(a[0]["TaskPeriodEnd"] for a in g)
        ok = max(g, key=lambda a: a[0]["TaskPeriodEnd"])[0]["TaskQualityBarMet"]    # the investigation that closes the incident decides
        recur = recur and ok and not breached; name = ["Exposed admin endpoint", "Leaked service token"][len(linked)] if breached else G.choice(titles)
        o = add_outcome(w, oid, st, en, "Incident Handled Without Recurrence", "Incidents", ok and not recur, int(ok), 0, int(recur), confirmed=en + td(14),
            by=("emp_1401", "Security Operations"), notes="Same activity came back inside the window" if recur else None if ok else "Analyst took over the incident",
            updated=min(en + td(6), ASOF) if recur else None, name=name)
        standard_claim(o, "coo", "COO", "Cost Reduction", 60, 48, "emp_1402")
        standard_claim(o, "ciso", "CISO", "Risk Avoidance", 8, 6.4, "emp_1403", unit="Risk Points")
        if breached:
            linked.append((oid, en))
            if o["OutcomeConfirmedDateTime"]:
                standard_claim(o, "ciso_usd", "CISO", "Risk Avoidance", 4200, None, "emp_1403", reported=D(12, 18, 1),
                    cutoff=D(12, 18), booked=(D(12, 19, 2), "emp_2002", "Internal Audit", "GL-7310 Incident Loss Reserve", "GRC Register", f"risk_{num}_v2"))
    return linked

# ---------------------------------------------------------------- 5. sales_outreach_agent: agentic, finished and retired at a loss
def sales_outreach_agent():
    w, n, leads = "sales_outreach_agent", 600, 0
    for d in workdays(D(11, 3), D(11, 30)):
        for _ in range(R.randint(7, 10)):
            n += 1; oid, tid = f"lead_{n}", f"outreach_{n}"; st = d + td(hours=R.randint(8, 17), minutes=R.randint(0, 59)); en = st + td(minutes=R.randint(9, 35))
            breach = n in (633, 701); ok = R.random() < .56 and not breach; s = R.uniform(.6, 1.7)
            add_tel(API(SONNET), w, tid, oid, d, int(34 * s), 150000 * s, 110000 * s, 1300000 * s, 26000 * s, 300000 * s)
            add_task(w, tid, oid, st, en, "Prospect Research And Draft", ok, "Minutes", int((en - st).seconds / 60), R.randint(4, 9),
                0 if ok else R.randint(6, 15), 40 if ok else 0, judge=("emp_1501", "Sales Operations"), metrics={"x_PolicyBreach": True} if breach else None)
            if not ok: continue
            leads += 1; good = leads in (11, 38, 64)
            o = add_outcome(w, oid, st, en, "Qualified Lead", "Leads", good, 1, 0, 0 if good else 1, confirmed=min(en + td(14), D(12, 15)),
                by=("emp_1502", "Sales Operations"), notes=None if good else "Lead rejected by the account team")
            standard_claim(o, "cro", "CRO", "Incremental Margin", 35, 8.75, "emp_1503")
            add_value(o, f"val_{oid}_cro_adj1", "CRO", "Incremental Margin", .8, real=-tasks[-1]["TaskFrictionQuantity"] * .8, by="emp_1503",
                period=month(o["OutcomeConfirmedDateTime"]))
        add_tel(API(SONNET), w, UNL, UNL, d, 30, 160000, 100000, 900000, 21000, 250000)

# ---------------------------------------------------------------- 6. contract_review: document agent, launched December 8, everything still open
def contract_review():
    w, n = "contract_review", 40
    def read(t, o, s, e, z): spread(API(OPUS), w, t, o, s, e, calls=int(18 * z), fresh=90000 * z, write=160000 * z, read=1500000 * z, out=21000 * z, ms=260000 * z)
    for d in workdays(D(12, 1), D(12, 7)): add_tel(API(OPUS), w, NPO, NPO, d, 60, 300000, 500000, 4200000, 70000, 900000)
    for d in workdays(D(12, 8), D(12, 17)):
        for _ in range(R.randint(1, 3)):
            n += 1; oid, any_ok = f"contract_{n}", True; s = d + td(hours=R.randint(8, 12)); cur = s; mine = []
            for ttype, b in (("Clause Extraction", 2), ("Redline Draft", 4)):
                e = cur + td(hours=R.randint(2, 22)); ok = R.random() < .85; t = f"{ttype.split()[0].lower()}_{n}"
                read(t, oid, cur, e, R.uniform(.6, 1.9))
                mine.append(add_task(w, t, oid, cur, e, ttype, ok, "Hours", round(R.uniform(.3, .8), 2), round(R.uniform(.2, .9), 2),
                    0 if ok else b + 1, b, judge=("emp_1601", "Legal"))); any_ok &= ok; cur = e + td(hours=1)
            S = lambda c: round(sum(t[c] for t in mine), 2)
            o = add_outcome(w, oid, s, e, "Contract Executed Without Reopened Terms", "Hours", any_ok, S("ObservedTaskQuantity"), S("TaskFrictionQuantity"),
                S("TaskReworkPenaltyQuantity"), S("BaselineTaskQuantity"), confirmed=e + td(30), by=("emp_1602", "Legal"),
                notes="Inside the 30-day window")
            if n in (43, 47, 50):            # baseline tracked on the Outcome only, so these Tasks have no net
                for t in mine: t["BaselineTaskQuantity"] = t["NetTaskQuantity"] = None
            standard_claim(o, "gc", "General Counsel", "Cost Reduction", 110, 385, "emp_1603")
    for i in (1, 2, 3): read(f"redline_{n + i}", UNL, D(12, 18, 9), LAST + td(hours=10), 1.2)     # running: no Task row yet
    add_tel(API(OPUS), w, UNL, UNL, D(12, 10), 12, 80000, 60000, 400000, 9000, 120000)

# ---------------------------------------------------------------- 7. catalog_enrichment: batch API, application logs only, Cohort
def catalog_enrichment():
    w = "catalog_enrichment"; c = f"{w}_2026_11"
    for d in workdays(D(11, 2), D(11, 27)):
        total = R.randint(2600000, 3400000); mix = R.uniform(.78, .82)
        add_tel(API(HAIKU), w, c, c, d, fresh=total * mix, out=total * (1 - mix), logs_only=True)
    add_task(w, c, c, D(11, 1), D(12, 1), "Listing Generation", True, "Listings", 9140, 0, 310, att=9140, qual=8830)
    add_outcome(w, c, D(11, 1), D(12, 1), "New Product Orders", "Orders", True, 236, 0, 11, att=236, qual=225, objective=ORDERS, name="New products bring in orders", confirmed=D(12, 15, 4),
        by=("emp_1701", "Merchandising"), notes="Orders for products that were not for sale before, less those returned within 14 days, against a target of 200. Nobody has agreed a margin for the new products, so no value claim exists")

# ---------------------------------------------------------------- 8 and 9. checkout_fraud and product_search: application APIs sharing two GPUs, Cohort
def gpu_workloads():
    def serve(w, d, hours, calls):
        c = f"{w}_2026_{d.month:02d}"
        for g in GPUS:
            h = round(hours * R.uniform(.9, 1.1), 3); n = int(calls * R.uniform(.9, 1.1) / 2)
            tel[(("AWS", ACCT, "synthetic-aws-prod", "Amazon Elastic Compute Cloud", g, GPU_MODEL), w, c, d)] = dict(
                o=c, n=n, i=n * 1150, out=n * 60, cr=n * 700, cw=0, ms=int(h * 3.6e6), aq=h, au="GPU-Hours", wt=h)
    for d in alldays(D(10, 1), LAST):
        serve("checkout_fraud", d, R.uniform(9, 13), 1380)
        if d >= D(12, 1): serve("product_search", d, R.uniform(3, 6), 5200)
    w = "checkout_fraud"
    for mo, seen, good, rec, cb, done in ((10, 42780, 42609, 640, 29, D(12, 1, 2)), (11, 41390, 41202, 655, 11, None), (12, 27510, 27402, 431, 2, None)):
        s, e = month(D(mo, 1)); c = f"{w}_2026_{mo:02d}"; rep = min(e, ASOF)
        add_task(w, c, c, s, e, "Order Risk Assessment", True, "Assessments", seen, 0, seen - good, att=seen, qual=good)
        o = add_outcome(w, c, s, e, "Good Orders Recovered", "Orders", True, rec, 0, cb, att=rec, qual=rec - cb, objective=ORDERS, name=f"Good orders no longer declined, {s:%B}", confirmed=done, by=("emp_1801", "Payments Operations"), reported=rep,
            updated=ASOF if not done else None, notes="Orders the earlier rules would have declined that cleared with no chargeback in 30 days")
        bk = done and (D(12, 4, 2), "emp_2001", "Controller", "GL-4000 Order Margin", "ERP", "je_2026_11_0502_v1")
        standard_claim(o, "cro", "CRO", "Incremental Margin", 42, 24192, "emp_1802", reported=D(12, 2, 3) if bk else None, cutoff=D(12, 1, 2) if bk else None, booked=bk)
        if done:
            at = D(12, 11, 3)
            add_outcome(w, c, s, e, "Good Orders Recovered", "Orders", True, 0, 0, 4, att=0, qual=-4, n=2, objective=ORDERS, name=f"Good orders no longer declined, {s:%B}", confirmed=at + td(1), by=("emp_1801", "Payments Operations"), reported=at,
                notes="Four chargebacks filed after confirmation; the cohort still meets its bar")
            add_value(o, f"val_{c}_cro_adj1", "CRO", "Incremental Margin", 42, real=-168, by="emp_1802", period=month(at), reported=D(12, 14, 1), cutoff=D(12, 14),
                booked=(D(12, 15, 2), "emp_2001", "Controller", "GL-4000 Order Margin", "ERP", "je_2026_12_0117_v1"))
    w, c = "product_search", "product_search_2026_12"
    add_task(w, c, c, D(12, 1), datetime(2027, 1, 1), "Search Query Rewrite", True, "Queries", 104300, 0, 2190, att=104300, qual=102110)
    o = add_outcome(w, c, D(12, 1), datetime(2027, 1, 1), "Search Order Growth", "Orders", True, 58, 0, 5, att=58, qual=53, objective=ORDERS, name="More orders than the control group", reported=ASOF,
        notes="Orders above the control group in a live experiment; month to date")
    standard_claim(o, "cro", "CRO", "Incremental Margin", 42, 5040, "emp_1802")

support_bot(); workforce_assistant(); incidents = soc_triage(); coding_agent(incidents)
sales_outreach_agent(); contract_review(); catalog_enrichment(); gpu_workloads()
for d in (D(11, 12), D(11, 19), D(12, 1), D(12, 9), D(12, 16)):      # a key nobody has claimed: even the workload is unknown
    add_tel(API(SONNET), UNL, UNL, UNL, d, None, 700000, 0, 0, 60000, None)

# ---------------------------------------------------------------- Outcomes: what changed in the business
# The functions above simulate the work and judge each ticket, release, incident, lead, and contract. In Schema 0.5 those are Tasks, not
# Outcomes. This section makes them parent Tasks where they group other Tasks, and replaces them with the change they led to together.
# It draws no random numbers, so usage and the bill do not depend on it.
def take(w):
    """Remove a workload's item-level results and claims, and hand back the results by ID."""
    items = defaultdict(list)
    for o in outcomes:
        if o["WorkloadId"] == w: items[o["OutcomeId"]].append(o)
    outcomes[:] = [o for o in outcomes if o["WorkloadId"] != w]; values[:] = [v for v in values if v["WorkloadId"] != w]
    return items
def relink(w, pick):
    """Point each Task, and the telemetry stamped with it, at its new Outcome."""
    new = {}
    for t in tasks:
        if t["WorkloadId"] == w: t["OutcomeId"] = new[t["TaskId"]] = pick(t)
    for k, v in tel.items():
        if k[1] == w and k[2] in new: v["o"] = new[k[2]]
def parent(w, tid, oid, kids, ttype, ok, unit, name=None, judge=None, end=None, **kw):
    """A Task that groups others. Time and baseline stay on its children, unless kw says otherwise."""
    for t in kids: t["ParentTaskId"] = tid
    q = dict(obs=0, base=0) | kw
    return add_task(w, tid, oid, min(t["TaskPeriodStart"] for t in kids), end or max(t["TaskPeriodEnd"] for t in kids), ttype, ok, unit, name=name, judge=judge, **q)
def expect(o, *claims, before=5):
    """A planned Outcome is recorded as Pending, with its planned value, before the spending starts."""
    o["OutcomeReportedDateTime"] = day0(o["OutcomePeriodStart"]) - td(before)
    if o["OutcomeStatus"] == "Pending": o["OutcomeUpdatedDateTime"] = ASOF
    for v in values:
        if v["OutcomeId"] == o["OutcomeId"] and v["OriginalValueClaimId"] is None:
            v["ValueUpdatedDateTime"] = max(v["ValueUpdatedDateTime"], o["OutcomeUpdatedDateTime"]); v["ValueReportedDateTime"] = o["OutcomeReportedDateTime"]
total = lambda rows, c: round(sum(r[c] or 0 for r in rows), 2)
of = lambda w: [t for t in tasks if t["WorkloadId"] == w]

def support_outcomes():
    """One Outcome a month: contacts that still needed an agent, against one contact for every ticket."""
    w, items = "support_bot", take("support_bot"); month_of = {i: e[0]["OutcomePeriodStart"].month for i, e in items.items()}
    kids = defaultdict(list)
    for t in of(w): kids[t["OutcomeId"]].append(t)
    for i, e in items.items():
        last = kids[i][-1]
        if e[0]["OutcomeEntryNotes"] == "Ticket reopened inside the window":
            last["TaskMetrics"] = json.dumps(json.loads(last["TaskMetrics"]) | {"x_ReopenedInWindow": True}); last["TaskUpdatedDateTime"] = max(last["TaskUpdatedDateTime"], e[0]["OutcomeUpdatedDateTime"] if e[0]["OutcomeStatus"] == "Pending" else last["TaskPeriodEnd"] + td(6))
        if len(kids[i]) > 1:                 # two sessions: the ticket groups them. One session: the session is the whole Task
            parent(w, i, i, kids[i], last["TaskType"], last["TaskQualityBarMet"], "Minutes", judge=("svc_handoff_rule", "System"))
    relink(w, lambda t: f"support_cost_2026_{month_of[t['OutcomeId']]:02d}")
    for mo, done in ((11, D(12, 8, 2)), (12, None)):
        mine = {i: e for i, e in items.items() if month_of[i] == mo}; s, e = month(D(mo, 1)); oid = f"support_cost_2026_{mo:02d}"
        kw = dict(objective=SUPPORT, name=f"Fewer contacts that need an agent, {s:%B}", by=("emp_1102", "Support Operations"))
        o = add_outcome(w, oid, s, e, "Support Cost Reduction", "Agent Contacts", True, sum(not x[0]["OutcomeQualityBarMet"] for x in mine.values()), base=len(mine), confirmed=done,
            notes="Baseline is one agent contact for every ticket. Contacts fell by more than a third" if done else "Month to date, December 1 to 20", **kw)
        pack = ("emp_2004", "FP&A", "CC-402 BPO Support OpEx", "Audit File Share")
        standard_claim(o, "cco", "CCO", "Cost Reduction", 8.5, 2380, "emp_1101", cutoff=D(12, 9) if done else None, booked=(D(12, 10, 3), *pack, "attest_support_bot_2026_11_v1") if done else None)
        expect(o)
        back = sorted(i for i, x in mine.items() if len(x) > 1)
        if back:
            add_outcome(w, oid, s, e, "Support Cost Reduction", "Agent Contacts", True, len(back), base=0, att=0, qual=0, n=2, confirmed=D(12, 17), reported=D(12, 16, 5),
                notes=f"{len(back)} tickets reopened after confirmation: {', '.join(back)}. The month still meets its bar", **kw)
            add_value(o, f"val_{oid}_cco_adj1", "CCO", "Cost Reduction", 8.5, real=-8.5 * len(back), by="emp_1101", period=month(D(12, 16)), reported=D(12, 17, 6), cutoff=D(12, 17, 6),
                booked=(D(12, 18, 3), *pack, "attest_support_bot_2026_12_adj_v1"))

FEATURE = {"Trim image payloads": "faster_product_pages", "Cache price lookup": "faster_product_pages", "Add invoice export": "invoice_requests_down", "Paginate order history": "order_questions_down",
           "Fix refund rounding": "tax_refund_errors_down", "Validate tax codes": "tax_refund_errors_down"}
def coding_outcomes():
    """One Outcome for each feature, judged by what it changed, and one for the quarter's maintenance. A release is a Task."""
    w, items = "coding_agent", take("coding_agent"); up = "less_downtime_2026_q4"
    ticket = {t["TaskId"]: t for t in of(w) if not t["ParentTaskId"]}
    rel = {i: t["OutcomeId"] for i, t in ticket.items()}
    root = lambda t: ticket[t["ParentTaskId"] or t["TaskId"]]
    relink(w, lambda t: UNL if rel[root(t)["TaskId"]] == UNL else FEATURE.get(root(t)["TaskName"], up))
    main = {"rel_2026_11_a": "invoice_requests_down", "rel_2026_11_b": "order_questions_down", "rel_2026_11_c": "faster_product_pages", "rel_2026_12_a": "faster_product_pages", "rel_2026_12_b": "tax_refund_errors_down"}
    ship = {}
    for r, e in items.items():               # testing and shipping carry the release's main Outcome; each ticket keeps its own
        back = r == "rel_2026_11_b"; ship[r] = e[0]["OutcomePeriodEnd"]
        parent(w, r, main[r], [t for i, t in ticket.items() if rel[i] == r], "Code Release", not back, "Hours", name=f"Release {r[4:].replace('_', '.')}", judge=("emp_1302", "Product Operations"), end=ship[r],
            obs=1.5, fr=.5, rw=18 if back else 0, updated=ship[r] + td(3) if back else None)
    first = lambda oid: min(t["TaskPeriodStart"] for t in of(w) if t["OutcomeId"] == oid)
    by, cpo = ("emp_1302", "Product Operations"), ("CPO", "emp_1303")
    def feature(oid, last, otype, unit, ok, obs, rw, base, days, rate, planned, name, objective, notes, cat="Cost Reduction"):
        o = add_outcome(w, oid, first(oid), ship[last], otype, unit, ok, obs, 0, rw, base, confirmed=ship[last] + td(days), by=by, name=name, objective=objective, notes=notes)
        standard_claim(o, "cpo", cpo[0], cat, rate, planned, cpo[1]); expect(o); return o
    apart = "Phone and email only, so it does not overlap the support bot"
    feature("faster_product_pages", "rel_2026_12_b", "Online Order Growth", "Orders", True, 118, 6, None, 7, 42, 3360, "Faster product pages bring more orders", ORDERS, "Orders above the control group. Four releases, seven-day window", "Incremental Margin")
    o = feature("invoice_requests_down", "rel_2026_11_c", "Fewer Agent Contacts", "Agent Contacts", True, 52, 0, 120, 14, 8.5, 510, "Fewer invoice requests need an agent", SUPPORT, apart)
    feature("order_questions_down", "rel_2026_11_b", "Fewer Agent Contacts", "Agent Contacts", False, 71, 0, 60, 14, 8.5, 340, "Fewer order questions need an agent", SUPPORT, "Phone and email only, so it does not overlap the support bot. Rolled back three days after release, and contacts rose while it was broken")
    feature("tax_refund_errors_down", "rel_2026_12_b", "Fewer Agent Contacts", "Agent Contacts", True, 47, 0, 84, 14, 8.5, 425, "Fewer tax and refund errors to correct", SUPPORT, apart)
    at = D(12, 14, 6)                        # confirmed on December 8, then withdrawn
    a = add_outcome(w, o["OutcomeId"], o["OutcomePeriodStart"], o["OutcomePeriodEnd"], o["OutcomeType"], "Agent Contacts", False, 68, 0, 9, 0, 0, -1, 2, confirmed=at + td(1), by=by, reported=at, name=o["OutcomeName"], objective=SUPPORT,
        notes="Exported totals were wrong; feature withdrawn after confirmation. The contacts came back, with nine more to fix the errors")
    add_value(o, "val_invoice_requests_down_cpo_adj1", "CPO", "Cost Reduction", 8.5, real=a["NetOutcomeQuantity"] * 8.5, by=cpo[1], period=month(at), reported=at + td(2), cutoff=at + td(2))
    o = add_outcome(w, up, D(10, 1), datetime(2027, 1, 1), "Less Downtime", "Downtime Hours", True, 4.5, base=9, objective=SAFE, name="Less unplanned downtime this quarter", notes="One Outcome covers all of the quarter's maintenance. Quarter to date")
    standard_claim(o, "cpo", "CPO", "Incremental Margin", 900, 2700, cpo[1]); expect(o)

def soc_outcomes():
    """Two kinds of change: analyst hours that came back each month, and real breaches contained. A routine incident is a Task."""
    w, items = "soc_triage", take("soc_triage"); kids = defaultdict(list)
    for t in of(w): kids[t["OutcomeId"]].append(t)
    breach = dict(zip([i for i in items if items[i][0]["OutcomeName"] in ("Exposed admin endpoint", "Leaked service token")], ("admin_endpoint_contained", "service_token_contained")))
    dest = {i: breach.get(i, f"analyst_time_2026_{e[0]['OutcomePeriodStart'].month:02d}") for i, e in items.items()}
    for i, e in items.items():
        closer = max(kids[i], key=lambda t: t["TaskPeriodEnd"])                    # the investigation that closes the incident decides
        recur = e[0]["OutcomeEntryNotes"] == "Same activity came back inside the window"
        parent(w, i, i, kids[i], "Security Incident", closer["TaskQualityBarMet"], "Minutes", name=e[0]["OutcomeName"], judge=("emp_1401", "Security Operations"), metrics={"x_Recurred": True} if recur else None, updated=e[0]["OutcomeUpdatedDateTime"] if recur else None)
    relink(w, lambda t: dest[t["OutcomeId"]])
    for t in tasks:
        if t["UpstreamOutcomeId"] in breach: t["UpstreamOutcomeId"] = breach[t["UpstreamOutcomeId"]]
    by = ("emp_1401", "Security Operations"); hours = lambda ts, c: round(total(ts, c) / 60, 2)
    for mo in (11, 12):
        oid = f"analyst_time_2026_{mo:02d}"; s, e = month(D(mo, 1)); ts = [t for t in of(w) if t["OutcomeId"] == oid]; done = e + td(14, hours=2)
        o = add_outcome(w, oid, s, e, "Analyst Time Returned", "Hours", True, 0, hours(ts, "TaskFrictionQuantity"), hours(ts, "TaskReworkPenaltyQuantity"), hours(ts, "BaselineTaskQuantity"), confirmed=done, by=by, objective=TIME,
            name=f"Analysts get time back, {s:%B}", notes="Baseline is the analyst time these alerts used to take. Friction is checking; rework is alerts an analyst took over" if done <= ASOF else "Month to date, December 1 to 20")
        standard_claim(o, "coo", "COO", "Productivity Capacity", 62, 4650, "emp_1402"); expect(o)
    for i, oid in breach.items():
        en = items[i][0]["OutcomePeriodEnd"]
        o = add_outcome(w, oid, items[i][0]["OutcomePeriodStart"], en, "Breach Contained", "Breaches", True, 1, confirmed=en + td(14), by=by, objective=SAFE, name={"admin": "Exposed admin endpoint contained", "servi": "Leaked service token contained"}[oid[:5]],
            notes="No recurrence in 14 days. Nobody plans a breach, so there was no plan to record first")
        standard_claim(o, "ciso", "CISO", "Risk Avoidance", 40, None, "emp_1403", unit="Risk Points")
        standard_claim(o, "ciso_usd", "CISO", "Risk Avoidance", 4200, None, "emp_1403", reported=D(12, 18, 1), cutoff=D(12, 18), booked=(D(12, 19, 2), "emp_2002", "Internal Audit", None, "GRC Register", f"risk_{i[4:]}_v2"))
        values[-1]["ValueStatus"] = "Reported"      # an avoided loss changes no budget, so it is attested with evidence but not booked

def sales_outcomes():
    """An accepted lead is a handoff. The change would have been more real sales opportunities. It supports no current Objective."""
    w, items = "sales_outreach_agent", take("sales_outreach_agent"); oid = "outbound_pipeline_2026_11"
    for t in of(w):
        if t["OutcomeId"] in items: t["TaskMetrics"] = json.dumps({"x_LeadAccepted": True, "x_BecameOpportunity": items[t["OutcomeId"]][0]["OutcomeQualityBarMet"]})
    won = sum(e[0]["OutcomeQualityBarMet"] for e in items.values()); review = total([t for t in of(w) if t["TaskQualityBarMet"]], "TaskFrictionQuantity")
    relink(w, lambda t: oid)
    o = add_outcome(w, oid, D(11, 1), D(12, 1), "Pipeline Growth", "Opportunities", False, won, confirmed=D(12, 15, 2), by=("emp_1502", "Sales Operations"), name="More sales pipeline from outbound email", notes=f"{len(items)} leads were handed over and {won} became real opportunities, against a target of 25")
    standard_claim(o, "cro", "CRO", "Incremental Margin", 35, 875, "emp_1503"); expect(o)
    add_value(o, f"val_{oid}_cro_adj1", "CRO", "Incremental Margin", .8, real=-review * .8, by="emp_1503", period=month(D(12, 15)))

def contract_outcomes():
    """A reviewed contract is a Task. The change is that Legal spends less time on contracts."""
    w, items = "contract_review", take("contract_review"); oid = "contract_time_2026_12"; kids = defaultdict(list)
    for t in of(w): kids[t["OutcomeId"]].append(t)
    for i, e in items.items():               # on three contracts the baseline is kept for the whole review, so its two steps have none
        whole = kids[i][0]["BaselineTaskQuantity"] is None
        parent(w, i, i, kids[i], "Contract Review", e[0]["OutcomeQualityBarMet"], "Hours", judge=("emp_1602", "Legal"), base=6 if whole else 0)
    relink(w, lambda t: oid)
    ts = of(w); s, e = month(D(12, 1))
    o = add_outcome(w, oid, s, e, "Legal Review Time Reduction", "Hours", True, total(ts, "ObservedTaskQuantity"), total(ts, "TaskFrictionQuantity"), total(ts, "TaskReworkPenaltyQuantity"), total(ts, "BaselineTaskQuantity"), objective=TIME,
        name="Legal spends less time on contracts", notes=f"{len(items)} contracts so far. The 30-day window closes on January 31")
    standard_claim(o, "gc", "General Counsel", "Cost Reduction", 110, 5775, "emp_1603"); expect(o)

support_outcomes(); coding_outcomes(); soc_outcomes(); sales_outcomes(); contract_outcomes()
for o in outcomes:
    if o["WorkloadId"] in ("workforce_assistant", "catalog_enrichment", "checkout_fraud", "product_search") and o["OutcomeEntryNumber"] == 1: expect(o)

# The company's own goal-tracking system. A helper for reporting, not a VEST dataset. CurrentValue is for MeasureMonth, the last full month. MeasureVolume is what a
# rate is divided by in that month: orders, for support cost per order.
OBJECTIVES = [("okr_profitable_growth_2026", None, "Company", "Grow profitably", "CEO", "Operating margin", "Percent", 8, 10, 9.4, "At Risk", None),
        (ORDERS, "okr_profitable_growth_2026", "Team", "Grow online orders", "CRO", "Completed orders a month", "Orders", 38000, 42000, 40300, "At Risk", None),
        (SUPPORT, "okr_profitable_growth_2026", "Team", "Lower support cost", "CCO", "Support cost per order", "USD", 2.1, 1.4, 1.46, "On Track", 40300),
        (SAFE, "okr_profitable_growth_2026", "Team", "Keep the store safe and available", "CIO", "Unplanned downtime hours a month", "Downtime Hours", 3, 1, 1.7, "At Risk", None),
        (TIME, "okr_profitable_growth_2026", "Team", "Give teams time back", "COO", "Hours returned a month", "Hours", 0, 680, 640, "On Track", None)]
OBJECTIVES = [dict(zip("ObjectiveId ParentObjectiveId ObjectiveLevel ObjectiveName ObjectiveOwnerRole MeasureName MeasureUnit BaselineValue TargetValue CurrentValue ObjectiveStatus MeasureVolume".split(), r)) | dict(MeasureMonth=D(11, 1), ObjectivePeriodStart=datetime(2026, 1, 1), ObjectivePeriodEnd=datetime(2027, 1, 1), ObjectiveUpdatedDateTime=ASOF) for r in OBJECTIVES]


# ---------------------------------------------------------------- UNLINKED Task and Outcome rows (Atomic workloads only)
for w in ("support_bot", "coding_agent", "soc_triage", "sales_outreach_agent", "contract_review"):
    td_ = [k[3] for k in tel if k[1] == w and k[2] == UNL]
    od_ = [k[3] for k, v in tel.items() if k[1] == w and v["o"] == UNL]
    t = add_task(w, UNL, UNL, min(td_), max(td_) + td(1), UNL, False, UNL, 0, base=0, att=0)
    t["TaskReportedDateTime"], t["TaskUpdatedDateTime"] = min(td_) + td(1), max(td_) + td(1)
    add_outcome(w, UNL, min(od_), max(od_) + td(1), UNL, UNL, False, 0, base=0, att=0, reported=min(od_) + td(1), updated=max(od_) + td(1))

# ---------------------------------------------------------------- CostAndUsage: FOCUS 1.5 charge rows built from the same usage
charges = []
METERS = [("input", "Uncached Input Tokens", "Input", "Uncached", None, 0), ("cache-write-5m", "Cache Write Input Tokens, 5 Minutes", "Input", "Write", "5m", 1),
          ("cache-write-1h", "Cache Write Input Tokens, 1 Hour", "Input", "Write", "1h", 2), ("cache-read", "Cache Read Input Tokens", "Input", "Read", None, 3),
          ("output", "Output Tokens", "Output", None, None, 4)]
def charge(scope, d, qty, unit, price, punit, pqty, **kw):
    prov, acct, sub, svc, res, _ = scope; cost = f"{pqty * price:.10f}".rstrip("0").rstrip("."); m = month(d)
    charges.append(dict(BilledCost=cost, BillingAccountId=acct, BillingAccountName="Synthetic Org", BillingCurrency="USD", BillingPeriodEnd=m[1], BillingPeriodStart=m[0],
        ChargeCategory="Usage", ChargeClass=None, ChargeFrequency="Usage-Based", ChargePeriodEnd=d + td(1), ChargePeriodStart=d, ConsumedQuantity=qty, ConsumedUnit=unit,
        ContractedCost=cost, ContractedUnitPrice=price, EffectiveCost=cost, HostProviderName=prov, InvoiceIssuerName=prov, ListCost=cost, ListUnitPrice=price,
        PricingCategory="Standard", PricingQuantity=pqty, PricingUnit=punit, ServiceName=svc, ServiceProviderName=prov, SubAccountId=sub, SubAccountName=sub, ResourceId=res, **kw))
for (scope, d), u in sorted(usage.items(), key=lambda x: (x[0][1], str(x[0][0]))):
    model = scope[5]; api = scope[3] == "Claude API"; gap = R.uniform(0, .012) if api else 0   # calls no instrumentation captured
    fam = model.split("-")[1].title()
    for sku, meter, direction, action, dur, ri in METERS:
        q = {"input": u[0], "cache-write-5m": u[1] if api else 0, "cache-write-1h": 0 if api else u[1], "cache-read": u[2], "output": u[3]}[sku]
        if not q: continue
        q = round(q * (1 + gap)); det = {"ModelDeveloper": "Anthropic", "ModelId": model, "ModelFamily": f"Claude {fam}", "ModelVersion": "5.5", "TokenDirection": direction}
        if action: det["TokenCacheAction"] = action
        if dur: det["x_CacheDuration"] = dur
        charge(scope, d, q, "Tokens", RATE[model][ri], "1000000 Tokens", q / 1e6, ServiceCategory="AI and Machine Learning", ServiceSubcategory="Generative AI", SkuId=f"{model}/{sku}",
            SkuMeter=meter, SkuPriceId=f"{model}/{sku}/standard/global", SkuPriceDetails=json.dumps(det, separators=(",", ":")), ChargeDescription=f"{scope[3]}: {model}, {meter}")
for d in alldays(D(10, 1), LAST):
    for g in GPUS:
        charge(("AWS", ACCT, "synthetic-aws-prod", "Amazon Elastic Compute Cloud", g, None), d, 24, "Hours", GPU_HOUR, "Hours", 24, ServiceCategory="Compute", ServiceSubcategory="Virtual Machines",
            SkuId="synthetic-g6-2xlarge", SkuMeter="Instance Hours", SkuPriceId="synthetic-g6-2xlarge/on-demand/us-east-1", RegionId="us-east-1", RegionName="US East (N. Virginia)", ResourceName="inference-pool", ResourceType="Instance",
            SkuPriceDetails=json.dumps({"InstanceType": "g6.2xlarge", "CoreCount": 8, "MemorySize": 32, "GpuCount": 1}, separators=(",", ":")), ChargeDescription="g6.2xlarge Linux, on demand, one GPU")

trows = []
for (s, w, t, d), v in sorted(tel.items(), key=lambda x: (x[0][3], x[0][1], x[0][2], str(x[0][0]))):
    trows.append(dict(TaskId=t, OutcomeId=v["o"], WorkloadId=w, ServiceProviderName=s[0], BillingAccountId=s[1], ResourceId=s[4], ServiceName=s[3], SubAccountId=s[2], ModelId=s[5],
        TelemetryPeriodStart=d, TelemetryPeriodEnd=d + td(1), ActivityUnit=v["au"], InvocationCount=None if v["n"] is None else int(v["n"]), InputTokenCount=v["i"], OutputTokenCount=v["out"],
        CacheReadTokenCount=v["cr"], CacheWriteTokenCount=v["cw"], InvocationDurationMs=v["ms"], ActivityQuantity=v["aq"], ActivityWeight=round(v["wt"], 4)))

FOCUS_COLS = """BilledCost BillingAccountId BillingAccountName BillingCurrency BillingPeriodEnd BillingPeriodStart ChargeCategory ChargeClass ChargeDescription ChargeFrequency
ChargePeriodEnd ChargePeriodStart ConsumedQuantity ConsumedUnit ContractedCost ContractedUnitPrice EffectiveCost HostProviderName InvoiceIssuerName ListCost ListUnitPrice PricingCategory
PricingQuantity PricingUnit RegionId RegionName ResourceId ResourceName ResourceType ServiceCategory ServiceName ServiceProviderName ServiceSubcategory SkuId SkuMeter SkuPriceDetails SkuPriceId
SubAccountId SubAccountName""".split()
def write(name, rows, cols=None):
    cols = cols or list(rows[0])
    assert not {k for r in rows for k in r} - set(cols)
    with open((SUPPORT_DIR if name == "Objective" else DATA_DIR) / f"{name}.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f, lineterminator="\n"); wr.writerow(cols)
        for r in rows: wr.writerow(["" if (v := r.get(c)) is None else str(v).upper() if isinstance(v, bool) else iso(v) for c in cols])
    print(f"{name}: {len(rows):,} rows, {len(cols)} columns")
write("CostAndUsage", charges, FOCUS_COLS); write("Telemetry", trows)
for o in outcomes: o["OutcomeConfirmationDueDateTime"] = due(o)
write("Task", sorted(tasks, key=lambda r: (r["WorkloadId"], r["TaskPeriodStart"], r["TaskId"])))
write("Outcome", sorted(outcomes, key=lambda r: (r["WorkloadId"], r["OutcomePeriodStart"], r["OutcomeId"], r["OutcomeEntryNumber"])))
write("Value", sorted(values, key=lambda r: (r["WorkloadId"], r["ValuePeriodStart"], r["ValueClaimId"])))
write("Objective", OBJECTIVES)
