
from pathlib import Path
from reportlab.pdfgen import canvas

output = Path(__file__).parent / "ClaimFlow_Normal_Receipt.pdf"

pdf = canvas.Canvas(str(output))
pdf.setTitle("ClaimFlow Normal Synthetic Receipt")

pdf.setFont("Helvetica-Bold", 16)
pdf.drawString(50, 790, "CLAIMFLOW - SYNTHETIC RECEIPT")

pdf.setFont("Helvetica", 11)

lines = [
    "DEMONSTRATION DOCUMENT - NOT A REAL RECEIPT",
    "",
    "Claim ID: C10",
    "Line ID: C10-L1",
    "Merchant: Demo Office Supplies",
    "Receipt Number: DEMO-2026-001",
    "Purchase Date: 20 November 2026",
    "",
    "Item: Printer Paper",
    "Quantity: 1",
    "Total Amount: R250.00",
    "Payment Status: Paid",
    "",
    "Thank you for your purchase.",
]

y = 750

for line in lines:
    pdf.drawString(50, y, line)
    y -= 24

pdf.save()

print(f"Created: {output}")
