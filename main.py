#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Kick Viewer - Android Kivy app
Simple vertical UI.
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

from kick_core import BotSettings, EventBus, KickViewerBot, MAX_VIEWERS_LIMIT

# Theme
BG = (0.05, 0.05, 0.05, 1)
CARD = (0.10, 0.10, 0.10, 1)
CARD_2 = (0.14, 0.14, 0.14, 1)
WHITE = (1, 1, 1, 1)
MUTED = (0.75, 0.75, 0.75, 1)
DIM = (0.50, 0.50, 0.50, 1)
LINE = (0.24, 0.24, 0.24, 1)

# Button colors
KICK_GREEN = (0.20, 0.78, 0.42, 1)      # Kick green
KICK_GREEN_DOWN = (0.14, 0.60, 0.32, 1)
PURPLE = (0.62, 0.35, 0.95, 1)            # Add Proxy / bright purple
PURPLE_DOWN = (0.48, 0.25, 0.78, 1)
TWITCH_DARK = (0.36, 0.18, 0.62, 1)       # Twitch dark purple
TWITCH_DARK_DOWN = (0.28, 0.12, 0.50, 1)
TIKTOK_PURPLE = (0.72, 0.30, 1.0, 1)      # TikTok bright purple
NEUTRAL = (0.18, 0.18, 0.18, 1)
NEUTRAL_DOWN = (0.26, 0.26, 0.26, 1)
DANGER_BG = (0.22, 0.22, 0.22, 1)


class StyledInput(TextInput):
    def __init__(self, **kwargs):
        kwargs.setdefault("background_normal", "")
        kwargs.setdefault("background_active", "")
        kwargs.setdefault("background_color", CARD_2)
        kwargs.setdefault("foreground_color", WHITE)
        kwargs.setdefault("cursor_color", KICK_GREEN)
        kwargs.setdefault("hint_text_color", DIM)
        kwargs.setdefault("padding", [dp(12), dp(10), dp(12), dp(10)])
        kwargs.setdefault("font_size", "15sp")
        kwargs.setdefault("write_tab", False)
        super().__init__(**kwargs)


class StyledButton(Button):
    def __init__(self, bg=NEUTRAL, bg_down=None, fg=WHITE, border=None, **kwargs):
        self._bg = bg
        self._bg_down = bg_down or bg
        self._fg = fg
        self._border = border
        kwargs.setdefault("background_normal", "")
        kwargs.setdefault("background_down", "")
        kwargs.setdefault("background_color", (0, 0, 0, 0))
        kwargs.setdefault("color", fg)
        kwargs.setdefault("bold", True)
        kwargs.setdefault("font_size", "14sp")
        super().__init__(**kwargs)
        self.bind(pos=self._redraw, size=self._redraw, state=self._redraw)
        Clock.schedule_once(lambda *_: self._redraw(), 0)

    def set_colors(self, bg, bg_down=None, fg=None):
        self._bg = bg
        self._bg_down = bg_down or bg
        if fg is not None:
            self._fg = fg
        self._redraw()

    def _redraw(self, *_):
        self.canvas.before.clear()
        from kivy.graphics import Color, RoundedRectangle, Line
        with self.canvas.before:
            if self.disabled:
                bg = (0.16, 0.16, 0.16, 1)
                fg = (0.45, 0.45, 0.45, 1)
                border = (0.25, 0.25, 0.25, 1)
            else:
                bg = self._bg_down if self.state == "down" else self._bg
                fg = self._fg
                border = self._border
            Color(*bg)
            RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(10)])
            if border:
                Color(*border)
                Line(rounded_rectangle=(self.x, self.y, self.width, self.height, dp(10)), width=1)
        self.color = (0.45, 0.45, 0.45, 1) if self.disabled else self._fg


