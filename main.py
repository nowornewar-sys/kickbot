#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Kick Viewer - Android Kivy app
Black & white classy UI.
created by redlue
"""

import asyncio
import os
import threading
from datetime import datetime

from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.metrics import dp
from kivy.properties import BooleanProperty, StringProperty
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput
from kivy.uix.widget import Widget

from kick_core import BotSettings, EventBus, KickViewerBot, MAX_VIEWERS_LIMIT

# Black & white theme
BG = (0, 0, 0, 1)
PANEL = (0.08, 0.08, 0.08, 1)
PANEL_2 = (0.12, 0.12, 0.12, 1)
WHITE = (1, 1, 1, 1)
MUTED = (0.72, 0.72, 0.72, 1)
DIM = (0.45, 0.45, 0.45, 1)
LINE = (0.28, 0.28, 0.28, 1)
ACCENT = (1, 1, 1, 1)
DANGER = (0.85, 0.85, 0.85, 1)


def mono_font():
    # Kivy default font is fine; we keep it simple and portable.
    return "Roboto"


class BWTextInput(TextInput):
    def __init__(self, **kwargs):
        kwargs.setdefault("background_normal", "")
        kwargs.setdefault("background_active", "")
        kwargs.setdefault("background_color", PANEL_2)
        kwargs.setdefault("foreground_color", WHITE)
        kwargs.setdefault("cursor_color", WHITE)
        kwargs.setdefault("hint_text_color", DIM)
        kwargs.setdefault("padding", [dp(12), dp(10), dp(12), dp(10)])
        kwargs.setdefault("font_size", "15sp")
        kwargs.setdefault("write_tab", False)
        super().__init__(**kwargs)


class BWButton(Button):
    def __init__(self, primary=False, danger=False, **kwargs):
        self._primary = primary
        self._danger = danger
        kwargs.setdefault("background_normal", "")
        kwargs.setdefault("background_down", "")
        kwargs.setdefault("background_color", (0, 0, 0, 0))
        kwargs.setdefault("color", WHITE if primary else MUTED)
        kwargs.setdefault("bold", True)
        kwargs.setdefault("font_size", "14sp")
        super().__init__(**kwargs)
        self.bind(pos=self._redraw, size=self._redraw, state=self._redraw)
        Clock.schedule_once(lambda *_: self._redraw(), 0)

    def _redraw(self, *_):
        self.canvas.before.clear()
        from kivy.graphics import Color, RoundedRectangle, Line
        with self.canvas.before:
            if self.disabled:
                bg = (0.12, 0.12, 0.12, 1)
                border = (0.25, 0.25, 0.25, 1)
                txt = (0.45, 0.45, 0.45, 1)
            elif self._primary:
                bg = (1, 1, 1, 1) if self.state != "down" else (0.82, 0.82, 0.82, 1)
                border = (1, 1, 1, 1)
                txt = (0, 0, 0, 1)
            elif self._danger:
                bg = (0.18, 0.18, 0.18, 1) if self.state != "down" else (0.28, 0.28, 0.28, 1)
                border = (0.7, 0.7, 0.7, 1)
                txt = (1, 1, 1, 1)
            else:
                bg = (0.12, 0.12, 0.12, 1) if self.state != "down" else (0.22, 0.22, 0.22, 1)
                border = (0.45, 0.45, 0.45, 1)
                txt = (1, 1, 1, 1)
            Color(*bg)
            RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(10)])
            Color(*border)
            Line(rounded_rectangle=(self.x, self.y, self.width, self.height, dp(10)), width=1)
        self.color = txt


class Section(BoxLayout):
    def __init__(self, title="", **kwargs):
        kwargs.setdefault("orientation", "vertical")
        kwargs.setdefault("size_hint_y", None)
        kwargs.setdefault("padding", [dp(14), dp(12), dp(14), dp(12)])
        kwargs.setdefault("spacing", dp(8))
        super().__init__(**kwargs)
        self.bind(minimum_height=self.setter("height"))
        self._title = title
        self.bind(pos=self._redraw, size=self._redraw)
        if title:
            lbl = Label(
                text=title,
                color=MUTED,
                font_size="12sp",
                bold=True,
                halign="left",
                valign="middle",
                size_hint_y=None,
                height=dp(18),
            )
            lbl.bind(size=lambda w, *_: setattr(w, "text_size", (w.width, w.height)))
            self.add_widget(lbl)

    def _redraw(self, *_):
        self.canvas.before.clear()
        from kivy.graphics import Color, RoundedRectangle, Line
        with self.canvas.before:
            Color(*PANEL)
            RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(14)])
            Color(*LINE)
            Line(rounded_rectangle=(self.x, self.y, self.width, self.height, dp(14)), width=1)

class KickViewerApp(App):
    mode = StringProperty("no_proxy")  # "no_proxy" or "own_proxy"
    running_state = BooleanProperty(False)

    def build(self):
        self.title = "Kick Viewer"
        Window.clearcolor = BG
        self.bot = None
        self.bot_thread = None
        self.bot_loop = None
        self.bus = EventBus()
        self.bus.on_log = self._on_log
        self.bus.on_stats = self._on_stats
        self.bus.on_state = self._on_state
        self._log_lines = []

        root = BoxLayout(orientation="vertical", padding=[dp(16), dp(16), dp(16), dp(10)], spacing=dp(12))

        # Header
        header = BoxLayout(orientation="vertical", size_hint_y=None, height=dp(72), spacing=dp(2))
        title = Label(
            text="[b]KICK VIEWER[/b]",
            markup=True,
            color=WHITE,
            font_size="30sp",
            halign="left",
            valign="middle",
        )
        title.bind(size=lambda w, *_: setattr(w, "text_size", (w.width, w.height)))
        subtitle = Label(
            text="clean black & white control panel",
            color=DIM,
            font_size="12sp",
            halign="left",
            valign="middle",
        )
        subtitle.bind(size=lambda w, *_: setattr(w, "text_size", (w.width, w.height)))
        header.add_widget(title)
        header.add_widget(subtitle)
        root.add_widget(header)

        scroll = ScrollView(do_scroll_x=False)
        content = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(12))
        content.bind(minimum_height=content.setter("height"))
        scroll.add_widget(content)
        root.add_widget(scroll)

        # Channel / target section
        sec = Section(title="CHANNEL")
        self.channel_input = BWTextInput(
            hint_text="Channel name (e.g. xqc)",
            multiline=False,
            size_hint_y=None,
            height=dp(46),
        )
        sec.add_widget(self.channel_input)

        row = BoxLayout(size_hint_y=None, height=dp(70), spacing=dp(10))
        left = BoxLayout(orientation="vertical", spacing=dp(4))
        lbl_n = Label(text="TARGET VIEWERS", color=MUTED, font_size="11sp", bold=True, halign="left", valign="middle", size_hint_y=None, height=dp(16))
        lbl_n.bind(size=lambda w, *_: setattr(w, "text_size", (w.width, w.height)))
        self.count_input = BWTextInput(hint_text="500", multiline=False, input_filter="int", size_hint_y=None, height=dp(46))
        left.add_widget(lbl_n)
        left.add_widget(self.count_input)

        right = BoxLayout(orientation="vertical", spacing=dp(4))
        lbl_mode = Label(text="MODE", color=MUTED, font_size="11sp", bold=True, halign="left", valign="middle", size_hint_y=None, height=dp(16))
        lbl_mode.bind(size=lambda w, *_: setattr(w, "text_size", (w.width, w.height)))
        mode_row = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(8))
        self.btn_no_proxy = BWButton(text="No Proxy", primary=True)
        self.btn_no_proxy.bind(on_release=lambda *_: self.set_mode("no_proxy"))
        self.btn_own_proxy = BWButton(text="Own Proxy  ♛ PRO")
        self.btn_own_proxy.bind(on_release=lambda *_: self.set_mode("own_proxy"))
        mode_row.add_widget(self.btn_no_proxy)
        mode_row.add_widget(self.btn_own_proxy)
        right.add_widget(lbl_mode)
        right.add_widget(mode_row)

        row.add_widget(left)
        row.add_widget(right)
        sec.add_widget(row)

        hint = Label(
            text="No Proxy = uses your own internet/device connection.",
            color=DIM,
            font_size="11sp",
            halign="left",
            valign="middle",
            size_hint_y=None,
            height=dp(18),
        )
        hint.bind(size=lambda w, *_: setattr(w, "text_size", (w.width, w.height)))
        self.mode_hint = hint
        sec.add_widget(hint)
        content.add_widget(sec)

        # Proxy section (PRO)
        self.proxy_section = Section(title="PRO  ♛  OWN PROXY")
        phead = BoxLayout(size_hint_y=None, height=dp(36), spacing=dp(8))
        ptitle = Label(
            text="Add your proxies (one per line)",
            color=MUTED,
            font_size="12sp",
            halign="left",
            valign="middle",
        )
        ptitle.bind(size=lambda w, *_: setattr(w, "text_size", (w.width, w.height)))
        self.btn_add_proxy = BWButton(text="+ Add Proxy's", size_hint_x=None, width=dp(140))
        self.btn_add_proxy.bind(on_release=self._focus_proxy_input)
        phead.add_widget(ptitle)
        phead.add_widget(self.btn_add_proxy)
        self.proxy_section.add_widget(phead)

        self.proxy_input = BWTextInput(
            hint_text="ip:port\nuser:pass@ip:port\nsocks5://ip:port",
            multiline=True,
            size_hint_y=None,
            height=dp(130),
        )
        self.proxy_section.add_widget(self.proxy_input)

        proxy_tools = BoxLayout(size_hint_y=None, height=dp(38), spacing=dp(8))
        self.proxy_path_input = BWTextInput(
            hint_text="Proxy file path (optional, e.g. /sdcard/proxy.txt)",
            multiline=False,
            size_hint_y=1,
        )
        self.btn_load_file = BWButton(text="Load File", size_hint_x=None, width=dp(100))
        self.btn_load_file.bind(on_release=self._load_proxy_file)
        proxy_tools.add_widget(self.proxy_path_input)
        proxy_tools.add_widget(self.btn_load_file)
        self.proxy_section.add_widget(proxy_tools)

        self.proxy_note = Label(
            text="Format: ip:port or user:pass@ip:port or socks5://ip:port",
            color=DIM,
            font_size="11sp",
            halign="left",
            valign="middle",
            size_hint_y=None,
            height=dp(18),
        )
        self.proxy_note.bind(size=lambda w, *_: setattr(w, "text_size", (w.width, w.height)))
        self.proxy_section.add_widget(self.proxy_note)
        content.add_widget(self.proxy_section)

        # Action section
        action = Section(title="CONTROL")
        btn_row = BoxLayout(size_hint_y=None, height=dp(52), spacing=dp(10))
        self.btn_start = BWButton(text="START", primary=True)
        self.btn_start.bind(on_release=self.start_bot)
        self.btn_stop = BWButton(text="STOP", danger=True)
        self.btn_stop.bind(on_release=self.stop_bot)
        self.btn_stop.disabled = True
        btn_row.add_widget(self.btn_start)
        btn_row.add_widget(self.btn_stop)
        action.add_widget(btn_row)

        self.status_label = Label(
            text="Status: idle",
            color=MUTED,
            font_size="13sp",
            halign="left",
            valign="middle",
            size_hint_y=None,
            height=dp(24),
        )
        self.status_label.bind(size=lambda w, *_: setattr(w, "text_size", (w.width, w.height)))
        action.add_widget(self.status_label)
        content.add_widget(action)

        # Stats
        stats_sec = Section(title="LIVE STATS")
        grid = GridLayout(cols=2, size_hint_y=None, height=dp(110), spacing=dp(6))
        self.stat_active = self._stat_label("Active: 0")
        self.stat_success = self._stat_label("Success: 0")
        self.stat_failed = self._stat_label("Failed: 0")
        self.stat_retries = self._stat_label("Retries: 0")
        self.stat_rate = self._stat_label("Success rate: 0%")
        self.stat_uptime = self._stat_label("Uptime: 0s")
        for w in [self.stat_active, self.stat_success, self.stat_failed, self.stat_retries, self.stat_rate, self.stat_uptime]:
            grid.add_widget(w)
        stats_sec.add_widget(grid)
        content.add_widget(stats_sec)

        # Logs
        log_sec = Section(title="LOG")
        self.log_output = Label(
            text="Ready.",
            color=MUTED,
            font_size="11sp",
            halign="left",
            valign="top",
            size_hint_y=None,
        )
        self.log_output.bind(texture_size=self._sync_log_height)
        self.log_output.bind(size=lambda w, *_: setattr(w, "text_size", (w.width, None)))
        log_scroll = ScrollView(size_hint_y=None, height=dp(180), do_scroll_x=False)
        log_scroll.add_widget(self.log_output)
        log_sec.add_widget(log_scroll)
        content.add_widget(log_sec)

        # Footer credit
        footer = Label(
            text="created by redlue",
            color=DIM,
            font_size="10sp",
            halign="center",
            valign="middle",
            size_hint_y=None,
            height=dp(20),
        )
        footer.bind(size=lambda w, *_: setattr(w, "text_size", (w.width, w.height)))
        root.add_widget(footer)

        self.set_mode("no_proxy")
        self._append_log("App ready. Choose mode and press START.")
        return root

    def _stat_label(self, text):
        lbl = Label(
            text=text,
            color=WHITE,
            font_size="13sp",
            halign="left",
            valign="middle",
            size_hint_y=None,
            height=dp(30),
        )
        lbl.bind(size=lambda w, *_: setattr(w, "text_size", (w.width, w.height)))
        return lbl

    def _sync_log_height(self, *_):
        self.log_output.height = max(dp(180), self.log_output.texture_size[1] + dp(10))

    def set_mode(self, mode):
        self.mode = mode
        is_proxy = mode == "own_proxy"
        self.btn_no_proxy._primary = not is_proxy
        self.btn_own_proxy._primary = is_proxy
        self.btn_no_proxy._redraw()
        self.btn_own_proxy._redraw()
        # Show/hide proxy section visually by height/opacity
        self.proxy_section.opacity = 1 if is_proxy else 0.45
        self.proxy_section.disabled = not is_proxy
        if is_proxy:
            self.mode_hint.text = "Own Proxy (PRO) = uses your proxy list. Add proxies below."
            self.btn_start.text = "START  ♛"
        else:
            self.mode_hint.text = "No Proxy = uses your own internet/device connection."
            self.btn_start.text = "START"
        self.btn_start._redraw()

    def _focus_proxy_input(self, *_):
        if self.mode != "own_proxy":
            self.set_mode("own_proxy")
        self.proxy_input.focus = True

    def _load_proxy_file(self, *_):
        path = (self.proxy_path_input.text or "").strip()
        if not path:
            self._append_log("Enter a proxy file path first.")
            return
        if not os.path.exists(path):
            self._append_log(f"Proxy file not found: {path}")
            return
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
            # merge with existing, keep unique-ish simple append
            existing = (self.proxy_input.text or "").strip()
            merged = (existing + "\n" + content).strip() if existing else content.strip()
            self.proxy_input.text = merged
            count = len([l for l in merged.splitlines() if l.strip() and not l.strip().startswith("#")])
            self._append_log(f"Loaded proxies from file ({count} lines).")
        except Exception as e:
            self._append_log(f"Failed to read proxy file: {e}")

    def _append_log(self, msg, level="info"):
        ts = datetime.now().strftime("%H:%M:%S")
        line = f"[{ts}] {msg}"
        self._log_lines.append(line)
        # keep last 200 lines
        if len(self._log_lines) > 200:
            self._log_lines = self._log_lines[-200:]
        self.log_output.text = "\n".join(self._log_lines)

    def _on_log(self, level, msg):
        Clock.schedule_once(lambda dt: self._append_log(msg, level))

    def _on_stats(self, stats, proxy_stats):
        def update(_dt):
            self.stat_active.text = f"Active: {stats.active_connections}"
            self.stat_success.text = f"Success: {stats.successful_connections}"
            self.stat_failed.text = f"Failed: {stats.failed_connections}"
            self.stat_retries.text = f"Retries: {stats.total_retries}"
            self.stat_rate.text = f"Success rate: {stats.success_rate:.1f}%"
            self.stat_uptime.text = f"Uptime: {stats.uptime_str}"
            if self.mode == "own_proxy":
                self.status_label.text = (
                    f"Status: running | proxies total={proxy_stats.get('total',0)} "
                    f"healthy={proxy_stats.get('healthy',0)} dead={proxy_stats.get('dead',0)}"
                )
            else:
                self.status_label.text = "Status: running (No Proxy)"
        Clock.schedule_once(update)

    def _on_state(self, state):
        def update(_dt):
            if state == "running":
                self.running_state = True
                self.btn_start.disabled = True
                self.btn_stop.disabled = False
                self.status_label.text = "Status: running"
            elif state == "stopping":
                self.status_label.text = "Status: stopping..."
                self.btn_stop.disabled = True
            elif state == "stopped":
                self.running_state = False
                self.btn_start.disabled = False
                self.btn_stop.disabled = True
                self.status_label.text = "Status: stopped"
        Clock.schedule_once(update)

    def _collect_settings(self):
        channel = (self.channel_input.text or "").strip().lower()
        if not channel:
            raise ValueError("Channel name is required.")

        raw_count = (self.count_input.text or "").strip()
        if not raw_count:
            raise ValueError("Target viewer count is required.")
        try:
            viewers = int(raw_count)
        except ValueError:
            raise ValueError("Target viewer count must be a number.")
        if viewers < 1:
            raise ValueError("Target viewer count must be at least 1.")
        if viewers > MAX_VIEWERS_LIMIT:
            viewers = MAX_VIEWERS_LIMIT
            self.count_input.text = str(viewers)

        use_proxy = self.mode == "own_proxy"
        proxy_lines = []
        proxy_file = None
        if use_proxy:
            raw = (self.proxy_input.text or "").strip()
            if raw:
                proxy_lines = [l.strip() for l in raw.splitlines() if l.strip()]
            proxy_file = (self.proxy_path_input.text or "").strip() or None
            if not proxy_lines and not proxy_file:
                raise ValueError("Own Proxy mode is selected. Add proxies or provide a proxy file path.")

        return BotSettings(
            channel=channel,
            viewer_goal=viewers,
            use_proxy=use_proxy,
            proxy_file=proxy_file,
            proxy_lines=proxy_lines,
        )

    def start_bot(self, *_):
        if self.running_state:
            return
        try:
            settings = self._collect_settings()
        except Exception as e:
            self._append_log(f"Input error: {e}")
            return

        # Warn about Android/runtime limitation honestly in log (not blocking)
        if settings.use_proxy and not settings.proxy_lines and settings.proxy_file and not os.path.exists(settings.proxy_file):
            self._append_log(f"Proxy file not found: {settings.proxy_file}")
            return

        self._append_log(f"Starting... channel={settings.channel} viewers={settings.viewer_goal} mode={'Own Proxy' if settings.use_proxy else 'No Proxy'}")
        self.btn_start.disabled = True
        self.btn_stop.disabled = False
        self.status_label.text = "Status: starting..."

        self.bot = KickViewerBot(settings=settings, bus=self.bus)
        self.bot_loop = asyncio.new_event_loop()

        def run_loop():
            asyncio.set_event_loop(self.bot_loop)
            try:
                self.bot_loop.run_until_complete(self.bot.run_forever())
            except Exception as e:
                self.bus.log("error", f"Bot crashed: {e}")
                self.bus.state("stopped")
            finally:
                try:
                    pending = asyncio.all_tasks(self.bot_loop)
                    for t in pending:
                        t.cancel()
                    if pending:
                        self.bot_loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
                except Exception:
                    pass
                try:
                    self.bot_loop.close()
                except Exception:
                    pass

        self.bot_thread = threading.Thread(target=run_loop, daemon=True, name="kick-bot-loop")
        self.bot_thread.start()

    def stop_bot(self, *_):
        if not self.bot or not self.bot_loop:
            self._append_log("Bot is not running.")
            return
        self._append_log("Stop requested...")
        self.status_label.text = "Status: stopping..."
        self.btn_stop.disabled = True
        loop = self.bot_loop
        bot = self.bot

        async def _stop():
            try:
                await bot.stop()
            except Exception as e:
                self.bus.log("error", f"Stop error: {e}")
                self.bus.state("stopped")

        try:
            fut = asyncio.run_coroutine_threadsafe(_stop(), loop)
            # don't block UI; result will come via callbacks
        except Exception as e:
            self._append_log(f"Stop failed: {e}")
            self.btn_start.disabled = False
            self.btn_stop.disabled = True

    def on_stop(self):
        # Called when app closes
        try:
            if self.bot and self.bot_loop and self.bot_loop.is_running():
                asyncio.run_coroutine_threadsafe(self.bot.stop(), self.bot_loop)
        except Exception:
            pass


if __name__ == "__main__":
    KickViewerApp().run()
