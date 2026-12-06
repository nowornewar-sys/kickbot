import asyncio
import os
import threading
from datetime import datetime
from queue import Queue, Empty
from typing import Optional

os.environ.setdefault("KIVY_NO_ENV_CONFIG", "1")
os.environ.setdefault("KIVY_ORIENTATION", "PORTRAIT")

from kivy.app import App
from kivy.clock import Clock, mainthread
from kivy.core.window import Window
from kivy.lang import Builder
from kivy.metrics import dp, sp
from kivy.properties import ListProperty
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.scrollview import ScrollView
from kivy.uix.label import Label
from kivy.uix.widget import Widget
from kivy.uix.textinput import TextInput
from kivy.graphics import Color, RoundedRectangle, Rectangle
from kivy.utils import get_color_from_hex
from kivy.animation import Animation

from bot_engine import BotSettings, KickViewerBot, BotStats, HAS_CURL_CFFI, VERSION

BG       = "#0A0A0A"
SURFACE  = "#111111"
SURFACE2 = "#1A1A1A"
BORDER   = "#222222"
TEXT     = "#EEEEEE"
TEXT_DIM = "#555555"
KICK_G   = "#53C28B"
KICK_GD  = "#2E7D52"
TWTCH    = "#6441A5"
TWTCH_D  = "#3B2060"
TIKTOK   = "#C13DDB"
TIKTOK_D = "#7B1FA2"
PROXY_C  = "#7C3AED"
GREY     = "#333333"
DANGER   = "#C0392B"
WHITE    = "#EEEEEE"

def c(h): return get_color_from_hex(h)

KV = """
#:import dp kivy.metrics.dp
#:import sp kivy.metrics.sp

<FlatCard>:
    canvas.before:
        Color:
            rgba: self.bg
        RoundedRectangle:
            pos: self.pos
            size: self.size
            radius: [self.r]

<SectionLabel>:
    size_hint_y: None
    height: dp(18)
    font_size: sp(9)
    bold: True
    color: 0.33, 0.33, 0.33, 1
    halign: 'left'
    text_size: self.width, None
"""
Builder.load_string(KV)


class FlatCard(BoxLayout):
    bg = ListProperty([0.07, 0.07, 0.07, 1])
    r  = ListProperty([dp(10)])

    def __init__(self, **kw):
        super().__init__(**kw)
        self.bind(pos=self._upd, size=self._upd)

    def _upd(self, *_):
        self.canvas.before.clear()
        with self.canvas.before:
            Color(*self.bg)
            RoundedRectangle(pos=self.pos, size=self.size, radius=self.r)


class SectionLabel(Label):
    pass


class StyledButton(ButtonBehavior, BoxLayout):
    def __init__(self, text="", bg="#333333", fg="#EEEEEE", radius=10, **kw):
        super().__init__(**kw)
        self.size_hint_y = None
        self.height = dp(46)
        self._bg_on  = c(bg)
        self._bg_off = [x * 0.55 for x in c(bg)[:3]] + [1]
        with self.canvas.before:
            self._col  = Color(*self._bg_on)
            self._rect = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(radius)])
        self.bind(pos=self._upd, size=self._upd)
        self._lbl = Label(text=text, font_size=sp(13), bold=True, color=c(fg))
        self.add_widget(self._lbl)

    def _upd(self, *_):
        self._rect.pos  = self.pos
        self._rect.size = self.size

    def set_text(self, t): self._lbl.text = t

    def set_active(self, v):
        self._col.rgba = self._bg_on if v else self._bg_off

    def on_press(self):
        anim = Animation(height=dp(42), duration=0.06) + Animation(height=dp(46), duration=0.06)
        anim.start(self)


