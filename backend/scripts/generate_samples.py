"""Creates the fictional guide PDF and the sample submission files. Dev-only (reportlab, XlsxWriter)."""
import io
from pathlib import Path

import pypdfium2
import xlsxwriter
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph, Table, TableStyle

from app.rules.guide_data import PAGES, RULES

OUT = Path(__file__).parents[2] / "samples"
NAVY, GREY = colors.HexColor("#12305a"), colors.HexColor("#5b6675")
W, H = letter
BODY = ParagraphStyle("b", fontName="Helvetica", fontSize=10, leading=14)
CELL = ParagraphStyle("c", fontName="Helvetica", fontSize=8.5, leading=11)


def para(c, text, y, style=BODY, x=54, width=W - 108):
    p = Paragraph(text, style)
    _, h = p.wrap(width, H)
    p.drawOn(c, x, y - h)
    return y - h


def make_guide(path):
    c = canvas.Canvas(str(path), pagesize=letter)
    c.setTitle("Fictional Underwriting Appetite Guide v1")
    for n in range(1, 23):
        title, body = PAGES[n]
        c.setFillColor(NAVY)
        if n == 1:
            c.rect(0, H - 260, W, 260, fill=1, stroke=0)
            y = para(c, title, H - 110, ParagraphStyle("t", fontName="Helvetica-Bold", fontSize=25, leading=31, textColor=colors.white)) - 100
        else:
            c.setFont("Helvetica-Bold", 17)
            c.drawString(54, H - 78, title)
            y = H - 104
        if body is None:
            body = [f"Page {k}. {v[0]}" for k, v in PAGES.items() if k > 2]
        for line in body:
            y = para(c, line, y) - 8
        rules = [r for r in RULES if r["page"] == n]
        if rules:
            rows = [["Rule", "Requirement", "Result"]] + [
                [r["code"], Paragraph(r["text"], CELL),
                 {"eligible": "Eligible", "refer": "Refer", "outside": "Outside appetite: refer", "info": "Missing: clarify"}[r["outcome"]]]
                for r in rules]
            t = Table(rows, colWidths=[62, 312, 130])
            t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), NAVY), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                                   ("FONTSIZE", (0, 0), (-1, -1), 8.5), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                   ("LINEBELOW", (0, 1), (-1, -1), .4, colors.lightgrey),
                                   ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
            _, h = t.wrap(W - 108, H)
            t.drawOn(c, 54, y - h - 8)
        c.setFillColor(GREY)
        c.setFont("Helvetica", 8)
        c.drawString(54, 34, "FICTIONAL - for software demonstration only. Not an official Tarnfield document.")
        c.drawRightString(W - 54, 34, f"Page {n} of 22")
        c.showPage()
    c.save()


class Doc:
    """Small helper that lays out simple business forms."""

    def __init__(self, title, sub):
        self.buf = io.BytesIO()
        self.c = canvas.Canvas(self.buf, pagesize=letter)
        self.page = 0
        self.title, self.sub = title, sub
        self.new()

    def new(self):
        if self.page:
            self.c.showPage()
        self.page += 1
        c = self.c
        c.setFillColor(NAVY)
        c.setFont("Helvetica-Bold", 15)
        c.drawString(54, H - 60, self.title)
        c.setFillColor(GREY)
        c.setFont("Helvetica", 9)
        c.drawString(54, H - 75, self.sub)
        c.drawString(54, 32, f"Fictional sample document. Page {self.page}")
        c.setFillColor(colors.black)
        self.y = H - 104

    def need(self, h):
        if self.y - h < 60:
            self.new()

    def head(self, text):
        self.need(50)
        self.y -= 8
        self.c.setFillColor(NAVY)
        self.c.setFont("Helvetica-Bold", 11)
        self.c.drawString(54, self.y, text)
        self.c.line(54, self.y - 4, W - 54, self.y - 4)
        self.c.setFillColor(colors.black)
        self.y -= 20

    def row(self, label, value):
        self.need(20)
        self.c.setFont("Helvetica-Bold", 9)
        self.c.drawString(54, self.y, label + ":")
        self.c.setFont("Helvetica", 9)
        self.c.drawString(230, self.y, str(value))
        self.y -= 16

    def text(self, text):
        self.need(60)
        self.y = para(self.c, text, self.y) - 8

    def table(self, rows, widths):
        t = Table(rows, colWidths=widths)
        t.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, -1), 8), ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                               ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8eef7")),
                               ("GRID", (0, 0), (-1, -1), .3, colors.lightgrey)]))
        _, h = t.wrap(W - 108, H)
        self.need(h)
        t.drawOn(self.c, 54, self.y - h)
        self.y -= h + 12

    def bytes(self):
        self.c.save()
        return self.buf.getvalue()


