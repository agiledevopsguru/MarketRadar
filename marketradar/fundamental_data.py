"""Provider-independent financial snapshots; no invented missing values."""
from dataclasses import dataclass,asdict
from datetime import datetime,date,timezone
from pathlib import Path
import csv,json,math,re,sqlite3
from .market_data import number

@dataclass(frozen=True)
class Fundamentals:
    isin: str
    symbol: str
    company: str
    sector: str
    fetched_at: str
    annual_period: str
    source: str
    source_url: str
    revenue: float|None=None
    revenue_previous: float|None=None
    profit: float|None=None
    profit_previous: float|None=None
    ocf: float|None=None
    liabilities_assets_pct: float|None=None
    roe: float|None=None
    roce: float|None=None
    pe: float|None=None
    sector_pe: float|None=None
    roa: float|None=None
    pb: float|None=None
    sector_pb: float|None=None
    quarter_period: str=""
    quarter_profit: float|None=None
    quarter_profit_yoy: float|None=None
    quarter_revenue_yoy: float|None=None
    debt_equity: float|None=None
    gnpa: float|None=None
    capital_adequacy: float|None=None
    model: str="nonfinancial"

def pct(value,old):
    return (value/old-1)*100 if value is not None and old is not None and old>0 else None

def numeric(value):
    if isinstance(value,str):
        value=value.strip().replace(',','').rstrip('%')
    return number(value)

def period_date(value):
    try:
        return datetime.strptime(value,'%b %Y').date()
    except (ValueError,TypeError):
        try:return date.fromisoformat(value).replace(day=1)
        except (ValueError,TypeError):return None

def history(data,field,category):
    matches=[x for x in data.get(field,[]) if x.get('category')==category]
    if not matches:
        return {}
    return {d:numeric(x.get('value')) for x in matches[0].get('history',[])
            if (d:=period_date(x.get('period'))) is not None and numeric(x.get('value')) is not None}

def preceding(d,years=1):
    return d.replace(year=d.year-years)

def ratio_map(ratios):
    return {r.get('name'):(numeric(r.get('company_value')),numeric(r.get('sector_value')))
            for r in ratios if isinstance(r,dict)}

def classify_model(sector):
    s=sector.lower()
    if any(x in s for x in ('bank','lending','nbfc','finance','financial','insurance','housing finance','microfinance','capital market')):
        return 'financial'
    return 'nonfinancial' if sector and sector!='Sector unclassified' else 'unknown'

def from_upstox(isin,symbol,company,sector,annual,quarter,cash,balance,ratios,now):
    # The annual metrics must refer to the same consolidated statement and units.
    for d in [annual,quarter,cash,balance]:
        if d.get('type')!='consolidated' or str(d.get('units_in','')).lower()!='crore':
            raise ValueError('Unexpected financial statement scope or units')
    if annual.get('time_period')!='yearly' or quarter.get('time_period')!='quarterly':
        raise ValueError('Wrong reporting frequency')
    rev=history(annual,'income_statement','revenue')
    prof=history(annual,'income_statement','net_profit')
    available=sorted(set(rev)&set(prof),reverse=True)
    if not available: raise ValueError('Annual financial periods unavailable')
    fy=available[0]
    prev=preceding(fy)
    ocf=history(cash,'cash_flow','operating').get(fy)
    liab_assets=None
    for b in balance.get('history',[]):
        if period_date(b.get('period'))==fy:
            asset=numeric(b.get('total_asset'));liab=numeric(b.get('total_liability'))
            if asset is not None and asset>0 and liab is not None and liab>=0:
                liab_assets=100*liab/asset
            break
    # Total liabilities are NOT interest-bearing debt: separately extract a
    # debt/equity ratio only if explicit unambiguous balance-sheet labels exist.
    full={str(x.get('particular','')).strip().lower():{period_date(y.get('period')):numeric(y.get('value')) for y in x.get('history',[])} for x in (balance.get('full_statement') or [])}
    debt=next((full[k].get(fy) for k in ('total debt','total borrowings') if k in full and full[k].get(fy) is not None),None)
    equity=next((full[k].get(fy) for k in ('total equity','total shareholders equity','total shareholders\' equity') if k in full and full[k].get(fy) is not None),None)
    de=debt/equity if debt is not None and equity is not None and debt>=0 and equity>0 else None
    qr=history(quarter,'income_statement','revenue')
    qp=history(quarter,'income_statement','net_profit')
    qdates=sorted(set(qr)&set(qp),reverse=True)
    qd=qdates[0] if qdates else None
    r=ratio_map(ratios)
    pe,sector_pe=r.get('P/E',(None,None))
    pb,sector_pb=r.get('P/B',(None,None))
    return Fundamentals(isin,symbol,company,sector,now.isoformat(),fy.isoformat(),'Upstox read-only',
        f'https://api.upstox.com/v2/fundamentals/{isin}/income-statement',
        rev.get(fy),rev.get(prev),prof.get(fy),prof.get(prev),ocf,liab_assets,
        r.get('ROE',(None,None))[0],r.get('ROCE',(None,None))[0],pe,sector_pe,
        r.get('ROA',(None,None))[0],pb,sector_pb,qd.isoformat() if qd else '',
        qp.get(qd),pct(qp.get(qd),qp.get(preceding(qd))) if qd else None,
        pct(qr.get(qd),qr.get(preceding(qd))) if qd else None,de,
        model=classify_model(sector))

