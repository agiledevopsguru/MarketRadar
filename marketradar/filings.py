"""Optional first-three-page PDF amount enrichment (no model API)."""
from dataclasses import replace
import urllib.parse
import shutil
import tempfile
import subprocess
from pathlib import Path
from .feeds import read_url
from .classify import amounts
from .intelligence import order_value

ALLOWED = {"www.bseindia.com", "bseindia.com", "nsearchives.nseindia.com", "archives.nseindia.com", "www.nseindia.com", "nsearchives.nseindia.in", "archives.nseindia.in"}

def enrich(event):
    url = urllib.parse.urlsplit(event.item.url)
    if event.category != "Order / contract win" or event.order_value_text or not event.item.direct_link or not shutil.which("pdftotext"):
        return event
    if url.hostname not in ALLOWED or not url.path.lower().endswith(".pdf"):
        return event
    try:
        data = read_url(event.item.url, max_bytes=5*1024*1024, timeout=8)
        if not data.startswith(b"%PDF-"):
            return event
        with tempfile.TemporaryDirectory() as td:
            file = Path(td) / "filing.pdf"
            file.write_bytes(data)
            proc = subprocess.run(["pdftotext", "-f", "1", "-l", "3", "-layout", str(file), "-"],
                                  capture_output=True, timeout=8, check=True)
            raw = proc.stdout.decode("utf-8", "replace")
        value, crore = order_value(raw)
        return replace(event, filing_mentions=amounts(raw),
                       order_value_text=value, order_value_crore=crore,
                       value_source="PDF text" if value else "")
    except Exception:
        # Keep the original alert when PDFs are unavailable or image-only.
        return event