class Card(BoxLayout):
    def __init__(self, title="", **kwargs):
        kwargs.setdefault("orientation", "vertical")
        kwargs.setdefault("size_hint_y", None)
        kwargs.setdefault("padding", [dp(14), dp(12), dp(14), dp(12)])
        kwargs.setdefault("spacing", dp(8))
        super().__init__(**kwargs)
        self.bind(minimum_height=self.setter("height"))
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
            Color(*CARD)
            RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(14)])
            Color(*LINE)
            Line(rounded_rectangle=(self.x, self.y, self.width, self.height, dp(14)), width=1)


class UpcomingRow(BoxLayout):
    def __init__(self, name, bg_color, fg=WHITE, **kwargs):
        super().__init__(orientation="horizontal", size_hint_y=None, height=dp(44), padding=[dp(12), dp(6)], **kwargs)
        self._bg = bg_color
        self.bind(pos=self._redraw, size=self._redraw)
        name_lbl = Label(text=name, color=fg, font_size="13sp", bold=True, halign="left", valign="middle")
        name_lbl.bind(size=lambda w, *_: setattr(w, "text_size", (w.width, w.height)))
        tag_color = (0, 0, 0, 0.65) if fg == (0, 0, 0, 1) else (1, 1, 1, 0.75)
        tag = Label(text="Upcoming...", color=tag_color, font_size="11sp", size_hint_x=None, width=dp(90), halign="right", valign="middle")
        tag.bind(size=lambda w, *_: setattr(w, "text_size", (w.width, w.height)))
        self.add_widget(name_lbl)
        self.add_widget(tag)

    def _redraw(self, *_):
        self.canvas.before.clear()
        from kivy.graphics import Color, RoundedRectangle
        with self.canvas.before:
            Color(*self._bg)
            RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(10)])


