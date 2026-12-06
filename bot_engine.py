import asyncio,json,logging,random
from dataclasses import dataclass,field
from datetime import datetime,timedelta
from enum import Enum
from typing import Any,Dict,List,Optional,Set,Tuple
from collections import defaultdict
try:
    import httpx
    HAS_CURL_CFFI=True
except ImportError:
    HAS_CURL_CFFI=False;httpx=None
try:
    from websockets.asyncio.client import connect as ws_connect
    from websockets.exceptions import ConnectionClosed
except ImportError:
    try:
        from websockets import connect as ws_connect
        from websockets.exceptions import ConnectionClosed
    except ImportError:
        ws_connect=None;ConnectionClosed=Exception
try:
    from websockets.proxy import Proxy as WsProxy
except ImportError:
    WsProxy=None
DEFAULT_CLIENT_TOKEN="e1393935a959b4020a4491574f6490129f678acdaa92760471263db43487f823"
MAX_VIEWERS_LIMIT=10000
VERSION="3.0.0"
class ConnectionState(Enum):
    INITIALIZING="initializing";CONNECTING="connecting";CONNECTED="connected"
    RECONNECTING="reconnecting";FAILED="failed";STOPPED="stopped"
class ProxyType(Enum):
    HTTP="http";SOCKS4="socks4";SOCKS5="socks5"
@dataclass
class ProxyMetrics:
    total_requests:int=0;successful_requests:int=0;failed_requests:int=0
    consecutive_failures:int=0;last_error:Optional[str]=None;last_used:Optional[datetime]=None
@dataclass
class ProxyEntry:
    raw:str;ip:str;port:int;username:Optional[str]=None;password:Optional[str]=None
    proxy_type:ProxyType=ProxyType.HTTP;metrics:ProxyMetrics=field(default_factory=ProxyMetrics)
    is_active:bool=True;cooldown_until:Optional[datetime]=None
    @property
    def http_url(self):
        if self.username and self.password:
            return f"http://{self.username}:{self.password}@{self.ip}:{self.port}"
        return f"http://{self.ip}:{self.port}"
    @property
    def label(self):return f"{self.ip}:{self.port}"
    @property
    def success_rate(self):
        if self.metrics.total_requests==0:return 100.0
        return(self.metrics.successful_requests/self.metrics.total_requests)*100
    def is_on_cooldown(self):return bool(self.cooldown_until and datetime.now()<self.cooldown_until)
@dataclass
class StreamInfo:
    channel_id:int;channel_name:str;viewer_count:int=0;stream_title:str="";category:str=""
@dataclass
class BotStats:
    start_time:datetime=field(default_factory=datetime.now)
    total_connections:int=0;active_connections:int=0
    successful_connections:int=0;failed_connections:int=0
    total_retries:int=0;total_bytes_received:int=0
    errors_by_type:Dict[str,int]=field(default_factory=lambda:defaultdict(int))
    @property
    def uptime(self):return datetime.now()-self.start_time
    @property
    def uptime_str(self):
        s=int(self.uptime.total_seconds())
        return f"{s//3600:02d}:{(s%3600)//60:02d}:{s%60:02d}"
    @property
    def success_rate(self):
        if self.total_connections==0:return 0.0
        return(self.successful_connections/self.total_connections)*100
@dataclass
class BotSettings:
    channel:str;viewer_goal:int;proxy_file:Optional[str]=None
    client_token:str=DEFAULT_CLIENT_TOKEN;proxy_permits:int=10
    keepalive_range:Tuple[float,float]=(13.0,21.0);ping_period:int=6
    retry_delay_range:Tuple[float,float]=(2.0,6.0);ramp_delay_range:Tuple[float,float]=(0.15,0.75)
    status_interval:float=30.0;proxy_cooldown:float=45.0;http_timeout:int=25
    ws_timeout:int=30;read_timeout:float=10.0;http_rps:float=120.0
    max_retries:int=10;verbose:bool=False;max_concurrent:Optional[int]=None
    def effective_concurrency(self,proxy_count):
        per_proxy=proxy_count*self.proxy_permits if proxy_count else self.viewer_goal
        requested=self.max_concurrent or self.viewer_goal
        return max(1,min(requested,per_proxy,self.viewer_goal,MAX_VIEWERS_LIMIT))