class ToggleGroup(BoxLayout):
    def __init__(self, on_change=None, **kw):
        super().__init__(size_hint_y=None, height=dp(40), spacing=dp(6), **kw)
        self._cb  = on_change
        self._sel = 0
        self._btns = []
        for i, label in enumerate(["No Proxy", "Own Proxy"]):
            btn = StyledButton(text=label, bg=PROXY_C if i == 0 else GREY, radius=8)
            btn.bind(on_press=lambda b, idx=i: self._pick(idx))
            self._btns.append(btn)
            self.add_widget(btn)

    def _pick(self, idx):
        self._sel = idx
        for i, b in enumerate(self._btns):
            b._col.rgba = c(PROXY_C) if i == idx else c(GREY)
        if self._cb: self._cb(idx)

    @property
    def value(self): return self._sel


def _input(hint, default="", h=44):
    return TextInput(
        hint_text=hint, text=default,
        multiline=False, size_hint_y=None, height=dp(h),
        background_color=c(SURFACE2),
        foreground_color=c(TEXT),
        hint_text_color=c(TEXT_DIM),
        cursor_color=c(WHITE),
        padding=[dp(12), dp(12)],
        font_size=sp(13),
    )


def _divider():
    d = Widget(size_hint_y=None, height=dp(1))
    with d.canvas:
        Color(*c(BORDER))
        r = Rectangle(pos=d.pos, size=d.size)
    d.bind(pos=lambda w, p: setattr(r, "pos", p),
           size=lambda w, s: setattr(r, "size", s))
    return d


class LogLine(BoxLayout):
    def __init__(self, msg, **kw):
        super().__init__(size_hint_y=None, height=dp(20), **kw)
        col = TEXT_DIM
        if any(x in msg for x in ["aktif", "Baslatiliyor", "Tum", "Final", "Hazir"]):
            col = KICK_G
        elif any(x in msg for x in ["HATA", "hata", "failed", "Error"]):
            col = DANGER
        elif any(x in msg for x in ["Durdur", "sinyal"]):
            col = "#E8A838"
        lbl = Label(text=msg, font_size=sp(10), color=c(col),
                    halign="left", valign="middle")
        lbl.bind(size=lambda w, s: setattr(w, "text_size", (s[0], None)))
        self.add_widget(lbl)


