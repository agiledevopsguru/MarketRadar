"""Best-effort refresh of publicly linked Nifty 500 and Microcap 250 rosters."""
import csv
import io
import time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from .feeds import read_url

URL = "https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv"

MICROCAP_URL = "https://nsearchives.nseindia.com/content/indices/ind_niftymicrocap250_list.csv"

def refresh(state_directory, url=URL, filename="ind_nifty500list.csv", minimum=400):

    directory = Path(state_directory)
    directory.mkdir(parents=True, exist_ok=True)
    file = directory / filename
    stamp = directory / (filename + ".attempt.txt")
    # Do not repeat a failing download on every scheduled poll.
    if stamp.exists() and time.time() - stamp.stat().st_mtime < 86400:
        return file
    if file.exists() and time.time() - file.stat().st_mtime < 7 * 86400:
        return file
    stamp.write_text("attempted\n")
    try:
        try:
            raw = read_url(url, max_bytes=2*1024*1024, timeout=8)
        except Exception:
            raw = read_url(url.replace("nseindia.com", "nseindia.in"),
                           max_bytes=2*1024*1024, timeout=8)
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
        rows = list(reader)
        if not {"Company Name", "Industry", "Symbol"}.issubset(reader.fieldnames or []) or len(rows) < minimum:
            raise ValueError("Unexpected sector roster schema")
        if any(not row.get("Company Name") or not row.get("Industry") for row in rows):
            raise ValueError("Incomplete sector roster")
        temp = file.with_suffix(".tmp")
        temp.write_bytes(raw)
        temp.replace(file)
        print(f"Sector roster refreshed: {filename} ({len(rows)} companies).")
    except Exception as exc:
        print(f"Optional sector roster unavailable ({type(exc).__name__}); using seed/previous mapping.")
    return file

def refresh_all(state_directory):
    with ThreadPoolExecutor(max_workers=2) as pool:
        large=pool.submit(refresh,state_directory)
        micro=pool.submit(refresh,state_directory,MICROCAP_URL,"ind_niftymicrocap250_list.csv",200)
        return [large.result(),micro.result()]
