import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# Upload settings
UPLOAD_DIR = Path("uploads")
UPLOAD_DIR.mkdir(exist_ok=True)

MAX_IMAGE_SIZE_MB = 10
MAX_IMAGE_SIZE_BYTES = MAX_IMAGE_SIZE_MB * 1024 * 1024

ALLOWED_IMAGE_TYPES = {
    "image/jpeg",
    "image/png",
    "image/webp",
    "image/tiff",
    "image/bmp",
}

ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".tiff", ".tif", ".bmp"}

# VLM / OpenAI-compatible settings
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")
OPENAI_BASE_URL = os.environ.get("OPENAI_BASE_URL", "https://api.groq.com/openai/v1")
VLM_MODEL = os.environ.get("VLM_MODEL", "meta-llama/llama-4-scout-17b-16e-instruct")
VLM_MAX_TOKENS = int(os.environ.get("VLM_MAX_TOKENS", "8192"))
VLM_TEMPERATURE = float(os.environ.get("VLM_TEMPERATURE", "0.1"))

# Prompts
PROMPTS_DIR = Path(__file__).parent / "prompts" / "templates"
