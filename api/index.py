"""Vercel's entry point for the API: every /api/... request runs the same handler as the local server.

The React dashboard is served by Vercel as static files from web/dist. Settings come from the
project's environment variables; DATABASE_URL points the app at Postgres (Supabase).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import discovery  # noqa: E402
import server  # noqa: E402
import store  # noqa: E402

discovery.init_db()      # creates any missing tables on a cold start; cheap when they exist
store.init()


class handler(server.Handler):   # Vercel looks for a class named "handler"
    pass
