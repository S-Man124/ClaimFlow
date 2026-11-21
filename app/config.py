"""Shared configuration constants for ClaimFlow."""

from pathlib import Path

DATA_FILE = (
    Path(__file__).resolve().parents[1]
    / "data"
    / "ClaimFlow_Synthetic_Claims.xlsx"
)
