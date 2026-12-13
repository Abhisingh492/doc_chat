import os
import sys
from pathlib import Path

EVALS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(EVALS))
sys.path.insert(0, str(EVALS.parent / "backend"))

os.environ.update(
    {
        "APP_ENV": "test",
        "SESSION_SECRET": "eval-test-secret",
        "GROQ_API_KEY": "",
        "PINECONE_API_KEY": "",
        "LANGFUSE_PUBLIC_KEY": "",
        "LANGFUSE_SECRET_KEY": "",
        "LANGSMITH_API_KEY": "",
        "DEEPEVAL_TELEMETRY_OPT_OUT": "true",
    }
)
