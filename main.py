import asyncio
import os
import threading
from datetime import datetime
from queue import Queue, Empty
from typing import Optional

os.environ.setdefault("KIVY_NO_ENV_CONFIG","1")

from kivy.app import App
from kivy.clock import Clock, mainthread
from kivy.core.window import Window
from kivy.lang import Builder
from kivy.metrics import dp, sp
from kivy.properties import StringProperty, NumericProperty, BooleanProperty, ListProperty
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView
from kivy.uix.widget import Widget
from kivy.uix.textinput import TextInput
from kivy.uix.switch import Switch
from kivy.graphics import Color, RoundedRectangle, Rectangle
from kivy.utils import get_color_from_hex
from kivy.animation import Animation

from bot_engine import BotSettings, KickViewerBot, BotStats, HAS_CURL_CFFI, VERSION

C = {
    "bg":       "#0D0F14",
    "surface":  "#161A23",
    "surface2": "#1E2330",
    "accent":   "#53C28B",
    "danger":   "#E05252",
    "warn":     "#E8A838",
    "text":     "#E8ECF4",
    "text_dim": "#7A8499",
    "border":   "#2A3045",
}

def c(k): return get_color_from_hex(C[k])

KV = """
<StatBlock>:
    orientation: 'vertical'
    spacing: dp(2)
    padding: dp(8)
    canvas.before:
        Color:
            rgba: 0.12, 0.14, 0.19, 1
        RoundedRectangle:
            pos: self.pos
            size: self.size
            radius: [dp(10),]
    Label:
        text: root.value
        font_size: sp(20)
        bold: True
        color: root.val_color
        size_hint_y: None
        height: dp(30)
        halign: 'center'
    Label:
        text: root.title
        font_size: sp(10)
        color: 0.48, 0.52, 0.6, 1
        size_hint_y: None
        height: dp(16)
        halign: 'center'
"""

Builder.load_string(KV)

class StatBlock(BoxLayout):
    value     = StringProperty("0")
    title     = StringProperty("")
    val_color = ListProperty([0.33, 0.76, 0.54, 1])

class RoundCard(BoxLayout):
    def __init__(self, **kw):
        super().__init__(**kw)
        with self.canvas.before:
            Color(*c("surface"))
            self._rect = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(14)])
        self.bind(pos=self._upd, size=self._upd)
    def _upd(self, *_):
        self._rect.pos  = self.pos
        self._rect.size = self.size

class GlowButton(ButtonBehavior, BoxLayout):
    def __init__(self, text="OK", color=None, **kw):
        super().__init__(**kw)
        self.size_hint_y = None
        self.height = dp(48)
        self._col = color or c("accent")
        with self.canvas.before:
            self._gc = Color(*self._col)
            self._gr = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(12)])
        self.bind(pos=self._upd, size=self._upd)
        self._lbl = Label(text=text, font_size=sp(14), bold=True, color=c("text"))
        self.add_widget(self._lbl)
    def _upd(self, *_):
        self._gr.pos  = self.pos
        self._gr.size = self.size
    def set_active(self, active):
        self._gc.rgba = self._col if active else c("surface2")
    def on_press(self):
        anim = Animation(height=dp(44), duration=0.07) + Animation(height=dp(48), duration=0.07)
        anim.start(self)

class LogLine(BoxLayout):
    _COLORS = {
        "Baslatiliyor": "#53C28B", "aktif": "#53C28B",
        "Durdur": "#E8A838", "sinyal": "#E8A838",
        "yuklu degil": "#E05252", "Final": "#53C28B",
        "Aktif:": "#7EC8E3",
    }
    def __init__(self, msg, **kw):
        super().__init__(**kw)
        self.size_hint_y = None
        self.height = dp(22)
        col = "#7A8499"
        for key, val in self._COLORS.items():
            if key in msg:
                col = val
                break
        lbl = Label(
            text=msg, font_size=sp(11),
            color=get_color_from_hex(col),
            text_size=(None, None),
            halign="left", valign="middle",
        )
        lbl.bind(size=lambda w, s: setattr(w, "text_size", (s[0], None)))
        self.add_widget(lbl)

def _field(hint, default="", pw=False):
    f = TextInput(
        hint_text=hint, text=default, password=pw,
        multiline=False, size_hint_y=None, height=dp(44),
        background_color=get_color_from_hex(C["surface2"]),
        foreground_color=c("text"),
        hint_text_color=c("text_dim"),
        cursor_color=c("accent"),
        padding=[dp(10), dp(12)],
    )
    return f