class KickViewerApp(App):
    mode = StringProperty("no_proxy")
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

        root = BoxLayout(orientation="vertical", padding=[dp(16), dp(14), dp(16), dp(10)], spacing=dp(10))

        # Header
        header = BoxLayout(orientation="vertical", size_hint_y=None, height=dp(62), spacing=dp(0))
        title = Label(
            text="[b]Kick Viewer[/b]",
            markup=True,
            color=WHITE,
            font_size="30sp",
            halign="left",
            valign="middle",
        )
        title.bind(size=lambda w, *_: setattr(w, "text_size", (w.width, w.height)))
        credit = Label(
            text="created by redlue",
            color=DIM,
            font_size="11sp",
            halign="left",
            valign="middle",
        )
        credit.bind(size=lambda w, *_: setattr(w, "text_size", (w.width, w.height)))
        header.add_widget(title)
        header.add_widget(credit)
        root.add_widget(header)

        scroll = ScrollView(do_scroll_x=False)
        content = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(10))
        content.bind(minimum_height=content.setter("height"))
        scroll.add_widget(content)
        root.add_widget(scroll)

        # Main controls
        sec = Card(title="CHANNEL")
        self.channel_input = StyledInput(
            hint_text="Channel name (e.g. xqc)",
            multiline=False,
            size_hint_y=None,
            height=dp(46),
        )
        sec.add_widget(self.channel_input)

        lbl_n = Label(text="TARGET VIEWERS", color=MUTED, font_size="11sp", bold=True,
                      halign="left", valign="middle", size_hint_y=None, height=dp(16))
        lbl_n.bind(size=lambda w, *_: setattr(w, "text_size", (w.width, w.height)))
        sec.add_widget(lbl_n)
        self.count_input = StyledInput(hint_text="100", multiline=False, input_filter="int",
                                       size_hint_y=None, height=dp(46))
        sec.add_widget(self.count_input)

        lbl_mode = Label(text="CONNECTION MODE", color=MUTED, font_size="11sp", bold=True,
                         halign="left", valign="middle", size_hint_y=None, height=dp(16))
        lbl_mode.bind(size=lambda w, *_: setattr(w, "text_size", (w.width, w.height)))
        sec.add_widget(lbl_mode)

        mode_row = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(8))
        self.btn_no_proxy = StyledButton(text="No Proxy", bg=KICK_GREEN, bg_down=KICK_GREEN_DOWN, fg=(0, 0, 0, 1))
        self.btn_no_proxy.bind(on_release=lambda *_: self.set_mode("no_proxy"))
        self.btn_own_proxy = StyledButton(text="Own Proxy", bg=NEUTRAL, bg_down=NEUTRAL_DOWN, fg=WHITE, border=LINE)
        self.btn_own_proxy.bind(on_release=lambda *_: self.set_mode("own_proxy"))
        mode_row.add_widget(self.btn_no_proxy)
        mode_row.add_widget(self.btn_own_proxy)
        sec.add_widget(mode_row)

        self.mode_hint = Label(
            text="No Proxy = uses your own internet connection.",
            color=DIM, font_size="11sp", halign="left", valign="middle",
            size_hint_y=None, height=dp(18),
        )
        self.mode_hint.bind(size=lambda w, *_: setattr(w, "text_size", (w.width, w.height)))
        sec.add_widget(self.mode_hint)
        content.add_widget(sec)

        # Proxy section
        self.proxy_section = Card(title="OWN PROXY")
        phead = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(8))
        ptitle = Label(text="Add your proxies (one per line)", color=MUTED, font_size="12sp",
                       halign="left", valign="middle")
        ptitle.bind(size=lambda w, *_: setattr(w, "text_size", (w.width, w.height)))
        self.btn_add_proxy = StyledButton(text="Add Proxy's", bg=PURPLE, bg_down=PURPLE_DOWN, fg=WHITE,
                                          size_hint_x=None, width=dp(130))
        self.btn_add_proxy.bind(on_release=self._focus_proxy_input)
        phead.add_widget(ptitle)
        phead.add_widget(self.btn_add_proxy)
        self.proxy_section.add_widget(phead)

        self.proxy_input = StyledInput(
            hint_text="ip:port\nuser:pass@ip:port\nsocks5://ip:port",
            multiline=True, size_hint_y=None, height=dp(120),
        )
        self.proxy_section.add_widget(self.proxy_input)

        proxy_tools = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(8))
        self.proxy_path_input = StyledInput(
            hint_text="Proxy file path (optional)",
            multiline=False, size_hint_y=1,
        )
        self.btn_load_file = StyledButton(text="Load", bg=NEUTRAL, bg_down=NEUTRAL_DOWN, fg=WHITE,
                                          border=LINE, size_hint_x=None, width=dp(80))
        self.btn_load_file.bind(on_release=self._load_proxy_file)
        proxy_tools.add_widget(self.proxy_path_input)
        proxy_tools.add_widget(self.btn_load_file)
        self.proxy_section.add_widget(proxy_tools)
        content.add_widget(self.proxy_section)

        # Control
        action = Card(title="CONTROL")
        btn_row = BoxLayout(size_hint_y=None, height=dp(50), spacing=dp(10))
        self.btn_start = StyledButton(text="START", bg=KICK_GREEN, bg_down=KICK_GREEN_DOWN, fg=(0, 0, 0, 1))
        self.btn_start.bind(on_release=self.start_bot)
        self.btn_stop = StyledButton(text="STOP", bg=DANGER_BG, bg_down=NEUTRAL_DOWN, fg=WHITE, border=LINE)
        self.btn_stop.bind(on_release=self.stop_bot)
        self.btn_stop.disabled = True
        btn_row.add_widget(self.btn_start)
        btn_row.add_widget(self.btn_stop)
        action.add_widget(btn_row)

        self.status_label = Label(
            text="Status: idle",
            color=MUTED, font_size="13sp", halign="left", valign="middle",
            size_hint_y=None, height=dp(22),
        )
        self.status_label.bind(size=lambda w, *_: setattr(w, "text_size", (w.width, w.height)))
        action.add_widget(self.status_label)
        content.add_widget(action)

        # Stats
        stats_sec = Card(title="STATS")
        grid = GridLayout(cols=2, size_hint_y=None, height=dp(96), spacing=dp(6))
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

        # Log
        log_sec = Card(title="LOG")
        self.log_output = Label(
            text="Ready.",
            color=MUTED, font_size="11sp", halign="left", valign="top", size_hint_y=None,
        )
        self.log_output.bind(texture_size=self._sync_log_height)
        self.log_output.bind(size=lambda w, *_: setattr(w, "text_size", (w.width, None)))
        log_scroll = ScrollView(size_hint_y=None, height=dp(140), do_scroll_x=False)
        log_scroll.add_widget(self.log_output)
        log_sec.add_widget(log_scroll)
        content.add_widget(log_sec)

        # Upcoming
        up = Card(title="MORE TOOLS")
        up.add_widget(UpcomingRow("Kick ChatBot", KICK_GREEN, fg=(0, 0, 0, 1)))
        up.add_widget(UpcomingRow("Twitch Viewer Bot", TWITCH_DARK, fg=WHITE))
        up.add_widget(UpcomingRow("Twitch Ad Bot", TWITCH_DARK, fg=WHITE))
        up.add_widget(UpcomingRow("TikTok Live Bot", TIKTOK_PURPLE, fg=WHITE))
        content.add_widget(up)

        # Footer
        footer = Label(
            text="created by redlue",
            color=DIM, font_size="10sp", halign="center", valign="middle",
            size_hint_y=None, height=dp(18),
        )
        footer.bind(size=lambda w, *_: setattr(w, "text_size", (w.width, w.height)))
        root.add_widget(footer)

        self.set_mode("no_proxy")
        self._append_log("Ready.")
        return root

    def _stat_label(self, text):
        lbl = Label(
            text=text, color=WHITE, font_size="13sp",
            halign="left", valign="middle", size_hint_y=None, height=dp(28),
        )
        lbl.bind(size=lambda w, *_: setattr(w, "text_size", (w.width, w.height)))
        return lbl

    def _sync_log_height(self, *_):
        self.log_output.height = max(dp(140), self.log_output.texture_size[1] + dp(10))

    def set_mode(self, mode):
        self.mode = mode
        is_proxy = mode == "own_proxy"
        if is_proxy:
            self.btn_no_proxy.set_colors(NEUTRAL, NEUTRAL_DOWN, WHITE)
            self.btn_no_proxy._border = LINE
            self.btn_own_proxy.set_colors(KICK_GREEN, KICK_GREEN_DOWN, (0, 0, 0, 1))
            self.btn_own_proxy._border = None
            self.mode_hint.text = "Own Proxy = uses your proxy list."
        else:
            self.btn_no_proxy.set_colors(KICK_GREEN, KICK_GREEN_DOWN, (0, 0, 0, 1))
            self.btn_no_proxy._border = None
            self.btn_own_proxy.set_colors(NEUTRAL, NEUTRAL_DOWN, WHITE)
            self.btn_own_proxy._border = LINE
            self.mode_hint.text = "No Proxy = uses your own internet connection."
        self.btn_no_proxy._redraw()
        self.btn_own_proxy._redraw()

        self.proxy_section.opacity = 1 if is_proxy else 0.45
        self.proxy_section.disabled = not is_proxy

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
            existing = (self.proxy_input.text or "").strip()
            merged = (existing + "\n" + content).strip() if existing else content.strip()
            self.proxy_input.text = merged
            count = len([l for l in merged.splitlines() if l.strip() and not l.strip().startswith("#")])
            self._append_log(f"Loaded proxies ({count} lines).")
        except Exception as e:
            self._append_log(f"Failed to read proxy file: {e}")

    def _append_log(self, msg, level="info"):
        ts = datetime.now().strftime("%H:%M:%S")
        line = f"[{ts}] {msg}"
        self._log_lines.append(line)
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
                    f"Status: running | proxies {proxy_stats.get('total',0)} "
                    f"(ok {proxy_stats.get('healthy',0)} / dead {proxy_stats.get('dead',0)})"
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
            i
