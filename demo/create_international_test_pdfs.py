"""Generate synthetic international currency receipts for ClaimFlow."""

from pathlib import Path

from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4


# Step 1: Define a separate directory for international test fixtures.
OUTPUT_DIR = Path(__file__).parent / "international_receipts"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


# Step 2: Define synthetic financial test cases.
# Amounts remain strings to preserve exact monetary precision.
RECEIPTS = [
    ("ZAR", "250.00", "South Africa"),
    ("USD", "75.50", "United States"),
    ("GBP", "120.50", "United Kingdom"),
    ("JPY", "4500", "Japan"),
    ("KWD", "12.375", "Kuwait"),
]


# Step 3: Generate one PDF for each currency.
for index, (currency, amount, country) in enumerate(
    RECEIPTS,
    start=1,
):
    output = OUTPUT_DIR / f"ClaimFlow_{currency}_Receipt.pdf"

    pdf = canvas.Canvas(str(output), pagesize=A4)

    pdf.setTitle(
        f"ClaimFlow {currency} Synthetic Receipt"
    )

    pdf.setFont("Helvetica-Bold", 16)
    pdf.drawString(
        50,
        790,
        "CLAIMFLOW - INTERNATIONAL RECEIPT",
    )

    pdf.setFont("Helvetica", 11)

    lines = [
        "SYNTHETIC TEST DOCUMENT - NOT A REAL RECEIPT",
        "",
        f"Claim ID: INT-{index:03d}",
        f"Line ID: INT-{index:03d}-L1",
        "Merchant: Demo International Supplies",
        f"Receipt Number: INT-2026-{index:03d}",
        f"Country: {country}",
        "Purchase Date: 20 October 2026",
        "",
        "Item: Educational Materials",
        "Quantity: 1",
        f"Total Amount: {currency} {amount}",
        "Payment Status: Paid",
        "",
        "Generated for ClaimFlow software testing.",
    ]

    y = 750

    for line in lines:
        pdf.drawString(50, y, line)
        y -= 24

    pdf.save()

    print(f"Created: {output.name}")


print("\nINTERNATIONAL PDF GENERATION: COMPLETE")
print("Total receipts:", len(RECEIPTS))
print("Output directory:", OUTPUT_DIR)