class HomeScreen(BoxLayout):
    def __init__(self, app_ref, **kw):
        super().__init__(orientation="vertical", spacing=dp(8),
                         padding=dp(12), **kw)
        self.app = app_ref
        self._build()

    def _build(self):
        # Header
        hdr = BoxLayout(size_hint_y=None, height=dp(52))
        logo = Label(
            text="[b][color=53C28B]KICK[/color] VIEWER BOT[/b]",
            markup=True, font_size=sp(18), color=c("text"),
            halign="left", size_hint_x=0.65,
        )
        logo.bind(size=lambda w, s: setattr(w, "text_size", s))
        credit = Label(
            text="[color=7A8499]by [b]redlue[/b][/color]",
            markup=True, font_size=sp(11),
            halign="right", size_hint_x=0.35,
        )
        credit.bind(size=lambda w, s: setattr(w, "text_size", s))
        hdr.add_widget(logo)
        hdr.add_widget(credit)
        self.add_widget(hdr)

        # Divider
        div = Widget(size_hint_y=None, height=dp(1))
        with div.canvas:
            Color(*c("border"))
            self._divr = Rectangle(pos=div.pos, size=div.size)
        div.bind(pos=lambda w, p: setattr(self._divr, "pos", p),
                 size=lambda w, s: setattr(self._divr, "size", s))
        self.add_widget(div)

        # Stats
        sg = GridLayout(cols=4, size_hint_y=None, height=dp(76), spacing=dp(5))
        self.s_active = StatBlock(title="Aktif",    val_color=c("accent"))
        self.s_ok     = StatBlock(title="Basarili", val_color=c("accent"))
        self.s_fail   = StatBlock(title="Hata",     val_color=c("danger"))
        self.s_rate   = StatBlock(title="Oran %",   val_color=c("warn"))
        for s in (self.s_active, self.s_ok, self.s_fail, self.s_rate):
            sg.add_widget(s)
        self.add_widget(sg)

        # Status row
        sr = BoxLayout(size_hint_y=None, height=dp(26), spacing=dp(6))
        self.dot    = Label(text="⬤", font_size=sp(12), color=c("text_dim"),
                            size_hint_x=None, width=dp(18))
        self.st_lbl = Label(text="Hazir", font_size=sp(12), color=c("text_dim"), halign="left")
        self.st_lbl.bind(size=lambda w, s: setattr(w, "text_size", s))
        self.up_lbl = Label(text="00:00:00", font_size=sp(12), color=c("text_dim"), halign="right")
        self.up_lbl.bind(size=lambda w, s: setattr(w, "text_size", s))
        sr.add_widget(self.dot); sr.add_widget(self.st_lbl); sr.add_widget(self.up_lbl)
        self.add_widget(sr)

        # Log
        log_card = RoundCard(orientation="vertical", padding=dp(6), spacing=dp(2))
        lh = Label(text="[b]LOG[/b]", markup=True, font_size=sp(11),
                   color=c("text_dim"), size_hint_y=None, height=dp(20), halign="left")
        lh.bind(size=lambda w, s: setattr(w, "text_size", s))
        log_card.add_widget(lh)
        self.log_scroll = ScrollView()
        self.log_list   = BoxLayout(orientation="vertical", spacing=dp(1), size_hint_y=None)
        self.log_list.bind(minimum_height=self.log_list.setter("height"))
        self.log_scroll.add_widget(self.log_list)
        log_card.add_widget(self.log_scroll)
        self.add_widget(log_card)

        # Buttons
        br = BoxLayout(size_hint_y=None, height=dp(52), spacing=dp(10))
        self.btn_start = GlowButton("▶  BASLAT", color=c("accent"))
        self.btn_stop  = GlowButton("■  DURDUR", color=c("danger"))
        self.btn_start.bind(on_press=lambda *_: self.app.start_bot())
        self.btn_stop.bind(on_press=lambda *_: self.app.stop_bot())
        self.btn_stop.set_active(False)
        br.add_widget(self.btn_start); br.add_widget(self.btn_stop)
        self.add_widget(br)

    @mainthread
    def push_log(self, msg):
        line = LogLine(msg=msg)
        self.log_list.add_widget(line)
        while len(self.log_list.children) > 200:
            self.log_list.remove_widget(self.log_list.children[-1])
        Clock.schedule_once(lambda dt: setattr(self.log_scroll, "scroll_y", 0), 0.05)

    @mainthread
    def update_stats(self, stats):
        self.s_active.value = str(stats.active_connections)
        self.s_ok.value     = str(stats.successful_connections)
        self.s_fail.value   = str(stats.failed_connections)
        self.s_rate.value   = f"{stats.success_rate:.0f}"
        self.up_lbl.text    = stats.uptime_str

    @mainthread
    def set_running(self, running):
        self.btn_start.set_active(not running)
        self.btn_stop.set_active(running)
        self.dot.color  = c("accent") if running else c("text_dim")
        self.st_lbl.text = "Calisiyor" if running else "Durduruldu"
        if not running:
            self.up_lbl.text = "00:00:00"

