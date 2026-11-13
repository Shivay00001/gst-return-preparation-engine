#!/usr/bin/env python3
"""Sim tests for gst-return-preparation-engine (no server, no LLM).

Run: python3 test_sim.py
"""
import sys

import gst_return_preparation_engine as E

PASSED = 0
FAILED = []


def check(name, cond, extra=""):
    global PASSED
    if cond:
        PASSED += 1
    else:
        FAILED.append("%s %s" % (name, extra))


def base(**kw):
    p = {"period": "2026-10", "filing_date": "2026-11-20",
         "turnover_cr": 1.0, "sales": [], "purchases": []}
    p.update(kw)
    return p


def main():
    # (a) intra-state 18% sale 1,00,000 -> CGST=SGST=9000, total 18000
    r = E.build(E.parse_inputs(base(sales=[
        {"desc": "Consulting", "taxable": 100000, "rate": 18, "place": "intra"}])))
    check("a: CGST 9000", r["output_tax"]["cgst"] == 9000.0, str(r["output_tax"]))
    check("a: SGST 9000", r["output_tax"]["sgst"] == 9000.0)
    check("a: IGST 0", r["output_tax"]["igst"] == 0.0)
    check("a: total 18000", r["output_tax"]["total"] == 18000.0)
    # (b) inter-state 12% sale 50000 -> IGST 6000
    r = E.build(E.parse_inputs(base(sales=[
        {"desc": "Goods", "taxable": 50000, "rate": 12, "place": "inter"}])))
    check("b: IGST 6000", r["output_tax"]["igst"] == 6000.0, str(r["output_tax"]))
    check("b: CGST 0", r["output_tax"]["cgst"] == 0.0)
    # (c) ITC offsets output: output 18000, ITC intra 18000 -> cash 0
    r = E.build(E.parse_inputs(base(
        sales=[{"taxable": 100000, "rate": 18, "place": "intra"}],
        purchases=[{"taxable": 100000, "rate": 18, "place": "intra"}])))
    check("c: net cash 0", r["net_cash_payable"] == 0.0, str(r["net_cash_payable"]))
    # (d) Rule 88A: IGST ITC offsets CGST. Output CGST 9000/SGST 9000,
    # ITC IGST 18000 -> cash 0, IGST ITC used 18000
    r = E.build(E.parse_inputs(base(
        sales=[{"taxable": 100000, "rate": 18, "place": "intra"}],
        purchases=[{"taxable": 100000, "rate": 18, "place": "inter"}])))
    check("d: net cash 0 via IGST ITC", r["net_cash_payable"] == 0.0,
          str(r["net_cash_payable"]))
    check("d: IGST ITC used 18000", r["itc_used"]["igst"] == 18000.0,
          str(r["itc_used"]))
    # (e) CGST ITC cannot pay SGST: output SGST 9000 only (via inter
    # sale? no — use intra sale 100000@18% = CGST 9000 + SGST 9000;
    # ITC CGST-only 9000 from a CGST-only purchase is impossible in
    # the split model, so instead: output IGST 18000, ITC CGST 9000
    # + SGST 9000 -> CGST ITC pays IGST 9000, SGST ITC pays IGST 9000
    r = E.build(E.parse_inputs(base(
        sales=[{"taxable": 100000, "rate": 18, "place": "inter"}],
        purchases=[{"taxable": 100000, "rate": 18, "place": "intra"}])))
    check("e: CGST+SGST ITC pay IGST, cash 0", r["net_cash_payable"] == 0.0,
          str(r["net_cash_payable"]))
    # (f) late fee: filing 25 Nov, GSTR-3B due 20 Nov -> 5 days x 50 = 250
    r = E.build(E.parse_inputs(base(filing_date="2026-11-25",
        sales=[{"taxable": 10000, "rate": 18, "place": "intra"}])))
    check("f: 3B late 5 days", r["late_days_gstr3b"] == 5, str(r["late_days_gstr3b"]))
    check("f: 3B fee 250", r["late_fee_gstr3b"] == 250.0, str(r["late_fee_gstr3b"]))
    check("f: GSTR-1 late 14 days fee 700", r["late_fee_gstr1"] == 700.0,
          str(r["late_fee_gstr1"]))
    # (g) late-fee cap: turnover <=1.5Cr cap 2000; 100 days late -> 2000
    r = E.build(E.parse_inputs(base(filing_date="2027-02-28", turnover_cr=1.0,
        sales=[{"taxable": 10000, "rate": 18, "place": "intra"}])))
    check("g: 3B fee capped 2000", r["late_fee_gstr3b"] == 2000.0,
          str(r["late_fee_gstr3b"]))
    # (h) nil return: 20/day, cap 500
    r = E.build(E.parse_inputs(base(filing_date="2026-12-20")))
    check("h: nil return", r["nil_return"] is True)
    check("h: nil 3B fee 500 cap", r["late_fee_gstr3b"] == 500.0,
          str(r["late_fee_gstr3b"]))
    # (i) interest 18% p.a.: cash payable 18000, 10 days late from 20 Nov
    # filing 30 Nov -> 18000*0.18*10/365 = 88.77
    r = E.build(E.parse_inputs(base(filing_date="2026-11-30",
        sales=[{"taxable": 100000, "rate": 18, "place": "intra"}])))
    check("i: interest 88.77", r["interest_18pct"] == 88.77,
          str(r["interest_18pct"]))
    # (j) zero rate sale -> zero tax; RCM sale excluded from output tax
    r = E.build(E.parse_inputs(base(sales=[
        {"taxable": 50000, "rate": 0, "place": "intra"},
        {"taxable": 100000, "rate": 18, "place": "intra", "reverse_charge": True}])))
    check("j: RCM not in output", r["output_tax"]["total"] == 0.0,
          str(r["output_tax"]))
    check("j: RCM payable 18000", r["rcm_payable"]["total"] == 18000.0,
          str(r["rcm_payable"]))
    # (k) due dates: period Oct 2026 -> GSTR-1 11 Nov, GSTR-3B 20 Nov
    r = E.build(E.parse_inputs(base()))
    check("k: GSTR-1 due 2026-11-11", r["due_gstr1"] == "2026-11-11")
    check("k: GSTR-3B due 2026-11-20", r["due_gstr3b"] == "2026-11-20")
    # (l) validation
    for bad, why in [
            (base(period="2026-13"), "bad month"),
            (base(sales=[{"taxable": -5, "rate": 18}]), "negative taxable"),
            (base(sales=[{"taxable": 100, "rate": 7}]), "bad rate 7"),
            (base(sales=[{"taxable": 100, "rate": 18, "place": "moon"}]), "bad place"),
            ("not a dict", "non-dict payload"),
    ]:
        try:
            E.parse_inputs(bad)
            check("reject: " + why, False, "no ValueError")
        except ValueError:
            check("reject: " + why, True)
    md = E.export_text(r, "md")
    check("export md has Total payable", "Total payable" in md)
    check("export mentions Sec 47", "Sec 47" in md)

    print("%d passed, %d failed" % (PASSED, len(FAILED)))
    for f in FAILED:
        print("FAIL:", f)
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
