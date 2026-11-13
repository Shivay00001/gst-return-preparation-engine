#!/usr/bin/env python3
"""GST Return Preparation Engine — 270 item #3.

Rules (CGST Act, 2017 + CGST Rules; verify on gst.gov.in / with a CA):
- GSTR-1 (outward supplies) due 11th of the next month; GSTR-3B
  (summary return + tax payment) due 20th of the next month
  (monthly regular filers). Sec 37 / Sec 39.
- GST rates: 0%, 5%, 12%, 18%, 28% (rate slabs under the CGST rate
  notifications; 28% slab items are few — rate is user-entered).
- Intra-state: tax splits equally CGST + SGST. Inter-state: IGST.
- Reverse charge (Sec 9(3)/9(4)): supplier does not charge tax;
  recipient pays in cash and the RCM tax is shown separately — it is
  NOT part of the supplier's output tax here, and RCM paid in cash
  is eligible as ITC to the recipient (subject to Sec 16/17).
- ITC utilisation order (Sec 49 + Rule 88A): IGST credit first
  against IGST, then CGST, then SGST; CGST credit against CGST then
  IGST; SGST credit against SGST then IGST; balance in cash.
- Late fee (Sec 47): Rs 50/day (Rs 20/day for a nil return).
  Caps per CBIC notifications: nil return Rs 500; turnover up to
  Rs 1.5 crore Rs 2,000; Rs 1.5–5 crore Rs 5,000; above Rs 5 crore
  Rs 10,000. (GSTR-1 and GSTR-3B each attract their own late fee;
  this engine reports the GSTR-3B late fee and the GSTR-1 late fee
  separately.)
- Interest (Sec 50): 18% p.a. on the tax paid late in cash, from
  the day after the due date to the payment date.
- Nil return = no outward supplies and no purchases in the period.
"""
import calendar
import datetime

RATES = {0, 5, 12, 18, 28}
CAPS = [(1.5, 2000.0), (5.0, 5000.0), (float("inf"), 10000.0)]


def _num(v, field):
    try:
        n = float(v)
    except (TypeError, ValueError):
        raise ValueError("%s must be a number" % field)
    if n < 0:
        raise ValueError("%s cannot be negative" % field)
    return round(n, 2)


def _rows(payload, key):
    rows = payload.get(key) or []
    if not isinstance(rows, list):
        raise ValueError("%s must be a list" % key)
    out = []
    for i, r in enumerate(rows):
        if not isinstance(r, dict):
            raise ValueError("%s[%d] must be an object" % (key, i))
        taxable = _num(r.get("taxable", 0), "%s[%d].taxable" % (key, i))
        rate = r.get("rate", 0)
        try:
            rate = int(rate)
        except (TypeError, ValueError):
            raise ValueError("%s[%d].rate must be 0/5/12/18/28" % (key, i))
        if rate not in RATES:
            raise ValueError("%s[%d].rate must be 0/5/12/18/28" % (key, i))
        place = str(r.get("place", "intra")).strip().lower()
        if place not in ("intra", "inter"):
            raise ValueError("%s[%d].place must be intra or inter" % (key, i))
        out.append({
            "desc": str(r.get("desc", "") or "")[:200],
            "taxable": taxable, "rate": rate, "place": place,
            "reverse_charge": bool(r.get("reverse_charge", False)),
            "itc_eligible": bool(r.get("itc_eligible", True)),
        })
    return out


def parse_inputs(payload):
    if not isinstance(payload, dict):
        raise ValueError("payload must be an object")
    period = str(payload.get("period", "")).strip()
    try:
        y, m = period.split("-")
        y, m = int(y), int(m)
        if not 1 <= m <= 12:
            raise ValueError()
    except ValueError:
        raise ValueError("period must be YYYY-MM")
    filing = payload.get("filing_date")
    if filing:
        try:
            filing = datetime.date.fromisoformat(str(filing).strip())
        except ValueError:
            raise ValueError("filing_date must be YYYY-MM-DD")
    else:
        filing = datetime.date.today()
    turnover = _num(payload.get("turnover_cr", 0), "turnover_cr")
    return {"period": (y, m), "filing_date": filing,
            "turnover_cr": turnover,
            "sales": _rows(payload, "sales"),
            "purchases": _rows(payload, "purchases")}