class SetupScreen(BoxLayout):
    def __init__(self, app_ref, **kw):
        super().__init__(orientation="vertical", spacing=dp(10),
                         padding=[dp(14), dp(10), dp(14), dp(10)], **kw)
        self.app = app_ref
        self._build()

    def _build(self):
        hdr = Label(
            text="[b]AYARLAR[/b]", markup=True,
            font_size=sp(16), color=c("text"),
            size_hint_y=None, height=dp(38), halign="left",
        )
        hdr.bind(size=lambda w, s: setattr(w, "text_size", s))
        self.add_widget(hdr)

        self.f_channel = _field("Kanal adi (ornek: xqc)")
        self.f_viewers = _field("Hedef izleyici", "500")
        self.f_proxy   = _field("Proxy dosyasi yolu (bos=proxysiz)")
        self.f_token   = _field("Client token (bos=varsayilan)")
        self.f_max     = _field("Max esz. baglanti (bos=otomatik)")
        for f in (self.f_channel, self.f_viewers, self.f_proxy, self.f_token, self.f_max):
            self.add_widget(f)

        sw_row = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(10))
        sw_lbl = Label(text="Detayli log", color=c("text"), font_size=sp(13), halign="left")
        sw_lbl.bind(size=lambda w, s: setattr(w, "text_size", s))
        self.sw = Switch(active=False, size_hint_x=None, width=dp(80))
        sw_row.add_widget(sw_lbl); sw_row.add_widget(self.sw)
        self.add_widget(sw_row)

        self.add_widget(Widget())

        save_btn = GlowButton("KAYDET", color=c("accent"))
        save_btn.bind(on_press=self._save)
        self.add_widget(save_btn)

        footer = Label(
            text=f"[color=7A8499]Kick Viewer Bot v{VERSION}  |  by [b]redlue[/b][/color]",
            markup=True, font_size=sp(10),
            size_hint_y=None, height=dp(24), halign="center",
        )
        footer.bind(size=lambda w, s: setattr(w, "text_size", s))
        self.add_widget(footer)

    def _save(self, *_):
        from bot_engine import DEFAULT_CLIENT_TOKEN, MAX_VIEWERS_LIMIT
        ch = self.f_channel.text.strip()
        if not ch:
            self.app._enqueue_log("Kanal adi bos olamaz"); return
        try:
            v = int(self.f_viewers.text.strip() or "500")
        except ValueError:
            self.app._enqueue_log("Gecersiz izleyici sayisi"); return
        v = max(1, min(v, MAX_VIEWERS_LIMIT))
        tok = self.f_token.text.strip() or DEFAULT_CLIENT_TOKEN
        proxy = self.f_proxy.text.strip() or None
        try:
            mc = int(self.f_max.text.strip()) if self.f_max.text.strip() else None
        except ValueError:
            mc = None
        self.app.pending_settings = BotSettings(
            channel=ch, viewer_goal=v, proxy_file=proxy,
            client_token=tok, max_concurrent=mc, verbose=self.sw.active,
        )
        self.app._enqueue_log(f"Kaydedildi: {ch} / {v} izleyici")

class TabBtn(ButtonBehavior, BoxLayout):
    def __init__(self, text, active=False, **kw):
        super().__init__(**kw)
        self.size_hint_y = None; self.height = dp(46)
        self._active = active
        self._lbl = Label(text=text, font_size=sp(13),
                          color=c("accent") if active else c("text_dim"))
        self.add_widget(self._lbl)
        self._draw_indicator()
        self.bind(pos=lambda *_: self._draw_indicator(),
                  size=lambda *_: self._draw_indicator())

    def set_active(self, v):
        self._active = v
        self._lbl.color = c("accent") if v else c("text_dim")
        self._draw_indicator()

    def _draw_indicator(self):
        self.canvas.after.clear()
        if self._active:
            with self.canvas.after:
                Color(*c("accent"))
                Rectangle(pos=(self.x, self.y), size=(self.width, dp(2)))

