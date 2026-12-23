"""ASGI entry point for local development and serverless deployment."""

import logging
import os
import sys

from dotenv import load_dotenv

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
load_dotenv()

# TEMPORARY: previews have no secrets; placeholders let the server start.
if os.getenv("VERCEL_ENV") == "preview":
    for _name in ("SECRET_KEY", "GROQ_API_KEY", "TAVILY_API_KEY", "SUPABASE_KEY"):
        os.environ.setdefault(_name, "preview-" + os.urandom(16).hex())
    os.environ.setdefault("SUPABASE_URL", "https://preview.invalid")

logging.basicConfig(level=logging.INFO)
logging.getLogger("invoicechaser").setLevel(logging.INFO)

from web.bootstrap import runtime  # noqa: E402  (environment must load first)

globals().update(runtime.exports)
app = runtime.app
