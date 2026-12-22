"""NSE official final equity Bhavcopy history, for completed sessions only."""
from dataclasses import dataclass
from datetime import date,datetime,timedelta
from pathlib import Path
import csv,io,math,zipfile
from concurrent.futures import ThreadPoolExecutor
from urllib.error import HTTPError
from .feeds import read_url,IST

URL='https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_{date}_F_0000.csv.zip'
MAX_BYTES=4*1024*1024

@dataclass(frozen=True)
class Bar:
    day: date
    isin: str
    symbol: str
    company: str
    open: float
    high: float
    low: float
    close: float
    previous: float
    volume: float
    turnover_cr: float

def number(value):
    try:
        value=float(value)
        return value if math.isfinite(value) else None
    except (TypeError,ValueError):
        return None

def file_url(day):
    return URL.format(date=day.strftime('%Y%m%d'))

def parse_zip(raw, expected):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        infos=[i for i in z.infolist() if not i.is_dir() and i.filename.lower().endswith('.csv')]
        if len(infos)!=1 or infos[0].file_size>8*1024*1024:
            raise ValueError('Unexpected Bhavcopy archive format')
        with z.open(infos[0]) as f:
            rows=csv.DictReader(io.TextIOWrapper(f,encoding='utf-8-sig'))
            required={'TradDt','TckrSymb','ISIN','SctySrs','FinInstrmTp','OpnPric','HghPric','LwPric','ClsPric','PrvsClsgPric','TtlTradgVol','TtlTrfVal'}
            if not required.issubset(rows.fieldnames or []):
                raise ValueError('Unexpected Bhavcopy columns')
            results={}
            for row in rows:
                if row['TradDt']!=expected.isoformat():
                    raise ValueError('Bhavcopy trade date differs from requested date')
                # Ordinary NSE-listed company equity; exclude ETFs/debt/SME and
                # trade-to-trade series from this initial intraday universe.
                if row['SctySrs']!='EQ' or row['FinInstrmTp']!='STK' or not row['ISIN'].startswith('INE'):
                    continue
                vals=[number(row[k]) for k in ('OpnPric','HghPric','LwPric','ClsPric','PrvsClsgPric','TtlTradgVol','TtlTrfVal')]
                if any(v is None or v<=0 for v in vals):
                    continue
                o,h,l,c,p,v,t=vals
                if h<l or not l<=o<=h or not l<=c<=h:
                    continue
                results[row['ISIN']]=Bar(expected,row['ISIN'],row['TckrSymb'],row.get('FinInstrmNm') or row['TckrSymb'],o,h,l,c,p,v,t/1e7)
    if len(results)<100:
        raise ValueError('Unexpectedly incomplete equity report')
    return results

def get_session(day, directory):
    directory=Path(directory)
    directory.mkdir(parents=True,exist_ok=True)
    path=directory/(day.isoformat()+'.zip')
    try:
        if path.exists():
            return day,parse_zip(path.read_bytes(),day),'cached'
        raw=read_url(file_url(day),max_bytes=MAX_BYTES,timeout=12)
        parsed=parse_zip(raw,day)
        tmp=path.with_suffix('.tmp')
        tmp.write_bytes(raw)
        tmp.replace(path)
        return day,parsed,'downloaded'
    except HTTPError as exc:
        return day,None,f'HTTP {exc.code}'
    except Exception as exc:
        return day,None,type(exc).__name__

def load_history(directory,now,sessions=6):
    # At pre-market or during session only prior completed sessions count.
    local=now.astimezone(IST)
    cutoff=local.date() if local.hour>=19 else local.date()-timedelta(days=1)
    days=[]
    for i in range(21):
        d=cutoff-timedelta(days=i)
        if d.weekday()<5:
            days.append(d)
    found,errors=[],[]
    # Limit concurrent calls; only request the next batch when needed.
    with ThreadPoolExecutor(max_workers=3) as pool:
        for i in range(0,len(days),3):
            for d,rows,status in pool.map(lambda x:get_session(x,directory),days[i:i+3]):
                if rows:
                    found.append((d,rows))
                else:
                    errors.append(f'{d}: {status}')
            if len(found)>=sessions:
                break
    found.sort(key=lambda x:x[0],reverse=True)
    return found[:sessions],errors
