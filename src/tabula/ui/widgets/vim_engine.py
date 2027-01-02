"""Modular Vim modal editing engine for Tabula's SQL Editor (zero external dependencies)."""

from __future__ import annotations

import curses
import re
from dataclasses import dataclass
from enum import Enum

from tabula.core.state import SqlTabState, StateStore


class VimMode(Enum):
    """Active sub-mode inside the Vim SQL editor."""

    NORMAL = "NORMAL"
    INSERT = "INSERT"
    VISUAL = "VISUAL"
    VISUAL_LINE = "V-LINE"
    COMMAND = "CMD"
    SEARCH = "SEARCH"


@dataclass(frozen=True)
class VimOutcome:
    """Result returned after processing a keystroke inside ``VimEngine``."""

    handled: bool = True
    signal: str | None = None
    arg: str | None = None
    message: str | None = None


def _is_word_char(ch: str) -> bool:
    return ch.isalnum() or ch == "_"


class VimEngine:
    """Vim modal keybinding processor operating cleanly on ``SqlTabState``."""

    def __init__(self, state: StateStore) -> None:
        self._state = state
        self.mode: VimMode = VimMode.NORMAL
        self.count_buf: str = ""
        self.pending: str = ""  # "", "d", "c", "y", "g", "gc", "r", ">", "<", "f", "F", "t", "T", "di", "da", "ci", "ca", "yi", "ya", "ctrl_w"
        self.command_buf: str = ""
        self.search_forward: bool = True
        self._last_find: tuple[str, str] | None = None  # (kind f/F/t/T, char)
        self._last_dot: tuple[int, ...] = ()
        self._recording_dot: list[int] = []
        self._replaying_dot: bool = False

    def reset_to_normal(self, tab: SqlTabState) -> None:
        self.mode = VimMode.NORMAL
        self.count_buf = ""
        self.pending = ""
        self.command_buf = ""
        tab.clear_selection()
        self._clamp_normal(tab)
        self._state.sql_insert_mode = False

    def enter_insert(self, tab: SqlTabState) -> None:
        self.mode = VimMode.INSERT
        self.count_buf = ""
        self.pending = ""
        tab.clear_selection()
        self._state.sql_insert_mode = True

    @property
    def status_indicator(self) -> str:
        """Compact pending count/operator hint for the editor footer."""
        if self.mode == VimMode.COMMAND:
            return f":{self.command_buf}"
        if self.mode == VimMode.SEARCH:
            prefix = "/" if self.search_forward else "?"
            return f"{prefix}{self.command_buf}"
        pending_str = f"{self.count_buf}{self.pending}"
        return f"-- {self.mode.value} -- {pending_str}".rstrip()

    def _consume_count(self) -> int:
        if not self.count_buf:
            return 1
        val = max(1, min(999, int(self.count_buf)))
        self.count_buf = ""
        return val

    @staticmethod
    def _clamp_normal(tab: SqlTabState) -> None:
        if not tab.lines:
            tab.lines = [""]
        tab.cursor_row = max(0, min(tab.cursor_row, len(tab.lines) - 1))
        line_len = len(tab.lines[tab.cursor_row])
        tab.cursor_col = 0 if line_len == 0 else max(0, min(tab.cursor_col, line_len - 1))

    @staticmethod
    def _clamp_insert(tab: SqlTabState) -> None:
        if not tab.lines:
            tab.lines = [""]
        tab.cursor_row = max(0, min(tab.cursor_row, len(tab.lines) - 1))
        tab.cursor_col = max(0, min(tab.cursor_col, len(tab.lines[tab.cursor_row])))

    # --- Main Key Entry Point ---

    def handle_key(self, key: int, tab: SqlTabState) -> VimOutcome:
        """Process a key in Vim NORMAL, VISUAL, VISUAL_LINE, COMMAND, or SEARCH mode."""
        if self.mode == VimMode.COMMAND:
            return self._handle_cmdline_key(key, tab)
        if self.mode == VimMode.SEARCH:
            return self._handle_search_key(key, tab)
        if self.mode in (VimMode.VISUAL, VimMode.VISUAL_LINE):
            return self._handle_visual_key(key, tab)
        return self._handle_normal_key(key, tab)

    # --- Ex Command Line (:) ---

    def _handle_cmdline_key(self, key: int, tab: SqlTabState) -> VimOutcome:
        if key == 27:  # Esc
            self.reset_to_normal(tab)
            return VimOutcome(message="Cancelled command.")
        if key in (13, 10, curses.KEY_ENTER):
            cmd = self.command_buf.strip()
            self.reset_to_normal(tab)
            return self._execute_ex_command(cmd, tab)
        if key in (curses.KEY_BACKSPACE, 127, 8):
            if self.command_buf:
                self.command_buf = self.command_buf[:-1]
            else:
                self.reset_to_normal(tab)
            return VimOutcome()
        if 32 <= key <= 126:
            self.command_buf += chr(key)
            return VimOutcome()
        return VimOutcome()

    def _execute_ex_command(self, cmd: str, tab: SqlTabState) -> VimOutcome:
        if not cmd:
            return VimOutcome()
        if cmd.isdigit():
            line_num = max(1, int(cmd))
            tab.cursor_row = max(0, min(line_num - 1, len(tab.lines) - 1))
            tab.cursor_col = 0
            return VimOutcome(message=f"Line {tab.cursor_row + 1}")
        if cmd in ("run", "x", "exec"):
            return VimOutcome(signal="execute_sql")
        if cmd == "w":
            return VimOutcome(signal="save_file", arg="")
        if cmd.startswith("w "):
            return VimOutcome(signal="save_file", arg=cmd[2:].strip())
        if cmd.startswith("e "):
            return VimOutcome(signal="open_file", arg=cmd[2:].strip())
        if cmd in ("q", "bd", "bdelete"):
            return VimOutcome(signal="close_tab")
        if cmd in ("qa", "q!", "qa!"):
            return VimOutcome(signal="quit_app")
        if cmd in ("tabnew", "tabe", "tabedit"):
            return VimOutcome(signal="new_tab")
        if cmd in ("tabn", "tabnext"):
            return VimOutcome(signal="next_tab")
        if cmd in ("tabp", "tabprev", "tabprevious"):
            return VimOutcome(signal="prev_tab")
        if cmd in ("noh", "nohl", "nohlsearch"):
            self._state.search_query = ""
            return VimOutcome(message="Search highlight cleared.")
        if cmd in ("set std", "set standard", "set novim"):
            return VimOutcome(signal="set_editor_mode", arg="standard")
        if cmd in ("set vim",):
            return VimOutcome(signal="set_editor_mode", arg="vim")
        if cmd.startswith("theme "):
            return VimOutcome(signal="set_theme", arg=cmd[6:].strip())

        # Substitute: :%s/old/new/g  or :s/old/new/g
        sub_match = re.match(r"^(%?)\s*s/(.*?)/(.*?)(?:/([gi]*))?$", cmd)
        if sub_match:
            whole_file = sub_match.group(1) == "%"
            old_s = sub_match.group(2)
            new_s = sub_match.group(3)
            flags_s = sub_match.group(4) or ""
            re_flags = re.IGNORECASE if "i" in flags_s else 0
            count_limit = 0 if "g" in flags_s else 1
            if not old_s:
                return VimOutcome(message="Empty search pattern.")
            pattern = re.compile(re.escape(old_s), re_flags)
            total = 0
            target_rows = range(len(tab.lines)) if whole_file else [tab.cursor_row]
            new_lines = list(tab.lines)
            for r in target_rows:
                replaced, n = pattern.subn(lambda _m: new_s, new_lines[r], count=count_limit)
                total += n
                new_lines[r] = replaced
            if total > 0:
                tab.push_undo()
                tab.lines = new_lines
                tab.dirty = True
                self._clamp_normal(tab)
            return VimOutcome(message=f"Substituted {total} occurrence(s).")

        return VimOutcome(message=f"Unknown Vim command: :{cmd}")

    # --- Inline Search (/ and ?) ---

    def _handle_search_key(self, key: int, tab: SqlTabState) -> VimOutcome:
        if key == 27:
            self.reset_to_normal(tab)
            return VimOutcome(message="Search cancelled.")
        if key in (13, 10, curses.KEY_ENTER):
            query = self.command_buf
            forward = self.search_forward
            self.reset_to_normal(tab)
            if query:
                self._state.search_query = query
                found = self._jump_search(tab, query, forward=forward)
                return VimOutcome(
                    message=f"/{query}" if found else f"Pattern not found: {query}"
                )
            return VimOutcome()
        if key in (curses.KEY_BACKSPACE, 127, 8):
            if self.command_buf:
                self.command_buf = self.command_buf[:-1]
            else:
                self.reset_to_normal(tab)
            return VimOutcome()
        if 32 <= key <= 126:
            self.command_buf += chr(key)
            return VimOutcome()
        return VimOutcome()

    def _jump_search(self, tab: SqlTabState, query: str, *, forward: bool) -> bool:
        if not query:
            return False
        needle = query.lower()
        n = len(tab.lines)
        if forward:
            for offset in range(n + 1):
                r = (tab.cursor_row + offset) % n
                low = tab.lines[r].lower()
                start_c = tab.cursor_col + 1 if offset == 0 else 0
                pos = low.find(needle, start_c)
                if pos != -1:
                    tab.cursor_row = r
                    tab.cursor_col = pos
                    return True
        else:
            for offset in range(n + 1):
                r = (tab.cursor_row - offset) % n
                low = tab.lines[r].lower()
                end_c = tab.cursor_col if offset == 0 else len(low)
                pos = low.rfind(needle, 0, end_c)
                if pos != -1:
                    tab.cursor_row = r
                    tab.cursor_col = pos
                    return True
        return False

    # --- NORMAL Mode ---

    def _handle_normal_key(self, key: int, tab: SqlTabState) -> VimOutcome:
        self._clamp_normal(tab)

        # Esc clears pending operator/count, or exits clean NORMAL into SQL NAV (1-4/Tab/q work)
        if key == 27:
            had_pending = bool(self.count_buf or self.pending)
            self.count_buf = ""
            self.pending = ""
            self._recording_dot.clear()
            tab.clear_selection()
            if not had_pending:
                return VimOutcome(
                    signal="exit_to_nav",
                    message="SQL NAV — 1-4/Tab/F6:Panels, i/Enter:Vim, F9/V:Std<->Vim, q:Quit",
                )
            return VimOutcome()

        # Tab / Shift-Tab cycles panels cleanly from Vim NORMAL mode
        if key == 9 and not self.pending:
            return VimOutcome(signal="cycle_panel", arg="next")
        if key == curses.KEY_BTAB and not self.pending:
            return VimOutcome(signal="cycle_panel", arg="prev")

        # Ctrl+W window switching prefix (`Ctrl+W h/j/k/l/w`)
        if self.pending == "ctrl_w":
            self.pending = ""
            if key in (ord("h"), curses.KEY_LEFT):
                return VimOutcome(signal="focus_panel", arg="schema")
            if key in (ord("j"), curses.KEY_DOWN):
                return VimOutcome(signal="focus_panel", arg="grid")
            if key in (ord("l"), curses.KEY_RIGHT):
                return VimOutcome(signal="focus_panel", arg="inspector")
            if key in (ord("w"), 23):
                return VimOutcome(signal="cycle_panel", arg="next")
            if key == ord("q"):
                return VimOutcome(signal="close_tab")
            return VimOutcome()

        if key == 23 and not self.pending:  # Ctrl+W
            self.pending = "ctrl_w"
            return VimOutcome()

        # Half-page / full-page scrolls
        if key == 4:  # Ctrl+D half-page down
            self._move_vertical(tab, 8)
            return VimOutcome()
        if key == 21:  # Ctrl+U half-page up
            self._move_vertical(tab, -8)
            return VimOutcome()
        if key in (6, curses.KEY_NPAGE):  # Ctrl+F / PgDn
            self._move_vertical(tab, 14)
            return VimOutcome()
        if key in (2, curses.KEY_PPAGE):  # Ctrl+B / PgUp
            self._move_vertical(tab, -14)
            return VimOutcome()

        # Ctrl+R -> Vim Redo!
        if key == 18:
            self.count_buf = ""
            self.pending = ""
            if tab.editor_redo():
                self._clamp_normal(tab)
                return VimOutcome(message="Redo.")
            return VimOutcome(message="Already at newest change.")

        # Dot repeat `.`
        if key == ord(".") and not self.pending and not self.count_buf:
            if not self._last_dot or self._replaying_dot:
                return VimOutcome()
            self._replaying_dot = True
            try:
                outcome = VimOutcome()
                for seq_key in self._last_dot:
                    outcome = self._handle_normal_key(seq_key, tab)
                return outcome
            finally:
                self._replaying_dot = False

        # Pending single-character replace `r<ch>`
        if self.pending == "r":
            self.pending = ""
            if 32 <= key <= 126:
                count = self._consume_count()
                line = tab.lines[tab.cursor_row]
                if line and tab.cursor_col < len(line):
                    tab.push_undo()
                    end_c = min(len(line), tab.cursor_col + count)
                    tab.lines[tab.cursor_row] = (
                        line[: tab.cursor_col] + (chr(key) * (end_c - tab.cursor_col)) + line[end_c:]
                    )
                    tab.cursor_col = max(tab.cursor_col, end_c - 1)
                    tab.dirty = True
                    self._finish_dot((ord("r"), key))
            return VimOutcome()

        # Pending char-find `f`/`F`/`t`/`T` (standalone or combined with d/c/y)
        if self.pending in ("f", "F", "t", "T") or (
            len(self.pending) == 2 and self.pending[0] in ("d", "c", "y") and self.pending[1] in ("f", "F", "t", "T")
        ):
            op = self.pending[0] if len(self.pending) == 2 else ""
            fkind = self.pending[-1]
            self.pending = ""
            if 32 <= key <= 126:
                ch = chr(key)
                self._last_find = (fkind, ch)
                count = self._consume_count()
                target = self._find_char_on_line(tab.lines[tab.cursor_row], tab.cursor_col, fkind, ch, count)
                if target is not None:
                    if op:
                        start_pos = (tab.cursor_row, tab.cursor_col)
                        end_c = target + 1 if fkind in ("f", "t") else target
                        end_pos = (tab.cursor_row, end_c)
                        return self._apply_char_operator(op, tab, start_pos, end_pos)
                    tab.cursor_col = target
            return VimOutcome()

        # Pending text object (`di`, `da`, `ci`, `ca`, `yi`, `ya`) or `dg`/`cg`/`yg` (`dgg`/`cgg`/`ygg`)
        if len(self.pending) == 2 and self.pending[0] in ("d", "c", "y") and self.pending[1] in ("i", "a"):
            op, inner_outer = self.pending[0], self.pending[1]
            self.pending = ""
            self.count_buf = ""
            if 32 <= key <= 126:
                span = self._resolve_text_object(tab, inner_outer == "i", chr(key))
                if span is not None:
                    self._finish_dot((ord(op), ord(inner_outer), key))
                    return self._apply_char_operator(op, tab, span[0], span[1])
            return VimOutcome()

        if len(self.pending) == 2 and self.pending[0] in ("d", "c", "y") and self.pending[1] == "g":
            op = self.pending[0]
            self.pending = ""
            if key == ord("g"):
                has_count = bool(self.count_buf)
                target_r = max(0, min(self._consume_count() - 1, len(tab.lines) - 1)) if has_count else 0
                r1, r2 = min(tab.cursor_row, target_r), max(tab.cursor_row, target_r)
                self._finish_dot((ord(op), ord("g"), ord("g")))
                if op == "y":
                    self._yank_lines(tab, r1, r2)
                    return VimOutcome(message=f"Yanked {r2 - r1 + 1} line(s).")
                if op == "d":
                    self._delete_lines(tab, r1, r2)
                    return VimOutcome(message=f"Deleted {r2 - r1 + 1} line(s).")
                tab.push_undo()
                tab.lines[r1 : r2 + 1] = [""]
                tab.cursor_row, tab.cursor_col = r1, 0
                tab.dirty = True
                self.enter_insert(tab)
                return VimOutcome()
            self.count_buf = ""
            return VimOutcome()

        # Count digits (1-9 always start/extend count; 0 extends count if already accumulating)
        if 32 <= key <= 126:
            ch = chr(key)
            if ch.isdigit() and (ch != "0" or self.count_buf):
                if len(self.count_buf) < 4:
                    self.count_buf += ch
                return VimOutcome()

        # Pending `g` prefix (`gg`, `gt`, `gT`, `gc` -> `gcc`)
        if self.pending == "g":
            self.pending = ""
            if key == ord("g"):
                count = self._consume_count()
                tab.cursor_row = max(0, min(count - 1, len(tab.lines) - 1))
                tab.cursor_col = self._first_non_blank(tab.lines[tab.cursor_row])
                return VimOutcome()
            if key == ord("t"):
                self.count_buf = ""
                return VimOutcome(signal="next_tab")
            if key == ord("T"):
                self.count_buf = ""
                return VimOutcome(signal="prev_tab")
            if key == ord("c"):
                self.pending = "gc"
                return VimOutcome()
            return VimOutcome()

        if self.pending == "gc":
            self.pending = ""
            if key == ord("c"):
                count = self._consume_count()
                end_r = min(len(tab.lines) - 1, tab.cursor_row + count - 1)
                self._toggle_comment_rows(tab, tab.cursor_row, end_r)
                self._finish_dot((ord("g"), ord("c"), ord("c")))
                return VimOutcome()
            return VimOutcome()

        # Pending indent `>>` / `<<`
        if self.pending in (">", "<"):
            op = self.pending
            self.pending = ""
            if key == ord(op):
                count = self._consume_count()
                end_r = min(len(tab.lines) - 1, tab.cursor_row + count - 1)
                self._indent_rows(tab, tab.cursor_row, end_r, unindent=(op == "<"))
                self._finish_dot((ord(op), ord(op)))
            return VimOutcome()

        # Pending operator `d`, `c`, `y`
        if self.pending in ("d", "c", "y"):
            return self._handle_operator_second_key(self.pending, key, tab)

        # --- Direct NORMAL commands ---
        if key == ord(":"):
            self.count_buf = ""
            self.mode = VimMode.COMMAND
            self.command_buf = ""
            return VimOutcome()
        if key in (ord("/"), ord("?")):
            self.count_buf = ""
            self.mode = VimMode.SEARCH
            self.search_forward = key == ord("/")
            self.command_buf = ""
            return VimOutcome()
        if key == ord("n"):
            self.count_buf = ""
            if self._state.search_query:
                found = self._jump_search(tab, self._state.search_query, forward=self.search_forward)
                return VimOutcome(message="" if found else "Pattern not found.")
            return VimOutcome()
        if key == ord("N"):
            self.count_buf = ""
            if self._state.search_query:
                found = self._jump_search(tab, self._state.search_query, forward=not self.search_forward)
                return VimOutcome(message="" if found else "Pattern not found.")
            return VimOutcome()
        if key == ord("*"):
            self.count_buf = ""
            word = self._word_under_cursor(tab)
            if word:
                self._state.search_query = word
                self.search_forward = True
                self._jump_search(tab, word, forward=True)
                return VimOutcome(message=f"/{word}")
            return VimOutcome()

        # Visual mode entry
        if key == ord("v"):
            self.count_buf = ""
            self.mode = VimMode.VISUAL
            tab.selection_anchor = (tab.cursor_row, tab.cursor_col)
            return VimOutcome()
        if key == ord("V"):
            self.count_buf = ""
            self.mode = VimMode.VISUAL_LINE
            tab.selection_anchor = (tab.cursor_row, 0)
            tab.cursor_col = len(tab.lines[tab.cursor_row])
            return VimOutcome()

        # Operators & prefixes
        if key in (ord("d"), ord("c"), ord("y"), ord("g"), ord("r"), ord(">"), ord("<"), ord("f"), ord("F"), ord("t"), ord("T")):
            self.pending = chr(key)
            return VimOutcome()

        # Enter INSERT mode variants
        if key == ord("i"):
            self.count_buf = ""
            self.enter_insert(tab)
            return VimOutcome()
        if key == ord("I"):
            self.count_buf = ""
            tab.cursor_col = self._first_non_blank(tab.lines[tab.cursor_row])
            self.enter_insert(tab)
            return VimOutcome()
        if key == ord("a"):
            self.count_buf = ""
            line_len = len(tab.lines[tab.cursor_row])
            if line_len > 0:
                tab.cursor_col = min(line_len, tab.cursor_col + 1)
            self.enter_insert(tab)
            return VimOutcome()
        if key == ord("A"):
            self.count_buf = ""
            tab.cursor_col = len(tab.lines[tab.cursor_row])
            self.enter_insert(tab)
            return VimOutcome()
        if key == ord("o"):
            self.count_buf = ""
            tab.push_undo()
            cur = tab.lines[tab.cursor_row]
            indent = " " * self._first_non_blank(cur)
            tab.lines.insert(tab.cursor_row + 1, indent)
            tab.cursor_row += 1
            tab.cursor_col = len(indent)
            tab.dirty = True
            self.enter_insert(tab)
            return VimOutcome()
        if key == ord("O"):
            self.count_buf = ""
            tab.push_undo()
            cur = tab.lines[tab.cursor_row]
            indent = " " * self._first_non_blank(cur)
            tab.lines.insert(tab.cursor_row, indent)
            tab.cursor_col = len(indent)
            tab.dirty = True
            self.enter_insert(tab)
            return VimOutcome()
        if key == ord("s"):
            count = self._consume_count()
            line = tab.lines[tab.cursor_row]
            tab.push_undo()
            end_c = min(len(line), tab.cursor_col + count)
            self._state.clipboard = line[tab.cursor_col : end_c]
            self._state.clipboard_linewise = False
            tab.lines[tab.cursor_row] = line[: tab.cursor_col] + line[end_c:]
            tab.dirty = True
            self.enter_insert(tab)
            return VimOutcome()
        if key == ord("S"):
            self.count_buf = ""
            tab.push_undo()
            cur = tab.lines[tab.cursor_row]
            indent = " " * self._first_non_blank(cur)
            self._state.clipboard = cur + "\n"
            self._state.clipboard_linewise = True
            tab.lines[tab.cursor_row] = indent
            tab.cursor_col = len(indent)
            tab.dirty = True
            self.enter_insert(tab)
            return VimOutcome()
        if key == ord("C"):
            self.count_buf = ""
            line = tab.lines[tab.cursor_row]
            tab.push_undo()
            self._state.clipboard = line[tab.cursor_col :]
            self._state.clipboard_linewise = False
            tab.lines[tab.cursor_row] = line[: tab.cursor_col]
            tab.dirty = True
            self.enter_insert(tab)
            return VimOutcome()

        # Direct mutations
        if key == ord("x"):
            count = self._consume_count()
            line = tab.lines[tab.cursor_row]
            if line:
                tab.push_undo()
                end_c = min(len(line), tab.cursor_col + count)
                self._state.clipboard = line[tab.cursor_col : end_c]
                self._state.clipboard_linewise = False
                tab.lines[tab.cursor_row] = line[: tab.cursor_col] + line[end_c:]
                self._clamp_normal(tab)
                tab.dirty = True
                self._finish_dot((ord("x"),))
            return VimOutcome()
        if key == ord("X"):
            count = self._consume_count()
            line = tab.lines[tab.cursor_row]
            if tab.cursor_col > 0:
                tab.push_undo()
                start_c = max(0, tab.cursor_col - count)
                self._state.clipboard = line[start_c : tab.cursor_col]
                self._state.clipboard_linewise = False
                tab.lines[tab.cursor_row] = line[:start_c] + line[tab.cursor_col :]
                tab.cursor_col = start_c
                self._clamp_normal(tab)
                tab.dirty = True
                self._finish_dot((ord("X"),))
            return VimOutcome()
        if key == ord("D"):
            self.count_buf = ""
            line = tab.lines[tab.cursor_row]
            if tab.cursor_col < len(line):
                tab.push_undo()
                self._state.clipboard = line[tab.cursor_col :]
                self._state.clipboard_linewise = False
                tab.lines[tab.cursor_row] = line[: tab.cursor_col]
                self._clamp_normal(tab)
                tab.dirty = True
                self._finish_dot((ord("D"),))
            return VimOutcome()
        if key == ord("Y"):
            count = self._consume_count()
            end_r = min(len(tab.lines) - 1, tab.cursor_row + count - 1)
            self._yank_lines(tab, tab.cursor_row, end_r)
            return VimOutcome(message=f"Yanked {end_r - tab.cursor_row + 1} line(s).")
        if key in (ord("p"), ord("P")):
            count = self._consume_count()
            self._paste(tab, before=(key == ord("P")), count=count)
            self._finish_dot((key,))
            return VimOutcome()
        if key == ord("J"):
            count = self._consume_count()
            self.join_lines(tab, count)
            self._finish_dot((ord("J"),))
            return VimOutcome()
        if key == ord("~"):
            count = self._consume_count()
            line = tab.lines[tab.cursor_row]
            if line and tab.cursor_col < len(line):
                tab.push_undo()
                end_c = min(len(line), tab.cursor_col + count)
                swapped = line[tab.cursor_col : end_c].swapcase()
                tab.lines[tab.cursor_row] = line[: tab.cursor_col] + swapped + line[end_c:]
                tab.cursor_col = min(max(0, len(line) - 1), end_c)
                tab.dirty = True
                self._finish_dot((ord("~"),))
            return VimOutcome()
        if key == ord("u"):
            self.count_buf = ""
            if tab.editor_undo():
                self._clamp_normal(tab)
                return VimOutcome(message="Undo.")
            return VimOutcome(message="Already at oldest change.")

        # Repeat char find `;` / `,`
        if key in (ord(";"), ord(",")) and self._last_find is not None:
            count = self._consume_count()
            fkind, ch = self._last_find
            if key == ord(","):
                fkind = {"f": "F", "F": "f", "t": "T", "T": "t"}[fkind]
            target = self._find_char_on_line(tab.lines[tab.cursor_row], tab.cursor_col, fkind, ch, count)
            if target is not None:
                tab.cursor_col = target
            return VimOutcome()

        # Motions
        if self._apply_motion(key, tab):
            return VimOutcome()

        return VimOutcome()

    # --- Operator + Motion (`d`, `c`, `y`) ---

    def _handle_operator_second_key(self, op: str, key: int, tab: SqlTabState) -> VimOutcome:
        # Linewise doubled operator: dd, cc, yy
        if key == ord(op):
            self.pending = ""
            count = self._consume_count()
            start_r = tab.cursor_row
            end_r = min(len(tab.lines) - 1, start_r + count - 1)
            self._finish_dot((ord(op), ord(op)))
            if op == "y":
                self._yank_lines(tab, start_r, end_r)
                return VimOutcome(message=f"Yanked {end_r - start_r + 1} line(s).")
            if op == "d":
                self._delete_lines(tab, start_r, end_r)
                return VimOutcome(message=f"Deleted {end_r - start_r + 1} line(s).")
            # cc -> replace lines with single auto-indented blank line & enter INSERT
            tab.push_undo()
            indent = " " * self._first_non_blank(tab.lines[start_r])
            self._state.clipboard = "\n".join(tab.lines[start_r : end_r + 1]) + "\n"
            self._state.clipboard_linewise = True
            tab.lines[start_r : end_r + 1] = [indent]
            tab.cursor_row = start_r
            tab.cursor_col = len(indent)
            tab.dirty = True
            self.enter_insert(tab)
            return VimOutcome()

        # Text object prefix `i` / `a` (e.g. `diw`, `ci'`, `ya(`)
        if key in (ord("i"), ord("a")):
            self.pending = op + chr(key)
            return VimOutcome()

        # Char-find motion after operator (`df,`, `ct)`, etc.)
        if key in (ord("f"), ord("F"), ord("t"), ord("T")):
            self.pending = op + chr(key)
            return VimOutcome()

        # `dgg` / `cgg` / `ygg` prefix
        if key == ord("g"):
            self.pending = op + "g"
            return VimOutcome()

        # `dG` / `yG` / `cG` (linewise to end of file)
        if key == ord("G"):
            self.pending = ""
            target_r = self._consume_count() - 1 if self.count_buf else len(tab.lines) - 1
            target_r = max(0, min(target_r, len(tab.lines) - 1))
            r1, r2 = min(tab.cursor_row, target_r), max(tab.cursor_row, target_r)
            if op == "y":
                self._yank_lines(tab, r1, r2)
                return VimOutcome(message=f"Yanked {r2 - r1 + 1} line(s).")
            if op == "d":
                self._delete_lines(tab, r1, r2)
                return VimOutcome(message=f"Deleted {r2 - r1 + 1} line(s).")
            tab.push_undo()
            tab.lines[r1 : r2 + 1] = [""]
            tab.cursor_row = r1
            tab.cursor_col = 0
            tab.dirty = True
            self.enter_insert(tab)
            return VimOutcome()

        # Motion-based charwise operator (`dw`, `cw`, `d$`, `c0`, `ye`, `db`, `d%`, etc.)
        self.pending = ""
        start_pos = (tab.cursor_row, tab.cursor_col)
        inclusive = key in (ord("e"), ord("E"), ord("$"), ord("%"))
        moved = self._apply_motion(key, tab, for_operator=op)
        if not moved:
            return VimOutcome()
        end_pos = (tab.cursor_row, tab.cursor_col)
        if inclusive and end_pos >= start_pos:
            end_pos = (end_pos[0], min(len(tab.lines[end_pos[0]]), end_pos[1] + 1))
        self._finish_dot((ord(op), key))
        return self._apply_char_operator(op, tab, start_pos, end_pos)

    def _apply_char_operator(
        self,
        op: str,
        tab: SqlTabState,
        pos1: tuple[int, int],
        pos2: tuple[int, int],
    ) -> VimOutcome:
        (r1, c1), (r2, c2) = (pos1, pos2) if pos1 <= pos2 else (pos2, pos1)
        if (r1, c1) == (r2, c2):
            return VimOutcome()

        # Extract slice
        if r1 == r2:
            extracted = tab.lines[r1][c1:c2]
        else:
            extracted = "\n".join([tab.lines[r1][c1:], *tab.lines[r1 + 1 : r2], tab.lines[r2][:c2]])

        self._state.clipboard = extracted
        self._state.clipboard_linewise = False

        if op == "y":
            tab.cursor_row, tab.cursor_col = r1, c1
            self._clamp_normal(tab)
            return VimOutcome(message=f"Yanked {len(extracted)} char(s).")

        tab.push_undo()
        if r1 == r2:
            line = tab.lines[r1]
            tab.lines[r1] = line[:c1] + line[c2:]
        else:
            merged = tab.lines[r1][:c1] + tab.lines[r2][c2:]
            tab.lines[r1 : r2 + 1] = [merged]
        tab.cursor_row, tab.cursor_col = r1, c1
        tab.dirty = True

        if op == "c":
            self.enter_insert(tab)
        else:
            self._clamp_normal(tab)
        return VimOutcome()

    # --- VISUAL & VISUAL-LINE Mode ---

    def _handle_visual_key(self, key: int, tab: SqlTabState) -> VimOutcome:
        if key == 27 or (key == ord("v") and self.mode == VimMode.VISUAL) or (
            key == ord("V") and self.mode == VimMode.VISUAL_LINE
        ):
            self.reset_to_normal(tab)
            return VimOutcome()

        if key == ord("V") and self.mode == VimMode.VISUAL:
            self.mode = VimMode.VISUAL_LINE
            self._sync_visual_line_bounds(tab)
            return VimOutcome()
        if key == ord("v") and self.mode == VimMode.VISUAL_LINE:
            self.mode = VimMode.VISUAL
            return VimOutcome()

        if key == ord("o") and tab.selection_anchor is not None:
            cur = (tab.cursor_row, tab.cursor_col)
            tab.cursor_row, tab.cursor_col = tab.selection_anchor
            tab.selection_anchor = cur
            return VimOutcome()

        if self.pending == "g":
            self.pending = ""
            if key == ord("c"):
                bounds = self._visual_bounds(tab)
                if bounds is not None:
                    self._toggle_comment_rows(tab, bounds[0][0], bounds[1][0])
                self.reset_to_normal(tab)
                return VimOutcome()
            if key == ord("g"):
                tab.cursor_row = 0
                tab.cursor_col = 0
                if self.mode == VimMode.VISUAL_LINE:
                    self._sync_visual_line_bounds(tab)
                return VimOutcome()
            return VimOutcome()

        if key == ord("g"):
            self.pending = "g"
            return VimOutcome()

        # Visual actions: d/x, c, y, >, <, ~, u, U
        bounds = self._visual_bounds(tab)
        if key in (ord("d"), ord("x"), ord("c"), ord("y")) and bounds is not None:
            op = "d" if key == ord("x") else chr(key)
            if self.mode == VimMode.VISUAL_LINE:
                r1, r2 = bounds[0][0], bounds[1][0]
                self.reset_to_normal(tab)
                if op == "y":
                    self._yank_lines(tab, r1, r2)
                    return VimOutcome(message=f"Yanked {r2 - r1 + 1} line(s).")
                if op == "d":
                    self._delete_lines(tab, r1, r2)
                    return VimOutcome(message=f"Deleted {r2 - r1 + 1} line(s).")
                tab.push_undo()
                tab.lines[r1 : r2 + 1] = [""]
                tab.cursor_row, tab.cursor_col = r1, 0
                tab.dirty = True
                self.enter_insert(tab)
                return VimOutcome()
            (r1, c1), (r2, c2) = bounds
            end_c = min(len(tab.lines[r2]), c2 + 1)
            self.reset_to_normal(tab)
            return self._apply_char_operator(op, tab, (r1, c1), (r2, end_c))

        if key in (ord(">"), ord("<")) and bounds is not None:
            self._indent_rows(tab, bounds[0][0], bounds[1][0], unindent=(key == ord("<")))
            self.reset_to_normal(tab)
            return VimOutcome()

        if key in (ord("~"), ord("u"), ord("U")) and bounds is not None:
            (r1, c1), (r2, c2) = bounds
            end_c = min(len(tab.lines[r2]), c2 + 1)
            tab.push_undo()
            for r in range(r1, r2 + 1):
                line = tab.lines[r]
                sc = c1 if r == r1 else 0
                ec = end_c if r == r2 else len(line)
                seg = line[sc:ec]
                if key == ord("~"):
                    seg = seg.swapcase()
                elif key == ord("u"):
                    seg = seg.lower()
                else:
                    seg = seg.upper()
                tab.lines[r] = line[:sc] + seg + line[ec:]
            tab.dirty = True
            self.reset_to_normal(tab)
            return VimOutcome()

        # Extend visual selection via motions
        if self._apply_motion(key, tab):
            if self.mode == VimMode.VISUAL_LINE:
                self._sync_visual_line_bounds(tab)
        return VimOutcome()

    def _visual_bounds(self, tab: SqlTabState) -> tuple[tuple[int, int], tuple[int, int]] | None:
        if tab.selection_anchor is None:
            return None
        cur = (tab.cursor_row, tab.cursor_col)
        if tab.selection_anchor <= cur:
            return (tab.selection_anchor, cur)
        return (cur, tab.selection_anchor)

    def _sync_visual_line_bounds(self, tab: SqlTabState) -> None:
        if tab.selection_anchor is None:
            return
        ar = tab.selection_anchor[0]
        if tab.cursor_row >= ar:
            tab.selection_anchor = (ar, 0)
            tab.cursor_col = len(tab.lines[tab.cursor_row])
        else:
            tab.selection_anchor = (ar, len(tab.lines[ar]))
            tab.cursor_col = 0

    # --- Motions & Text Objects ---

    def _apply_motion(self, key: int, tab: SqlTabState, *, for_operator: str = "") -> bool:
        has_count = bool(self.count_buf)
        count = self._consume_count()
        if key in (ord("h"), curses.KEY_LEFT):
            tab.cursor_col = max(0, tab.cursor_col - count)
            return True
        if key in (ord("l"), curses.KEY_RIGHT):
            line_len = len(tab.lines[tab.cursor_row])
            limit = line_len if for_operator else max(0, line_len - 1)
            tab.cursor_col = min(limit, tab.cursor_col + count)
            return True
        if key in (ord("j"), curses.KEY_DOWN):
            self._move_vertical(tab, count)
            return True
        if key in (ord("k"), curses.KEY_UP):
            self._move_vertical(tab, -count)
            return True
        if key in (ord("0"), curses.KEY_HOME):
            tab.cursor_col = 0
            return True
        if key == ord("^"):
            tab.cursor_col = self._first_non_blank(tab.lines[tab.cursor_row])
            return True
        if key in (ord("$"), curses.KEY_END):
            line_len = len(tab.lines[tab.cursor_row])
            tab.cursor_col = max(0, line_len - 1) if line_len > 0 else 0
            return True
        if key == ord("G"):
            if has_count:
                tab.cursor_row = max(0, min(len(tab.lines) - 1, count - 1))
            else:
                tab.cursor_row = len(tab.lines) - 1
            tab.cursor_col = self._first_non_blank(tab.lines[tab.cursor_row])
            return True
        if key in (ord("w"), ord("W")):
            big = key == ord("W")
            for _ in range(count):
                self._motion_word_forward(tab, big_word=big, stop_at_end_for_change=(for_operator == "c"))
            return True
        if key in (ord("b"), ord("B")):
            big = key == ord("B")
            for _ in range(count):
                self._motion_word_backward(tab, big_word=big)
            return True
        if key in (ord("e"), ord("E")):
            big = key == ord("E")
            for _ in range(count):
                self._motion_word_end(tab, big_word=big)
            return True
        if key == ord("%"):
            target = self._find_matching_paren(tab.lines, tab.cursor_row, tab.cursor_col)
            if target is not None:
                tab.cursor_row, tab.cursor_col = target
                return True
            return False
        return False

    def _move_vertical(self, tab: SqlTabState, delta: int) -> None:
        tab.cursor_row = max(0, min(len(tab.lines) - 1, tab.cursor_row + delta))
        self._clamp_normal(tab)

    @staticmethod
    def _first_non_blank(line: str) -> int:
        stripped = line.lstrip(" \t")
        return len(line) - len(stripped) if stripped else 0

    @staticmethod
    def _motion_word_forward(tab: SqlTabState, *, big_word: bool, stop_at_end_for_change: bool = False) -> None:
        line = tab.lines[tab.cursor_row]
        col = tab.cursor_col
        n = len(line)
        if col >= n:
            if tab.cursor_row + 1 < len(tab.lines):
                tab.cursor_row += 1
                tab.cursor_col = VimEngine._first_non_blank(tab.lines[tab.cursor_row])
            return

        if big_word:
            while col < n and not line[col].isspace():
                col += 1
        elif _is_word_char(line[col]):
            while col < n and _is_word_char(line[col]):
                col += 1
        elif not line[col].isspace():
            while col < n and not _is_word_char(line[col]) and not line[col].isspace():
                col += 1

        if stop_at_end_for_change:
            tab.cursor_col = col
            return

        while col < n and line[col].isspace():
            col += 1

        if col >= n and tab.cursor_row + 1 < len(tab.lines):
            tab.cursor_row += 1
            tab.cursor_col = VimEngine._first_non_blank(tab.lines[tab.cursor_row])
        else:
            tab.cursor_col = min(col, n)

    @staticmethod
    def _motion_word_backward(tab: SqlTabState, *, big_word: bool) -> None:
        if tab.cursor_col == 0:
            if tab.cursor_row > 0:
                tab.cursor_row -= 1
                tab.cursor_col = max(0, len(tab.lines[tab.cursor_row]) - 1)
            return
        line = tab.lines[tab.cursor_row]
        col = min(tab.cursor_col - 1, len(line) - 1)
        while col > 0 and line[col].isspace():
            col -= 1
        if big_word:
            while col > 0 and not line[col - 1].isspace():
                col -= 1
        elif _is_word_char(line[col]):
            while col > 0 and _is_word_char(line[col - 1]):
                col -= 1
        else:
            while col > 0 and not _is_word_char(line[col - 1]) and not line[col - 1].isspace():
                col -= 1
        tab.cursor_col = col

    @staticmethod
    def _motion_word_end(tab: SqlTabState, *, big_word: bool) -> None:
        line = tab.lines[tab.cursor_row]
        n = len(line)
        col = tab.cursor_col + 1
        while col >= n:
            if tab.cursor_row + 1 >= len(tab.lines):
                tab.cursor_col = max(0, n - 1)
                return
            tab.cursor_row += 1
            line = tab.lines[tab.cursor_row]
            n = len(line)
            col = 0
        while col < n and line[col].isspace():
            col += 1
        if col >= n:
            tab.cursor_col = max(0, n - 1)
            return
        if big_word:
            while col + 1 < n and not line[col + 1].isspace():
                col += 1
        elif _is_word_char(line[col]):
            while col + 1 < n and _is_word_char(line[col + 1]):
                col += 1
        else:
            while col + 1 < n and not _is_word_char(line[col + 1]) and not line[col + 1].isspace():
                col += 1
        tab.cursor_col = col

    @staticmethod
    def _find_char_on_line(line: str, col: int, fkind: str, ch: str, count: int) -> int | None:
        pos = col
        for _ in range(count):
            if fkind in ("f", "t"):
                nxt = line.find(ch, pos + 1)
                if nxt == -1:
                    return None
                pos = nxt
            else:
                nxt = line.rfind(ch, 0, pos)
                if nxt == -1:
                    return None
                pos = nxt
        if fkind == "t":
            return max(col, pos - 1)
        if fkind == "T":
            return min(col, pos + 1)
        return pos

    @staticmethod
    def _find_matching_paren(lines: list[str], row: int, col: int) -> tuple[int, int] | None:
        line = lines[row]
        # Vim `%` scans forward on current line if cursor isn't already on a bracket
        c = col
        if c < len(line) and line[c] not in "()":
            for i in range(c, len(line)):
                if line[i] in "()":
                    c = i
                    break
            else:
                return None
        if c >= len(line):
            return None
        ch = line[c]
        if ch == "(":
            depth = 0
            for r in range(row, len(lines)):
                sc = c if r == row else 0
                for j in range(sc, len(lines[r])):
                    if lines[r][j] == "(":
                        depth += 1
                    elif lines[r][j] == ")":
                        depth -= 1
                        if depth == 0:
                            return (r, j)
        elif ch == ")":
            depth = 0
            for r in range(row, -1, -1):
                ec = c if r == row else len(lines[r]) - 1
                for j in range(ec, -1, -1):
                    if lines[r][j] == ")":
                        depth += 1
                    elif lines[r][j] == "(":
                        depth -= 1
                        if depth == 0:
                            return (r, j)
        return None

    @staticmethod
    def _resolve_text_object(
        tab: SqlTabState,
        inner: bool,
        obj: str,
    ) -> tuple[tuple[int, int], tuple[int, int]] | None:
        """Resolve Vim text objects: ``iw``/``aw``, ``i'``/``a'``, ``i\"``/``a\"``, ``i(``/``a(``."""
        line = tab.lines[tab.cursor_row]
        col = min(tab.cursor_col, max(0, len(line) - 1))
        if not line:
            return None

        if obj == "w":
            if _is_word_char(line[col]):
                s, e = col, col
                while s > 0 and _is_word_char(line[s - 1]):
                    s -= 1
                while e + 1 < len(line) and _is_word_char(line[e + 1]):
                    e += 1
                e += 1
            else:
                s, e = col, col + 1
            if not inner:
                while e < len(line) and line[e] == " ":
                    e += 1
            return ((tab.cursor_row, s), (tab.cursor_row, e))

        if obj in ("'", '"', "`"):
            left = line.rfind(obj, 0, col + 1)
            right = line.find(obj, col if left != col else col + 1)
            if left == -1 or right == -1 or left == right:
                # Fallback: search forward on line for a quoted pair
                left = line.find(obj, col)
                right = line.find(obj, left + 1) if left != -1 else -1
            if left != -1 and right != -1 and right > left:
                s = left + 1 if inner else left
                e = right if inner else right + 1
                return ((tab.cursor_row, s), (tab.cursor_row, e))
            return None

        if obj in ("(", ")", "b"):
            left = line.rfind("(", 0, col + 1)
            right = line.find(")", col)
            if left != -1 and right != -1 and right > left:
                s = left + 1 if inner else left
                e = right if inner else right + 1
                return ((tab.cursor_row, s), (tab.cursor_row, e))
            return None

        return None

    # --- Buffer Operations ---

    def _yank_lines(self, tab: SqlTabState, r1: int, r2: int) -> None:
        self._state.clipboard = "\n".join(tab.lines[r1 : r2 + 1]) + "\n"
        self._state.clipboard_linewise = True

    def _delete_lines(self, tab: SqlTabState, r1: int, r2: int) -> None:
        tab.push_undo()
        self._yank_lines(tab, r1, r2)
        del tab.lines[r1 : r2 + 1]
        if not tab.lines:
            tab.lines = [""]
        tab.cursor_row = max(0, min(r1, len(tab.lines) - 1))
        tab.cursor_col = self._first_non_blank(tab.lines[tab.cursor_row])
        tab.dirty = True

    _MAX_PASTE_CHARS: int = 2 * 1024 * 1024

    def _paste(self, tab: SqlTabState, *, before: bool, count: int) -> None:
        clip = self._state.clipboard
        if not clip:
            return
        safe_count = max(1, min(count, max(1, self._MAX_PASTE_CHARS // max(1, len(clip)))))
        tab.push_undo()
        if self._state.clipboard_linewise or clip.endswith("\n"):
            pasted_lines = clip.rstrip("\n").split("\n") * safe_count
            insert_at = tab.cursor_row if before else tab.cursor_row + 1
            tab.lines[insert_at:insert_at] = pasted_lines
            tab.cursor_row = insert_at
            tab.cursor_col = self._first_non_blank(tab.lines[tab.cursor_row])
        else:
            payload = clip * safe_count
            line = tab.lines[tab.cursor_row]
            pos = tab.cursor_col if before else min(len(line), tab.cursor_col + 1)
            chunks = payload.split("\n")
            if len(chunks) == 1:
                tab.lines[tab.cursor_row] = line[:pos] + chunks[0] + line[pos:]
                tab.cursor_col = max(0, pos + len(chunks[0]) - 1)
            else:
                new_slice = [line[:pos] + chunks[0], *chunks[1:-1], chunks[-1] + line[pos:]]
                tab.lines[tab.cursor_row : tab.cursor_row + 1] = new_slice
                tab.cursor_row += len(chunks) - 1
                tab.cursor_col = max(0, len(chunks[-1]) - 1)
        tab.dirty = True

    @staticmethod
    def join_lines(tab: SqlTabState, count: int = 1) -> None:
        if tab.cursor_row + 1 >= len(tab.lines):
            return
        tab.push_undo()
        for _ in range(count):
            if tab.cursor_row + 1 >= len(tab.lines):
                break
            nxt = tab.lines.pop(tab.cursor_row + 1).lstrip()
            cur = tab.lines[tab.cursor_row].rstrip()
            sep = " " if (cur and nxt) else ""
            tab.cursor_col = len(cur)
            tab.lines[tab.cursor_row] = cur + sep + nxt
        tab.dirty = True

    @staticmethod
    def _indent_rows(tab: SqlTabState, r1: int, r2: int, *, unindent: bool) -> None:
        tab.push_undo()
        for r in range(r1, r2 + 1):
            if unindent:
                if tab.lines[r].startswith("  "):
                    tab.lines[r] = tab.lines[r][2:]
                elif tab.lines[r].startswith(" "):
                    tab.lines[r] = tab.lines[r][1:]
            else:
                tab.lines[r] = "  " + tab.lines[r]
        tab.cursor_col = VimEngine._first_non_blank(tab.lines[tab.cursor_row])
        tab.dirty = True

    @staticmethod
    def _toggle_comment_rows(tab: SqlTabState, r1: int, r2: int) -> None:
        tab.push_undo()
        non_empty = [tab.lines[r] for r in range(r1, r2 + 1) if tab.lines[r].strip()]
        all_commented = bool(non_empty) and all(ln.lstrip().startswith("--") for ln in non_empty)
        for r in range(r1, r2 + 1):
            ln = tab.lines[r]
            if all_commented:
                idx = ln.find("--")
                if idx != -1:
                    after = ln[idx + 2 :]
                    if after.startswith(" "):
                        after = after[1:]
                    tab.lines[r] = ln[:idx] + after
            else:
                tab.lines[r] = "-- " + ln
        tab.dirty = True

    @staticmethod
    def _word_under_cursor(tab: SqlTabState) -> str:
        line = tab.lines[tab.cursor_row]
        if not line:
            return ""
        col = min(tab.cursor_col, len(line) - 1)
        if not _is_word_char(line[col]):
            return ""
        s, e = col, col
        while s > 0 and _is_word_char(line[s - 1]):
            s -= 1
        while e + 1 < len(line) and _is_word_char(line[e + 1]):
            e += 1
        return line[s : e + 1]

    def _finish_dot(self, keys: tuple[int, ...]) -> None:
        if not self._replaying_dot:
            self._last_dot = keys
