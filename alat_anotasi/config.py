import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATASET_ROOT = Path(os.environ.get("ALAT_DATASET_ROOT", r"D:\SKRIPSI\DATASET"))
WORKSPACE = ROOT / "workspace"
EXPORT_DIR = ROOT / "export"

PHOTO_DIR = "DATASET GAMBAR"
REF_DIR = "DATASET REFERENSI TITIK GAMBAR"
JSON_DIR = "DATASET REFERENSI TITIK JSON"

MIN_INLIERS = 15
SCALE_RANGE = (0.5, 3.0)

MODELS_DIR = ROOT / "models"
SAM_MODEL = "mobile_sam.pt"