def _split(taxable, rate, place):
    tax = round(taxable * rate / 100.0, 2)
    if place == "intra":
        return {"cgst": round(tax / 2, 2), "sgst": round(tax / 2, 2),
                "igst": 0.0, "total": tax}
    return {"cgst": 0.0, "sgst": 0.0, "igst": tax, "total": tax}


def _cap(turnover_cr, nil):
    if nil:
        return 500.0
    for limit, cap in CAPS:
        if turnover_cr <= limit:
            return cap
    return 10000.0


def _late_fee(due, filing, nil, turnover_cr):
    days = max(0, (filing - due).days)
    if days == 0:
        return 0.0, 0
    rate = 20.0 if nil else 50.0
    return round(min(days * rate, _cap(turnover_cr, nil)), 2), days


def _utilise(output, itc):
    """Rule 88A order. Returns (cash_payable_by_head, itc_used_by_head)."""
    avail = dict(itc)
    cash = {}
    used = {"igst": 0.0, "cgst": 0.0, "sgst": 0.0}
    # IGST credit -> IGST, CGST, SGST
    for head in ("igst", "cgst", "sgst"):
        take = min(avail["igst"], output[head])
        avail["igst"] -= take
        used["igst"] += take
        output = dict(output)
        output[head] -= take
    # CGST credit -> CGST, IGST
    for head in ("cgst", "igst"):
        take = min(avail["cgst"], output[head])
        avail["cgst"] -= take
        used["cgst"] += take
        output[head] -= take
    # SGST credit -> SGST, IGST
    for head in ("sgst", "igst"):
        take = min(avail["sgst"], output[head])
        avail["sgst"] -= take
        used["sgst"] += take
        output[head] -= take
    for head in ("igst", "cgst", "sgst"):
        cash[head] = round(output[head], 2)
    return cash, {k: round(v, 2) for k, v in used.items()}


def build(inp):
    y, m = inp["period"]
    ny = y + (1 if m == 12 else 0)
    nm = 1 if m == 12 else m + 1
    due1 = datetime.date(ny, nm, 11)
    due3b = datetime.date(ny, nm, 20)
    filing = inp["filing_date"]
    sales, purchases = inp["sales"], inp["purchases"]
    nil = not sales and not purchases
    output = {"cgst": 0.0, "sgst": 0.0, "igst": 0.0, "total": 0.0}
    rcm_payable = {"cgst": 0.0, "sgst": 0.0, "igst": 0.0, "total": 0.0}
    sales_rows = []
    for r in sales:
        s = _split(r["taxable"], r["rate"], r["place"])
        if r["reverse_charge"]:
            for k in ("cgst", "sgst", "igst", "total"):
                rcm_payable[k] += s[k]
            note = "RCM — tax payable by recipient, not in output tax"
        else:
            for k in ("cgst", "sgst", "igst", "total"):
                output[k] += s[k]
            note = ""
        sales_rows.append({**r, **s, "note": note})
    itc = {"cgst": 0.0, "sgst": 0.0, "igst": 0.0, "total": 0.0}
    itc_blocked = 0.0
    purch_rows = []
    for r in purchases:
        s = _split(r["taxable"], r["rate"], r["place"])
        if r["reverse_charge"]:
            # RCM on purchases: tax paid in cash by recipient; ITC
            # available on it (subject to Sec 16/17) — count it as
            # both cash-payable and ITC, flagged separately.
            for k in ("cgst", "sgst", "igst", "total"):
                rcm_payable[k] += s[k]
            note = "RCM purchase — pay in cash, ITC available"
            if r["itc_eligible"]:
                for k in ("cgst", "sgst", "igst", "total"):
                    itc[k] += s[k]
        elif r["itc_eligible"]:
            for k in ("cgst", "sgst", "igst", "total"):
                itc[k] += s[k]
            note = ""
        else:
            itc_blocked += s["total"]
            note = "ITC not claimed (ineligible / blocked)"
        purch_rows.append({**r, **s, "note": note})
    output = {k: round(v, 2) for k, v in output.items()}
    itc = {k: round(v, 2) for k, v in itc.items()}
    rcm_payable = {k: round(v, 2) for k, v in rcm_payable.items()}
    cash, used = _utilise(dict(output), dict(itc))
    net_cash = round(sum(cash.values()) + rcm_payable["total"], 2)
    fee1, days1 = _late_fee(due1, filing, nil, inp["turnover_cr"])
    fee3b, days3b = _late_fee(due3b, filing, nil, inp["turnover_cr"])
    interest = 0.0
    if days3b > 0 and net_cash > 0:
        interest = round(net_cash * 0.18 * days3b / 365.0, 2)
    return {
        "title": "GST return — %04d-%02d" % (y, m),
        "period": "%04d-%02d" % (y, m),
        "filing_date": filing.isoformat(),
        "due_gstr1": due1.isoformat(), "due_gstr3b": due3b.isoformat(),
        "nil_return": nil,
        "sales_rows": sales_rows, "purchase_rows": purch_rows,
        "output_tax": output, "itc_available": itc,
        "itc_blocked_total": round(itc_blocked, 2),
        "itc_used": used,
        "cash_payable_by_head": cash,
        "rcm_payable": rcm_payable,
        "net_cash_payable": net_cash,
        "late_fee_gstr1": fee1, "late_days_gstr1": days1,
        "late_fee_gstr3b": fee3b, "late_days_gstr3b": days3b,
        "total_late_fee": round(fee1 + fee3b, 2),
        "interest_18pct": interest,
        "total_payable": round(net_cash + fee1 + fee3b + interest, 2),
        "rules": [
            "GSTR-1 due 11th, GSTR-3B due 20th of next month (Sec 37/39).",
            "Late fee Sec 47: Rs 50/day, Rs 20/day nil; caps Rs 500 nil, "
            "Rs 2,000 (turnover <= Rs 1.5 Cr), Rs 5,000 (<= Rs 5 Cr), "
            "Rs 10,000 (above Rs 5 Cr).",
            "Interest Sec 50: 18% p.a. on tax paid late in cash.",
            "ITC utilisation order Sec 49 / Rule 88A: IGST->IGST/CGST/SGST, "
            "CGST->CGST/IGST, SGST->SGST/IGST.",
        ],
    }


