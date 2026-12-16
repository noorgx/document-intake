"""Generates invented invoices as PDFs in 3 layouts (60 files) plus ground truth, for testing the
extraction pipeline. Companies, people and amounts are fictional.
Usage: uv run --with reportlab python scripts/generate_invoices.py"""

import json
import random
from datetime import date, timedelta
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

OUT = Path(__file__).resolve().parent.parent / "corpus" / "invoices"
rng = random.Random(20261216)
VENDORS = [("Brightloop Supplies Ltd", "GB123456789"), ("Kelpworks GmbH", "DE811907980"), ("Northbeam Logistics Inc", "US-EIN 84-2219034"),
           ("Quarry Labs BV", "NL859123784B01"), ("Tidewater Office Co", "US-EIN 47-1183390"), ("Copperfield Print SARL", "FR40303265045")]
BUYERS = ["Northwind Ledger, Inc.", "Acme Analytics LLC", "Harbor & Pine Studio", "Fernmetrics Ltd"]
ITEMS = [("Paper A4, 80gsm, box of 5 reams", 24.50), ("Toner cartridge, black", 89.00), ("Freight, pallet", 145.00), ("Desk chair, ergonomic", 329.00),
         ("Monthly cleaning service", 410.00), ("Business cards, 500", 38.00), ("USB-C dock", 179.00), ("Label printer rolls", 12.75)]
CURRENCY = {"GB": ("GBP", 0.20), "DE": ("EUR", 0.19), "NL": ("EUR", 0.21), "FR": ("EUR", 0.20), "US": ("USD", 0.0)}


def invoice(i: int) -> dict:
    vendor, tax_id = rng.choice(VENDORS)
    country = tax_id[:2]
    currency, vat = CURRENCY[country]
    issued = date(2026, 9, 1) + timedelta(days=rng.randint(0, 100))
    lines = []
    for _ in range(rng.randint(1, 5)):
        desc, price = rng.choice(ITEMS)
        qty = rng.randint(1, 12)
        lines.append({"description": desc, "quantity": qty, "unit_price": price, "amount": round(qty * price, 2)})
    subtotal = round(sum(x["amount"] for x in lines), 2)
    tax = round(subtotal * vat, 2)
    return {
        "invoice_number": f"{['INV', 'BL', 'NB'][i % 3]}-{2026}-{1000 + i}",
        "vendor_name": vendor, "vendor_tax_id": tax_id, "buyer_name": rng.choice(BUYERS),
        "issue_date": issued.isoformat(), "due_date": (issued + timedelta(days=rng.choice([14, 30, 45]))).isoformat(),
        "currency": currency, "subtotal": subtotal, "tax": tax, "total": round(subtotal + tax, 2), "line_items": lines,
    }


def money(v: float, cur: str) -> str:
    sym = {"GBP": "£", "EUR": "€", "USD": "$"}[cur]
    return f"{sym}{v:,.2f}"


def layout_classic(c, d):
    w, h = A4
    c.setFont("Helvetica-Bold", 18)
    c.drawString(20 * mm, h - 25 * mm, d["vendor_name"])
    c.setFont("Helvetica", 9)
    c.drawString(20 * mm, h - 31 * mm, f"VAT / Tax ID: {d['vendor_tax_id']}")
    c.setFont("Helvetica-Bold", 14)
    c.drawRightString(w - 20 * mm, h - 25 * mm, "INVOICE")
    c.setFont("Helvetica", 10)
    for k, (label, val) in enumerate([("Invoice no.", d["invoice_number"]), ("Date", d["issue_date"]), ("Due", d["due_date"])]):
        c.drawRightString(w - 20 * mm, h - (33 + 6 * k) * mm, f"{label}: {val}")
    c.drawString(20 * mm, h - 50 * mm, "Bill to:")
    c.drawString(20 * mm, h - 56 * mm, d["buyer_name"])
    y = h - 75 * mm
    c.setFont("Helvetica-Bold", 10)
    for x, t in [(20, "Description"), (120, "Qty"), (140, "Unit"), (170, "Amount")]:
        c.drawString(x * mm, y, t)
    c.setFont("Helvetica", 10)
    for li in d["line_items"]:
        y -= 7 * mm
        c.drawString(20 * mm, y, li["description"])
        c.drawString(120 * mm, y, str(li["quantity"]))
        c.drawString(140 * mm, y, money(li["unit_price"], d["currency"]))
        c.drawString(170 * mm, y, money(li["amount"], d["currency"]))
    y -= 14 * mm
    for label, val in [("Subtotal", d["subtotal"]), ("Tax", d["tax"]), ("Total due", d["total"])]:
        c.drawRightString(165 * mm, y, label)
        c.drawString(170 * mm, y, money(val, d["currency"]))
        y -= 6 * mm