class RootLayout(BoxLayout):
    def __init__(self, app_ref, **kw):
        super().__init__(orientation="vertical", **kw)
        with self.canvas.before:
            Color(*c("bg"))
            self._bg = Rectangle(pos=self.pos, size=self.size)
        self.bind(pos=lambda *_: setattr(self._bg, "pos", self.pos),
                  size=lambda *_: setattr(self._bg, "size", self.size))

        tab_bar = BoxLayout(size_hint_y=None, height=dp(46))
        with tab_bar.canvas.before:
            Color(*c("surface"))
            self._tb = Rectangle(pos=tab_bar.pos, size=tab_bar.size)
        tab_bar.bind(pos=lambda w, p: setattr(self._tb, "pos", p),
                     size=lambda w, s: setattr(self._tb, "size", s))

        self.t_home  = TabBtn("🏠  ANA EKRAN", active=True)
        self.t_setup = TabBtn("⚙  AYARLAR")
        self.t_home.bind(on_press=lambda *_: self._switch(0))
        self.t_setup.bind(on_press=lambda *_: self._switch(1))
        tab_bar.add_widget(self.t_home)
        tab_bar.add_widget(self.t_setup)
        self.add_widget(tab_bar)

        self.home  = HomeScreen(app_ref)
        self.setup = SetupScreen(app_ref)
        self._cont = BoxLayout()
        self._cont.add_widget(self.home)
        self.add_widget(self._cont)

    def _switch(self, idx):
        self.t_home.set_active(idx == 0)
        self.t_setup.set_active(idx == 1)
        self._cont.clear_widgets()
        self._cont.add_widget(self.home if idx == 0 else self.setup)

class KickBotApp(App):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.title = "Kick Viewer Bot"
        self.pending_settings: Optional[BotSettings] = None
        self._bot: Optional[KickViewerBot] = None
        self._bot_thread = None
        self._running = False
        self._log_queue: Queue = Queue()
        self._root: Optional[RootLayout] = None

    def build(self):
        Window.clearcolor = c("bg")
        self._root = RootLayout(self)
        Clock.schedule_interval(self._flush_log, 0.1)
        self._enqueue_log(f"Kick Viewer Bot v{VERSION} - by redlue")
        if not HAS_CURL_CFFI:
            self._enqueue_log("curl_cffi yuklu degil! pip install curl-cffi")
        else:
            self._enqueue_log("Hazir. Ayarlar sekmesinden baslayin.")
        return self._root

    def _enqueue_log(self, msg):
        ts = datetime.now().strftime("%H:%M:%S")
        self._log_queue.put(f"[{ts}] {msg}")

    def _flush_log(self, dt):
        try:
            while True:
                msg = self._log_queue.get_nowait()
                if self._root:
                    self._root.home.push_log(msg)
        except Empty:
            pass

    def start_bot(self):
        if self._running:
            self._enqueue_log("Bot zaten calisiyor"); return
        if not self.pending_settings:
            self._enqueue_log("Once Ayarlar sekmesinden kanalı yapilandirin")
            self._root._switch(1); return
        self._running = True
        self._root.home.set_running(True)
        self._bot = KickViewerBot(
            settings=self.pending_settings,
            log_callback=self._enqueue_log,
            stats_callback=self._on_stats,
        )
        self._bot_thread = threading.Thread(target=self._run_thread, daemon=True)
        self._bot_thread.start()

    def _run_thread(self):
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(self._bot.start())
        except Exception as e:
            self._enqueue_log(f"Bot hatasi: {e}")
        finally:
            loop.close()
            self._on_finished()

    @mainthread
    def _on_finished(self):
        self._running = False
        if self._root:
            self._root.home.set_running(False)
        self._enqueue_log("Bot durduruldu.")

    def stop_bot(self):
        if not self._running or not self._bot: return
        self._enqueue_log("Durdurma sinyali gonderildi...")
        loop = asyncio.new_event_loop()
        t = threading.Thread(
            target=lambda: loop.run_until_complete(self._bot.stop()), daemon=True)
        t.start()

    @mainthread
    def _on_stats(self, stats):
        if self._root:
            self._root.home.update_stats(stats)

if __name__ == "__main__":
    KickBotApp().run()