def usd(n):
    return f"${n:,.0f}"


def application(s):
    d = Doc("Commercial Insurance Application", "Property and General Liability | " + s["name"])
    d.head("Section 1. Applicant")
    for k in ("Applicant name", "Mailing address", "FEIN", "Years in business", "Employees", "Annual revenue"):
        d.row(k, s["applicant"][k])
    d.row("Proposed effective date", s["effective"])
    d.head("Section 2. Operations")
    d.row("Industry", s["industry"])
    d.row("NAICS code", s["naics"])
    d.text("Description of operations: " + s["operations"])
    d.row("Hazardous materials stored or used", s["hazmat"])
    d.head("Section 3. Coverage requested")
    d.row("GL each occurrence limit", usd(s["gl"][0]))
    d.row("GL general aggregate limit", usd(s["gl"][1]))
    d.row("Property valuation basis", "Replacement cost")
    d.row("Total insured value (TIV)", usd(s["app_tiv"]))
    d.new()
    d.head("Section 4. Premises")
    for i, loc in enumerate(s["app_locs"], 1):
        d.row(f"Premises {i} address", loc)
    if s.get("fire_note"):
        d.text("Fire protection: " + s["fire_note"])
    d.head("Section 5. Prior losses")
    d.text(s["loss_statement"])
    d.head("Section 6. Declaration")
    d.text("The applicant declares that the information above is complete and accurate to the best of its knowledge.")
    d.row("Signed", s["signer"])
    return d.bytes()


def schedule(s, path):
    wb = xlsxwriter.Workbook(str(path))
    ws = wb.add_worksheet("Schedule of Values")
    bold, money = wb.add_format({"bold": True, "bg_color": "#DCE6F4"}), wb.add_format({"num_format": "$#,##0"})
    ws.write(0, 0, f"{s['name']} - Statement of Values", wb.add_format({"bold": True, "font_size": 14}))
    ws.write(1, 0, "Valuation basis: replacement cost. Fictional sample.")
    cols = ["Loc No", "Address", "City", "State", "Occupancy", "Construction", "Year Built", "Sprinklered",
            "Building Value", "Contents Value", "Business Income", "Location Total"]
    for i, h in enumerate(cols):
        ws.write(3, i, h, bold)
    ws.set_column(1, 1, 30)
    ws.set_column(2, 11, 17)
    grand = 0
    for r, loc in enumerate(s["locs"], 4):
        for i, v in enumerate(loc):
            if v is not None:
                ws.write(r, i, v, money if i >= 8 else None)
        total = sum(v or 0 for v in loc[8:11])
        grand += total
        ws.write_formula(r, 11, f"=SUM(I{r+1}:K{r+1})", money, total)
    last = 4 + len(s["locs"])
    ws.write(last, 10, "Schedule TIV", bold)
    ws.write_formula(last, 11, f"=SUM(L5:L{last})", money, grand)
    wb.close()


def loss_run(s):
    d = Doc("Loss Run Report", f"Insured: {s['name']} | Issued by Meridian Example Mutual (fictional)")
    d.row("Reporting period", "2021-12-01 to 2026-12-01 (5 years)")
    d.row("Valuation date", "2026-12-01")
    d.head("Claims")
    if s["claims"]:
        d.table([["Claim No", "Date of Loss", "Line", "Description", "Status", "Paid", "Reserved", "Incurred"]] +
                [[*c[:5], usd(c[5]), usd(c[6]), usd(c[5] + c[6])] for c in s["claims"]],
                [58, 60, 52, 150, 42, 50, 50, 50])
        d.row("Total claims", len(s["claims"]))
    else:
        d.text("No claims reported for this insured during the reporting period.")
    return d.bytes()


