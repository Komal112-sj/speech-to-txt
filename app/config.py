"""Application settings, read from environment variables (or a .env file)."""
import os

from dotenv import load_dotenv

load_dotenv()

# Any SQLAlchemy URL works. Examples:
#   sqlite:///./transcripts.db                                  (default, zero setup)
#   postgresql+psycopg://stt:stt@localhost:5432/stt
#   mysql+pymysql://stt:stt@localhost:3306/stt?charset=utf8mb4  (utf8mb4 is required for Devanagari)
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./transcripts.db")

# Optional server-side engine (Deepgram Nova-3 multilingual, true Hindi-English code-switching).
# Leave empty to use only the in-browser engine (Web Speech API).
DEEPGRAM_API_KEY = os.getenv("DEEPGRAM_API_KEY", "").strip()
DEEPGRAM_URL = os.getenv("DEEPGRAM_URL", "wss://api.deepgram.com/v1/listen")
DEEPGRAM_MODEL = os.getenv("DEEPGRAM_MODEL", "nova-3")