class FundamentalStore:
    def __init__(self,path):
        Path(path).parent.mkdir(parents=True,exist_ok=True)
        self.db=sqlite3.connect(path)
        self.db.execute('CREATE TABLE IF NOT EXISTS fundamentals (isin TEXT PRIMARY KEY, fetched_at TEXT, payload TEXT)')
        self.db.execute('CREATE TABLE IF NOT EXISTS fundamental_attempts (isin TEXT PRIMARY KEY, at TEXT, outcome TEXT)')
        self.db.commit()
    def put(self,snapshot):
        existing=self.db.execute('SELECT fetched_at FROM fundamentals WHERE isin=?',(snapshot.isin,)).fetchone()
        if existing and datetime.fromisoformat(existing[0])>datetime.fromisoformat(snapshot.fetched_at):
            return
        self.db.execute('INSERT OR REPLACE INTO fundamentals VALUES (?,?,?)',(snapshot.isin,snapshot.fetched_at,json.dumps(asdict(snapshot),ensure_ascii=False)))
        self.db.commit()
    def attempt(self,isin,when,outcome):
        self.db.execute('INSERT OR REPLACE INTO fundamental_attempts VALUES (?,?,?)',(isin,when.isoformat(),outcome))
        self.db.commit()
    def snapshots(self):
        return {isin:Fundamentals(**json.loads(raw)) for isin,raw in self.db.execute('SELECT isin,payload FROM fundamentals')}
    def attempts(self):
        return {isin:datetime.fromisoformat(at) for isin,at in self.db.execute('SELECT isin,at FROM fundamental_attempts')}
    def close(self): self.db.close()

TEXT_FIELDS={'isin','symbol','company','sector','fetched_at','annual_period','source','source_url','quarter_period','model'}
def import_csv(path,store):
    """Normalized CSV from authorized data or manually checked company filings."""
    count=0
    with open(path,encoding='utf-8-sig',newline='') as f:
        for row in csv.DictReader(f):
            if not row.get('isin') or not row.get('symbol'):continue
            if not re.fullmatch(r'INE[A-Z0-9]{9}',row['isin']):
                raise ValueError('Invalid equity ISIN in CSV')
            if not row.get('source_url','').startswith('https://') or not row.get('source'):
                raise ValueError('Every CSV snapshot requires source name and HTTPS reference')
            at=datetime.fromisoformat(row['fetched_at'])
            if at.tzinfo is None or at>datetime.now(timezone.utc):
                raise ValueError('fetched_at must be a past timezone-aware ISO timestamp')
            if not period_date(row['annual_period']):
                raise ValueError('Invalid annual period')
            fields={k:row.get(k,'') for k in TEXT_FIELDS if k in row}
            if not fields.get('model'):fields['model']=classify_model(row.get('sector',''))
            for key in Fundamentals.__dataclass_fields__:
                if key not in TEXT_FIELDS: fields[key]=numeric(row.get(key))
            if fields['model'] not in ('nonfinancial','financial','unknown'):raise ValueError('Invalid company model')
            store.put(Fundamentals(**fields));count+=1
    return count
