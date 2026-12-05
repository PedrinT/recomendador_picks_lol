"""Interface gráfica do recomendador de junglers.

Abra com:  python app.py
(ou dê dois cliques em "Abrir recomendador.bat")
"""
import queue
import threading
import tkinter as tk
from tkinter import messagebox, ttk

import config
from config import POSITION_NAMES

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
        self.title("Recomendador de Junglers")
        self.geometry("1000x700")
        self.minsize(760, 540)
        self.configure(bg=BG)
        self._style()

        from champions import load_champions
        self.champs = load_champions()
        self.icons = Icons(self.champs)
        self.full_settings = config.load_settings()
        self.perfil = self.full_settings["perfil"]
        self.model = None
        self.load_model(silent=True)
        self.ui_queue: queue.Queue = queue.Queue()
        self._icons_pending = False

        # seletor do perfil de análise (vale para todas as abas)
        pbar = ttk.Frame(self)
        pbar.pack(fill="x", padx=12, pady=(10, 0))
        ttk.Label(pbar, text="Análise:", style="Muted.TLabel").pack(side="left")
        self.profile_names = {k: f"{v['nome']}  ({v['elos']})" for k, v in config.PROFILES.items()}
        self.profile_var = tk.StringVar(value=self.profile_names[self.perfil])
        pcb = ttk.Combobox(pbar, textvariable=self.profile_var, state="readonly", width=52,
                           values=list(self.profile_names.values()))
        pcb.pack(side="left", padx=(8, 0))
        pcb.bind("<<ComboboxSelected>>", lambda e: self.change_profile())
        self.profile_info = ttk.Label(pbar, text="", style="Muted.TLabel")
        self.profile_info.pack(side="left", padx=(12, 0))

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
        self.champs_tab = ChampsTab(nb, self)
        self.pool_tab = PoolTab(nb, self)
        self.data_tab = DataTab(nb, self)
        nb.add(self.live_tab, text="  Ao vivo  ")
        nb.add(self.champs_tab, text="  Campeões  ")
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
        self.load_model(silent=True)   # preenche o resumo ao lado do seletor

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
        self.champs_tab.refresh_icons()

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
        s.configure("Small.Treeview", rowheight=26)

    def load_model(self, silent=False) -> bool:
        from recommender import Recommender
        from stats import load_stats
        try:
            self.model = Recommender(load_stats(self.perfil))
            ok = True
        except FileNotFoundError:
            self.model = None
            ok = False
            if not silent:
                messagebox.showwarning("Sem estatísticas", "Colete partidas e calcule as estatísticas na aba Dados.")
        if hasattr(self, "profile_info"):
            if self.model is None:
                self.profile_info.config(text="sem estatísticas neste perfil ainda")
            else:
                i = self.model.info
                self.profile_info.config(text=f"{i.get('lados_validos')} partidas de {i.get('junglers')} junglers")
        return ok

    def profile_settings(self) -> dict:
        return config.profile_settings(self.full_settings, self.perfil)

    def change_profile(self):
        nome = self.profile_var.get()
        perfil = next(k for k, v in self.profile_names.items() if v == nome)
        if perfil == self.perfil:
            return
        self.perfil = perfil
        self.full_settings["perfil"] = perfil
        config.save_settings(self.full_settings)
        self.load_model(silent=True)
        self.live_tab.refresh(force=True)
        self.champs_tab.fill()
        self.pool_tab.refresh_model()
        self.data_tab.load_profile()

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
        self.todos_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(top, text="Ignorar minha lista", variable=self.todos_var,
                        command=lambda: self.refresh(force=True)).pack(side="right")
        # selo de conexão com o cliente
        self.badge = tk.Label(top, text="", font=("Segoe UI", 9, "bold"), padx=10, pady=3)
        self.badge.pack(side="right", padx=(0, 14))
        self.set_badge("fechado")

        self.warn = ttk.Label(self, text="", style="Muted.TLabel", foreground=BAD)
        self.warn.pack(anchor="w", padx=14)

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
        ttk.Label(best, text="MELHOR JUNGLER PRA ESSE DRAFT", style="PanelMuted.TLabel",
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

        # textos de baixo primeiro (side=bottom), para nunca serem empurrados pra fora pela tabela
        self.unavail = ttk.Label(self, text="", style="Muted.TLabel", wraplength=900, justify="left")
        self.unavail.pack(side="bottom", anchor="w", padx=14, pady=(0, 10))
        self.why = ttk.Label(self, text="", style="Muted.TLabel", wraplength=900, justify="left")
        self.why.pack(side="bottom", anchor="w", padx=14, pady=(6, 2))

        cols = ("pos", "wr", "base", "jg", "inim", "aliad", "jogos")
        heads = ("#", "WR est.", "Base", "vs Jungler", "Inimigos", "Aliados", "Jogos")
        widths = (36, 80, 70, 90, 80, 80, 90)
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
        self.bind("<Configure>", lambda e: (self.why.configure(wraplength=max(300, e.width - 40)),
                                            self.unavail.configure(wraplength=max(300, e.width - 40))))
        self.start()

    BADGES = {
        "fechado": ("●  LoL fechado", BAD),
        "conectado": ("●  LoL aberto", GOOD),
        "selecao": ("●  Seleção de campeões", ACCENT),
    }

    def set_badge(self, state):
        if getattr(self, "_badge_state", None) == state:
            return
        self._badge_state = state
        text, color = self.BADGES[state]
        self.badge.configure(text=text, fg=color, bg=PANEL)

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
                    self.set_badge("fechado")
                    self.last_key = None
                else:
                    self._handle_session(data)
        except queue.Empty:
            pass
        if self.running.is_set():
            self.after(200, self._poll)

    def _handle_session(self, session):
        from lcu import parse_session
        if not session:
            self.status.config(text="Conectado. Fora da seleção de campeões.")
            self.set_badge("conectado")
            self.warn.config(text="")
            return
        draft, _my_champ = parse_session(session)
        self.status.config(text="Seleção de campeões em andamento")
        self.set_badge("selecao")
        if draft.minha_rota and draft.minha_rota != "JUNGLE":
            self.warn.config(text=f"Atenção: nesta partida sua rota é "
                                  f"{POSITION_NAMES[draft.minha_rota]}. As sugestões continuam sendo de jungle.")
        else:
            self.warn.config(text="")
        key = (tuple(draft.aliados), tuple(draft.inimigos), tuple(sorted(draft.banidos)))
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
        pool = [] if self.todos_var.get() else load_pool_ids(self.app.champs)[0]
        draft.lista = pool or None
        self.recs = self.app.model.recommend(draft, top=None if draft.lista else 15, nome=name)
        origem = "sua lista" if draft.lista else "todos os junglers"
        nome = config.PROFILES[self.app.perfil]["nome"]
        blind = bool(self.recs) and self.recs[0].blind
        extra = " · jungler inimigo ainda não escolhido: usando a nota blind" if blind else ""
        self.title_lbl.config(text=f"Jungle · {nome}: {origem}, da melhor pra pior escolha{extra}")
        self.tree.heading("base", text="Blind" if blind else "Base")

        for i, r in enumerate(self.recs, 1):
            p = r.partes
            tag = "best" if i == 1 else ("few" if r.jogos < config.MIN_GAMES else "")
            jogos = f"{r.jogos}" + (" (poucos)" if r.jogos < config.MIN_GAMES else "")
            self.tree.insert("", "end", iid=str(i - 1), tags=(tag,), text="  " + name(r.campeao),
                             image=self.app.icons.get(r.campeao, ICON_SMALL), values=(
                                 i, f"{r.winrate_estimado*100:.1f}%", fmt_pp(p["base"]),
                                 fmt_pp(p["jungler"]), fmt_pp(p["inimigos"]), fmt_pp(p["aliados"]), jogos))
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
        self.classe = None        # filtro de classe (None = todas)
        self._search_job = None

        from my_pool import load_pool_names
        self.pool = load_pool_names()

        # filtros: busca + opção na primeira linha, classes na segunda
        filters = ttk.Frame(self)
        filters.pack(fill="x", padx=14, pady=(12, 4))
        ttk.Label(filters, text="Buscar:", style="Muted.TLabel").pack(side="left")
        self.search = tk.StringVar()
        self.search.trace_add("write", lambda *a: self._schedule_filter())
        entry = ttk.Entry(filters, textvariable=self.search, width=22)
        entry.pack(side="left", padx=(6, 16))
        entry.bind("<Return>", lambda e: self.add_first())
        entry.bind("<Escape>", lambda e: self.search.set(""))

        self.common_var = tk.BooleanVar(value=self.app.model is not None)
        self.common_chk = ttk.Checkbutton(filters, text="Só os jogados na jungle",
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
        self.apply_filter()
        self.fill_mine()

    # ---------- dados ----------
    def pool_ids(self) -> list[int]:
        ids = []
        for n in self.pool:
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
        if self.app.champs_tab.only_mine.get():
            self.app.champs_tab.fill()

    # ---------- ações ----------
    def select_class(self, key, apply=True):
        self.classe = key
        for k, b in self.chips.items():
            b.configure(style="ChipOn.TButton" if k == key else "Chip.TButton")
        if apply:
            self.apply_filter()

    def toggle(self, cid):
        if cid in self.pool_ids():
            self.pool = [n for n in self.pool if self.app.champs.find(n) != cid]
        else:
            self.pool.append(self.app.champs.name(cid))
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
            self.common_chk.configure(state="normal", text="Só os jogados na jungle")
        else:
            self.common_chk.configure(state="disabled",
                                      text="Só os jogados na jungle (colete partidas e calcule as estatísticas na aba Dados)")
        mine = set(self.pool_ids())

        visible = []
        for cid, tile in self.tiles_all.items():
            if term and term not in _normalize(champs.name(cid)):
                continue
            if self.classe and self.classe not in champs.tags.get(cid, []):
                continue
            if common and not model.is_jungler(cid):
                continue
            tile.set_selected(cid in mine)
            visible.append(tile)

        if common:
            visible.sort(key=lambda t: -model.games(t.cid))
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
                                 empty_text="Vazia: o app vai considerar todos os junglers.")
        self.my_title.config(text=f"Minha lista de junglers ({len(ids)})")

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
class ChampsTab(ttk.Frame):
    """Winrate e números de cada jungler, com os melhores e piores confrontos."""

    COLS = [  # (id, título, largura)
        ("wr", "Winrate", 76),
        ("blind", "Blind", 70),
        ("jogos", "Partidas", 74),
        ("vit", "Vitórias", 72),
        ("pres", "Presença", 74),
        ("conf", "Amostra", 72),
    ]
    MIN_PAIR = 5   # partidas mínimas para um confronto aparecer nos detalhes

    def __init__(self, parent, app: App):
        super().__init__(parent)
        self.app = app
        self.sort_col, self.sort_desc = "wr", True
        self.rows: list[dict] = []
        self.selected = None

        top = ttk.Frame(self)
        top.pack(fill="x", padx=14, pady=(12, 6))
        ttk.Label(top, text="Buscar:", style="Muted.TLabel").pack(side="left")
        self.search = tk.StringVar()
        self.search.trace_add("write", lambda *a: self.fill())
        ttk.Entry(top, textvariable=self.search, width=20).pack(side="left", padx=(6, 16))
        self.only_mine = tk.BooleanVar(value=False)
        ttk.Checkbutton(top, text="Só minha lista", variable=self.only_mine,
                        command=self.fill).pack(side="left")
        self.summary = ttk.Label(top, text="", style="Muted.TLabel")
        self.summary.pack(side="right")

        body = ttk.Frame(self)
        body.pack(fill="both", expand=True, padx=14, pady=(0, 12))
        body.columnconfigure(0, weight=3)
        body.columnconfigure(1, weight=2, minsize=330)
        body.rowconfigure(0, weight=1)

        # tabela
        tf = ttk.Frame(body)
        tf.grid(row=0, column=0, sticky="nsew")
        self.tree = ttk.Treeview(tf, columns=[c for c, _, _ in self.COLS], show="tree headings",
                                 selectmode="browse")
        self.tree.heading("#0", text="Campeão", anchor="w", command=lambda: self.sort_by("nome"))
        self.tree.column("#0", width=170, anchor="w", stretch=True)
        for cid, title, w in self.COLS:
            self.tree.heading(cid, text=title, anchor="center", command=lambda c=cid: self.sort_by(c))
            self.tree.column(cid, width=w, anchor="center", stretch=False)
        self.tree.tag_configure("good", foreground=GOOD)
        self.tree.tag_configure("bad", foreground=BAD)
        self.tree.tag_configure("few", foreground=MUTED)
        sb = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        sb.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.bind("<<TreeviewSelect>>", self.on_select)

        # detalhes
        scroller = ScrollGrid(body, tile_width=10_000, bg=PANEL)   # painel rolável
        scroller.grid(row=0, column=1, sticky="nsew", padx=(10, 0))
        scroller.canvas.configure(width=300)
        det = scroller.inner
        head = tk.Frame(det, bg=PANEL)
        head.pack(fill="x", padx=14, pady=(14, 6))
        self.d_img = tk.Label(head, image=app.icons.placeholder(ICON_BIG), bg=PANEL, bd=0)
        self.d_img.pack(side="left")
        txt = tk.Frame(head, bg=PANEL)
        txt.pack(side="left", padx=10)
        self.d_name = ttk.Label(txt, text="Selecione um campeão", style="PanelTitle.TLabel")
        self.d_name.pack(anchor="w")
        self.d_wr = ttk.Label(txt, text="", style="Big.TLabel")
        self.d_wr.pack(anchor="w")
        self.d_info = ttk.Label(det, text="", style="PanelMuted.TLabel", wraplength=260, justify="left")
        self.d_info.pack(anchor="w", padx=14)
        self.d_best = self._section(det, "Melhores contra (jungler inimigo)")
        self.d_worst = self._section(det, "Piores contra (jungler inimigo)")
        self.d_syn = self._section(det, "Melhores parceiros (mid e suporte)")
        self.d_blind = self._section(det, "Blind: counters populares que mais pesam")

        self.fill()

    def _section(self, parent, title):
        tk.Label(parent, text=title.upper(), bg=PANEL, fg=MUTED,
                 font=("Segoe UI", 8, "bold")).pack(anchor="w", padx=14, pady=(14, 4))
        frame = tk.Frame(parent, bg=PANEL)
        frame.pack(fill="x", padx=14)
        return frame

    # ---------- dados ----------
    def build_rows(self):
        m = self.app.model
        self.rows = []
        if m is None:
            return
        for c, (g, w) in m.base.items():
            if g == 0:
                continue
            self.rows.append({"cid": c, "nome": self.app.champs.name(c), "wr": w / g, "jogos": g,
                              "vit": w, "pres": m.jungle_share(c), "blind": m.blind(c).nota})

    def sort_by(self, col):
        if self.sort_col == col:
            self.sort_desc = not self.sort_desc
        else:
            self.sort_col, self.sort_desc = col, col != "nome"
        self.fill()

    def fill(self):
        from champions import _normalize
        self.build_rows()
        m = self.app.model
        self.tree.delete(*self.tree.get_children())
        if m is None:
            self.summary.config(text="Sem estatísticas: colete partidas e calcule na aba Dados.")
            return
        i = m.info
        self.summary.config(text=f"{config.PROFILES[self.app.perfil]['nome']} · "
                                 f"{i.get('lados_validos')} partidas de {i.get('junglers')} junglers · "
                                 f"patches {', '.join(i.get('patches') or [])}")
        term = _normalize(self.search.get())
        mine = None
        if self.only_mine.get():
            from my_pool import load_pool_ids
            mine = set(load_pool_ids(self.app.champs)[0])
        rows = [r for r in self.rows
                if (not term or term in _normalize(r["nome"])) and (mine is None or r["cid"] in mine)]
        key = (lambda r: r["nome"].lower()) if self.sort_col == "nome" else (lambda r: r[self.sort_col])
        rows.sort(key=key, reverse=self.sort_desc)
        # amostras pequenas sempre por último quando ordenar por winrate
        if self.sort_col in ("wr", "blind"):
            rows.sort(key=lambda r: r["jogos"] < config.MIN_GAMES)

        for r in rows:
            few = r["jogos"] < config.MIN_GAMES
            tag = "few" if few else ("good" if r["wr"] >= 0.52 else "bad" if r["wr"] <= 0.48 else "")
            amostra = "pequena" if few else ("boa" if r["jogos"] >= 100 else "média")
            self.tree.insert("", "end", iid=str(r["cid"]), tags=(tag,), text="  " + r["nome"],
                             image=self.app.icons.get(r["cid"], ICON_SMALL),
                             values=(f"{r['wr']*100:.1f}%", f"{r['blind']*100:.1f}%", r["jogos"], r["vit"],
                                     f"{r['pres']*100:.1f}%", amostra))
        for cid, title, _ in self.COLS:
            arrow = (" ▼" if self.sort_desc else " ▲") if cid == self.sort_col else ""
            self.tree.heading(cid, text=title + arrow)
        self.tree.heading("#0", text="Campeão" + ((" ▼" if self.sort_desc else " ▲")
                                                  if self.sort_col == "nome" else ""))
        if self.selected is not None and self.tree.exists(str(self.selected)):
            self.tree.selection_set(str(self.selected))
        elif rows:
            self.tree.selection_set(str(rows[0]["cid"]))

    # ---------- detalhes ----------
    def on_select(self, _event=None):
        sel = self.tree.selection()
        if not sel:
            return
        self.selected = int(sel[0])
        self.show_details(self.selected)

    def _pairs(self, table, c, positions):
        """Confrontos/sinergias do campeão com amostra mínima: (outro, winrate, jogos)."""
        out = []
        for (a, other, pos), (g, w) in table.items():
            if a == c and pos in positions and g >= self.MIN_PAIR:
                out.append((other, w / g, g, pos))
        return out

    def _fill_list(self, frame, items, empty):
        for wdg in frame.winfo_children():
            wdg.destroy()
        if not items:
            tk.Label(frame, text=empty, bg=PANEL, fg=MUTED, font=("Segoe UI", 9)).pack(anchor="w")
            return
        name = self.app.champs.name
        for other, wr, g, pos in items:
            row = tk.Frame(frame, bg=PANEL)
            row.pack(fill="x", pady=1)
            tk.Label(row, image=self.app.icons.get(other, ICON_SMALL), bg=PANEL, bd=0).pack(side="left")
            label = name(other) + (f" ({POSITION_NAMES[pos]})" if pos != "JUNGLE" else "")
            tk.Label(row, text=label, bg=PANEL, fg=FG, font=("Segoe UI", 9)).pack(side="left", padx=6)
            color = GOOD if wr >= 0.52 else BAD if wr <= 0.48 else FG
            tk.Label(row, text=f"{g} jogos", bg=PANEL, fg=MUTED, font=("Segoe UI", 8)).pack(side="right")
            tk.Label(row, text=f"{wr*100:.0f}%", bg=PANEL, fg=color,
                     font=("Segoe UI", 9, "bold")).pack(side="right", padx=8)

    def show_details(self, c):
        m = self.app.model
        if m is None:
            return
        g, w = m.base.get(c, (0, 0))
        self.d_img.configure(image=self.app.icons.get(c, ICON_BIG))
        self.d_name.configure(text=self.app.champs.name(c))
        self.d_wr.configure(text=f"{w / g * 100:.1f}%" if g else "-")
        classes = ", ".join(self.app.champs.classes(c)) or "-"
        self.d_info.configure(text=f"{g} partidas · {w} vitórias\nPresença: {m.jungle_share(c)*100:.1f}% "
                                   f"dos jogos de jungle\nClasse: {classes}")
        vs = self._pairs(m.contra, c, {"JUNGLE"})
        self._fill_list(self.d_best, sorted(vs, key=lambda x: -x[1])[:5],
                        f"Ainda sem confrontos com {self.MIN_PAIR}+ partidas.")
        self._fill_list(self.d_worst, sorted(vs, key=lambda x: x[1])[:5],
                        f"Ainda sem confrontos com {self.MIN_PAIR}+ partidas.")
        syn = self._pairs(m.com, c, {"MIDDLE", "UTILITY"})
        self._fill_list(self.d_syn, sorted(syn, key=lambda x: -x[1])[:5],
                        f"Ainda sem duplas com {self.MIN_PAIR}+ partidas.")
        b = m.blind(c)
        self._fill_list(self.d_blind, [(e, wr, g, "JUNGLE") for e, wr, g in b.counters[:3]],
                        "Sem junglers populares suficientes ainda.")
        self.d_info.configure(text=self.d_info.cget("text") +
                              f"\nBlind: {b.nota*100:.1f}%\nContra o jungler médio: {b.media*100:.1f}%")

    def refresh_icons(self):
        for iid in self.tree.get_children():
            self.tree.item(iid, image=self.app.icons.get(int(iid), ICON_SMALL))
        if self.selected is not None:
            self.show_details(self.selected)


# ======================================================================
class DataTab(ttk.Frame):
    def __init__(self, parent, app: App):
        super().__init__(parent)
        self.app = app
        self.stop_flag = threading.Event()
        self.q: queue.Queue = queue.Queue()
        self.collecting_profile = None

        # resumo
        info = ttk.Frame(self, style="Panel.TFrame")
        info.pack(fill="x", padx=14, pady=(12, 8))
        self.info_db = ttk.Label(info, text="", style="Panel.TLabel")
        self.info_db.pack(anchor="w", padx=12, pady=(10, 2))
        self.info_stats = ttk.Label(info, text="", style="PanelMuted.TLabel")
        self.info_stats.pack(anchor="w", padx=12, pady=(0, 10))

        # botões
        btns = ttk.Frame(self)
        btns.pack(fill="x", padx=14, pady=4)
        self.btn_collect = ttk.Button(btns, text="Coletar partidas", style="Accent.TButton", command=self.collect)
        self.btn_collect.pack(side="left")
        self.btn_stop = ttk.Button(btns, text="Parar", command=self.stop_collect, state="disabled")
        self.btn_stop.pack(side="left", padx=6)
        self.btn_stats = ttk.Button(btns, text="Calcular estatísticas", command=self.calc_stats)
        self.btn_stats.pack(side="left", padx=(18, 0))
        ttk.Button(btns, text="Verificar atualização", command=self.check_update).pack(side="right")

        # ajustes do filtro
        head = ttk.Frame(self)
        head.pack(fill="x", padx=14, pady=(10, 2))
        self.filter_lbl = ttk.Label(head, text="", style="Muted.TLabel")
        self.filter_lbl.pack(side="left")
        # opções que só existem em um dos perfis
        self.var_master = tk.BooleanVar(value=False)
        self.chk_master = ttk.Checkbutton(head, text="Incluir Mestre (além de Desafiante e Grão-Mestre)",
                                          variable=self.var_master, command=self.save_settings)
        self.pages_frame = ttk.Frame(head)
        self.var_pages = tk.StringVar(value="2")
        self._spin(self.pages_frame, "Páginas por divisão (~205 jogadores cada)", self.var_pages, 1, 30, 1)
        adj = ttk.Frame(self)
        adj.pack(fill="x", padx=14, pady=(0, 4))
        self.var_wr = tk.StringVar()
        self.var_games = tk.StringVar()
        self.var_jg = tk.StringVar()
        self.var_patches = tk.StringVar()
        self._spin(adj, "Winrate mín. (%)", self.var_wr, 45, 70, 1)
        self._spin(adj, "Partidas na temporada", self.var_games, 0, 1000, 10)
        self._spin(adj, "Jungle mín. (%)", self.var_jg, 50, 100, 5)
        ttk.Label(adj, text="Patches:", style="Muted.TLabel").pack(side="left", padx=(14, 4))
        cb = ttk.Combobox(adj, textvariable=self.var_patches, state="readonly", width=10,
                          values=["Último", "Últimos 2", "Últimos 3", "Últimos 4", "Últimos 5", "Todos"])
        cb.pack(side="left")
        cb.bind("<<ComboboxSelected>>", lambda e: self.save_settings())

        ttk.Label(self, style="Muted.TLabel", wraplength=900, justify="left", text=(
            "Patches vale para a coleta e para as estatísticas. "
            "A coleta pega os jogadores dos elos escolhidos com o winrate e as partidas mínimas, "
            "descobre quais são junglers (pelas 5 partidas mais recentes) e baixa as partidas deles. "
            "Rende cerca de 2.500 partidas por hora. Pode parar e continuar quando quiser. Depois de "
            "mudar o filtro, clique em Calcular estatísticas.")).pack(anchor="w", padx=14, pady=(6, 6))

        # junglers encontrados | registro
        body = ttk.Frame(self)
        body.pack(fill="both", expand=True, padx=14, pady=(0, 12))
        body.columnconfigure(0, weight=3)
        body.columnconfigure(1, weight=2)
        body.rowconfigure(1, weight=1)
        self.jg_title = ttk.Label(body, text="Junglers que passam no filtro", style="Muted.TLabel")
        self.jg_title.grid(row=0, column=0, sticky="w", pady=(0, 4))
        ttk.Label(body, text="Registro", style="Muted.TLabel").grid(row=0, column=1, sticky="w", padx=(10, 0))

        jf = ttk.Frame(body)
        jf.grid(row=1, column=0, sticky="nsew")
        cols = ("nick", "elo", "wr", "jg", "jogos")
        self.jg_tree = ttk.Treeview(jf, columns=cols, show="headings", style="Small.Treeview")
        for c, h, w, a in (("nick", "Jogador", 140, "w"), ("elo", "Elo · PDL", 150, "w"), ("wr", "Winrate", 62, "center"),
                           ("jg", "Jungle", 56, "center"), ("jogos", "Partidas", 64, "center")):
            self.jg_tree.heading(c, text=h, anchor=a)
            self.jg_tree.column(c, width=w, anchor=a, stretch=(c == "nick"))
        self.jg_tree.pack(side="left", fill="both", expand=True)
        self.jg_tree.bind("<Configure>", lambda e: self.jg_tree.column(
            "nick", width=max(110, e.width - 150 - 62 - 56 - 64 - 4)))
        sb = ttk.Scrollbar(jf, orient="vertical", command=self.jg_tree.yview)
        sb.pack(side="right", fill="y")
        self.jg_tree.configure(yscrollcommand=sb.set)

        lf = ttk.Frame(body)
        lf.grid(row=1, column=1, sticky="nsew", padx=(10, 0))
        self.log_box = tk.Text(lf, bg=PANEL, fg=MUTED, borderwidth=0, highlightthickness=0,
                               font=("Consolas", 9), state="disabled", wrap="word", width=30)
        self.log_box.pack(side="left", fill="both", expand=True)
        sb2 = ttk.Scrollbar(lf, orient="vertical", command=self.log_box.yview)
        sb2.pack(side="right", fill="y")
        self.log_box.configure(yscrollcommand=sb2.set)

        self.load_profile()
        self.after(300, self._poll)

    @property
    def settings(self) -> dict:
        """Ajustes do perfil ativo (com a chave "perfil")."""
        return self.app.profile_settings()

    def load_profile(self):
        """Preenche os campos com os ajustes do perfil ativo."""
        perfil = self.app.perfil
        ps = self.settings
        self._loading = True
        self.var_wr.set(f"{ps['winrate_minimo']*100:g}")
        self.var_games.set(str(ps["partidas_minimas"]))
        self.var_jg.set(f"{ps['jungle_minimo']*100:g}")
        self.var_patches.set(self._patch_label(ps["patches"]))
        self.var_master.set(bool(ps.get("incluir_mestre")))
        self.var_pages.set(str(ps.get("paginas_por_divisao", 2)))
        self._loading = False
        nome = config.PROFILES[perfil]["nome"]
        self.filter_lbl.config(text=f"Filtro dos junglers do BR · {nome}:")
        self.chk_master.pack_forget()
        self.pages_frame.pack_forget()
        if perfil == "alto":
            self.chk_master.pack(side="left", padx=(12, 0))
        else:
            self.pages_frame.pack(side="left", padx=(12, 0))
        self.update_info()

    @staticmethod
    def _patch_label(n):
        return {1: "Último", 2: "Últimos 2", 3: "Últimos 3", 4: "Últimos 4", 5: "Últimos 5"}.get(n, "Todos")

    def _spin(self, parent, label, var, lo, hi, step):
        ttk.Label(parent, text=label + ":", style="Muted.TLabel").pack(
            side="left", padx=(0 if not parent.winfo_children() else 14, 4))
        sp = tk.Spinbox(parent, from_=lo, to=hi, increment=step, textvariable=var, width=5,
                        bg=FIELD, fg=FG, buttonbackground=FIELD, insertbackground=FG,
                        highlightthickness=0, relief="flat", command=self.save_settings)
        sp.pack(side="left")
        sp.bind("<FocusOut>", lambda e: self.save_settings())
        sp.bind("<Return>", lambda e: self.save_settings())

    def save_settings(self):
        if getattr(self, "_loading", False):
            return
        ps = self.app.full_settings[self.app.perfil]
        try:
            ps["winrate_minimo"] = max(0.0, min(1.0, float(self.var_wr.get().replace(",", ".")) / 100))
            ps["partidas_minimas"] = max(0, int(float(self.var_games.get())))
            ps["jungle_minimo"] = max(0.0, min(1.0, float(self.var_jg.get().replace(",", ".")) / 100))
            if self.app.perfil == "medio":
                ps["paginas_por_divisao"] = max(1, int(float(self.var_pages.get())))
        except ValueError:
            return
        ps["patches"] = {"Último": 1, "Últimos 2": 2, "Últimos 3": 3,
                         "Últimos 4": 4, "Últimos 5": 5}.get(self.var_patches.get(), 0)
        if self.app.perfil == "alto":
            ps["incluir_mestre"] = bool(self.var_master.get())
        config.save_settings(self.app.full_settings)
        self.update_info()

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
                        self.app.champs_tab.fill()
                        self.update_info()
                elif kind == "error":
                    self.set_busy(False)
                    messagebox.showerror("Erro", data)
        except queue.Empty:
            pass
        self.after(300, self._poll)

    def update_info(self):
        try:
            from database import connect, count_matches, jungle_mains
            conn = connect()
            n = count_matches(conn)
            mains = jungle_mains(conn, self.settings)
        except Exception:
            n, mains = 0, []
        self.info_db.config(text=f"Partidas no banco (todos os perfis): {n}   |   "
                                 f"Junglers deste perfil no filtro: {len(mains)}")
        m = self.app.model
        if m is not None:
            i = m.info
            self.info_stats.config(text=f"Estatísticas atuais: {i.get('lados_validos')} partidas de "
                                        f"{i.get('junglers')} junglers (patches {', '.join(i.get('patches') or [])})")
        else:
            self.info_stats.config(text="Estatísticas ainda não calculadas.")
        self.jg_tree.delete(*self.jg_tree.get_children())
        for mm in mains:
            self.jg_tree.insert("", "end", values=(mm["nick"], f"{mm['elo']} · {mm['pdl']}",
                                                   f"{mm['winrate']*100:.1f}%", f"{mm['jungle']*100:.0f}%",
                                                   mm["jogos_coletados"]))
        self.jg_title.config(text=f"Junglers que passam no filtro ({len(mains)})")

    def set_busy(self, busy, collecting=False):
        self.btn_collect.configure(state="disabled" if busy else "normal")
        self.btn_stats.configure(state="disabled" if busy else "normal")
        self.btn_stop.configure(state="normal" if busy and collecting else "disabled")

    def collect(self):
        key = config.load_api_key()
        if not key:
            messagebox.showerror("Sem chave", "Coloque sua chave da Riot no arquivo .env (RIOT_API_KEY=RGAPI-...).")
            return
        self.save_settings()
        self.stop_flag.clear()
        self.set_busy(True, collecting=True)
        settings = dict(self.settings)
        self.collecting_profile = settings["perfil"]
        self.log(f"Iniciando coleta ({config.PROFILES[settings['perfil']]['nome']})...")

        def run():
            try:
                from collector import collect
                from database import connect
                from riot_api import RiotClient
                client = RiotClient(key, config.PLATFORM, config.REGION)
                novas = collect(client, connect(), settings, log=self.log, should_stop=self.stop_flag.is_set)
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
        self.save_settings()
        self.set_busy(True)
        settings = dict(self.settings)
        self.log(f"Calculando estatísticas ({config.PROFILES[settings['perfil']]['nome']})...")

        def run():
            try:
                from database import connect
                from stats import build_stats, save_stats
                s = build_stats(connect(), settings)
                save_stats(s)
                self.log(f"Estatísticas geradas: {s['lados_validos']} partidas de {s['junglers']} junglers.")
                self.q.put(("done", "stats"))
            except Exception as e:
                self.log(f"Erro: {e}")
                self.q.put(("error", str(e)))

        threading.Thread(target=run, daemon=True).start()


if __name__ == "__main__":
    App().mainloop()
