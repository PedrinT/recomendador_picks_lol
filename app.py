"""Interface gráfica do recomendador de picks.

Abra com:  python app.py
(ou dê dois cliques em "Abrir recomendador.bat")
"""
import queue
import threading
import tkinter as tk
from tkinter import messagebox, ttk

import config
from config import POSITION_NAMES, POSITIONS

# ---------------- cores ----------------
BG = "#10141c"
PANEL = "#181e2a"
FIELD = "#202838"
HOVER = "#3a4660"
FG = "#e6e9ef"
MUTED = "#8a93a6"
ACCENT = "#c8a046"
GOOD = "#5cc98b"
BAD = "#e0646a"

ELOS = {
    "Desafiante + Grão-Mestre": ["challenger", "grandmaster"],
    "Desafiante + Grão-Mestre + Mestre": ["challenger", "grandmaster", "master"],
}

ROLE_SHORT = {"TOP": "Topo", "JUNGLE": "Selva", "MIDDLE": "Meio", "BOTTOM": "Atirador", "UTILITY": "Suporte"}

ICON_BIG = 60     # tamanho na grade (ícones do Data Dragon têm 120px)
ICON_SMALL = 30   # tamanho nas tabelas


def fmt_pp(x: float) -> str:
    return f"{x*100:+.1f}"