def layout_modern(c, d):
    w, h = A4
    c.setFillColor(colors.HexColor("#1f3a5f"))
    c.rect(0, h - 40 * mm, w, 40 * mm, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 20)
    c.drawString(20 * mm, h - 22 * mm, "Tax invoice")
    c.setFont("Helvetica", 10)
    c.drawString(20 * mm, h - 30 * mm, f"{d['vendor_name']}  |  Reg. {d['vendor_tax_id']}")
    c.setFillColor(colors.black)
    c.setFont("Helvetica", 10)
    c.drawString(20 * mm, h - 52 * mm, f"Customer: {d['buyer_name']}")
    c.drawString(120 * mm, h - 52 * mm, f"Number {d['invoice_number']}")
    c.drawString(120 * mm, h - 58 * mm, f"Issued {date.fromisoformat(d['issue_date']).strftime('%d %B %Y')}")
    c.drawString(120 * mm, h - 64 * mm, f"Pay by {date.fromisoformat(d['due_date']).strftime('%d %B %Y')}")
    y = h - 85 * mm
    for li in d["line_items"]:
        c.drawString(20 * mm, y, f"{li['quantity']} x {li['description']} @ {money(li['unit_price'], d['currency'])}")
        c.drawRightString(w - 20 * mm, y, money(li["amount"], d["currency"]))
        y -= 7 * mm
    y -= 6 * mm
    c.line(110 * mm, y + 4 * mm, w - 20 * mm, y + 4 * mm)
    for label, val in [("Net", d["subtotal"]), ("VAT", d["tax"]), ("Gross total", d["total"])]:
        c.drawString(110 * mm, y, label)
        c.drawRightString(w - 20 * mm, y, money(val, d["currency"]))
        y -= 6 * mm


def layout_compact(c, d):
    w, h = A4
    c.setFont("Courier-Bold", 12)
    c.drawString(15 * mm, h - 20 * mm, d["vendor_name"].upper())
    c.setFont("Courier", 9)
    rows = [f"TAX REF ........ {d['vendor_tax_id']}", f"DOCUMENT ....... {d['invoice_number']}", f"DATE ........... {d['issue_date'].replace('-', '/')}",
            f"TERMS .......... due {d['due_date'].replace('-', '/')}", f"SOLD TO ........ {d['buyer_name']}", ""]
    for li in d["line_items"]:
        rows.append(f"{li['description'][:34]:<34} {li['quantity']:>3} {li['amount']:>12,.2f}")
    rows += ["", f"{'SUBTOTAL':<38} {d['subtotal']:>12,.2f}", f"{'TAX':<38} {d['tax']:>12,.2f}", f"{'TOTAL ' + d['currency']:<38} {d['total']:>12,.2f}"]
    for k, r in enumerate(rows):
        c.drawString(15 * mm, h - (32 + 5 * k) * mm, r)


LAYOUTS = {"classic": layout_classic, "modern": layout_modern, "compact": layout_compact}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    truth = {}
    for i in range(60):
        layout = list(LAYOUTS)[i % 3]
        d = invoice(i)
        name = f"{layout}-{i:02d}.pdf"
        c = canvas.Canvas(str(OUT / name), pagesize=A4)
        c.setTitle(d["invoice_number"])
        LAYOUTS[layout](c, d)
        c.showPage()
        c.save()
        truth[name] = {"layout": layout, **d}
    (OUT / "truth.json").write_text(json.dumps(truth, indent=1, ensure_ascii=True), encoding="utf-8")
    print(f"{len(truth)} invoices in 3 layouts")


if __name__ == "__main__":
    main()