class MainUI(BoxLayout):
    def __init__(self, app_ref, **kw):
        super().__init__(orientation="vertical", spacing=0,
                         padding=[dp(14), dp(10), dp(14), 0], **kw)
        self.app = app_ref
        self._proxy_mode = 0
        self._build()

    def _build(self):
        sv    = ScrollView(do_scroll_x=False)
        inner = BoxLayout(orientation="vertical", spacing=dp(10),
                          size_hint_y=None, padding=[0, 0, 0, dp(16)])
        inner.bind(minimum_height=inner.setter("height"))

        # Header
        hdr = BoxLayout(size_hint_y=None, height=dp(48))
        ttl = Label(text="KICK VIEWER BOT", font_size=sp(17), bold=True,
                    color=c(WHITE), halign="left")
        ttl.bind(size=lambda w, s: setattr(w, "text_size", s))
        crd = Label(text="created by redlue", font_size=sp(9),
                    color=c(TEXT_DIM), halign="right")
        crd.bind(size=lambda w, s: setattr(w, "text_size", s))
        hdr.add_widget(ttl); hdr.add_widget(crd)
        inner.add_widget(hdr)
        inner.add_widget(_divider())

        # Proxy Mode
        inner.add_widget(SectionLabel(text="PROXY MODE"))
        self._toggle = ToggleGroup(on_change=self._on_proxy)
        inner.add_widget(self._toggle)

        self._proxy_card = BoxLayout(orientation="vertical",
                                     size_hint_y=None, height=0,
                                     opacity=0, spacing=dp(6))
        self._proxy_input   = _input("Proxy dosyası yolu  /sdcard/proxy.txt")
        self._btn_add_proxy = StyledButton("＋  Add Proxy's", bg=PROXY_C, fg=WHITE, radius=8)
        self._btn_add_proxy.bind(on_press=self._add_proxy)
        self._proxy_card.add_widget(self._proxy_input)
        self._proxy_card.add_widget(self._btn_add_proxy)
        inner.add_widget(self._proxy_card)

        # Kanal
        inner.add_widget(SectionLabel(text="KANAL AYARLARI"))
        self._f_channel = _input("Kanal adı  (örn: xqc)")
        self._f_viewers = _input("Hedef izleyici", "500")
        inner.add_widget(self._f_channel)
        inner.add_widget(self._f_viewers)

        # Stats
        sg = GridLayout(cols=3, size_hint_y=None, height=dp(62), spacing=dp(6))
        self._s_active = self._stat("0",  "AKTİF",    KICK_G)
        self._s_ok     = self._stat("0",  "BAŞARILI", WHITE)
        self._s_rate   = self._stat("0%", "ORAN",     TEXT_DIM)
        for s in (self._s_active, self._s_ok, self._s_rate):
            sg.add_widget(s)
        inner.add_widget(sg)

        self._st_lbl = Label(text="● Hazır", font_size=sp(11), color=c(TEXT_DIM),
                             size_hint_y=None, height=dp(20), halign="left")
        self._st_lbl.bind(size=lambda w, s: setattr(w, "text_size", s))
        inner.add_widget(self._st_lbl)

        # Log
        inner.add_widget(SectionLabel(text="LOG"))
        log_wrap = FlatCard(orientation="vertical", bg=list(c(SURFACE)),
                            size_hint_y=None, height=dp(130), padding=dp(6))
        self._log_scroll = ScrollView(do_scroll_x=False)
        self._log_list   = BoxLayout(orientation="vertical", spacing=dp(1), size_hint_y=None)
        self._log_list.bind(minimum_height=self._log_list.setter("height"))
        self._log_scroll.add_widget(self._log_list)
        log_wrap.add_widget(self._log_scroll)
        inner.add_widget(log_wrap)

        # Başlat / Durdur
        br = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(8))
        self._btn_start = StyledButton("▶  BAŞLAT", bg=KICK_G,  fg="#000000", radius=10)
        self._btn_stop  = StyledButton("■  DURDUR", bg=DANGER, fg=WHITE,    radius=10)
        self._btn_start.bind(on_press=lambda *_: self.app.start_bot())
        self._btn_stop.bind(on_press=lambda *_: self.app.stop_bot())
        self._btn_stop.set_active(False)
        br.add_widget(self._btn_start); br.add_widget(self._btn_stop)
        inner.add_widget(br)

        inner.add_widget(_divider())

        # Upcoming
        inner.add_widget(SectionLabel(text="DİĞER ARAÇLAR"))
        for label, fg, bg in [
            ("💬  Kick Chat Bot",     KICK_G,  KICK_GD),
            ("📺  Twitch Viewer Bot", TWTCH,   TWTCH_D),
            ("📢  Twitch Ad Bot",     TWTCH,   TWTCH_D),
            ("🎵  TikTok Live Bot",   TIKTOK,  TIKTOK_D),
        ]:
            row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
            btn = StyledButton(text=label, bg=bg, fg=fg, radius=8)
            btn.set_active(False)
            bdg = Label(text="(Upcoming...)", font_size=sp(9), color=c(TEXT_DIM),
                        size_hint_x=None, width=dp(90), halign="right")
            bdg.bind(size=lambda w, s: setattr(w, "text_size", s))
            row.add_widget(btn); row.add_widget(bdg)
            inner.add_widget(row)

        inner.add_widget(Widget(size_hint_y=None, height=dp(20)))
        sv.add_widget(inner)
        self.add_widget(sv)

    def _stat(self, val, title, col):
        card = FlatCard(orientation="vertical", bg=list(c(SURFACE2)),
                        padding=dp(6), spacing=dp(2))
        v = Label(text=val, font_size=sp(18), bold=True, color=c(col),
                  size_hint_y=None, height=dp(28), halign="center")
        v.bind(size=lambda w, s: setattr(w, "text_size", s))
        t = Label(text=title, font_size=sp(8), color=c(TEXT_DIM),
                  size_hint_y=None, height=dp(14), halign="center")
        t.bind(size=lambda w, s: setattr(w, "text_size", s))
        card.add_widget(v); card.add_widget(t)
        card._val = v
        return card

    def _on_proxy(self, idx):
        self._proxy_mode = idx
        if idx == 1:
            self._proxy_card.height  = dp(100)
            self._proxy_card.opacity = 1
        else:
            self._proxy_card.height  = 0
            self._proxy_card.opacity = 0

    def _add_proxy(self, *_):
        p = self._proxy_input.text.strip()
        self.app._enqueue_log(f"Proxy: {p}" if p else "Proxy yolu girin.")

    @mainthread
    def push_log(self, msg):
        self._log_list.add_widget(LogLine(msg=msg))
        while len(self._log_list.children) > 150:
            self._log_list.remove_widget(self._log_list.children[-1])
        Clock.schedule_once(lambda dt: setattr(self._log_scroll, "scroll_y", 0), 0.05)

    @mainthread
    def update_stats(self, stats):
        self._s_active._val.text = str(stats.active_connections)
        self._s_ok._val.text     = str(stats.successful_connections)
        self._s_rate._val.text   = f"{stats.success_rate:.0f}%"

    @mainthread
    def set_running(self, running):
        self._btn_start.set_active(not running)
        self._btn_stop.set_active(running)
        self._st_lbl.text  = "● Çalışıyor" if running else "● Durduruldu"
        self._st_lbl.color = c(KICK_G) if running else c(TEXT_DIM)

    def get_settings(self):
        ch = self._f_channel.text.strip()
        try: v = int(self._f_viewers.text.strip() or "500")
        except ValueError: v = 500
        proxy = self._proxy_input.text.strip() if self._proxy_mode == 1 else None
        return ch, v, proxy or None