# ======================================================================
# Ícones e componentes reutilizáveis
# ======================================================================
class Icons:
    """Carrega e guarda os ícones em memória (só na thread da interface)."""

    FACTORS = {ICON_BIG: 2, ICON_SMALL: 4}

    def __init__(self, champs):
        self.champs = champs
        self.cache: dict[tuple[int, int], tk.PhotoImage] = {}
        self.placeholders: dict[int, tk.PhotoImage] = {}

    def placeholder(self, size):
        if size not in self.placeholders:
            img = tk.PhotoImage(width=size, height=size)
            img.put(FIELD, to=(0, 0, size, size))
            self.placeholders[size] = img
        return self.placeholders[size]

    def get(self, cid, size=ICON_BIG):
        key = (cid, size)
        if key in self.cache:
            return self.cache[key]
        path = self.champs.icon_path(cid)
        if not path.exists():
            return self.placeholder(size)
        try:
            img = tk.PhotoImage(file=str(path))
            factor = max(1, img.width() // size)
            if factor > 1:
                img = img.subsample(factor)
        except tk.TclError:
            return self.placeholder(size)
        self.cache[key] = img
        return img


class ScrollGrid(tk.Frame):
    """Grade com rolagem que se reorganiza conforme a largura da janela."""

    def __init__(self, parent, tile_width, bg=BG):
        super().__init__(parent, bg=bg)
        self.tile_width = tile_width
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, borderwidth=0)
        self.vsb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.vsb.set)
        self.vsb.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner = tk.Frame(self.canvas, bg=bg)
        self.window = self.canvas.create_window(0, 0, window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", self._on_resize)
        self.items: list[tk.Widget] = []
        self.cols = 0
        self.empty_lbl = tk.Label(self.inner, text="", bg=bg, fg=MUTED, font=("Segoe UI", 10))

    def scroll_wheel(self, steps):
        if self.canvas.yview() != (0.0, 1.0):
            self.canvas.yview_scroll(steps, "units")

    def _on_resize(self, event):
        self.canvas.itemconfigure(self.window, width=event.width)
        cols = max(1, event.width // self.tile_width)
        if cols != self.cols:
            self.cols = cols
            self._layout()

    def set_items(self, widgets, empty_text="", reset_scroll=False):
        keep = set(map(id, widgets))
        for w in self.items:
            if id(w) not in keep:
                w.grid_forget()
        self.items = list(widgets)
        if not self.items and empty_text:
            self.empty_lbl.config(text=empty_text)
            self.empty_lbl.grid(row=0, column=0, columnspan=max(1, self.cols), sticky="w", padx=8, pady=8)
        else:
            self.empty_lbl.grid_forget()
        self._layout()
        if reset_scroll:
            self.canvas.yview_moveto(0)

    def _layout(self):
        cols = max(1, self.cols)
        for i, w in enumerate(self.items):
            w.grid(row=i // cols, column=i % cols, padx=3, pady=3, sticky="n")


class Tile(tk.Frame):
    """Quadradinho com a foto e o nome do campeão, como na seleção do jogo."""

    def __init__(self, parent, app, cid, size=ICON_BIG, on_click=None, show_name=True):
        super().__init__(parent, bg=PANEL, highlightthickness=2, highlightbackground=PANEL,
                         cursor="hand2" if on_click else "")
        self.app, self.cid, self.size = app, cid, size
        self.selected = False
        self.img = tk.Label(self, image=app.icons.get(cid, size), bg=PANEL, bd=0)
        self.img.pack(padx=2, pady=(2, 0 if show_name else 2))
        widgets = [self, self.img]
        if show_name:
            name = app.champs.name(cid)
            limit = 10 if size >= ICON_BIG else 7
            short = name if len(name) <= limit else name[: limit - 1] + "…"
            self.name = tk.Label(self, text=short, bg=PANEL, fg=FG,
                                 font=("Segoe UI", 8 if size >= ICON_BIG else 7))
            self.name.pack(fill="x", pady=(0, 2))
            widgets.append(self.name)
        else:
            self.name = None
        if on_click:
            for w in widgets:
                w.bind("<Button-1>", lambda e: on_click(cid))
                w.bind("<Enter>", lambda e: self._hover(True))
                w.bind("<Leave>", lambda e: self._hover(False))

    def _hover(self, on):
        if not self.selected:
            self.configure(highlightbackground=HOVER if on else PANEL)

    def set_selected(self, selected):
        self.selected = selected
        self.configure(highlightbackground=ACCENT if selected else PANEL)
        if self.name:
            self.name.configure(fg=ACCENT if selected else FG)

    def refresh_image(self):
        self.img.configure(image=self.app.icons.get(self.cid, self.size))


class IconStrip(tk.Frame):
    """Fileira de ícones pequenos (aliados, inimigos, bans)."""

    def __init__(self, parent, app, bg=PANEL):
        super().__init__(parent, bg=bg)
        self.app, self.bg = app, bg
        self.cids: list[int] = []

    def set(self, cids):
        self.cids = list(cids)
        for w in self.winfo_children():
            w.destroy()
        if not self.cids:
            tk.Label(self, text="-", bg=self.bg, fg=MUTED).pack(side="left")
        for c in self.cids:
            Tile(self, self.app, c, size=ICON_SMALL).pack(side="left", padx=2)

    def refresh_images(self):
        self.set(self.cids)


# ======================================================================
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Recomendador de Picks")
        self.geometry("1000x700")
        self.minsize(760, 540)
        self.configure(bg=BG)
        self._style()

        from champions import load_champions
        self.champs = load_champions()
        self.icons = Icons(self.champs)
        self.model = None
        self.load_model(silent=True)
        self.ui_queue: queue.Queue = queue.Queue()
        self._icons_pending = False

        # faixa de atualização (aparece só quando há versão nova)
        self.update_bar = ttk.Frame(self, style="Panel.TFrame")
        self.update_lbl = ttk.Label(self.update_bar, text="", style="Panel.TLabel")
        self.update_lbl.pack(side="left", padx=12, pady=6)
        self.update_btn = ttk.Button(self.update_bar, text="Atualizar agora", style="Accent.TButton",
                                     command=self.do_update)
        self.update_btn.pack(side="right", padx=8, pady=4)

        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=10, pady=10)
        self.notebook = nb
        self.live_tab = LiveTab(nb, self)
        self.pool_tab = PoolTab(nb, self)
        self.data_tab = DataTab(nb, self)
        nb.add(self.live_tab, text="  Ao vivo  ")
        nb.add(self.pool_tab, text="  Minha lista  ")
        nb.add(self.data_tab, text="  Dados  ")

        # rolagem com a roda do mouse em qualquer grade sob o cursor
        self.bind_all("<MouseWheel>", self._on_wheel)
        self.bind_all("<Button-4>", self._on_wheel)
        self.bind_all("<Button-5>", self._on_wheel)

        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.after(100, self._run_ui_queue)
        self.after(1500, self.check_update)
        self.after(200, self.start_icon_download)

    def call_in_ui(self, fn):
        """Agenda fn para rodar na thread da interface (seguro de chamar de qualquer thread)."""
        self.ui_queue.put(fn)

    def _run_ui_queue(self):
        try:
            while True:
                self.ui_queue.get_nowait()()
        except queue.Empty:
            pass
        self.after(50, self._run_ui_queue)

    def _on_wheel(self, event):
        w = self.winfo_containing(event.x_root, event.y_root)
        while w is not None and not hasattr(w, "scroll_wheel"):
            w = w.master
        if w is None:
            return
        if getattr(event, "num", None) == 4:
            steps = -3
        elif getattr(event, "num", None) == 5:
            steps = 3
        else:
            steps = -3 if event.delta > 0 else 3
        w.scroll_wheel(steps)

    # ---------- ícones ----------
    def start_icon_download(self):
        def on_each(cid):
            self.call_in_ui(lambda: self.icon_ready(cid))
        threading.Thread(target=self.champs.download_icons, kwargs={"on_each": on_each}, daemon=True).start()

    def icon_ready(self, cid):
        self.pool_tab.icon_ready(cid)
        if not self._icons_pending:  # agrupa várias atualizações numa só
            self._icons_pending = True
            self.after(400, self._flush_icons)

    def _flush_icons(self):
        self._icons_pending = False
        self.live_tab.refresh_icons()

    def _style(self):
        s = ttk.Style(self)
        s.theme_use("clam")
        s.configure(".", background=BG, foreground=FG, fieldbackground=FIELD,
                    bordercolor=PANEL, font=("Segoe UI", 10))
        s.configure("TFrame", background=BG)
        s.configure("Panel.TFrame", background=PANEL)
        s.configure("TLabel", background=BG, foreground=FG)
        s.configure("Panel.TLabel", background=PANEL, foreground=FG)
        s.configure("Muted.TLabel", background=BG, foreground=MUTED)
        s.configure("PanelMuted.TLabel", background=PANEL, foreground=MUTED)
        s.configure("Title.TLabel", background=BG, foreground=ACCENT, font=("Segoe UI", 13, "bold"))
        s.configure("PanelTitle.TLabel", background=PANEL, foreground=ACCENT, font=("Segoe UI", 15, "bold"))
        s.configure("Big.TLabel", background=PANEL, foreground=GOOD, font=("Segoe UI", 20, "bold"))
        s.configure("TNotebook", background=BG, borderwidth=0)
        s.configure("TNotebook.Tab", background=PANEL, foreground=MUTED, padding=(12, 6))
        s.map("TNotebook.Tab", background=[("selected", FIELD)], foreground=[("selected", ACCENT)])
        s.configure("TButton", background=FIELD, foreground=FG, borderwidth=0, padding=(10, 6))
        s.map("TButton", background=[("active", HOVER), ("disabled", PANEL)],
              foreground=[("disabled", MUTED)])
        s.configure("Accent.TButton", background=ACCENT, foreground="#141414")
        s.map("Accent.TButton", background=[("active", "#ddb75a")])
        s.configure("Role.TButton", padding=(14, 6))
        s.configure("RoleOn.TButton", background=ACCENT, foreground="#141414", padding=(14, 6))
        s.map("RoleOn.TButton", background=[("active", "#ddb75a")])
        s.configure("Chip.TButton", padding=(6, 3), font=("Segoe UI", 9), width=-9)
        s.configure("ChipOn.TButton", background=ACCENT, foreground="#141414", padding=(6, 3), width=-9,
                    font=("Segoe UI", 9))
        s.map("ChipOn.TButton", background=[("active", "#ddb75a")])
        s.configure("TCheckbutton", background=BG, foreground=FG)
        s.map("TCheckbutton", background=[("active", BG)], foreground=[("disabled", MUTED)])
        s.configure("TCombobox", fieldbackground=FIELD, background=FIELD, foreground=FG,
                    arrowcolor=FG, bordercolor=FIELD, lightcolor=FIELD, darkcolor=FIELD)
        s.map("TCombobox", fieldbackground=[("readonly", FIELD)], foreground=[("readonly", FG)],
              selectbackground=[("readonly", FIELD)], selectforeground=[("readonly", FG)],
              background=[("active", HOVER), ("readonly", FIELD)])
        self.option_add("*TCombobox*Listbox.background", FIELD)
        self.option_add("*TCombobox*Listbox.foreground", FG)
        self.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
        self.option_add("*TCombobox*Listbox.selectForeground", "#141414")
        s.configure("Vertical.TScrollbar", background=FIELD, troughcolor=PANEL, bordercolor=PANEL,
                    arrowcolor=MUTED, lightcolor=FIELD, darkcolor=FIELD)
        s.map("Vertical.TScrollbar", background=[("active", HOVER)])
        s.configure("TEntry", fieldbackground=FIELD, foreground=FG, insertcolor=FG,
                    bordercolor=FIELD, lightcolor=FIELD, darkcolor=FIELD)
        s.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=FG,
                    rowheight=36, borderwidth=0)
        s.configure("Treeview.Heading", background=FIELD, foreground=MUTED, borderwidth=0)
        s.map("Treeview", background=[("selected", HOVER)])

    def load_model(self, silent=False) -> bool:
        from recommender import Recommender
        from stats import load_stats
        try:
            self.model = Recommender(load_stats())
            return True
        except FileNotFoundError:
            self.model = None
            if not silent:
                messagebox.showwarning("Sem estatísticas", "Colete partidas e calcule as estatísticas na aba Dados.")
            return False

    # ---------- atualização ----------
    def check_update(self):
        def run():
            try:
                from updater import check
                has, _sha, msg = check()
                if has:
                    self.call_in_ui(lambda: self.show_update_bar(msg))
            except Exception:
                pass  # sem internet ou GitHub fora: tenta de novo na próxima abertura
        threading.Thread(target=run, daemon=True).start()

    def show_update_bar(self, msg):
        self.update_lbl.config(text=f"Nova versão disponível: {msg}")
        self.update_bar.pack(fill="x", padx=10, pady=(10, 0), before=self.notebook)

    def do_update(self):
        self.update_btn.configure(state="disabled", text="Atualizando...")

        def run():
            try:
                from updater import update
                changed = update(log=self.data_tab.log)
                self.call_in_ui(lambda: self.after_update(changed, None))
            except Exception as e:
                err = str(e)
                self.call_in_ui(lambda: self.after_update(False, err))
        threading.Thread(target=run, daemon=True).start()

    def after_update(self, changed, error):
        if error:
            self.update_btn.configure(state="normal", text="Atualizar agora")
            messagebox.showerror("Erro ao atualizar", error)
            return
        self.update_bar.pack_forget()
        if changed and messagebox.askyesno("Atualizado", "Atualização instalada. Reabrir o app agora?"):
            import subprocess
            import sys
            subprocess.Popen([sys.executable, str(config.BASE_DIR / "app.py")], cwd=str(config.BASE_DIR))
            self.on_close()

    def on_close(self):
        self.live_tab.stop()
        self.data_tab.stop_flag.set()
        self.destroy()


# ======================================================================
class LiveTab(ttk.Frame):
    def __init__(self, parent, app: App):
        super().__init__(parent)
        self.app = app
        self.q: queue.Queue = queue.Queue()
        self.running = threading.Event()
        self.last_key = None
        self.last_draft = None
        self.recs = []

        top = ttk.Frame(self)
        top.pack(fill="x", padx=14, pady=(12, 6))
        self.status = ttk.Label(top, text="Procurando o cliente do LoL...", style="Title.TLabel")
        self.status.pack(side="left")

        opts = ttk.Frame(top)
        opts.pack(side="right")
        ttk.Label(opts, text="Rota:", style="Muted.TLabel").pack(side="left", padx=(0, 4))
        self.rota_var = tk.StringVar(value="Automática")
        rota = ttk.Combobox(opts, textvariable=self.rota_var, state="readonly", width=11,
                            values=["Automática"] + [ROLE_SHORT[p] for p in POSITIONS])
        rota.pack(side="left", padx=(0, 12))
        rota.bind("<<ComboboxSelected>>", lambda e: self.refresh(force=True))
        self.todos_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(opts, text="Ignorar minha lista", variable=self.todos_var,
                        command=lambda: self.refresh(force=True)).pack(side="left")

        # linha do topo: draft à esquerda, melhor escolha à direita
        head = ttk.Frame(self)
        head.pack(fill="x", padx=14, pady=6)
        draft = tk.Frame(head, bg=PANEL)
        draft.pack(side="left", fill="both", expand=True)
        self.strip_allies = self._draft_row(draft, "Aliados")
        self.strip_enemies = self._draft_row(draft, "Inimigos")
        self.strip_bans = self._draft_row(draft, "Banidos")

        best = tk.Frame(head, bg=PANEL, width=300)
        best.pack(side="right", fill="y", padx=(8, 0))
        best.pack_propagate(False)
        ttk.Label(best, text="MELHOR ESCOLHA", style="PanelMuted.TLabel",
                  font=("Segoe UI", 8, "bold")).pack(anchor="w", padx=12, pady=(8, 0))
        row = tk.Frame(best, bg=PANEL)
        row.pack(fill="x", padx=12, pady=6)
        self.best_img = tk.Label(row, image=app.icons.placeholder(ICON_BIG), bg=PANEL, bd=0)
        self.best_img.pack(side="left")
        txt = tk.Frame(row, bg=PANEL)
        txt.pack(side="left", padx=10)
        self.best_name = ttk.Label(txt, text="-", style="PanelTitle.TLabel")
        self.best_name.pack(anchor="w")
        self.best_wr = ttk.Label(txt, text="", style="Big.TLabel")
        self.best_wr.pack(anchor="w")
        self.best_cid = None

        self.title_lbl = ttk.Label(self, text="Entre numa seleção de campeões que as sugestões aparecem aqui.",
                                   style="Muted.TLabel")
        self.title_lbl.pack(anchor="w", padx=14, pady=(8, 2))

        cols = ("pos", "wr", "base", "rota", "inim", "aliad", "jogos")
        heads = ("#", "WR est.", "Base", "Rota", "Inimigos", "Aliados", "Jogos")
        widths = (36, 80, 70, 70, 80, 80, 90)
        tree_frame = ttk.Frame(self)
        tree_frame.pack(fill="both", expand=True, padx=14)
        self.tree = ttk.Treeview(tree_frame, columns=cols, show="tree headings", selectmode="browse")
        self.tree.heading("#0", text="Campeão", anchor="w")
        self.tree.column("#0", width=200, anchor="w", stretch=True)
        for c, h, w in zip(cols, heads, widths):
            self.tree.heading(c, text=h, anchor="center")
            self.tree.column(c, width=w, anchor="center", stretch=False)
        self.tree.tag_configure("best", foreground=GOOD)
        self.tree.tag_configure("few", foreground=MUTED)
        self.tree.pack(side="left", fill="both", expand=True)
        sb = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        sb.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.bind("<<TreeviewSelect>>", self.show_why)

        self.why = ttk.Label(self, text="", style="Muted.TLabel", wraplength=900, justify="left")
        self.why.pack(anchor="w", padx=14, pady=(6, 2))
        self.unavail = ttk.Label(self, text="", style="Muted.TLabel", wraplength=900, justify="left")
        self.unavail.pack(anchor="w", padx=14, pady=(0, 10))
        self.bind("<Configure>", lambda e: (self.why.configure(wraplength=max(300, e.width - 40)),
                                            self.unavail.configure(wraplength=max(300, e.width - 40))))
        self.start()

    def _draft_row(self, parent, label):
        row = tk.Frame(parent, bg=PANEL)
        row.pack(fill="x", padx=12, pady=4)
        tk.Label(row, text=f"{label}:", width=9, anchor="w", bg=PANEL, fg=MUTED).pack(side="left")
        strip = IconStrip(row, self.app)
        strip.pack(side="left")
        strip.set([])
        return strip

    # ---------- leitura do cliente em segundo plano ----------
    def start(self):
        self.running.set()
        threading.Thread(target=self._worker, daemon=True).start()
        self.after(200, self._poll)

    def stop(self):
        self.running.clear()

    def _worker(self):
        import time
        from lcu import LCU
        lcu = None
        while self.running.is_set():
            try:
                if lcu is None:
                    lcu = LCU.connect()
                    if lcu is None:
                        self.q.put(("status", "Cliente do LoL fechado. Esperando..."))
                        time.sleep(3)
                        continue
                session = lcu.champ_select()
                self.q.put(("session", session))
            except Exception:
                lcu = None
                self.q.put(("status", "Conexão com o cliente perdida. Tentando de novo..."))
                time.sleep(3)
                continue
            time.sleep(0.8)

    def _poll(self):
        try:
            while True:
                kind, data = self.q.get_nowait()
                if kind == "status":
                    self.status.config(text=data)
                    self.last_key = None
                else:
                    self._handle_session(data)
        except queue.Empty:
            pass
        if self.running.is_set():
            self.after(200, self._poll)

    def selected_rota(self):
        v = self.rota_var.get()
        for p, n in ROLE_SHORT.items():
            if n == v:
                return p
        return None

    def _handle_session(self, session):
        from lcu import parse_session
        if not session:
            self.status.config(text="Conectado. Fora da seleção de campeões.")
            return
        draft, _my_champ = parse_session(session, self.selected_rota())
        if draft is None:
            self.status.config(text="O cliente não informou sua rota. Escolha a rota no canto superior direito.")
            return
        self.status.config(text="Seleção de campeões em andamento")
        key = (draft.rota, tuple(draft.aliados), tuple(draft.inimigos), tuple(sorted(draft.banidos)))
        self.last_draft = draft
        if key != self.last_key:
            self.last_key = key
            self.refresh()

    def refresh_icons(self):
        """Chamado quando novos ícones terminam de baixar."""
        for strip in (self.strip_allies, self.strip_enemies, self.strip_bans):
            strip.refresh_images()
        if self.best_cid is not None:
            self.best_img.configure(image=self.app.icons.get(self.best_cid, ICON_BIG))
        for iid in self.tree.get_children():
            r = self.recs[int(iid)]
            self.tree.item(iid, image=self.app.icons.get(r.campeao, ICON_SMALL))

    def refresh(self, force=False):
        if force:
            self.last_key = None
        draft = self.last_draft
        if draft is None:
            return
        rota_forcada = self.selected_rota()
        if rota_forcada:
            draft.rota = rota_forcada
        name = self.app.champs.name
        self.strip_allies.set([c for c, _ in draft.aliados])
        self.strip_enemies.set(draft.inimigos)
        self.strip_bans.set(sorted(draft.banidos))

        self.tree.delete(*self.tree.get_children())
        self.why.config(text="")
        self.unavail.config(text="")
        self.recs = []
        if self.app.model is None:
            self.title_lbl.config(text="Sem estatísticas ainda: colete partidas e calcule na aba Dados.")
            self._set_best(None)
            return

        from my_pool import load_pool_ids
        pool = {} if self.todos_var.get() else load_pool_ids(self.app.champs)[0]
        draft.lista = pool.get(draft.rota) or None
        self.recs = self.app.model.recommend(draft, top=None if draft.lista else 15, nome=name)
        origem = "sua lista" if draft.lista else "todos os campeões"
        self.title_lbl.config(text=f"{POSITION_NAMES[draft.rota]}: {origem}, da melhor pra pior escolha")

        for i, r in enumerate(self.recs, 1):
            p = r.partes
            tag = "best" if i == 1 else ("few" if r.jogos < config.MIN_GAMES else "")
            jogos = f"{r.jogos}" + (" (poucos)" if r.jogos < config.MIN_GAMES else "")
            self.tree.insert("", "end", iid=str(i - 1), tags=(tag,), text="  " + name(r.campeao),
                             image=self.app.icons.get(r.campeao, ICON_SMALL), values=(
                                 i, f"{r.winrate_estimado*100:.1f}%", fmt_pp(p["base"]),
                                 fmt_pp(p["rota"]), fmt_pp(p["inimigos"]), fmt_pp(p["aliados"]), jogos))
        self._set_best(self.recs[0] if self.recs else None)
        if self.recs:
            self.tree.selection_set("0")
        unav = self.app.model.unavailable(draft)
        if unav:
            self.unavail.config(text="Indisponíveis (banidos ou já escolhidos): " + ", ".join(name(c) for c in unav))

    def _set_best(self, rec):
        if rec is None:
            self.best_cid = None
            self.best_img.configure(image=self.app.icons.placeholder(ICON_BIG))
            self.best_name.configure(text="-")
            self.best_wr.configure(text="")
            return
        self.best_cid = rec.campeao
        self.best_img.configure(image=self.app.icons.get(rec.campeao, ICON_BIG))
        self.best_name.configure(text=self.app.champs.name(rec.campeao))
        self.best_wr.configure(text=f"{rec.winrate_estimado*100:.1f}%")

    def show_why(self, _event=None):
        sel = self.tree.selection()
        if not sel or not self.recs:
            return
        r = self.recs[int(sel[0])]
        det = "; ".join(r.detalhes) if r.detalhes else "sem confrontos relevantes neste draft"
        self.why.config(text=f"{self.app.champs.name(r.campeao)}: {det}")


# ======================================================================
class PoolTab(ttk.Frame):
    TILE_W = ICON_BIG + 18

    def __init__(self, parent, app: App):
        super().__init__(parent)
        self.app = app
        self.rota = "TOP"
        self.classe = None        # filtro de classe (None = todas)
        self._search_job = None

        from my_pool import load_pool_names
        self.pool = load_pool_names()

        # rotas
        roles = ttk.Frame(self)
        roles.pack(fill="x", padx=14, pady=(12, 6))
        self.role_buttons = {}
        for p in POSITIONS:
            b = ttk.Button(roles, text=ROLE_SHORT[p], style="Role.TButton",
                           command=lambda p=p: self.select_role(p))
            b.pack(side="left", padx=(0, 6))
            self.role_buttons[p] = b

        # filtros: busca + opção na primeira linha, classes na segunda
        filters = ttk.Frame(self)
        filters.pack(fill="x", padx=14, pady=(2, 4))
        ttk.Label(filters, text="Buscar:", style="Muted.TLabel").pack(side="left")
        self.search = tk.StringVar()
        self.search.trace_add("write", lambda *a: self._schedule_filter())
        entry = ttk.Entry(filters, textvariable=self.search, width=22)
        entry.pack(side="left", padx=(6, 16))
        entry.bind("<Return>", lambda e: self.add_first())
        entry.bind("<Escape>", lambda e: self.search.set(""))

        self.common_var = tk.BooleanVar(value=self.app.model is not None)
        self.common_chk = ttk.Checkbutton(filters, text="Só os jogados nesta rota",
                                          variable=self.common_var, command=self.apply_filter)
        self.common_chk.pack(side="left")

        chips_row = ttk.Frame(self)
        chips_row.pack(fill="x", padx=14, pady=(2, 8))
        ttk.Label(chips_row, text="Classe:", style="Muted.TLabel").pack(side="left", padx=(0, 6))
        from champions import CLASSES
        self.chips = {}
        for key, label in [(None, "Todas")] + list(CLASSES.items()):
            b = ttk.Button(chips_row, text=label, style="Chip.TButton",
                           command=lambda k=key: self.select_class(k))
            b.pack(side="left", padx=(0, 4))
            self.chips[key] = b

        # corpo: todos os campeões | minha lista
        body = ttk.Frame(self)
        body.pack(fill="both", expand=True, padx=14, pady=(0, 6))
        body.columnconfigure(0, weight=3)
        body.columnconfigure(1, weight=1, minsize=3 * self.TILE_W + 20)
        body.rowconfigure(1, weight=1)

        self.all_title = ttk.Label(body, text="", style="Muted.TLabel")
        self.all_title.grid(row=0, column=0, sticky="w", pady=(0, 4))
        self.grid_all = ScrollGrid(body, self.TILE_W)
        self.grid_all.grid(row=1, column=0, sticky="nsew", padx=(0, 10))

        self.my_title = ttk.Label(body, text="", style="Title.TLabel")
        self.my_title.grid(row=0, column=1, sticky="w", pady=(0, 4))
        self.grid_mine = ScrollGrid(body, self.TILE_W, bg=PANEL)
        self.grid_mine.grid(row=1, column=1, sticky="nsew")

        hint = ttk.Label(self, style="Muted.TLabel", justify="left", text=(
            "Clique num campeão para colocar ou tirar da lista (os da lista ficam com borda dourada). "
            "Enter na busca adiciona o primeiro resultado."))
        hint.pack(anchor="w", padx=14, pady=(0, 10))
        self.bind("<Configure>", lambda e: hint.configure(wraplength=max(300, e.width - 40)))

        # cria os quadradinhos uma vez só; os filtros só mostram/escondem
        self.tiles_all = {cid: Tile(self.grid_all.inner, app, cid, on_click=self.toggle)
                          for cid in app.champs.names}
        self.tiles_mine: dict[int, Tile] = {}
        self.select_class(None, apply=False)
        self.select_role("TOP")

    # ---------- dados ----------
    def pool_ids(self) -> list[int]:
        ids = []
        for n in self.pool[self.rota]:
            cid = self.app.champs.find(n)
            if cid is not None:
                ids.append(cid)
        return ids

    def save(self):
        from my_pool import save_pool_names
        save_pool_names(self.pool)
        self.apply_filter(reset_scroll=False)
        self.fill_mine()
        self.app.live_tab.refresh(force=True)

    # ---------- ações ----------
    def select_role(self, rota):
        self.rota = rota
        for p, b in self.role_buttons.items():
            b.configure(style="RoleOn.TButton" if p == rota else "Role.TButton")
        self.apply_filter()
        self.fill_mine()

    def select_class(self, key, apply=True):
        self.classe = key
        for k, b in self.chips.items():
            b.configure(style="ChipOn.TButton" if k == key else "Chip.TButton")
        if apply:
            self.apply_filter()

    def toggle(self, cid):
        name = self.app.champs.name(cid)
        lst = self.pool[self.rota]
        if cid in self.pool_ids():
            self.pool[self.rota] = [n for n in lst if self.app.champs.find(n) != cid]
        else:
            lst.append(name)
        self.save()

    def add_first(self):
        for t in self.grid_all.items:
            if not t.selected:
                self.toggle(t.cid)
                break
        self.search.set("")

    # ---------- exibição ----------
    def _schedule_filter(self):
        if self._search_job:
            self.after_cancel(self._search_job)
        self._search_job = self.after(120, self.apply_filter)

    def apply_filter(self, reset_scroll=True):
        from champions import _normalize
        self._search_job = None
        champs, model = self.app.champs, self.app.model
        term = _normalize(self.search.get())
        common = self.common_var.get() and model is not None
        if model is not None:
            self.common_chk.configure(state="normal", text="Só os jogados nesta rota")
        else:
            self.common_chk.configure(state="disabled",
                                      text="Só os jogados nesta rota (colete partidas e calcule as estatísticas na aba Dados)")
        mine = set(self.pool_ids())

        visible = []
        for cid, tile in self.tiles_all.items():
            if term and term not in _normalize(champs.name(cid)):
                continue
            if self.classe and self.classe not in champs.tags.get(cid, []):
                continue
            if common and (model.games(cid, self.rota) < config.MIN_GAMES
                           or model.pick_share(cid, self.rota) < config.MIN_PICK_SHARE):
                continue
            tile.set_selected(cid in mine)
            visible.append(tile)

        if common:
            visible.sort(key=lambda t: -model.pick_share(t.cid, self.rota))
            ordem = "mais jogados primeiro"
        else:
            visible.sort(key=lambda t: champs.name(t.cid).lower())
            ordem = "ordem alfabética"
        self.all_title.config(text=f"Campeões ({len(visible)}), {ordem}")
        empty = "Nenhum campeão encontrado." if champs.names else \
            "Sem internet: não deu pra baixar a lista de campeões."
        self.grid_all.set_items(visible, empty_text=empty, reset_scroll=reset_scroll)

    def fill_mine(self):
        ids = sorted(self.pool_ids(), key=lambda c: self.app.champs.name(c).lower())
        for cid in ids:
            if cid not in self.tiles_mine:
                self.tiles_mine[cid] = Tile(self.grid_mine.inner, self.app, cid, on_click=self.toggle)
        self.grid_mine.set_items([self.tiles_mine[c] for c in ids],
                                 empty_text="Vazia: o app vai considerar todos os campeões.")
        self.my_title.config(text=f"Minha lista: {ROLE_SHORT[self.rota]} ({len(ids)})")

    def icon_ready(self, cid):
        if cid in self.tiles_all:
            self.tiles_all[cid].refresh_image()
        if cid in self.tiles_mine:
            self.tiles_mine[cid].refresh_image()

    def refresh_model(self):
        """Chamado depois de recalcular as estatísticas."""
        if self.app.model is not None and not self.common_var.get():
            self.common_var.set(True)
        self.apply_filter()


# ======================================================================
class DataTab(ttk.Frame):
    def __init__(self, parent, app: App):
        super().__init__(parent)
        self.app = app
        self.stop_flag = threading.Event()
        self.q: queue.Queue = queue.Queue()
        self.busy = False

        info = ttk.Frame(self, style="Panel.TFrame")
        info.pack(fill="x", padx=14, pady=(12, 8))
        self.info_db = ttk.Label(info, text="", style="Panel.TLabel")
        self.info_db.pack(anchor="w", padx=12, pady=(10, 2))
        self.info_stats = ttk.Label(info, text="", style="PanelMuted.TLabel")
        self.info_stats.pack(anchor="w", padx=12, pady=(0, 10))

        btns = ttk.Frame(self)
        btns.pack(fill="x", padx=14, pady=4)
        self.btn_collect = ttk.Button(btns, text="Coletar partidas", style="Accent.TButton", command=self.collect)
        self.btn_collect.pack(side="left")
        self.btn_stop = ttk.Button(btns, text="Parar", command=self.stop_collect, state="disabled")
        self.btn_stop.pack(side="left", padx=6)
        self.btn_stats = ttk.Button(btns, text="Calcular estatísticas", command=self.calc_stats)
        self.btn_stats.pack(side="left", padx=(18, 0))
        ttk.Button(btns, text="Verificar atualização", command=self.check_update).pack(side="right")

        ttk.Label(btns, text="Elos:", style="Muted.TLabel").pack(side="left", padx=(24, 4))
        self.elos = tk.StringVar(value=list(ELOS)[0])
        ttk.Combobox(btns, textvariable=self.elos, state="readonly", width=30,
                     values=list(ELOS)).pack(side="left")

        ttk.Label(self, style="Muted.TLabel", wraplength=840, justify="left", text=(
            "A coleta rende cerca de 2.500 partidas por hora (limite da chave da Riot). "
            "Pode parar e continuar quando quiser: nada se perde. Depois de coletar, "
            "clique em Calcular estatísticas para atualizar as sugestões.")).pack(anchor="w", padx=14, pady=(8, 6))

        log_frame = ttk.Frame(self)
        log_frame.pack(fill="both", expand=True, padx=14, pady=(0, 12))
        self.log_box = tk.Text(log_frame, bg=PANEL, fg=MUTED, borderwidth=0, highlightthickness=0,
                               font=("Consolas", 9), state="disabled", wrap="word")
        self.log_box.pack(side="left", fill="both", expand=True)
        sb = ttk.Scrollbar(log_frame, orient="vertical", command=self.log_box.yview)
        sb.pack(side="right", fill="y")
        self.log_box.configure(yscrollcommand=sb.set)

        self.update_info()
        self.after(300, self._poll)

    def log(self, msg):
        self.q.put(("log", msg))

    def _poll(self):
        try:
            while True:
                kind, data = self.q.get_nowait()
                if kind == "log":
                    self.log_box.configure(state="normal")
                    self.log_box.insert("end", data + "\n")
                    self.log_box.see("end")
                    self.log_box.configure(state="disabled")
                elif kind == "done":
                    self.set_busy(False)
                    self.update_info()
                    if data == "stats":
                        self.app.load_model(silent=True)
                        self.app.live_tab.refresh(force=True)
                        self.app.pool_tab.refresh_model()
                elif kind == "error":
                    self.set_busy(False)
                    messagebox.showerror("Erro", data)
        except queue.Empty:
            pass
        self.after(300, self._poll)

    def update_info(self):
        try:
            from database import connect, count_matches
            n = count_matches(connect())
        except Exception:
            n = 0
        self.info_db.config(text=f"Partidas coletadas: {n:,}".replace(",", "."))
        if self.app.model is not None:
            from stats import load_stats
            s = load_stats()
            self.info_stats.config(text=f"Estatísticas atuais: {s['partidas']} partidas "
                                        f"(patches {', '.join(s['patches'])})")
        else:
            self.info_stats.config(text="Estatísticas ainda não calculadas.")

    def set_busy(self, busy, collecting=False):
        self.busy = busy
        self.btn_collect.configure(state="disabled" if busy else "normal")
        self.btn_stats.configure(state="disabled" if busy else "normal")
        self.btn_stop.configure(state="normal" if busy and collecting else "disabled")

    def collect(self):
        key = config.load_api_key()
        if not key:
            messagebox.showerror("Sem chave", "Coloque sua chave da Riot no arquivo .env (RIOT_API_KEY=RGAPI-...).")
            return
        tiers = ELOS[self.elos.get()]
        self.stop_flag.clear()
        self.set_busy(True, collecting=True)
        self.log("Iniciando coleta...")

        def run():
            try:
                from collector import collect
                from database import connect
                from riot_api import RiotClient
                client = RiotClient(key, config.PLATFORM, config.REGION)
                conn = connect()
                novas = collect(client, conn, tiers, log=self.log, should_stop=self.stop_flag.is_set)
                self.log(f"Coleta finalizada: {novas} partidas novas.")
                self.q.put(("done", "collect"))
            except Exception as e:
                self.log(f"Erro: {e}")
                self.q.put(("error", str(e)))

        threading.Thread(target=run, daemon=True).start()

    def check_update(self):
        self.log("Verificando atualização...")

        def run():
            try:
                from updater import check
                has, _sha, msg = check()
                if has:
                    self.log(f"Nova versão disponível: {msg}")
                    self.app.call_in_ui(lambda: self.app.show_update_bar(msg))
                else:
                    self.log("Você já está na versão mais recente.")
            except Exception as e:
                self.log(f"Não foi possível verificar: {e}")

        threading.Thread(target=run, daemon=True).start()

    def stop_collect(self):
        self.stop_flag.set()
        self.log("Parando depois da partida atual...")
        self.btn_stop.configure(state="disabled")

    def stop(self):
        self.stop_flag.set()

    def calc_stats(self):
        self.set_busy(True)
        self.log("Calculando estatísticas...")

        def run():
            try:
                from database import connect
                from stats import build_stats, save_stats
                s = build_stats(connect())
                save_stats(s)
                self.log(f"Estatísticas geradas com {s['partidas']} partidas.")
                self.q.put(("done", "stats"))
            except Exception as e:
                self.log(f"Erro: {e}")
                self.q.put(("error", str(e)))

        threading.Thread(target=run, daemon=True).start()


if __name__ == "__main__":
    App().mainloop()
