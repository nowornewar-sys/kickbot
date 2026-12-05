#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Kick viewer bot core (Android-friendly adaptation).
Adapted from the provided kick_bot.py for use inside a Kivy app.

Notes:
- Original script used tls_client for Kick HTTP requests. tls_client is not
  Android-friendly, so this version uses urllib (stdlib) for HTTP.
- WebSocket uses the 'websockets' package (pure Python).
- This module does not touch the UI directly; it reports through callbacks.
"""

import asyncio
import json
import logging
import os
import random
import ssl
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Set, Tuple
from urllib.parse import quote
from urllib.request import Request, build_opener, ProxyHandler, HTTPSHandler
from urllib.error import HTTPError, URLError

try:
    from websockets.asyncio.client import connect as ws_connect
    from websockets.exceptions import ConnectionClosed, WebSocketException
except ImportError:
    try:
        from websockets import connect as ws_connect
        from websockets.exceptions import ConnectionClosed, WebSocketException
    except ImportError as exc:
        ws_connect = None
        ConnectionClosed = Exception
        WebSocketException = Exception
        _WS_IMPORT_ERROR = exc
    else:
        _WS_IMPORT_ERROR = None
else:
    _WS_IMPORT_ERROR = None


DEFAULT_CLIENT_TOKEN = "e1393935a959b4020a4491574f6490129f678acdaa92760471263db43487f823"
MAX_VIEWERS_LIMIT = 10000
VERSION = "3.0.0-android"


class ConnectionState(Enum):
    INITIALIZING = "initializing"
    CONNECTING = "connecting"
    CONNECTED = "connected"
    RECONNECTING = "reconnecting"
    FAILED = "failed"
    STOPPED = "stopped"


class ProxyType(Enum):
    HTTP = "http"
    SOCKS4 = "socks4"
    SOCKS5 = "socks5"


@dataclass
class ProxyMetrics:
    total_requests: int = 0
    successful_requests: int = 0
    failed_requests: int = 0
    last_used: Optional[datetime] = None
    last_error: Optional[str] = None
    consecutive_failures: int = 0


@dataclass
class ProxyEntry:
    raw: str
    ip: str
    port: int
    username: Optional[str] = None
    password: Optional[str] = None
    proxy_type: ProxyType = ProxyType.HTTP
    metrics: ProxyMetrics = field(default_factory=ProxyMetrics)
    is_active: bool = True
    cooldown_until: Optional[datetime] = None

    @property
    def label(self) -> str:
        return f"{self.ip}:{self.port}"

    @property
    def http_url(self) -> str:
        if self.username and self.password:
            return f"http://{self.username}:{self.password}@{self.ip}:{self.port}"
        if self.username:
            return f"http://{self.username}@{self.ip}:{self.port}"
        return f"http://{self.ip}:{self.port}"

    @property
    def ws_proxy_url(self) -> Optional[str]:
        # websockets library supports http proxy URL for ws connections.
        if self.proxy_type in (ProxyType.HTTP, ProxyType.SOCKS5, ProxyType.SOCKS4):
            # For SOCKS, many setups expect socks scheme; keep raw scheme when known.
            if self.proxy_type == ProxyType.SOCKS5:
                if self.username and self.password:
                    return f"socks5://{self.username}:{self.password}@{self.ip}:{self.port}"
                return f"socks5://{self.ip}:{self.port}"
            if self.proxy_type == ProxyType.SOCKS4:
                return f"socks4://{self.ip}:{self.port}"
            return self.http_url
        return self.http_url

    def is_available(self) -> bool:
        if not self.is_active:
            return False
        if self.cooldown_until and datetime.now() < self.cooldown_until:
            return False
        return True

    @property
    def success_rate(self) -> float:
        if self.metrics.total_requests == 0:
            return 0.0
        return (self.metrics.successful_requests / self.metrics.total_requests) * 100


@dataclass
class ConnectionMetrics:
    connection_id: int
    start_time: datetime
    end_time: Optional[datetime] = None
    messages_sent: int = 0
    messages_received: int = 0
    bytes_sent: int = 0
    bytes_received: int = 0
    errors: List[Tuple[datetime, str]] = field(default_factory=list)
    state: ConnectionState = ConnectionState.INITIALIZING


@dataclass
class StreamInfo:
    channel_id: int
    channel_name: str
    stream_title: str = ""
    streamer_name: str = ""
    category: str = ""
    viewer_count: int = 0


@dataclass
class BotStats:
    total_connections: int = 0
    successful_connections: int = 0
    failed_connections: int = 0
    active_connections: int = 0
    total_messages_sent: int = 0
    total_messages_received: int = 0
    total_bytes_sent: int = 0
    total_bytes_received: int = 0
    total_retries: int = 0
    start_time: datetime = field(default_factory=datetime.now)
    errors_by_type: Dict[str, int] = field(default_factory=dict)

    @property
    def uptime(self) -> float:
        return (datetime.now() - self.start_time).total_seconds()

    @property
    def uptime_str(self) -> str:
        s = int(self.uptime)
        h, rem = divmod(s, 3600)
        m, sec = divmod(rem, 60)
        if h > 0:
            return f"{h}h {m}m {sec}s"
        if m > 0:
            return f"{m}m {sec}s"
        return f"{sec}s"

    @property
    def success_rate(self) -> float:
        total = self.successful_connections + self.failed_connections
        if total == 0:
            return 0.0
        return (self.successful_connections / total) * 100


class EventBus:
    """Simple callback bus for UI updates."""

    def __init__(self):
        self.on_log: Optional[Callable[[str, str], None]] = None  # (level, msg)
        self.on_stats: Optional[Callable[[BotStats, Dict[str, int]], None]] = None
        self.on_state: Optional[Callable[[str], None]] = None

    def log(self, level: str, msg: str):
        if self.on_log:
            try:
                self.on_log(level, msg)
            except Exception:
                pass

    def stats(self, stats: BotStats, proxy_stats: Dict[str, int]):
        if self.on_stats:
            try:
                self.on_stats(stats, proxy_stats)
            except Exception:
                pass

    def state(self, state: str):
        if self.on_state:
            try:
                self.on_state(state)
            except Exception:
                pass

def generate_user_agent() -> str:
    chrome_version = random.randint(120, 131)
    windows_version = random.choice(["10.0", "11.0"])
    return (
        f"Mozilla/5.0 (Windows NT {windows_version}; Win64; x64) "
        f"AppleWebKit/537.36 (KHTML, like Gecko) "
        f"Chrome/{chrome_version}.0.0.0 Safari/537.36"
    )


class ProxyPool:
    """Proxy pool manager. Accepts file path or raw proxy lines."""

    def __init__(
        self,
        proxy_file: Optional[str] = None,
        proxy_lines: Optional[List[str]] = None,
        cooldown: float = 45.0,
        max_failures: int = 3,
    ):
        self.cooldown = max(0.0, cooldown)
        self.max_failures = max_failures
        self.proxies: List[ProxyEntry] = []
        self._lock = asyncio.Lock()
        self._rr_index = 0

        if proxy_lines:
            self.load_from_lines(proxy_lines)
        elif proxy_file:
            self.load_from_file(proxy_file)

    def load_from_file(self, path: str) -> None:
        if not path or not os.path.exists(path):
            return
        with open(path, "r", encoding="utf-8") as f:
            lines = [line.strip() for line in f if line.strip() and not line.startswith("#")]
        self.load_from_lines(lines)

    def load_from_lines(self, lines: List[str]) -> None:
        for line in lines:
            line = (line or "").strip()
            if not line or line.startswith("#"):
                continue
            entry = self._parse_proxy_line(line)
            if entry:
                self.proxies.append(entry)

    def _parse_proxy_line(self, line: str) -> Optional[ProxyEntry]:
        try:
            proxy_type = ProxyType.HTTP
            username = None
            password = None

            raw = line.strip()
            work = raw
            if work.startswith("http://"):
                work = work[7:]
            elif work.startswith("https://"):
                work = work[8:]
            elif work.startswith("socks5://"):
                proxy_type = ProxyType.SOCKS5
                work = work[9:]
            elif work.startswith("socks4://"):
                proxy_type = ProxyType.SOCKS4
                work = work[9:]

            if "@" in work:
                auth, address = work.rsplit("@", 1)
                if ":" in auth:
                    username, password = auth.split(":", 1)
                else:
                    username, password = auth, ""
            else:
                address = work

            if ":" not in address:
                return None
            ip, port_str = address.rsplit(":", 1)
            ip = ip.strip()
            port = int(port_str.strip())
            if not ip or port <= 0 or port > 65535:
                return None

            return ProxyEntry(
                raw=raw,
                ip=ip,
                port=port,
                username=username,
                password=password,
                proxy_type=proxy_type,
            )
        except Exception:
            return None

    @property
    def stats(self) -> Dict[str, int]:
        total = len(self.proxies)
        healthy = len([p for p in self.proxies if p.is_available() and p.metrics.consecutive_failures == 0])
        dead = len([p for p in self.proxies if not p.is_active])
        cooldown = len([p for p in self.proxies if p.cooldown_until and datetime.now() < p.cooldown_until])
        return {"total": total, "healthy": healthy, "dead": dead, "cooldown": cooldown}

    async def get_proxy(self) -> Optional[ProxyEntry]:
        async with self._lock:
            if not self.proxies:
                return None
            # Prefer available proxies with lowest consecutive failures (simple smart pick).
            candidates = [p for p in self.proxies if p.is_available()]
            if not candidates:
                # If all cooling down, pick the one whose cooldown ends soonest.
                cooling = [p for p in self.proxies if p.is_active]
                if not cooling:
                    return None
                cooling.sort(key=lambda p: p.cooldown_until or datetime.min)
                return cooling[0]

            candidates.sort(key=lambda p: (p.metrics.consecutive_failures, p.metrics.total_requests))
            # small randomness among top candidates to avoid stampede
            top_n = min(5, len(candidates))
            return random.choice(candidates[:top_n])

    async def mark_success(self, proxy: Optional[ProxyEntry]) -> None:
        if not proxy:
            return
        async with self._lock:
            proxy.metrics.total_requests += 1
            proxy.metrics.successful_requests += 1
            proxy.metrics.consecutive_failures = 0
            proxy.metrics.last_used = datetime.now()
            proxy.cooldown_until = None

    async def mark_failure(self, proxy: Optional[ProxyEntry], error: str = "") -> None:
        if not proxy:
            return
        async with self._lock:
            proxy.metrics.total_requests += 1
            proxy.metrics.failed_requests += 1
            proxy.metrics.consecutive_failures += 1
            proxy.metrics.last_error = (error or "")[:200]
            proxy.metrics.last_used = datetime.now()
            # cooldown
            delay = min(self.cooldown * proxy.metrics.consecutive_failures, 300)
            proxy.cooldown_until = datetime.fromtimestamp(datetime.now().timestamp() + delay)
            if proxy.metrics.consecutive_failures >= self.max_failures * 5:
                # keep it but mark inactive after many failures
                proxy.is_active = False


class TokenBucket:
    def __init__(self, rate: float, capacity: float):
        self.rate = max(0.1, rate)
        self.capacity = max(1.0, capacity)
        self._tokens = self.capacity
        self._last = time.monotonic()
        self._lock = asyncio.Lock()

    async def acquire(self, tokens: float = 1.0) -> None:
        while True:
            async with self._lock:
                now = time.monotonic()
                elapsed = now - self._last
                self._last = now
                self._tokens = min(self.capacity, self._tokens + elapsed * self.rate)
                if self._tokens >= tokens:
                    self._tokens -= tokens
                    return
                needed = (tokens - self._tokens) / self.rate
            await asyncio.sleep(min(max(needed, 0.01), 1.0))


class SimpleSemaphore:
    def __init__(self, value: int):
        self._sem = asyncio.Semaphore(max(1, value))

    @property
    def value(self) -> int:
        # asyncio.Semaphore doesn't expose current value portably; best effort
        return getattr(self._sem, "_value", 0)

    async def __aenter__(self):
        await self._sem.acquire()
        return self

    async def __aexit__(self, exc_type, exc, tb):
        self._sem.release()
        return False


class StatsCollector:
    def __init__(self):
        self.stats = BotStats()
        self._lock = asyncio.Lock()

    async def record_connection_start(self):
        async with self._lock:
            self.stats.total_connections += 1
            self.stats.active_connections += 1

    async def record_connection_success(self):
        async with self._lock:
            self.stats.successful_connections += 1

    async def record_connection_close(self):
        async with self._lock:
            self.stats.active_connections = max(0, self.stats.active_connections - 1)

    async def record_failure(self):
        async with self._lock:
            self.stats.failed_connections += 1

    async def record_retry(self):
        async with self._lock:
            self.stats.total_retries += 1

    async def record_messages(self, sent: int = 0, received: int = 0):
        async with self._lock:
            self.stats.total_messages_sent += sent
            self.stats.total_messages_received += received

    async def record_bytes(self, sent: int = 0, received: int = 0):
        async with self._lock:
            self.stats.total_bytes_sent += sent
            self.stats.total_bytes_received += received

    async def record_error(self, error_type: str):
        async with self._lock:
            self.stats.errors_by_type[error_type] = self.stats.errors_by_type.get(error_type, 0) + 1

    async def snapshot(self) -> BotStats:
        async with self._lock:
            # return a shallow copy
            s = BotStats(
                total_connections=self.stats.total_connections,
                successful_connections=self.stats.successful_connections,
                failed_connections=self.stats.failed_connections,
                active_connections=self.stats.active_connections,
                total_messages_sent=self.stats.total_messages_sent,
                total_messages_received=self.stats.total_messages_received,
                total_bytes_sent=self.stats.total_bytes_sent,
                total_bytes_received=self.stats.total_bytes_received,
                total_retries=self.stats.total_retries,
                start_time=self.stats.start_time,
                errors_by_type=dict(self.stats.errors_by_type),
            )
            return s

class KickAPIClient:
    """HTTP client for Kick endpoints using stdlib urllib (Android-friendly)."""

    def __init__(self, client_token: str, proxy: Optional[ProxyEntry] = None, timeout: int = 25):
        self.client_token = client_token
        self.proxy = proxy
        self.timeout = timeout
        self.user_agent = generate_user_agent()
        self._cookie_jar = {}  # simple cookie store

    def _build_opener(self):
        handlers = []
        if self.proxy:
            handlers.append(ProxyHandler({
                "http": self.proxy.http_url,
                "https": self.proxy.http_url,
            }))
        # default SSL context
        ctx = ssl.create_default_context()
        handlers.append(HTTPSHandler(context=ctx))
        return build_opener(*handlers)

    def _cookie_header(self) -> str:
        if not self._cookie_jar:
            return ""
        return "; ".join(f"{k}={v}" for k, v in self._cookie_jar.items())

    def _store_cookies(self, headers) -> None:
        # minimal Set-Cookie parsing
        try:
            # urllib EmailMessage / HTTPMessage supports get_all
            set_cookies = headers.get_all("Set-Cookie") if hasattr(headers, "get_all") else None
        except Exception:
            set_cookies = None
        if not set_cookies:
            # fallback single header
            raw = headers.get("Set-Cookie")
            if raw:
                set_cookies = [raw]
        if not set_cookies:
            return
        for sc in set_cookies:
            try:
                part = sc.split(";", 1)[0]
                if "=" in part:
                    name, value = part.split("=", 1)
                    name = name.strip()
                    value = value.strip()
                    if name:
                        self._cookie_jar[name] = value
            except Exception:
                continue

    def _request_json(self, url: str, extra_headers: Optional[Dict[str, str]] = None) -> Any:
        headers = {
            "User-Agent": self.user_agent,
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "en-US,en;q=0.9",
            "Origin": "https://kick.com",
            "Referer": "https://kick.com/",
            "Cache-Control": "no-cache",
            "Pragma": "no-cache",
        }
        cookie = self._cookie_header()
        if cookie:
            headers["Cookie"] = cookie
        if extra_headers:
            headers.update(extra_headers)

        req = Request(url, headers=headers, method="GET")
        opener = self._build_opener()
        with opener.open(req, timeout=self.timeout) as resp:
            self._store_cookies(resp.headers)
            raw = resp.read()
            charset = "utf-8"
            try:
                ct = resp.headers.get("Content-Type", "")
                if "charset=" in ct:
                    charset = ct.split("charset=")[-1].split(";")[0].strip() or "utf-8"
            except Exception:
                pass
            text = raw.decode(charset, errors="replace")
            return json.loads(text)

    async def fetch_token(self) -> str:
        def _fetch():
            # Prime cookies/session like original code did.
            try:
                self._request_json("https://kick.com")
            except Exception:
                # Not fatal; token endpoint may still work.
                pass
            data = self._request_json(
                "https://websockets.kick.com/viewer/v1/token",
                extra_headers={"X-CLIENT-TOKEN": self.client_token},
            )
            token = (data or {}).get("data", {}).get("token")
            if not token:
                raise RuntimeError(f"Token not found in response: {str(data)[:200]}")
            return token

        return await asyncio.to_thread(_fetch)

    async def fetch_channel_info(self, channel: str) -> StreamInfo:
        def _fetch():
            safe_channel = quote(str(channel).strip().lower(), safe="")
            data = self._request_json(f"https://kick.com/api/v2/channels/{safe_channel}")
            if not isinstance(data, dict):
                raise RuntimeError("Unexpected channel response")
            channel_id = data.get("id")
            if channel_id is None:
                # some responses nest data
                nested = data.get("data") or {}
                if isinstance(nested, dict):
                    channel_id = nested.get("id")
            if channel_id is None:
                raise ValueError("Channel ID not found (channel may not exist)")
            playback_url = data.get("playback_url") or ""
            # started_at may be missing
            return StreamInfo(
                channel_id=int(channel_id),
                channel_name=channel,
                stream_title=str(data.get("livestream", {}).get("session_title") or data.get("user", {}).get("bio") or ""),
                streamer_name=str((data.get("user") or {}).get("username") or channel),
                category=str(((data.get("livestream") or {}).get("categories") or [{}])[0].get("name") or (data.get("category") or {}).get("name") or ""),
                viewer_count=int((data.get("livestream") or {}).get("viewer_count") or 0),
            )

        return await asyncio.to_thread(_fetch)

    def close(self):
        self._cookie_jar.clear()

class WebSocketConnection:
    def __init__(
        self,
        connection_id: int,
        token: str,
        channel_id: int,
        proxy: Optional[ProxyEntry],
        user_agent: str,
        stats: StatsCollector,
        settings: "BotSettings",
        bus: EventBus,
    ):
        self.id = connection_id
        self.token = token
        self.channel_id = channel_id
        self.proxy = proxy
        self.user_agent = user_agent
        self.stats = stats
        self.settings = settings
        self.bus = bus
        self.ws = None
        self.state = ConnectionState.INITIALIZING
        self._stop_event = asyncio.Event()

    @property
    def label(self) -> str:
        p = self.proxy.label if self.proxy else "no-proxy"
        return f"[#{self.id:04d} {p}]"

    async def connect(self) -> bool:
        if ws_connect is None:
            raise RuntimeError(f"websockets package is missing: {_WS_IMPORT_ERROR}")

        headers = {
            "User-Agent": self.user_agent,
            "Origin": "https://kick.com",
            "Cookie": f"client_token={self.settings.client_token}",
            "Pragma": "no-cache",
            "Cache-Control": "no-cache",
            "Accept-Language": "en-US,en;q=0.9",
        }
        url = f"wss://websockets.kick.com/viewer/v1/connect?token={self.token}&EIO=4&transport=websocket"

        kwargs = {
            "ping_interval": None,
            "open_timeout": self.settings.ws_timeout,
            "close_timeout": 10,
            "max_size": 2 ** 20,
        }
        # websockets versions differ: additional_headers vs extra_headers
        # We'll try additional_headers first in call wrapper.
        if self.proxy and self.proxy.ws_proxy_url:
            # newer websockets may accept proxy=, older may not; handle below
            kwargs["proxy"] = self.proxy.ws_proxy_url

        try:
            self.state = ConnectionState.CONNECTING
            # Try compatible connect call signatures.
            try:
                self.ws = await ws_connect(url, additional_headers=headers, **kwargs)
            except TypeError:
                # try extra_headers and/or no proxy kw
                kwargs2 = dict(kwargs)
                kwargs2.pop("proxy", None)
                try:
                    self.ws = await ws_connect(url, extra_headers=headers, **kwargs2)
                except TypeError:
                    # last fallback: no headers kwargs name we know
                    self.ws = await ws_connect(url, **kwargs2)

            handshake = json.dumps({
                "type": "channel_handshake",
                "data": {"message": {"channelId": self.channel_id}},
            })
            await self.ws.send(handshake)
            await self.stats.record_messages(sent=1)
            await self.stats.record_bytes(sent=len(handshake.encode("utf-8", errors="ignore")))

            self.state = ConnectionState.CONNECTED
            self.bus.log("info", f"{self.label} connected")
            return True
        except Exception as e:
            self.state = ConnectionState.FAILED
            self.bus.log("debug", f"{self.label} connect error: {e}")
            return False

    async def maintain(self):
        iteration = 0
        while not self._stop_event.is_set() and self.ws:
            try:
                low, high = self.settings.keepalive_range
                delay = random.uniform(low, high)
                try:
                    await asyncio.wait_for(self._stop_event.wait(), timeout=delay)
                    break
                except asyncio.TimeoutError:
                    pass

                if self._stop_event.is_set() or not self.ws:
                    break

                iteration += 1
                if iteration % max(1, self.settings.ping_period) == 0:
                    payload = json.dumps({"type": "ping"})
                else:
                    payload = json.dumps({
                        "type": "channel_handshake",
                        "data": {"message": {"channelId": self.channel_id}},
                    })

                await self.ws.send(payload)
                await self.stats.record_messages(sent=1)
                await self.stats.record_bytes(sent=len(payload.encode("utf-8", errors="ignore")))

                try:
                    message = await asyncio.wait_for(self.ws.recv(), timeout=self.settings.read_timeout)
                    if isinstance(message, bytes):
                        size = len(message)
                        text = message.decode("utf-8", errors="ignore")
                    else:
                        text = str(message)
                        size = len(text.encode("utf-8", errors="ignore"))
                    await self.stats.record_messages(received=1)
                    await self.stats.record_bytes(received=size)
                except asyncio.TimeoutError:
                    continue
                except ConnectionClosed:
                    break
                except WebSocketException:
                    break

            except asyncio.CancelledError:
                break
            except ConnectionClosed:
                break
            except Exception:
                break

    async def stop(self):
        self._stop_event.set()
        self.state = ConnectionState.STOPPED
        ws = self.ws
        self.ws = None
        if ws:
            try:
                await ws.close()
            except Exception:
                pass

    async def run(self) -> bool:
        await self.stats.record_connection_start()
        ok = False
        try:
            if await self.connect():
                await self.stats.record_connection_success()
                ok = True
                await self.maintain()
        except asyncio.CancelledError:
            pass
        except Exception as e:
            await self.stats.record_error(type(e).__name__)
            self.bus.log("debug", f"{self.label} run error: {e}")
        finally:
            await self.stop()
            await self.stats.record_connection_close()
        return ok

@dataclass
class BotSettings:
    channel: str
    viewer_goal: int
    use_proxy: bool = False
    proxy_file: Optional[str] = None
    proxy_lines: Optional[List[str]] = None
    client_token: str = DEFAULT_CLIENT_TOKEN
    proxy_permits: int = 10
    keepalive_range: Tuple[float, float] = (13.0, 21.0)
    ping_period: int = 6
    retry_delay_range: Tuple[float, float] = (2.0, 6.0)
    ramp_delay_range: Tuple[float, float] = (0.15, 0.75)
    status_interval: float = 5.0
    proxy_cooldown: float = 45.0
    http_timeout: int = 25
    ws_timeout: int = 30
    read_timeout: float = 10.0
    http_gate: Optional[int] = None
    http_rps: float = 120.0
    max_retries: int = 10

    def effective_concurrency(self, proxy_count: int) -> int:
        if self.use_proxy and proxy_count > 0:
            per_proxy_cap = proxy_count * max(1, self.proxy_permits)
            requested = self.viewer_goal
            return max(1, min(requested, per_proxy_cap, self.viewer_goal, MAX_VIEWERS_LIMIT))
        # No proxy mode: still cap to goal/limit; practical limit is lower but we respect request.
        return max(1, min(self.viewer_goal, MAX_VIEWERS_LIMIT))


class ViewerWorker:
    def __init__(
        self,
        worker_id: int,
        settings: BotSettings,
        proxy_pool: ProxyPool,
        http_gate: SimpleSemaphore,
        http_limiter: TokenBucket,
        stats: StatsCollector,
        bus: EventBus,
    ):
        self.id = worker_id
        self.settings = settings
        self.proxy_pool = proxy_pool
        self.http_gate = http_gate
        self.http_limiter = http_limiter
        self.stats = stats
        self.bus = bus
        self._stop_event = asyncio.Event()
        self._task: Optional[asyncio.Task] = None
        self._retry_count = 0

    async def start(self):
        if self._task and not self._task.done():
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self.run(), name=f"viewer-{self.id}")

    async def stop(self):
        self._stop_event.set()
        task = self._task
        if task and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            except Exception:
                pass

    def _get_retry_delay(self) -> float:
        base = random.uniform(*self.settings.retry_delay_range)
        multiplier = min(2 ** max(0, self._retry_count), 60)
        return min(base * multiplier, 120.0)

    async def _get_auth_data(self) -> Tuple[Optional[str], Optional[int], Optional[ProxyEntry]]:
        proxy = await self.proxy_pool.get_proxy() if self.settings.use_proxy else None
        try:
            await self.http_limiter.acquire()
            async with self.http_gate:
                client = KickAPIClient(self.settings.client_token, proxy, self.settings.http_timeout)
                try:
                    token = await client.fetch_token()
                    info = await client.fetch_channel_info(self.settings.channel)
                    channel_id = info.channel_id
                    await self.proxy_pool.mark_success(proxy)
                    self._retry_count = 0
                    return token, channel_id, proxy
                finally:
                    client.close()
        except Exception as e:
            await self.proxy_pool.mark_failure(proxy, str(e))
            await self.stats.record_error(type(e).__name__)
            await self.stats.record_retry()
            self._retry_count += 1
            self.bus.log("debug", f"[worker {self.id}] auth error: {e}")
            return None, None, proxy

    async def run(self):
        while not self._stop_event.is_set():
            try:
                await asyncio.sleep(random.uniform(*self.settings.ramp_delay_range))
                if self._stop_event.is_set():
                    break

                token, channel_id, proxy = await self._get_auth_data()
                if not token or not channel_id:
                    await asyncio.sleep(self._get_retry_delay())
                    continue

                # Reuse same proxy for WS if proxy mode; else None
                ws_proxy = proxy if self.settings.use_proxy else None
                conn = WebSocketConnection(
                    connection_id=self.id,
                    token=token,
                    channel_id=channel_id,
                    proxy=ws_proxy,
                    user_agent=generate_user_agent(),
                    stats=self.stats,
                    settings=self.settings,
                    bus=self.bus,
                )
                ok = await conn.run()
                if not ok:
                    self._retry_count += 1
                    await self.stats.record_retry()
                    await self.stats.record_failure()
                    await asyncio.sleep(self._get_retry_delay())
                else:
                    # connection ended normally; small pause before reconnect
                    self._retry_count = 0
                    await asyncio.sleep(random.uniform(*self.settings.retry_delay_range))
            except asyncio.CancelledError:
                break
            except Exception as e:
                self._retry_count += 1
                await self.stats.record_error(type(e).__name__)
                await self.stats.record_retry()
                self.bus.log("debug", f"[worker {self.id}] error: {e}")
                await asyncio.sleep(self._get_retry_delay())


class KickViewerBot:
    def __init__(self, settings: BotSettings, bus: Optional[EventBus] = None):
        self.settings = settings
        self.bus = bus or EventBus()
        self.proxy_pool = ProxyPool(
            proxy_file=settings.proxy_file if settings.use_proxy else None,
            proxy_lines=settings.proxy_lines if settings.use_proxy else None,
            cooldown=settings.proxy_cooldown,
        )
        self.stats = StatsCollector()
        self.http_gate = SimpleSemaphore(self._calc_gate())
        self.http_limiter = TokenBucket(rate=max(1.0, settings.http_rps), capacity=max(10.0, settings.http_rps))
        self.workers: List[ViewerWorker] = []
        self._stop_event = asyncio.Event()
        self._monitor_task: Optional[asyncio.Task] = None

    def _calc_gate(self) -> int:
        if self.settings.http_gate is not None:
            return max(1, int(self.settings.http_gate))
        base = max(10, self.settings.viewer_goal // 75)
        return min(self.settings.viewer_goal, base, 200)

    async def start(self):
        self._stop_event.clear()
        self.stats = StatsCollector()  # fresh stats per run
        self.workers = []
        worker_count = self.settings.effective_concurrency(self.proxy_pool.stats["total"])
        self.bus.log("info", f"Starting {worker_count} workers for channel '{self.settings.channel}'")
        self.bus.log("info", f"Mode: {'Own Proxy (PRO)' if self.settings.use_proxy else 'No Proxy'}")
        if self.settings.use_proxy:
            ps = self.proxy_pool.stats
            self.bus.log("info", f"Proxies loaded: total={ps['total']} healthy={ps['healthy']}")
            if ps["total"] == 0:
                self.bus.log("warning", "No valid proxies loaded. Own Proxy mode needs proxies.")
        self.bus.state("running")

        for i in range(worker_count):
            w = ViewerWorker(
                worker_id=i + 1,
                settings=self.settings,
                proxy_pool=self.proxy_pool,
                http_gate=self.http_gate,
                http_limiter=self.http_limiter,
                stats=self.stats,
                bus=self.bus,
            )
            self.workers.append(w)

        for w in self.workers:
            await w.start()
            await asyncio.sleep(0.03)

        self._monitor_task = asyncio.create_task(self._monitor())

    async def _monitor(self):
        while not self._stop_event.is_set():
            try:
                snap = await self.stats.snapshot()
                self.bus.stats(snap, self.proxy_pool.stats)
                await asyncio.sleep(self.settings.status_interval)
            except asyncio.CancelledError:
                break
            except Exception:
                await asyncio.sleep(self.settings.status_interval)

    async def stop(self):
        if self._stop_event.is_set():
            return
        self._stop_event.set()
        self.bus.state("stopping")
        self.bus.log("info", "Stopping workers...")
        # stop monitor
        if self._monitor_task and not self._monitor_task.done():
            self._monitor_task.cancel()
            try:
                await self._monitor_task
            except Exception:
                pass
        # stop workers
        await asyncio.gather(*[w.stop() for w in self.workers], return_exceptions=True)
        snap = await self.stats.snapshot()
        self.bus.stats(snap, self.proxy_pool.stats)
        self.bus.state("stopped")
        self.bus.log("info", f"Stopped. success={snap.successful_connections} failed={snap.failed_connections} retries={snap.total_retries}")

    async def run_forever(self):
        await self.start()
        try:
            await self._stop_event.wait()
        except asyncio.CancelledError:
            pass
        finally:
            if not self._stop_event.is_set():
                await self.stop()