class KickBotApp(App):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.title = "Kick Viewer Bot"
        self._bot = None
        self._bot_thread = None
        self._running = False
        self._log_queue = Queue()
        self._ui: Optional[MainUI] = None

    def build(self):
        Window.clearcolor = c(BG)
        self._ui = MainUI(self)
        Clock.schedule_interval(self._flush_log, 0.1)
        self._enqueue_log(f"Kick Viewer Bot v{VERSION} — by redlue")
        self._enqueue_log("Hazir." if HAS_CURL_CFFI else "HATA: httpx yuklu degil")
        return self._ui

    def _enqueue_log(self, msg):
        ts = datetime.now().strftime("%H:%M:%S")
        self._log_queue.put(f"[{ts}] {msg}")

    def _flush_log(self, dt):
        try:
            while True:
                msg = self._log_queue.get_nowait()
                if self._ui: self._ui.push_log(msg)
        except Empty:
            pass

    def start_bot(self):
        if self._running:
            self._enqueue_log("Bot zaten calisiyor."); return
        ch, viewers, proxy = self._ui.get_settings()
        if not ch:
            self._enqueue_log("HATA: Kanal adi bos."); return
        self._running = True
        self._ui.set_running(True)
        self._bot = KickViewerBot(
            settings=BotSettings(channel=ch, viewer_goal=viewers,
                                 proxy_file=proxy, status_interval=20.0),
            log_callback=self._enqueue_log,
            stats_callback=lambda s: self._ui.update_stats(s),
        )
        self._bot_thread = threading.Thread(target=self._run_thread, daemon=True)
        self._bot_thread.start()

    def _run_thread(self):
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(self._bot.start())
        except Exception as e:
            self._enqueue_log(f"HATA: {e}")
        finally:
            loop.close()
            self._on_finished()

    @mainthread
    def _on_finished(self):
        self._running = False
        if self._ui: self._ui.set_running(False)
        self._enqueue_log("Bot durduruldu.")

    def stop_bot(self):
        if not self._running or not self._bot: return
        self._enqueue_log("Durdurma sinyali...")
        loop = asyncio.new_event_loop()
        threading.Thread(target=lambda: loop.run_until_complete(self._bot.stop()),
                         daemon=True).start()

if __name__ == "__main__":
    KickBotApp().run()
