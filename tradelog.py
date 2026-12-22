import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import sqlite3, json, shutil, sys, types, zipfile, math, re
try:
    from PIL import Image, ImageTk
except ImportError:
    Image = ImageTk = None
from pathlib import Path
from datetime import date, datetime

def parse_date(text):
    for f in ("%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(str(text).strip(), f).date().isoformat()
        except ValueError:
            pass
    return None

def parse_num(text, money=False):
    t = text.replace(" ", "")
    if "," in t and "." in t:
        thousands = "." if t.rfind(",") > t.rfind(".") else ","
        t = t.replace(thousands, "")
    elif money and re.fullmatch(r"[+-]?[1-9]\d{0,2}(\.\d{3})+", t):
        t = t.replace(".", "")
    value = float(t.replace(",", "."))
    if not math.isfinite(value):
        raise ValueError
    return value

def signed(value, result):
    if value is None or result not in ("Win", "Loss"):
        return value
    return abs(value) if result == "Win" else -abs(value)

def fold(text):
    return (text or "").replace("İ", "i").replace("I", "i").replace("ı", "i").lower()

APP_NAME = "TradeLog"
BASE = Path.home() / "TradeJournal"
DATA = BASE / "data"
IMAGES = DATA / "screenshots"
DB = DATA / "trades.db"
DATA.mkdir(parents=True, exist_ok=True)
IMAGES.mkdir(parents=True, exist_ok=True)

THEMES = {
    "Lacivert": {'bg': '#0b1020', 'panel': '#121a2d', 'side': '#0e1628', 'fg': '#e8eefb', 'muted': '#8d9bb5', 'soft': '#aebbd2', 'btn': '#202d47', 'hover': '#304b75', 'acc': '#79a7ff', 'acc2': '#9bbcff', 'accfg': '#071126', 'input': '#0d1628'},
    "Siyah": {'bg': '#050505', 'panel': '#141414', 'side': '#0c0c0c', 'fg': '#f2f2f2', 'muted': '#999999', 'soft': '#c4c4c4', 'btn': '#242424', 'hover': '#3a3a3a', 'acc': '#79a7ff', 'acc2': '#9bbcff', 'accfg': '#071126', 'input': '#1d1d1d'},
    "Beyaz": {'bg': '#f4f6fa', 'panel': '#ffffff', 'side': '#e8ecf4', 'fg': '#141b2b', 'muted': '#5d6980', 'soft': '#33405a', 'btn': '#dde3ee', 'hover': '#c9d8f5', 'acc': '#2f6bdb', 'acc2': '#4a82ea', 'accfg': '#ffffff', 'input': '#eef1f7'},
}
SETTINGS = DATA / "settings.json"

FIELDS = [
    ("Tarih", "date"), ("Parite", "pair"), ("Seans", "session"),
    ("Yön", "direction"), ("Sonuç", "result"), ("Gerçekleşen R", "rr"),
    ("Kâr / Zarar ($)", "pnl"), ("Risk %", "risk"), ("Entry", "entry"), ("Stop Loss", "sl"),
    ("Take Profit", "tp"), ("HTF yönü", "bias"), ("Setup", "setup"),
    ("Konfirmasyon", "confirmation"), ("İşlem gerekçesi", "thesis"),
    ("Psikoloji", "mood"), ("Plan disiplini", "discipline"),
    ("Hata etiketi", "mistake"), ("İşlem sonrası değerlendirme", "review"),
]

class TradeJournal:
    def __init__(self, root):
        self.root = root
        self.root.title("TradeLog")
        self.s = max(1.0, root.winfo_fpixels("1i") / 96)
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight() - 80
        w, h = min(int(1180 * self.s), sw), min(int(760 * self.s), sh)
        root.geometry(f"{w}x{h}")
        root.minsize(min(int(920 * self.s), w), min(int(620 * self.s), h))
        try:
            root.iconbitmap(default=str(Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / "assets" / "tradelog.ico"))
        except Exception:
            pass
        root.report_callback_exception = lambda *e: messagebox.showerror("Hata", f"İşlem tamamlanamadı:\n{e[1]}")
        root.protocol("WM_DELETE_WINDOW", lambda: self.leave() and root.destroy())
        self.dirty = None
        try:
            self.theme = json.loads(SETTINGS.read_text(encoding="utf-8"))["theme"]
            self.c = THEMES[self.theme]
        except Exception:
            self.theme, self.c = "Lacivert", THEMES["Lacivert"]
        self.root.configure(bg=self.c["bg"])
        self.conn = sqlite3.connect(DB)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("""CREATE TABLE IF NOT EXISTS trades (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT, pair TEXT, session TEXT, direction TEXT, result TEXT,
            rr REAL, risk REAL, entry TEXT, sl TEXT, tp TEXT, bias TEXT,
            setup TEXT, confirmation TEXT, thesis TEXT, mood TEXT,
            discipline TEXT, mistake TEXT, review TEXT, screenshot TEXT
        )""")
        if "pnl" not in [r[1] for r in self.conn.execute("PRAGMA table_info(trades)")]:
            self.conn.execute("ALTER TABLE trades ADD COLUMN pnl REAL")
        if "fee" not in [r[1] for r in self.conn.execute("PRAGMA table_info(trades)")]:
            self.conn.execute("ALTER TABLE trades ADD COLUMN fee REAL")
        self.conn.commit()
        self.auto_backup()
        with self.conn:
            for r in self.conn.execute("SELECT id, date, result, rr FROM trades").fetchall():
                rr = self._finite_number(r["rr"])
                self.conn.execute("UPDATE trades SET date=?, rr=? WHERE id=?",
                                  (parse_date(r["date"]) or r["date"], signed(rr, r["result"]) if rr is not None else r["rr"], r["id"]))
        self.vars = {}
        self.build_style()
        self.build_shell()
        self.show_dashboard()

    def auto_backup(self):
        folder = DATA / "backups"
        folder.mkdir(exist_ok=True)
        target = folder / f"trades-{date.today().isoformat()}.db"
        if not target.exists():
            copy = sqlite3.connect(target)
            self.conn.backup(copy)
            copy.close()
        for old in sorted(folder.glob("trades-*.db"))[:-10]:
            old.unlink()

    def leave(self):
        """Kaydedilmemiş form varsa onay ister."""
        if self.dirty and self.dirty() and not messagebox.askyesno(
                "Kaydedilmedi", "Kaydedilmemiş değişiklikler silinsin mi?"):
            return False
        self.dirty = None
        return True

    def build_style(self):
        c = self.c
        st = ttk.Style()
        st.theme_use("clam")
        st.configure(".", font=("Segoe UI", 10), bordercolor=c["btn"], lightcolor=c["panel"], darkcolor=c["panel"])
        st.configure("TButton", padding=(16, 9), background=c["btn"], foreground=c["fg"], borderwidth=0, focuscolor=c["btn"])
        st.map("TButton", background=[("active", c["hover"])])
        st.configure("Accent.TButton", background=c["acc"], foreground=c["accfg"], font=("Segoe UI", 10, "bold"))
        st.map("Accent.TButton", background=[("active", c["acc2"])])
        st.configure("TEntry", fieldbackground=c["input"], foreground=c["fg"], insertcolor=c["fg"], insertwidth=2,
                     padding=8, lightcolor=c["input"], darkcolor=c["input"])
        st.map("TEntry", bordercolor=[("focus", c["acc"])])
        st.configure("Treeview", background=c["panel"], fieldbackground=c["panel"], foreground=c["fg"], rowheight=38, borderwidth=0)
        st.configure("Treeview.Heading", background=c["panel"], foreground=c["muted"], relief="flat",
                     padding=10, font=("Segoe UI", 9, "bold"))
        st.map("Treeview.Heading", background=[("active", c["btn"])])
        st.map("Treeview", background=[("selected", c["hover"])], foreground=[("selected", c["fg"])])
        st.configure("TCombobox", fieldbackground=c["input"], background=c["btn"], foreground=c["fg"],
                     arrowcolor=c["fg"], bordercolor=c["btn"], padding=6)
        st.map("TCombobox", fieldbackground=[("readonly", c["input"])], foreground=[("readonly", c["fg"])])
        for opt, key in (("background", "input"), ("foreground", "fg"), ("selectBackground", "hover"), ("selectForeground", "fg")):
            self.root.option_add(f"*TCombobox*Listbox.{opt}", c[key])
        st.configure("Vertical.TScrollbar", background=c["btn"], troughcolor=c["bg"], arrowcolor=c["muted"], borderwidth=0)

    def chips(self, parent, var, options):
        c = self.c
        frame = tk.Frame(parent, bg=c["panel"])
        buttons = {}
        def paint():
            for o, b in buttons.items():
                on = var.get() == o
                b.configure(bg=c["acc"] if on else c["btn"], fg=c["accfg"] if on else c["soft"])
        def pick(o):
            var.set(o)
            paint()
        for i, o in enumerate(options):
            b = tk.Button(frame, text=o, relief="flat", bd=0, cursor="hand2", padx=8, pady=6,
                          activebackground=c["hover"], activeforeground=c["fg"], command=lambda o=o: pick(o))
            b.grid(row=i // 3, column=i % 3, sticky="ew", padx=(0, 6), pady=(0, 6))
            buttons[o] = b
        frame.columnconfigure((0, 1, 2), weight=1, uniform="chip")
        paint()
        return frame

    def set_theme(self, name):
        self.theme, self.c = name, THEMES[name]
        SETTINGS.write_text(json.dumps({"theme": name}), encoding="utf-8")
        self.shell.destroy()
        self.root.configure(bg=self.c["bg"])
        self.build_style()
        self.build_shell()
        self.show_dashboard()

    def add_hover(self, button, key):
        state = {"step": 0, "target": 0, "job": None}
        def tick():
            state["job"] = None
            if state["step"] == state["target"]:
                return
            state["step"] += 1 if state["target"] > state["step"] else -1
            n = state["step"]
            a, b = self.c["btn" if self.active == key else "side"], self.c["hover"]
            button.configure(bg=self.mix(a, b, n / 12), padx=16 + n)
            state["job"] = button.after(15, tick)
        def go(target):
            state["target"] = target
            if state["job"] is None:
                tick()
        button.bind("<Enter>", lambda e: go(8))
        button.bind("<Leave>", lambda e: go(0))

    def mix(self, a, b, t):
        return "#" + "".join(f"{round(int(a[i:i+2],16)*(1-t)+int(b[i:i+2],16)*t):02x}" for i in (1,3,5))

    def set_active(self, key):
        self.active = key
        for k, (bar, button) in self.nav.items():
            on = k == key
            bar.configure(bg=self.c["acc" if on else "side"])
            button.configure(bg=self.c["btn" if on else "side"], fg=self.c["fg" if on else "soft"])

    def build_shell(self):
        c = self.c
        self.shell = tk.Frame(self.root, bg=c["bg"])
        self.shell.pack(fill="both", expand=True)
        side = tk.Frame(self.shell, bg=c["side"], width=int(220 * self.s))
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        tk.Label(side, text="TradeLog", bg=c["side"], fg=c["fg"],
                 font=("Segoe UI", 15, "bold")).pack(anchor="w", padx=20, pady=(26, 30))
        self.nav, self.active = {}, None
        for key, label, fn in [("dash", "▦  Genel Bakış", self.show_dashboard),
                               ("list", "☷  İşlemlerim", self.show_trades),
                               ("new", "＋  Yeni İşlem", self.new_trade)]:
            row = tk.Frame(side, bg=c["side"])
            row.pack(fill="x", padx=8, pady=3)
            bar = tk.Frame(row, bg=c["side"], width=3)
            bar.pack(side="left", fill="y")
            b = tk.Button(row, text=label, command=fn, anchor="w", relief="flat", bd=0, cursor="hand2",
                          bg=c["side"], fg=c["soft"], activebackground=c["hover"], activeforeground=c["fg"],
                          padx=16, pady=12)
            b.pack(side="left", fill="x", expand=True)
            self.nav[key] = (bar, b)
            self.add_hover(b, key)
        self.main = tk.Frame(self.shell, bg=c["bg"])
        self.main.pack(side="left", fill="both", expand=True, padx=28, pady=24)

    def clear(self):
        for w in self.main.winfo_children():
            w.destroy()

    def heading(self, title, subtitle=""):
        top = tk.Frame(self.main, bg=self.c["bg"])
        top.pack(fill="x", pady=(0, 20))
        tk.Label(top, text=title, bg=self.c["bg"], fg=self.c["fg"],
                 font=("Segoe UI", 23, "bold")).pack(anchor="w")
        if subtitle:
            tk.Label(top, text=subtitle, bg=self.c["bg"], fg=self.c["muted"]).pack(anchor="w", pady=(4, 0))

    def all_trades(self):
        return self.conn.execute("SELECT * FROM trades ORDER BY date DESC, id DESC").fetchall()

    def show_dashboard(self):
        if not self.leave():
            return
        self.clear()
        self.set_active("dash")
        c = self.c
        self.heading("Genel Bakış", "İstatistiklerim (kapanan işlemler)")
 
        pick = ttk.Combobox(self.main, values=list(THEMES), state="readonly", width=11)
        pick.set(self.theme)
        pick.place(relx=1.0, y=8, anchor="ne")
        pick.bind("<<ComboboxSelected>>", lambda e: self.set_theme(pick.get()))
        done = [r for r in self.all_trades() if r["result"] in ("Win", "Loss", "BE")]
        stats = self.calculate_statistics(done)
        net = stats["net_pnl"]
        metrics = [
            ("Kâr / Zarar ($)", stats["net_display"], stats["net_info"]),
            ("Win Rate (%)", stats["win_rate_display"], "Win Rate = Kazanan işlem / (Kazanan + Kaybeden) × 100. BE işlemleri paydaya dahil edilmez."),
            ("Ortalama R:R", stats["avg_rr_display"], "Kazanan işlemlerin ortalama gerçekleşen R değeri / kaybeden işlemlerin ortalama gerçekleşen R değeri. BE işlemleri hariçtir. Örneğin 2.00 : 1, ortalama kazancın ortalama kaybının 2 katı demektir."),
            ("Profit Factor", stats["profit_factor_display"], stats["pf_info"]),
            ("Toplam İşlem Sayısı", str(len(done)), "Sonucu girilmiş (Win, Loss, BE) işlem sayısı.")]
        cards = tk.Frame(self.main, bg=c["bg"])
        cards.pack(fill="x")
        for i, (title, value, info) in enumerate(metrics):
            box = tk.Frame(cards, bg=c["panel"], padx=22, pady=20, highlightthickness=1, highlightbackground=c["btn"])
            box.grid(row=i//2, column=i%2, columnspan=2 if i == 4 else 1, sticky="nsew", padx=(0, 12), pady=(0, 12))
            top = tk.Frame(box, bg=c["panel"])
            top.pack(fill="x")
            tk.Label(top, text=title, bg=c["panel"], fg=c["muted"]).pack(side="left")
            note = tk.Label(box, text=info, bg=c["panel"], fg=c["soft"], wraplength=int(330 * self.s), justify="left")
            def toggle(note=note):
                if note.winfo_ismapped():
                    note.pack_forget()
                else:
                    note.pack(anchor="w", pady=(8, 0))
            tk.Button(top, text="ⓘ", relief="flat", bd=0, cursor="hand2", bg=c["panel"], fg=c["acc"],
                      activebackground=c["panel"], activeforeground=c["acc2"], command=toggle).pack(side="right")
            color = ("#22a865" if net > 0 else "#e5534b" if net < 0 else c["fg"]) if i == 0 and net is not None else c["fg"]
            tk.Label(box, text=value, bg=c["panel"], fg=color, font=("Segoe UI", 26, "bold")).pack(anchor="w", pady=(6, 0))
        cards.columnconfigure((0, 1), weight=1, uniform="card")

    @staticmethod
    def _finite_number(value):
        """Return a finite float, or None for missing/invalid values."""
        if value is None or value == "":
            return None
        try:
            number = float(str(value).replace(",", "."))
        except (TypeError, ValueError):
            return None
        return number if math.isfinite(number) else None

    def _trade_pnl(self, trade):
        """Signed realized P/L. Win/Loss sign is normalized from the recorded outcome."""
        value = self._finite_number(trade["pnl"])
        if value is None:
            return None
        if trade["result"] == "Win":
            return abs(value)
        if trade["result"] == "Loss":
            return -abs(value)
        # For BE, preserve the entered realized amount (e.g. commissions can make it negative).
        return value

    def calculate_statistics(self, done):
        """Calculate dashboard statistics without mixing monetary P/L and R multiples."""
        wins = [r for r in done if r["result"] == "Win"]
        losses = [r for r in done if r["result"] == "Loss"]
        decisive = len(wins) + len(losses)

        # Win rate: BE is not a win or a loss, so it is excluded from the denominator.
        win_rate = (len(wins) / decisive * 100.0) if decisive else None

        # Average R:R uses realized R multiples only, not dollar P/L.
        win_rs = [abs(self._finite_number(r["rr"])) for r in wins
                  if self._finite_number(r["rr"]) is not None and abs(self._finite_number(r["rr"])) > 0]
        loss_rs = [abs(self._finite_number(r["rr"])) for r in losses
                   if self._finite_number(r["rr"]) is not None and abs(self._finite_number(r["rr"])) > 0]
        rr_complete = len(win_rs) == len(wins) and len(loss_rs) == len(losses)
        avg_rr = None
        if rr_complete and win_rs and loss_rs:
            avg_win_r = sum(win_rs) / len(win_rs)
            avg_loss_r = sum(loss_rs) / len(loss_rs)
            if avg_loss_r > 0:
                avg_rr = avg_win_r / avg_loss_r

        # P/L and Profit Factor are calculated only when every closed trade has recorded P/L.
        pnl_values = [self._trade_pnl(r) for r in done]
        pnl_complete = bool(done) and all(v is not None for v in pnl_values)
        if pnl_complete:
            net_pnl = sum(pnl_values)
            gross_profit = sum(v for v in pnl_values if v > 0)
            gross_loss = -sum(v for v in pnl_values if v < 0)
            if gross_loss > 0:
                profit_factor = gross_profit / gross_loss
                pf_display = f"{profit_factor:.2f}"
            elif gross_profit > 0:
                profit_factor = math.inf
                pf_display = "∞"
            else:
                profit_factor = None
                pf_display = "—"
            net_display = self.money(net_pnl)
            net_info = "Kapanan işlemlerin girilmiş gerçekleşen P/L değerlerinin toplamı. Win pozitif, Loss negatif kabul edilir; BE satırındaki girilen işaret korunur."
            pf_info = "Profit Factor = Brüt kâr / Brüt zarar. Gerçekleşen P/L tutarları kullanılır; BE işlemlerindeki komisyon/masraf kaynaklı net tutarlar da hesaba katılır. Zarar yok ve kâr varsa ∞ gösterilir. P/L eksikse hesaplanmaz."
        else:
            missing = sum(v is None for v in pnl_values)
            net_pnl = None
            profit_factor = None
            net_display = f"Eksik veri ({missing}/{len(done)})" if done else "—"
            pf_display = "Eksik veri" if done else "—"
            net_info = "Net Kâr/Zarar hesaplanmadı: kapanan işlemlerin bazılarında Kâr/Zarar ($) alanı boş veya geçersiz. Eksik tutarlar sıfır varsayılmaz."
            pf_info = "Profit Factor hesaplanmadı: tüm kapanan işlemlerde geçerli Kâr/Zarar ($) tutarı bulunmalı. R değerleriyle dolar P/L karıştırılmaz."

        return {
            "win_rate": win_rate,
            "win_rate_display": f"{win_rate:.2f}%" if win_rate is not None else "—",
            "avg_rr": avg_rr,
            "avg_rr_display": f"{avg_rr:.2f} : 1" if avg_rr is not None else "—",
            "net_pnl": net_pnl,
            "net_display": net_display,
            "net_info": net_info,
            "profit_factor": profit_factor,
            "profit_factor_display": pf_display,
            "pf_info": pf_info,
        }

    def net(self, r):
        return self._trade_pnl(r)

    def money(self, n):
        return f"{'+' if n > 0 else '-' if n < 0 else ''}${abs(n):,.2f}"

    def show_trades(self):
        if not self.leave():
            return
        self.clear()
        self.set_active("list")
        c = self.c
        self.heading("İşlemlerim", "Detayları açmak için bir işleme çift tıkla")
        tools = tk.Frame(self.main, bg=c["bg"])
        tools.pack(fill="x", pady=(0, 12))
        self.search_var = tk.StringVar()
        ent = ttk.Entry(tools, textvariable=self.search_var, width=32)
        ent.pack(side="left")
        ttk.Button(tools, text="Ara", command=self.refresh_tree).pack(side="left", padx=6)
        ent.bind("<Return>", lambda e: self.refresh_tree())
        row = tk.Frame(self.main, bg=c["bg"])
        row.pack(side="bottom", fill="x", pady=(12, 0))
        ttk.Button(row, text="Detay / Düzenle", style="Accent.TButton", command=lambda: self.open_selected(self.tree)).pack(side="left")
        ttk.Button(row, text="Bu işlemi yedekle", command=self.backup_selected).pack(side="left", padx=8)
        ttk.Button(row, text="Tümünü yedekle", command=self.backup_all).pack(side="left", padx=(0, 8))
        ttk.Button(row, text="Yedeği geri yükle", command=self.restore).pack(side="left", padx=(0, 8))
        ttk.Button(row, text="Sil", command=self.delete_selected).pack(side="left")
        self.selected = None
        self.tree = types.SimpleNamespace(selection=lambda: (str(self.selected),) if self.selected else ())
        self.cols = [("date", "Tarih", 100), ("pair", "Parite", 100), ("session", "Seans", 100), ("direction", "Yön", 70),
                     ("setup", "Setup", 160), ("result", "Sonuç", 90), ("rr", "R", 70), ("net", "Kâr/Zarar $", 120)]
        head = tk.Frame(self.main, bg=c["panel"])
        head.pack(fill="x", padx=(0, 16))
        for k, (_, label, w) in enumerate(self.cols):
            head.columnconfigure(k, minsize=int(w * self.s), weight=1 if k == 4 else 0)
            tk.Label(head, text=label.upper(), anchor="w", bg=c["panel"], fg=c["muted"], padx=12, pady=10,
                     font=("Segoe UI", 8, "bold")).grid(row=0, column=k, sticky="ew")
        tk.Frame(self.main, bg=c["hover"], height=1).pack(fill="x", padx=(0, 16))
        box = tk.Frame(self.main, bg=c["panel"])
        box.pack(fill="both", expand=True)
        canvas = tk.Canvas(box, bg=c["panel"], highlightthickness=0)
        scroll = ttk.Scrollbar(box, orient="vertical", command=canvas.yview)
        self.rows_frame = tk.Frame(canvas, bg=c["panel"])
        self.rows_frame.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        win = canvas.create_window((0, 0), window=self.rows_frame, anchor="nw")
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(win, width=e.width))
        canvas.configure(yscrollcommand=scroll.set)
        canvas.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        canvas.bind_all("<MouseWheel>", lambda e: canvas.yview_scroll(-1 if e.delta > 0 else 1, "units"))
        canvas.bind("<Destroy>", lambda e: canvas.unbind_all("<MouseWheel>"))
        self.refresh_tree()

    def refresh_tree(self):
        c = self.c
        q = fold(self.search_var.get())
        for w in self.rows_frame.winfo_children():
            w.destroy()
        self.row_items = {}
        green, red = "#22a865", "#e5534b"
        shown = 0
        for r in self.all_trades():
            if q and q not in fold(r["pair"]) and q not in fold(r["thesis"]):
                continue
            shown += 1
            net = self.net(r)
            pnl_text = self.money(net) if net is not None else "—"
            texts = [r["date"], r["pair"], r["session"], r["direction"], r["setup"], r["result"],
                     f'{float(r["rr"]):.2f}R' if self._finite_number(r["rr"]) is not None else "—", pnl_text]
            colors = {5: green if r["result"] == "Win" else red if r["result"] == "Loss" else c["fg"],
                      7: green if net is not None and net > 0 else red if net is not None and net < 0 else c["fg"]}
            line = tk.Frame(self.rows_frame, bg=c["panel"])
            line.pack(fill="x")
            labels = []
            for k, text in enumerate(texts):
                line.columnconfigure(k, minsize=int(self.cols[k][2] * self.s), weight=1 if k == 4 else 0)
                lab = tk.Label(line, text=text or "", anchor="w", bg=c["panel"], fg=colors.get(k, c["fg"]), padx=12, pady=11,
                               font=("Segoe UI", 10, "bold" if k in colors else "normal"))
                lab.grid(row=0, column=k, sticky="ew")
                labels.append(lab)
            tk.Frame(self.rows_frame, bg=c["btn"], height=1).pack(fill="x")
            item = {"line": line, "labels": labels, "step": 0, "target": 0, "job": None}
            self.row_items[r["id"]] = item
            for w in [line] + labels:
                w.bind("<Enter>", lambda e, i=r["id"]: self.row_hover(i, 6))
                w.bind("<Leave>", lambda e, i=r["id"]: self.row_hover(i, 0))
                w.bind("<Button-1>", lambda e, i=r["id"]: self.select_row(i))
                w.bind("<Double-1>", lambda e, i=r["id"]: (self.select_row(i), self.open_selected(self.tree)))
        if not shown:
            tk.Label(self.rows_frame, text="Gösterilecek işlem yok.", bg=c["panel"], fg=c["muted"], pady=24).pack()

    def paint_row(self, trade_id):
        item = self.row_items.get(trade_id)
        if not item:
            return
        c = self.c
        color = c["hover"] if trade_id == self.selected else self.mix(c["panel"], c["btn"], item["step"] / 6)
        item["line"].configure(bg=color)
        for lab in item["labels"]:
            lab.configure(bg=color)

    def row_hover(self, trade_id, target):
        item = self.row_items.get(trade_id)
        if not item:
            return
        item["target"] = target
        if item["job"] is None:
            self.row_tick(trade_id)

    def row_tick(self, trade_id):
        item = self.row_items.get(trade_id)
        if not item or not item["line"].winfo_exists():
            return
        item["job"] = None
        if item["step"] != item["target"]:
            item["step"] += 1 if item["target"] > item["step"] else -1
            self.paint_row(trade_id)
            item["job"] = item["line"].after(18, self.row_tick, trade_id)

    def select_row(self, trade_id):
        old, self.selected = self.selected, trade_id
        self.paint_row(old)
        self.paint_row(trade_id)

    def open_selected(self, tree):
        sel = tree.selection()
        if not sel:
            return
        self.edit_trade(int(sel[0]))

    def delete_selected(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Bilgi", "Önce bir işlem seç.")
            return
        if messagebox.askyesno("İşlemi sil", "Seçili işlem kalıcı olarak silinsin mi?"):
            self.conn.execute("DELETE FROM trades WHERE id=?", (int(sel[0]),))
            self.conn.commit()
            self.selected = None
            self.refresh_tree()

    def new_trade(self):
        if self.leave():
            self.trade_form()

    def edit_trade(self, trade_id):
        row = self.conn.execute("SELECT * FROM trades WHERE id=?", (trade_id,)).fetchone()
        if row:
            self.trade_form(dict(row))

    def trade_form(self, existing=None):
        self.clear()
        self.set_active("list" if existing else "new")
        self.heading("İşlemi düzenle" if existing else "Yeni işlem", "İşlem planını, sonucunu ve psikolojini kaydet")
        canvas = tk.Canvas(self.main, bg=self.c["bg"], highlightthickness=0)
        scroll = ttk.Scrollbar(self.main, orient="vertical", command=canvas.yview)
        inner = tk.Frame(canvas, bg=self.c["bg"])
        inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        win = canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(win, width=e.width))
        canvas.configure(yscrollcommand=scroll.set)
        canvas.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        canvas.bind("<Destroy>", lambda e: canvas.unbind_all("<MouseWheel>"))
        def wheel(e):
            # Açık seçenek listesi varsa kapat, sayfa normal kaysın
            for cb in self.combos:
                try:
                    self.root.tk.call("ttk::combobox::Unpost", str(cb))
                except Exception:
                    pass
            canvas.yview_scroll(-1 if e.delta > 0 else 1, "units")
        canvas.bind_all("<MouseWheel>", wheel)
        self.root.unbind_class("TCombobox", "<MouseWheel>")
        values = existing or {}
        self.vars = {}
        self.combos = []
        choices = {
            "session":["London","New York","Asia","Diğer"], "direction":["Buy","Sell"],
            "result":["Win","Loss","BE"], "bias":["Bullish","Bearish","Range"],
            "setup":["FVG","Order Block","Liquidity Sweep","Break of Structure","Breaker","Silver Bullet","Judas Swing","Diğer"],
            "mood":["Sakin","Sabırsız","FOMO","Öfkeli","Yorgun","Kararsız"],
            "discipline":["Evet","Kısmen","Hayır"],
            "mistake":["Yok","Erken giriş","Geç giriş","FOMO","Revenge trading","Stop taşıma","Plansız işlem","Erken çıkış","Diğer"]
        }
        labels = dict((v,k) for k,v in FIELDS)
        for idx, (label, key) in enumerate(FIELDS):
            row = idx // 2 + 1
            col = idx % 2
            cell = tk.Frame(inner, bg=self.c["panel"], padx=12, pady=9)
            cell.grid(row=row, column=col, sticky="nsew", padx=(0, 10), pady=(0, 10))
            tk.Label(cell, text=label, bg=self.c["panel"], fg=self.c["muted"]).pack(anchor="w", pady=(0, 5))
            var = tk.StringVar(value=str(values[key] if values.get(key) is not None else date.today().isoformat() if key=="date" and not existing else ""))
            if key in ("pnl", "rr", "risk"):
                var.set(var.get().replace(".", ","))
            self.vars[key] = var
            if key in choices:
                widget = ttk.Combobox(cell, textvariable=var, values=choices[key], state="readonly")
                self.combos.append(widget)
            elif key in ("thesis", "review"):
                widget = tk.Text(cell, height=4, bg=self.c["input"], fg=self.c["fg"], insertbackground=self.c["fg"],
                                 relief="flat", wrap="word", font=("Segoe UI", 10))
                widget.insert("1.0", values.get(key, "") or "")
                self.vars[key] = widget
            else:
                widget = ttk.Entry(cell, textvariable=var)
            widget.pack(fill="x")
        inner.columnconfigure(0, weight=1)
        inner.columnconfigure(1, weight=1)
        image_row = tk.Frame(inner, bg=self.c["panel"], padx=12, pady=12)
        image_row.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0,10))
        self.images = [p for p in (values.get("screenshot") or "").split("|") if p]
        tk.Label(image_row, text="Grafik ekran görüntüleri", bg=self.c["panel"], fg=self.c["muted"]).pack(anchor="w")
        ttk.Button(image_row, text="＋ Görsel ekle", command=self.choose_image).pack(anchor="w", pady=8)
        self.gallery = tk.Frame(image_row, bg=self.c["panel"])
        self.gallery.pack(fill="x")
        self.show_gallery()
        def state():
            return ([w.get("1.0", "end-1c") if isinstance(w, tk.Text) else w.get() for w in self.vars.values()], list(self.images))
        initial = state()
        self.dirty = lambda: state() != initial
        buttons = tk.Frame(inner, bg=self.c["bg"])
        buttons.grid(row=(len(FIELDS)+1)//2+1, column=0, columnspan=2, sticky="w", pady=8)
        ttk.Button(buttons, text="Kaydet", style="Accent.TButton",
                   command=lambda: self.save_trade(values.get("id"))).pack(side="left")
        ttk.Button(buttons, text="İptal", command=self.show_trades).pack(side="left", padx=8)

    def load_photo(self, path, size):
        if Image:
            with Image.open(path) as im:
                im.thumbnail(size)
                return ImageTk.PhotoImage(im.copy())
        photo = tk.PhotoImage(file=path)
        factor = max(1, -(-photo.width() // size[0]), -(-photo.height() // size[1]))
        return photo.subsample(factor)

    def show_gallery(self):
        for w in self.gallery.winfo_children():
            w.destroy()
        self.thumbs = []
        if not self.images:
            tk.Label(self.gallery, text="Henüz görsel yok.", bg=self.c["panel"], fg=self.c["muted"]).pack(anchor="w")
        for i, path in enumerate(self.images):
            cell = tk.Frame(self.gallery, bg=self.c["panel"])
            cell.grid(row=i // 3, column=i % 3, padx=(0, 10), pady=(0, 10), sticky="n")
            try:
                photo = self.load_photo(path, (230, 140))
                self.thumbs.append(photo)
                lab = tk.Label(cell, image=photo, bg=self.c["panel"], cursor="hand2")
                lab.bind("<Button-1>", lambda e, p=path: self.open_large(p))
            except Exception:
                lab = tk.Label(cell, text="Görsel açılamadı", bg=self.c["panel"], fg=self.c["muted"], width=24, height=6)
            lab.pack()
            tk.Button(cell, text="✕ Kaldır", relief="flat", bd=0, cursor="hand2", bg=self.c["btn"], fg=self.c["soft"],
                      activebackground=self.c["hover"], activeforeground=self.c["fg"],
                      command=lambda i=i: self.remove_image(i)).pack(fill="x", pady=(4, 0))

    def remove_image(self, i):
        del self.images[i]
        self.show_gallery()

    def open_large(self, path):
        win = tk.Toplevel(self.root, bg=self.c["bg"])
        win.title("Grafik görseli")
        size = (int(win.winfo_screenwidth()*0.9), int(win.winfo_screenheight()*0.85))
        photo = self.load_photo(path, size)
        label = tk.Label(win, image=photo, bg=self.c["bg"])
        label.image = photo
        label.pack()
        win.bind("<Escape>", lambda e: win.destroy())

    def choose_image(self):
        files = filedialog.askopenfilenames(title="Grafik görsellerini seç",
             filetypes=[("Görseller", "*.png *.jpg *.jpeg *.webp *.bmp"), ("Tüm dosyalar", "*.*")])
        for p in files:
            src = Path(p)
            target = IMAGES / src.name
            if src.resolve() != target.resolve():
                n = 1
                while target.exists():
                    target = IMAGES / f"{src.stem}_{n}{src.suffix}"; n += 1
                shutil.copy2(src, target)
            if str(target) not in self.images:
                self.images.append(str(target))
        self.show_gallery()

    def save_trade(self, trade_id=None):
        data = {}
        for key, widget in self.vars.items():
            data[key] = widget.get("1.0", "end-1c").strip() if isinstance(widget, tk.Text) else widget.get().strip()
        if not data["date"] or not data["pair"] or (data["result"] and not data["rr"]):
            messagebox.showerror("Eksik bilgi", "Tarih ve parite zorunlu. Sonuç seçtiysen gerçekleşen R de gerekli.")
            return
        data["date"] = parse_date(data["date"])
        if not data["date"]:
            messagebox.showerror("Hatalı tarih", "Tarihi GG.AA.YYYY veya YYYY-AA-GG biçiminde gir.")
            return
        try:
            for key in ("rr", "risk", "pnl"):
                data[key] = parse_num(data[key], key == "pnl") if data[key] else None
        except ValueError:
            messagebox.showerror("Hatalı değer", "R, Kâr/Zarar ve Risk alanlarına geçerli bir sayı gir.")
            return
        if data["result"] in ("Win", "Loss") and data["rr"] == 0:
            messagebox.showerror("Geçersiz R", "Win veya Loss işleminin R değeri sıfır olamaz.")
            return
        for key in ("rr", "pnl"):
            data[key] = signed(data[key], data["result"])
        data["screenshot"] = "|".join(self.images)
        keys = [k for _, k in FIELDS] + ["screenshot"]
        if trade_id:
            sql = "UPDATE trades SET " + ",".join(f"{k}=?" for k in keys) + " WHERE id=?"
            self.conn.execute(sql, [data.get(k, "") for k in keys] + [trade_id])
        else:
            sql = "INSERT INTO trades (" + ",".join(keys) + ") VALUES (" + ",".join("?" for _ in keys) + ")"
            self.conn.execute(sql, [data.get(k, "") for k in keys])
        self.conn.commit()
        self.dirty = None
        messagebox.showinfo("Kaydedildi", "İşlem kaydın yerel veritabanına kaydedildi.")
        self.show_trades()

    def write_backup(self, path, rows):
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            out = []
            for r in rows:
                d = dict(r)
                names = []
                for i, p in enumerate(x for x in (d.get("screenshot") or "").split("|") if x):
                    if Path(p).is_file():
                        names.append(f'images/{d["id"]}_{i}_{Path(p).name}')
                        z.write(p, names[-1])
                d["screenshot"] = "|".join(names)
                out.append(d)
            z.writestr("trades.json", json.dumps(out, ensure_ascii=False, indent=2))

    def read_backup(self, path):
        keys = [k for _, k in FIELDS]
        sig = lambda d: tuple("" if d.get(k) is None else str(d.get(k)) for k in keys)
        have = [sig(dict(r)) for r in self.all_trades()]
        added = 0
        with zipfile.ZipFile(path) as z, self.conn:
            for d in json.loads(z.read("trades.json").decode("utf-8")):
                d["date"] = parse_date(d.get("date")) or d.get("date")
                if d.get("rr") is not None:
                    d["rr"] = signed(self._finite_number(d["rr"]), d.get("result"))
                if sig(d) in have:
                    have.remove(sig(d))
                    continue
                paths = []
                for name in (x for x in (d.get("screenshot") or "").split("|") if x):
                    src = Path(name)
                    target, n = IMAGES / src.name, 1
                    while target.exists():
                        target, n = IMAGES / f"{src.stem}_{n}{src.suffix}", n + 1
                    target.write_bytes(z.read(name))
                    paths.append(str(target))
                shot = "|".join(paths)
                cols = keys + ["screenshot"]
                self.conn.execute(f'INSERT INTO trades ({",".join(cols)}) VALUES ({",".join("?" * len(cols))})',
                                  [d.get(k) for k in keys] + [shot])
                added += 1
        return added

    def save_backup(self, rows, name):
        p = filedialog.asksaveasfilename(defaultextension=".zip", initialfile=name, filetypes=[("Yedek", "*.zip")])
        if p:
            self.write_backup(p, rows)
            messagebox.showinfo("Tamamlandı", f"{len(rows)} işlem yedeklendi.")

    def backup_all(self):
        self.save_backup(self.all_trades(), f"trade-yedek-{date.today()}.zip")

    def backup_selected(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("Bilgi", "Önce bir işlem seç.")
            return
        row = self.conn.execute("SELECT * FROM trades WHERE id=?", (int(sel[0]),)).fetchone()
        self.save_backup([row], f'islem-{row["pair"]}-{row["date"]}.zip'.replace("/", "-"))

    def restore(self):
        p = filedialog.askopenfilename(title="Yedek dosyasını seç", filetypes=[("Yedek", "*.zip")])
        if not p:
            return
        try:
            added = self.read_backup(p)
        except Exception:
            messagebox.showerror("Hata", "Bu dosya geçerli bir yedek değil.")
            return
        self.show_dashboard()
        messagebox.showinfo("Tamamlandı", f"{added} işlem eklendi.")

if __name__ == "__main__":
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    root = tk.Tk()
    app = TradeJournal(root)
    root.mainloop()