def export_text(result, fmt):
    lines = []
    o, i = result["output_tax"], result["itc_available"]
    if fmt == "md":
        lines.append("# " + result["title"])
        lines.append("")
        lines.append("**Period:** %s | **Filing date:** %s | **GSTR-1 due:** %s | **GSTR-3B due:** %s"
                     % (result["period"], result["filing_date"], result["due_gstr1"], result["due_gstr3b"]))
        lines.append("")
        lines.append("Output tax: CGST Rs %.2f, SGST Rs %.2f, IGST Rs %.2f, total Rs %.2f"
                     % (o["cgst"], o["sgst"], o["igst"], o["total"]))
        lines.append("ITC available: CGST Rs %.2f, SGST Rs %.2f, IGST Rs %.2f, total Rs %.2f"
                     % (i["cgst"], i["sgst"], i["igst"], i["total"]))
        lines.append("Net cash payable: Rs %.2f (incl. RCM Rs %.2f)"
                     % (result["net_cash_payable"], result["rcm_payable"]["total"]))
        lines.append("Late fee: GSTR-1 Rs %.2f (%d days), GSTR-3B Rs %.2f (%d days)"
                     % (result["late_fee_gstr1"], result["late_days_gstr1"],
                        result["late_fee_gstr3b"], result["late_days_gstr3b"]))
        lines.append("Interest @18%% p.a.: Rs %.2f" % result["interest_18pct"])
        lines.append("**Total payable: Rs %.2f**" % result["total_payable"])
        lines.append("")
        for r in result["rules"]:
            lines.append("- " + r)
    else:
        lines.append(result["title"])
        lines.append("Period: %s Filing: %s" % (result["period"], result["filing_date"]))
        lines.append("Output tax total: Rs %.2f" % o["total"])
        lines.append("ITC total: Rs %.2f" % i["total"])
        lines.append("Net cash payable: Rs %.2f" % result["net_cash_payable"])
        lines.append("Late fee total: Rs %.2f" % result["total_late_fee"])
        lines.append("Interest: Rs %.2f" % result["interest_18pct"])
        lines.append("Total payable: Rs %.2f" % result["total_payable"])
    return "\n".join(lines) + "\n"
