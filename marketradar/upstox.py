"""GET-only Upstox analytics adapter. Never writes credentials or places orders."""
import os,json,http.client,urllib.parse,time,threading,re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone,timedelta
from .fundamental_data import from_upstox,classify_model

class APIError(RuntimeError): pass
class AuthError(APIError): pass

class Upstox:
    def __init__(self,token=None):
        self.token=(token or os.environ.get('UPSTOX_ANALYTICS_TOKEN','')).strip()
        if not self.token: raise AuthError('Set UPSTOX_ANALYTICS_TOKEN locally (read-only token).')
        self.lock=threading.Lock()
        self.last=0.
        self.stop=threading.Event()
    def get(self,isin,endpoint,params=None):
        if not re.fullmatch(r'INE[A-Z0-9]{9}',isin) or endpoint not in {'key-ratios','income-statement','cash-flow','balance-sheet','profile'}:
            raise APIError('Unsupported endpoint or invalid ISIN')
        path='/v2/fundamentals/'+isin+'/'+endpoint
        if params:path+='?'+urllib.parse.urlencode(params)
        return self._request(path)
    def quotes(self,isins):
        if not 1<=len(isins)<=100 or any(not re.fullmatch(r'INE[A-Z0-9]{9}',i) for i in isins):
            raise APIError('Invalid quote instrument batch')
        query=urllib.parse.urlencode({'instrument_key':','.join('NSE_EQ|'+i for i in isins)})
        return self._request('/v3/market-quote/quotes?'+query)
    def candles(self,isin,*,start=None,end=None):
        if not re.fullmatch(r'INE[A-Z0-9]{9}',isin):
            raise APIError('Invalid candle instrument')
        key=urllib.parse.quote('NSE_EQ|'+isin,safe='')
        if start is None and end is None:
            path=f'/v3/historical-candle/intraday/{key}/minutes/5'
        elif (type(start).__name__=='date' and type(end).__name__=='date'
              and 0<=(end-start).days<=20):
            path=f'/v3/historical-candle/{key}/minutes/5/{end.isoformat()}/{start.isoformat()}'
        else:raise APIError('Invalid bounded historical candle dates')
        data=self._request(path)
        if not isinstance(data,dict) or not isinstance(data.get('candles'),list):
            raise APIError('Missing candle list')
        return data['candles']
    def daily_candles(self,isin,start,end):
        if not re.fullmatch(r'INE[A-Z0-9]{9}',isin) or not (type(start).__name__=='date' and type(end).__name__=='date' and 0<=(end-start).days<=180):
            raise APIError('Invalid daily candle request')
        key=urllib.parse.quote('NSE_EQ|'+isin,safe='')
        data=self._request(f'/v3/historical-candle/{key}/days/1/{end.isoformat()}/{start.isoformat()}')
        if not isinstance(data,dict) or not isinstance(data.get('candles'),list):
            raise APIError('Missing daily candle list')
        return data['candles']
    def _request(self,path):
        if self.stop.is_set(): raise AuthError('Further requests stopped after authentication/rate-limit failure')
        with self.lock:
            delay=.25-(time.monotonic()-self.last)
            if delay>0:time.sleep(delay)
            self.last=time.monotonic()
        conn=http.client.HTTPSConnection('api.upstox.com',timeout=15)
        try:
            conn.request('GET',path,headers={'Accept':'application/json','Authorization':'Bearer '+self.token,'User-Agent':'MarketRadar/4.1'})
            res=conn.getresponse()
            if res.status in (401,403):
                self.stop.set();raise AuthError('Upstox rejected the analytics token (HTTP '+str(res.status)+')')
            if res.status==429:
                self.stop.set();raise AuthError('Provider rate limit reached; stopping this refresh')
            if res.status!=200:raise APIError(f'Upstox HTTP {res.status}')
            raw=res.read(3*1024*1024+1)
            if len(raw)>3*1024*1024:raise APIError('Provider response too large')
            data=json.loads(raw)
            if data.get('status')!='success' or data.get('data') is None:
                raise APIError('No successful financial response')
            return data['data']
        except (APIError,AuthError):raise
        except Exception:raise APIError('Upstox connection or response error') from None
        finally:conn.close()
    def snapshot(self,bar,sector,now):
        if classify_model(sector)=='unknown':
            profile=self.get(bar.isin,'profile')
            sector=profile.get('sector') or 'Sector unclassified'
        annual=self.get(bar.isin,'income-statement',{'type':'consolidated','time_period':'yearly'})
        quarter=self.get(bar.isin,'income-statement',{'type':'consolidated','time_period':'quarterly'})
        cash=self.get(bar.isin,'cash-flow',{'type':'consolidated'})
        balance=self.get(bar.isin,'balance-sheet',{'type':'consolidated','fs':'true'})
        ratios=self.get(bar.isin,'key-ratios')
        return from_upstox(bar.isin,bar.symbol,bar.company,sector,annual,quarter,cash,balance,ratios,now)

def refresh_batch(bars,store,sector_of,priority,budget=12):
    now=datetime.now(timezone.utc)
    cache=store.snapshots();attempts=store.attempts()
    # First inspect new catalysts and active names; reserve about half of every
    # batch for broad-coverage rotation so quiet companies aren't starved.
    due=[b for b in bars if (b.isin not in cache or datetime.fromisoformat(cache[b.isin].fetched_at)<now-timedelta(days=7))
        and (b.isin not in attempts or attempts[b.isin]<now-timedelta(hours=12))]
    priority=set(priority)
    hot=sorted((b for b in due if b.isin in priority),key=lambda b:b.turnover_cr,reverse=True)
    chosen=hot[:budget//2]
    chosen_ids={b.isin for b in chosen}
    oldest_first=sorted((b for b in due if b.isin not in chosen_ids),
                        key=lambda b:(attempts.get(b.isin,datetime.min.replace(tzinfo=timezone.utc)),-b.turnover_cr,b.symbol))
    chosen+=oldest_first[:budget-len(chosen)]
    if not chosen:return {'due':len(due),'attempted':0,'stored':0,'failed':0}
    api=Upstox()
    def one(b):
        try:return b,api.snapshot(b,sector_of(b),now),None
        except AuthError as e:return b,None,str(e)
        except (APIError,ValueError,TypeError,KeyError):return b,None,'Missing or invalid financial response'
    saved=failed=0;errors=set()
    with ThreadPoolExecutor(max_workers=3) as pool:
        for b,s,error in pool.map(one,chosen):
            if s:
                store.put(s);store.attempt(b.isin,now,'ok');saved+=1
            else:
                # Do not cool down company IDs for an auth/limit configuration
                # failure; a fresh valid token should be able to retry them.
                if not api.stop.is_set():store.attempt(b.isin,now,error)
                errors.add(error);failed+=1
    return {'due':len(due),'attempted':len(chosen),'stored':saved,'failed':failed,'errors':sorted(errors)}