class UserAgentManager:
    _T=["Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/{v} Safari/537.36",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/{v} Safari/537.36",
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/{v} Safari/537.36"]
    def __init__(self,count=120):
        self._a=[]
        for _ in range(count):
            v=f"{random.randint(120,130)}.0.{random.randint(6000,6500)}.{random.randint(100,200)}"
            self._a.append(random.choice(self._T).format(v=v))
    def get_random(self):return random.choice(self._a)
class ProxyPool:
    def __init__(self,proxy_file,cooldown=45.0,max_failures=3):
        self.cooldown=cooldown;self.max_failures=max_failures
        self.proxies=[];self._lock=asyncio.Lock()
        self._healthy=set();self._dead=set()
        if proxy_file:self._load(proxy_file)
    def _load(self,path):
        try:
            with open(path,"r",encoding="utf-8") as f:
                lines=[l.strip() for l in f if l.strip() and not l.startswith("#")]
        except OSError:logging.warning(f"Proxy dosyasi acilamadi: {path}");return
        ok=bad=0
        for line in lines:
            e=self._parse(line)
            if e:self.proxies.append(e);ok+=1
            else:bad+=1
        logging.info(f"Proxy yuklendi: {ok} gecerli, {bad} gecersiz")
    @staticmethod
    def _parse(line):
        try:
            ptype=ProxyType.HTTP
            if line.startswith("socks4://"):ptype,line=ProxyType.SOCKS4,line[9:]
            elif line.startswith("socks5://"):ptype,line=ProxyType.SOCKS5,line[9:]
            elif line.startswith("http://"):line=line[7:]
            user=pw=None
            if "@" in line:
                auth,line=line.split("@",1)
                if ":" in auth:user,pw=auth.split(":",1)
                else:user=auth
            if ":" not in line:return None
            ip,port_s=line.split(":",1)
            return ProxyEntry(raw=line,ip=ip,port=int(port_s),username=user,password=pw,proxy_type=ptype)
        except Exception:return None
    async def get_proxy(self):
        async with self._lock:
            if not self.proxies:return None
            available=[p for p in self.proxies if p.is_active and not p.is_on_cooldown() and p.metrics.consecutive_failures<self.max_failures]
            if not available:return None
            def score(p):
                s=p.success_rate/100;u=1.0/(p.metrics.total_requests+1)
                return s*0.7+u*0.3
            proxy=max(available,key=score)
            proxy.metrics.total_requests+=1;proxy.metrics.last_used=datetime.now()
            return proxy
    async def mark_success(self,proxy):
        if not proxy:return
        async with self._lock:
            proxy.metrics.successful_requests+=1;proxy.metrics.consecutive_failures=0
            proxy.cooldown_until=None;self._healthy.add(proxy.raw);self._dead.discard(proxy.raw)
    async def mark_failure(self,proxy,error=""):
        if not proxy:return
        async with self._lock:
            proxy.metrics.failed_requests+=1;proxy.metrics.consecutive_failures+=1
            proxy.metrics.last_error=error
            if proxy.metrics.consecutive_failures>=self.max_failures:
                extra=2**(proxy.metrics.consecutive_failures-self.max_failures)
                proxy.cooldown_until=datetime.now()+timedelta(seconds=self.cooldown*extra)
                self._dead.add(proxy.raw);self._healthy.discard(proxy.raw)
            else:proxy.cooldown_until=datetime.now()+timedelta(seconds=10)
    @property
    def stats(self):
        return{"total":len(self.proxies),"healthy":len(self._healthy),"dead":len(self._dead),"cooldown":len([p for p in self.proxies if p.is_on_cooldown()])}
class StatsCollector:
    def __init__(self):self._stats=BotStats();self._lock=asyncio.Lock()
    async def connection_start(self):
        async with self._lock:self._stats.total_connections+=1;self._stats.active_connections+=1
    async def connection_success(self):
        async with self._lock:self._stats.successful_connections+=1
    async def connection_close(self):
        async with self._lock:self._stats.active_connections=max(0,self._stats.active_connections-1)
    async def connection_fail(self):
        async with self._lock:self._stats.failed_connections+=1
    async def record_error(self,name):
        async with self._lock:self._stats.errors_by_type[name]+=1
    async def record_retry(self):
        async with self._lock:self._stats.total_retries+=1
    async def record_bytes(self,received):
        async with self._lock:self._stats.total_bytes_received+=received
    async def snapshot(self):
        async with self._lock:return self._stats

HEADERS_BASE={
    "Accept":"application/json, text/plain, */*",
    "Accept-Language":"en-US,en;q=0.9",
    "Origin":"https://kick.com",
    "Referer":"https://kick.com/",
    "Cache-Control":"no-cache",
}

async def _fetch_token(client_token,proxy,timeout):
    proxy_url=proxy.http_url if proxy else None
    headers={**HEADERS_BASE,"X-CLIENT-TOKEN":client_token}
    proxies={"http://":proxy_url,"https://":proxy_url} if proxy_url else None
    async with httpx.AsyncClient(proxies=proxies,timeout=timeout,follow_redirects=True) as s:
        headers["User-Agent"]=UserAgentManager().get_random()
        await s.get("https://kick.com",headers=headers)
        resp=await s.get("https://websockets.kick.com/viewer/v1/token",headers=headers)
    if resp.status_code>=400:raise RuntimeError(f"Token request failed: {resp.status_code}")
    return resp.json()["data"]["token"]

async def _fetch_channel_info(channel,proxy,timeout):
    proxy_url=proxy.http_url if proxy else None
    headers={**HEADERS_BASE,"User-Agent":UserAgentManager().get_random()}
    proxies={"http://":proxy_url,"https://":proxy_url} if proxy_url else None
    async with httpx.AsyncClient(proxies=proxies,timeout=timeout,follow_redirects=True) as s:
        resp=await s.get(f"https://kick.com/api/v2/channels/{channel}",headers=headers)
    if resp.status_code>=400:raise RuntimeError(f"Channel request failed: {resp.status_code}")
    data=resp.json()
    cid=data.get("id") or data.get("data",{}).get("id")
    if not cid:raise ValueError("Channel ID not found")
    return StreamInfo(channel_id=int(cid),channel_name=channel,viewer_count=data.get("viewer_count",0))

class WSConnection:
    def __init__(self,conn_id,token,channel_id,proxy,user_agent,stats,settings):
        self.id=conn_id;self.token=token;self.channel_id=channel_id
        self.proxy=proxy;self.user_agent=user_agent;self.stats=stats;self.settings=settings
        self._stop=asyncio.Event();self.ws=None
    async def run(self):
        await self.stats.connection_start()
        try:
            ok=await self._connect()
            if ok:await self.stats.connection_success()
            else:await self.stats.connection_fail()
            return ok
        except Exception as e:
            await self.stats.connection_fail();await self.stats.record_error(type(e).__name__);return False
        finally:await self.stats.connection_close()
    async def _connect(self):
        url=f"wss://websockets.kick.com/viewer/v1/connect?token={self.token}&EIO=4&transport=websocket"
        headers={"User-Agent":self.user_agent,"Origin":"https://kick.com","Cookie":f"client_token={self.settings.client_token}"}
        kw={"additional_headers":headers,"ping_interval":None,"open_timeout":self.settings.ws_timeout,"close_timeout":20,"max_size":2**20}
        try:self.ws=await ws_connect(url,**kw)
        except Exception as e:logging.debug(f"WS connect failed [{self.id}]: {e}");return False
        hs=json.dumps({"type":"channel_handshake","data":{"message":{"channelId":self.channel_id}}})
        await self.ws.send(hs)
        i=0
        while not self._stop.is_set():
            try:
                low,high=self.settings.keepalive_range
                try:await asyncio.wait_for(self._stop.wait(),timeout=random.uniform(low,high))
                except asyncio.TimeoutError:pass
                if self._stop.is_set():break
                i+=1
                payload=json.dumps({"type":"ping"}) if i%self.settings.ping_period==0 else hs
                await self.ws.send(payload)
                try:
                    msg=await asyncio.wait_for(self.ws.recv(),timeout=self.settings.read_timeout)
                    await self.stats.record_bytes(len(msg) if msg else 0)
                except asyncio.TimeoutError:pass
            except ConnectionClosed:break
            except Exception:break
        try:await self.ws.close()
        except Exception:pass
        return True
    async def stop(self):
        self._stop.set()
        if self.ws:
            try:await self.ws.close()
            except Exception:pass

class ViewerWorker:
    def __init__(self,worker_id,settings,proxy_pool,stats,ua_mgr,sem):
        self.id=worker_id;self.settings=settings;self.pool=proxy_pool
        self.stats=stats;self.ua=ua_mgr;self.sem=sem
        self._stop=asyncio.Event();self._conn=None;self._task=None;self._retries=0
    async def _auth(self):
        proxy=await self.pool.get_proxy()
        try:
            token=await _fetch_token(self.settings.client_token,proxy,self.settings.http_timeout)
            info=await _fetch_channel_info(self.settings.channel,proxy,self.settings.http_timeout)
            await self.pool.mark_success(proxy);return token,info.channel_id
        except Exception as e:
            await self.pool.mark_failure(proxy,str(e));await self.stats.record_error(type(e).__name__);return None,None
    def _backoff(self):
        base=random.uniform(*self.settings.retry_delay_range)
        return base*min(2**self._retries,60)
    async def run(self):
        while not self._stop.is_set():
            try:
                await asyncio.sleep(random.uniform(*self.settings.ramp_delay_range))
                if self._stop.is_set():break
                token,cid=await self._auth()
                if not token or not cid:
                    self._retries+=1;await self.stats.record_retry();await asyncio.sleep(self._backoff());continue
                self._retries=0;ua=self.ua.get_random();proxy=await self.pool.get_proxy()
                self._conn=WSConnection(self.id,token,cid,proxy,ua,self.stats,self.settings)
                async with self.sem:success=await self._conn.run()
                if success:await self.pool.mark_success(proxy)
                else:await self.pool.mark_failure(proxy,"ws_failed");self._retries+=1;await self.stats.record_retry();await asyncio.sleep(self._backoff())
            except asyncio.CancelledError:break
            except Exception as e:self._retries+=1;await self.stats.record_error(type(e).__name__);await asyncio.sleep(self._backoff())
    async def start(self):self._task=asyncio.create_task(self.run(),name=f"w{self.id}")
    async def stop(self):
        self._stop.set()
        if self._conn:await self._conn.stop()
        if self._task and not self._task.done():
            self._task.cancel()
            try:await self._task
            except asyncio.CancelledError:pass

class KickViewerBot:
    def __init__(self,settings,log_callback=None,stats_callback=None):
        self.settings=settings;self._log_cb=log_callback;self._stats_cb=stats_callback
        self.proxy_pool=ProxyPool(settings.proxy_file,settings.proxy_cooldown)
        self.stats_col=StatsCollector();self.ua_mgr=UserAgentManager()
        self._workers=[];self._stop_event=asyncio.Event();self._monitor_task=None
    def _log(self,msg):
        logging.info(msg)
        if self._log_cb:
            try:self._log_cb(msg)
            except Exception:pass
    async def start(self):
        if not HAS_CURL_CFFI:self._log("httpx yuklu degil");return
        if ws_connect is None:self._log("websockets yuklu degil");return
        proxy_count=self.proxy_pool.stats["total"]
        n=self.settings.effective_concurrency(proxy_count)
        sem=asyncio.Semaphore(n);self._log(f"Baslatiyor: {n} worker, kanal: {self.settings.channel}")
        for i in range(n):
            w=ViewerWorker(i+1,self.settings,self.proxy_pool,self.stats_col,self.ua_mgr,sem)
            self._workers.append(w)
        for w in self._workers:await w.start();await asyncio.sleep(0.05)
        self._monitor_task=asyncio.create_task(self._monitor())
        self._log("Tum workerlar aktif")
        await self._stop_event.wait();await self._cleanup()
    async def stop(self):self._log("Durdurma sinyali...");self._stop_event.set()
    async def _monitor(self):
        while not self._stop_event.is_set():
            await asyncio.sleep(self.settings.status_interval)
            snap=await self.stats_col.snapshot()
            self._log(f"Aktif:{snap.active_connections} Basarili:{snap.successful_connections} Oran:%{snap.success_rate:.1f} Sure:{snap.uptime_str}")
            if self._stats_cb:
                try:self._stats_cb(snap)
                except Exception:pass
    async def _cleanup(self):
        self._log("Workerlar duruyor...")
        await asyncio.gather(*(w.stop() for w in self._workers),return_exceptions=True)
        if self._monitor_task and not self._monitor_task.done():self._monitor_task.cancel()
        snap=await self.stats_col.snapshot()
        self._log(f"Final: Sure:{snap.uptime_str} Basarili:{snap.successful_connections} Basarisiz:{snap.failed_connections}")