def broker_note(s):
    d = Doc("Broker Covering Note", s["broker"] + " | " + s["broker_email"])
    d.row("To", "Tarnfield Commercial Insurance, Submissions")
    d.row("Re", s["name"])
    for p in s["note"]:
        d.text(p)
    d.row("From", s["signer_broker"])
    return d.bytes()


def scan(pdf_bytes):
    """Replace every page with an image so the file has no text layer, like a real scan."""
    src, buf = pypdfium2.PdfDocument(pdf_bytes), io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    for page in src:
        c.drawImage(ImageReader(page.render(scale=2.6).to_pil().convert("L")), 0, 0, W, H)
        c.showPage()
    c.save()
    return buf.getvalue()


def applicant(name, addr, fein, years, emp, rev):
    return {"Applicant name": name, "Mailing address": addr, "FEIN": fein, "Years in business": years,
            "Employees": emp, "Annual revenue": usd(rev)}


SCENARIOS = {
    "1-clean-standard": dict(
        name="Bluestem Office Partners LLC", broker="Harbor Ridge Insurance Brokers", broker_email="submissions@harborridge.example",
        applicant=applicant("Bluestem Office Partners LLC", "410 Prairie Avenue, Columbus, OH 43215", "00-1840217", 14, 62, 9_800_000),
        effective="2027-02-15", industry="Professional offices", naics="531120",
        operations="Owns and manages two professional office buildings leased to accounting and engineering firms. No manufacturing, storage or cooking takes place at either building.",
        hazmat="No", gl=(1_000_000, 2_000_000), app_tiv=8_450_000,
        app_locs=["410 Prairie Avenue, Columbus, OH", "88 Mill Street, Dayton, OH"],
        fire_note="Both buildings have automatic sprinklers throughout and central station alarms.",
        locs=[(1, "410 Prairie Avenue", "Columbus", "OH", "Professional offices", "Reinforced concrete", 2006, "Yes", 4_200_000, 650_000, 400_000),
              (2, "88 Mill Street", "Dayton", "OH", "Professional offices", "Masonry non-combustible", 1998, "Yes", 2_600_000, 350_000, 250_000)],
        claims=[("BO-1107", "2023-03-14", "Property", "Water damage from burst pipe", "Closed", 18_400, 0)],
        loss_statement="One property claim in the last five years: water damage in March 2023, closed.",
        signer="Dana Whitcombe, Managing Partner", signer_broker="Priya Raman, Account Executive",
        note=["Please find the application, statement of values and five-year loss run for Bluestem Office Partners LLC.",
              "The insured is moving from Meridian Example Mutual because of a change in property strategy. There have been no changes in operations."]),
    "2-tiv-conflict": dict(
        name="Kestrel Distribution Inc", broker="Northgate Commercial Brokers", broker_email="newbusiness@northgate.example",
        applicant=applicant("Kestrel Distribution Inc", "2200 Logistics Parkway, Indianapolis, IN 46241", "00-5528841", 21, 140, 38_000_000),
        effective="2027-01-31", industry="General warehousing", naics="493110",
        operations="Warehousing and distribution of packaged household goods and paper products for retail customers. No hazardous or temperature-controlled goods.",
        hazmat="No", gl=(1_000_000, 2_000_000), app_tiv=9_600_000,
        app_locs=["2200 Logistics Parkway, Indianapolis, IN", "715 Rail Yard Road, Nashville, TN"],
        fire_note="Automatic sprinklers throughout at all buildings.",
        locs=[(1, "2200 Logistics Parkway", "Indianapolis", "IN", "Warehouse", "Steel frame", 2011, "Yes", 5_100_000, 2_300_000, 600_000),
              (2, "715 Rail Yard Road", "Nashville", "TN", "Warehouse", "Steel frame", 2004, "Yes", 2_900_000, 1_100_000, 400_000),
              (3, "715 Rail Yard Rd", "Nashville", "TN", "Warehouse annex", "Steel frame", 2004, "Yes", 900_000, 300_000, 0)],
        claims=[("KD-2201", "2022-08-02", "GL", "Visitor slip at loading dock", "Closed", 32_000, 0),
                ("KD-2417", "2024-11-19", "Property", "Forklift damage to racking", "Closed", 21_500, 0)],
        loss_statement="Two claims in the last five years, both closed.",
        signer="Morgan Ellery, CFO", signer_broker="Tom Akers, Producer",
        note=["Attached is the Kestrel Distribution submission. The insured has asked us to keep the program at the current TIV of $9,600,000.",
              "The statement of values was updated by the client last week."]),
    "3-outside-appetite": dict(
        name="Verdant Coatings and Solvents Co", broker="Harbor Ridge Insurance Brokers", broker_email="submissions@harborridge.example",
        applicant=applicant("Verdant Coatings and Solvents Co", "95 Industrial Loop, Akron, OH 44306", "00-7713302", 9, 48, 16_500_000),
        effective="2027-03-01", industry="Industrial coatings manufacturing", naics="325510",
        operations="Blends and processes solvents, resins and pigments to manufacture industrial coatings. Bulk solvents are held in above-ground tanks beside the production building.",
        hazmat="Yes - bulk solvents, approximately 12,000 gallons", gl=(2_000_000, 4_000_000), app_tiv=6_900_000,
        app_locs=["95 Industrial Loop, Akron, OH"], fire_note="Sprinklers in the production area only. Offices are not protected.",
        locs=[(1, "95 Industrial Loop", "Akron", "OH", "Coatings production", "Joisted masonry", 1974, "Partial", 4_100_000, 2_000_000, 800_000)],
        claims=[("VC-3090", "2022-05-27", "Property", "Fire in mixing room", "Closed", 310_000, 0),
                ("VC-3322", "2025-02-11", "GL", "Solvent vapor complaint", "Open", 12_000, 45_000)],
        loss_statement="Two claims in the last five years.", signer="Ellis Moreau, President", signer_broker="Priya Raman, Account Executive",
        note=["Verdant is a paint maker with a strong local reputation. We would describe the risk as light manufacturing.",
              "The incumbent insurer is not offering renewal terms."]),
    "4-missing-information": dict(
        name="Copper Lantern Restaurant Group LLC", broker="Summit Lane Insurance Agency", broker_email="team@summitlane.example",
        applicant=applicant("Copper Lantern Restaurant Group LLC", "1530 Orchard Street, Denver, CO 80203", "00-3390458", 6, 85, 7_200_000),
        effective="2027-01-20", industry="Full-service restaurants", naics="722511",
        operations="Operates two full-service restaurants with table service. Alcohol is served with meals. No delivery fleet.",
        hazmat="No", gl=(1_000_000, 2_000_000), app_tiv=4_150_000,
        app_locs=["1530 Orchard Street, Denver, CO", "27 Canyon Drive, Boulder, CO"], fire_note="To be confirmed by the insured.",
        locs=[(1, "1530 Orchard Street", "Denver", "CO", "Restaurant", "Masonry non-combustible", 1992, "Yes", 1_500_000, 450_000, 500_000),
              (2, "27 Canyon Drive", "Boulder", "CO", "Restaurant", "Masonry non-combustible", 1987, None, 1_050_000, 300_000, 350_000)],
        claims=None, loss_statement="Loss history to follow.", signer="Jordan Achebe, Owner", signer_broker="Lena Fox, Account Manager",
        note=["Please begin review of Copper Lantern Restaurant Group. The current insurer has not yet released loss runs.",
              "We are also waiting for the insured to confirm sprinkler protection at the Boulder restaurant."]),
    "5-cuo-authority": dict(
        name="Ironvale Precision Manufacturing Corp", broker="Northgate Commercial Brokers", broker_email="newbusiness@northgate.example",
        applicant=applicant("Ironvale Precision Manufacturing Corp", "6000 Foundry Way, Grand Rapids, MI 49512", "00-9067734", 33, 610, 148_000_000),
        effective="2027-04-01", industry="Metal parts manufacturing", naics="332710",
        operations="Machines and assembles precision metal components for agricultural and industrial equipment. No plating, painting or chemical treatment is carried out on site.",
        hazmat="No", gl=(1_000_000, 2_000_000), app_tiv=72_500_000,
        app_locs=["6000 Foundry Way, Grand Rapids, MI", "3410 Commerce Boulevard, Fort Wayne, IN", "120 Assembly Drive, Milwaukee, WI"],
        fire_note="Automatic sprinklers throughout at all three plants.",
        locs=[(1, "6000 Foundry Way", "Grand Rapids", "MI", "Machine shop", "Reinforced concrete", 2008, "Yes", 16_000_000, 14_500_000, 5_000_000),
              (2, "3410 Commerce Boulevard", "Fort Wayne", "IN", "Assembly plant", "Steel frame", 2013, "Yes", 10_500_000, 8_500_000, 3_000_000),
              (3, "120 Assembly Drive", "Milwaukee", "WI", "Assembly plant", "Steel frame", 1996, "Yes", 7_000_000, 6_000_000, 2_000_000)],
        claims=[("IP-5102", "2022-01-30", "Property", "Roof damage from ice", "Closed", 84_000, 0),
                ("IP-5388", "2024-06-08", "GL", "Contractor injury on site", "Closed", 56_000, 0)],
        loss_statement="Two claims in the last five years, both closed.", signer="Rowan Castellano, VP Finance", signer_broker="Tom Akers, Producer",
        scan_note=True, note=["Ironvale is a well-established manufacturer with three plants and a full-time safety manager.",
                              "Loss control reports are available on request."]),
    "6-live-demo-upload": dict(
        name="Saltmarsh Hardware Stores Inc", broker="Summit Lane Insurance Agency", broker_email="team@summitlane.example",
        applicant=applicant("Saltmarsh Hardware Stores Inc", "901 Harbor Street, Savannah, GA 31401", "00-2246190", 27, 96, 22_400_000),
        effective="2027-02-28", industry="Retail hardware stores", naics="444140",
        operations="Operates three retail hardware and garden stores. Sells packaged paint, tools and garden supplies in retail quantities.",
        hazmat="No", gl=(1_000_000, 2_000_000), app_tiv=11_300_000,
        app_locs=["901 Harbor Street, Savannah, GA", "44 Peachtree Lane, Macon, GA", "610 Dune Road, Hilton Head Island, SC"],
        fire_note="Automatic sprinklers throughout at all stores.",
        locs=[(1, "901 Harbor Street", "Savannah", "GA", "Hardware store", "Masonry non-combustible", 2001, "Yes", 3_100_000, 1_200_000, 400_000),
              (2, "44 Peachtree Lane", "Macon", "GA", "Hardware store", "Masonry non-combustible", 1994, "Yes", 2_000_000, 900_000, 300_000),
              (3, "610 Dune Road", "Hilton Head Island", "SC", "Hardware store", "Frame", 1989, "Yes", 1_700_000, 800_000, 300_000)],
        claims=[("SH-6120", "2023-09-05", "Property", "Storm damage to signage", "Closed", 9_700, 0)],
        loss_statement="One claim in the last five years, closed.", signer="Avery Lindqvist, Owner", signer_broker="Lena Fox, Account Manager",
        note=["Saltmarsh Hardware has three stores and is looking for a single program."]),
}


def main():
    OUT.mkdir(exist_ok=True)
    make_guide(OUT / "Fictional_Appetite_Guide_v1.pdf")
    for key, s in SCENARIOS.items():
        folder = OUT / key
        folder.mkdir(exist_ok=True)
        stem = s["name"].split()[0]
        (folder / f"{stem}_Application.pdf").write_bytes(application(s))
        schedule(s, folder / f"{stem}_Schedule_of_Values.xlsx")
        if s["claims"] is not None:
            (folder / f"{stem}_Loss_Run.pdf").write_bytes(loss_run(s))
        note = broker_note(s)
        (folder / f"{stem}_Broker_Note.pdf").write_bytes(scan(note) if s.get("scan_note") else note)
    print("Wrote", OUT)


if __name__ == "__main__":
    main()
