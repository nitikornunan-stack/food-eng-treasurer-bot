import os
from pathlib import Path
from secrets import token_hex

from fastapi import Depends
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

if os.getenv("TREASURER_STAGING") != "1":
    raise RuntimeError("This entrypoint is for staging only")

from main import app, require_dashboard_auth, sheet

BOOT = token_hex(8)


@app.get("/healthz")
def health():
    return {"status": "online", "mode": "staging", "boot": BOOT}


@app.get("/api/staging/ready", dependencies=[Depends(require_dashboard_auth)])
def staging_ready():
    sheet.worksheet("ปี1")
    return {"fixture": "available"}


@app.get("/student")
def student():
    return RedirectResponse("/food-eng-treasurer-bot/student.html")


app.mount("/food-eng-treasurer-bot", StaticFiles(directory=Path("frontend/dist"), html=True), name="frontend")
