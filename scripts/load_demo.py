from pathlib import Path

from app.claimflow_pipeline import run_pipeline
from app.storage import list_findings, save_results

data = Path("data/ClaimFlow_Synthetic_Claims.xlsx")
print("saved:", save_results(run_pipeline(data)))
print("findings in Firestore:", len(list_findings()))
print("C09 findings:", [f["line_id"] for f in list_findings("C09")])
