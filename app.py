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


def fmt_pp(x: float) -> str:
    return f"{x*100:+.1f}"


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Recomendador de Picks")
        self.geometry("920x680")
        self.minsize(780, 520)
        self.configure(bg=BG)
        self._style()

        from champions import load_champions
        self.champs = load_champions()
        self.model = None
        self.load_model(silent=True)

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

        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.ui_queue: queue.Queue = queue.Queue()
        self.after(100, self._run_ui_queue)
        self.after(1500, self.check_update)

    def call_in_ui(self, fn):
        """Agenda fn para rodar na thread da interface (seguro de chamar de qualquer thread)."""
        self.ui_queue.put(fn)

    def _run_ui_queue(self):
        try:
            while True:
                self.ui_queue.get_nowait()()
        except queue.Empty:
            pass
        self.after(100, self._run_ui_queue)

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
        s.configure("TNotebook", background=BG, borderwidth=0)
        s.configure("TNotebook.Tab", background=PANEL, foreground=MUTED, padding=(12, 6))
        s.map("TNotebook.Tab", background=[("selected", FIELD)], foreground=[("selected", ACCENT)])
        s.configure("TButton", background=FIELD, foreground=FG, borderwidth=0, padding=(10, 6))
        s.map("TButton", background=[("active", "#2b3549"), ("disabled", PANEL)],
              foreground=[("disabled", MUTED)])
        s.configure("Accent.TButton", background=ACCENT, foreground="#141414")
        s.map("Accent.TButton", background=[("active", "#ddb75a")])
        s.configure("Role.TButton", padding=(14, 6))
        s.configure("RoleOn.TButton", background=ACCENT, foreground="#141414", padding=(14, 6))
        s.map("RoleOn.TButton", background=[("active", "#ddb75a")])
        s.configure("TCheckbutton", background=BG, foreground=FG)
        s.map("TCheckbutton", background=[("active", BG)])
        s.configure("TCombobox", fieldbackground=FIELD, background=FIELD, foreground=FG,
                    arrowcolor=FG, bordercolor=FIELD, lightcolor=FIELD, darkcolor=FIELD)
        s.map("TCombobox", fieldbackground=[("readonly", FIELD)], foreground=[("readonly", FG)],
              selectbackground=[("readonly", FIELD)], selectforeground=[("readonly", FG)],
              background=[("active", "#2b3549"), ("readonly", FIELD)])
        self.option_add("*TCombobox*Listbox.background", FIELD)
        self.option_add("*TCombobox*Listbox.foreground", FG)
        self.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
        self.option_add("*TCombobox*Listbox.selectForeground", "#141414")
        s.configure("Vertical.TScrollbar", background=FIELD, troughcolor=PANEL, bordercolor=PANEL,
                    arrowcolor=MUTED, lightcolor=FIELD, darkcolor=FIELD)
        s.map("Vertical.TScrollbar", background=[("active", "#2b3549")])
        s.configure("TEntry", fieldbackground=FIELD, foreground=FG, insertcolor=FG,
                    bordercolor=FIELD, lightcolor=FIELD, darkcolor=FIELD)
        s.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=FG,
                    rowheight=28, borderwidth=0)
        s.configure("Treeview.Heading", background=FIELD, foreground=MUTED, borderwidth=0)
        s.map("Treeview", background=[("selected", "#2b3549")])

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

        draft = ttk.Frame(self, style="Panel.TFrame")
        draft.pack(fill="x", padx=14, pady=6)
        self.lbl_allies = self._draft_row(draft, "Aliados")
        self.lbl_enemies = self._draft_row(draft, "Inimigos")
        self.lbl_bans = self._draft_row(draft, "Banidos")

        self.title_lbl = ttk.Label(self, text="", style="Muted.TLabel")
        self.title_lbl.pack(anchor="w", padx=14, pady=(10, 2))

        cols = ("pos", "champ", "wr", "base", "rota", "inim", "aliad", "jogos")
        heads = ("#", "Campeão", "WR est.", "Base", "Rota", "Inimigos", "Aliados", "Jogos")
        widths = (36, 180, 80, 70, 70, 80, 80, 80)
        tree_frame = ttk.Frame(self)
        tree_frame.pack(fill="both", expand=True, padx=14)
        self.tree = ttk.Treeview(tree_frame, columns=cols, show="headings", selectmode="browse")
        for c, h, w in zip(cols, heads, widths):
            self.tree.heading(c, text=h, anchor="w" if c == "champ" else "center")
            self.tree.column(c, width=w, anchor="w" if c == "champ" else "center", stretch=(c == "champ"))
        self.tree.tag_configure("best", foreground=GOOD)
        self.tree.tag_configure("few", foreground=MUTED)
        self.tree.pack(side="left", fill="both", expand=True)
        sb = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        sb.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.bind("<<TreeviewSelect>>", self.show_why)

        self.why = ttk.Label(self, text="", style="Muted.TLabel", wraplength=840, justify="left")
        self.why.pack(anchor="w", padx=14, pady=(6, 2))
        self.unavail = ttk.Label(self, text="", style="Muted.TLabel", wraplength=840, justify="left")
        self.unavail.pack(anchor="w", padx=14, pady=(0, 10))

        self.recs = []
        self.title_lbl.config(text="Entre numa seleção de campeões que as sugestões aparecem aqui.")
        self.start()

    def _draft_row(self, parent, label):
        row = ttk.Frame(parent, style="Panel.TFrame")
        row.pack(fill="x", padx=12, pady=3)
        ttk.Label(row, text=f"{label}:", width=9, style="PanelMuted.TLabel").pack(side="left")
        val = ttk.Label(row, text="-", style="Panel.TLabel")
        val.pack(side="left")
        return val

    # ---------- leitura do cliente em segundo plano ----------
    def start(self):
        self.running.set()
        threading.Thread(target=self._worker, daemon=True).start()
        self.after(300, self._poll)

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
            time.sleep(1.2)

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
            self.after(300, self._poll)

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
            if self.last_key != "fora":
                self.last_key = "fora"
            return
        draft, my_champ = parse_session(session, self.selected_rota())
        if draft is None:
            self.status.config(text="O cliente não informou sua rota. Escolha a rota no canto superior direito.")
            return
        self.status.config(text="Seleção de campeões em andamento")
        key = (draft.rota, tuple(draft.aliados), tuple(draft.inimigos), tuple(sorted(draft.banidos)))
        self.last_draft = draft
        if key != self.last_key:
            self.last_key = key
            self.refresh()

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
        self.lbl_allies.config(text=", ".join(name(c) for c, _ in draft.aliados) or "-")
        self.lbl_enemies.config(text=", ".join(name(c) for c in draft.inimigos) or "-")
        self.lbl_bans.config(text=", ".join(name(c) for c in sorted(draft.banidos)) or "-")

        self.tree.delete(*self.tree.get_children())
        self.why.config(text="")
        self.unavail.config(text="")
        if self.app.model is None:
            self.title_lbl.config(text="Sem estatísticas ainda: colete partidas e calcule na aba Dados.")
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
            self.tree.insert("", "end", iid=str(i - 1), tags=(tag,), values=(
                i, name(r.campeao), f"{r.winrate_estimado*100:.1f}%", fmt_pp(p["base"]),
                fmt_pp(p["rota"]), fmt_pp(p["inimigos"]), fmt_pp(p["aliados"]), jogos))
        if self.recs:
            self.tree.selection_set("0")
        unav = self.app.model.unavailable(draft)
        if unav:
            self.unavail.config(text="Indisponíveis (banidos ou já escolhidos): " + ", ".join(name(c) for c in unav))

    def show_why(self, _event=None):
        sel = self.tree.selection()
        if not sel or not self.recs:
            return
        r = self.recs[int(sel[0])]
        det = "; ".join(r.detalhes) if r.detalhes else "sem confrontos relevantes neste draft"
        self.why.config(text=f"{self.app.champs.name(r.campeao)}: {det}")


# ======================================================================
class PoolTab(ttk.Frame):
    def __init__(self, parent, app: App):
        super().__init__(parent)
        self.app = app
        self.rota = "TOP"

        from my_pool import load_pool_names
        self.pool = load_pool_names()

        roles = ttk.Frame(self)
        roles.pack(fill="x", padx=14, pady=(12, 8))
        self.role_buttons = {}
        for p in POSITIONS:
            b = ttk.Button(roles, text=ROLE_SHORT[p], style="Role.TButton",
                           command=lambda p=p: self.select_role(p))
            b.pack(side="left", padx=(0, 6))
            self.role_buttons[p] = b

        body = ttk.Frame(self)
        body.pack(fill="both", expand=True, padx=14, pady=(0, 12))
        body.columnconfigure(0, weight=1)
        body.columnconfigure(2, weight=1)
        body.rowconfigure(1, weight=1)

        # esquerda: todos os campeões
        left_head = ttk.Frame(body)
        left_head.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        ttk.Label(left_head, text="Buscar:", style="Muted.TLabel").pack(side="left")
        self.search = tk.StringVar()
        self.search.trace_add("write", lambda *a: self.fill_all())
        e = ttk.Entry(left_head, textvariable=self.search)
        e.pack(side="left", fill="x", expand=True, padx=(6, 0))
        self.all_list = self._listbox(body, 1, 0)
        self.all_list.bind("<Double-Button-1>", lambda e: self.add())
        self.all_list.bind("<Return>", lambda e: self.add())
        e.bind("<Return>", lambda ev: self.add_first())

        mid = ttk.Frame(body)
        mid.grid(row=1, column=1, padx=10)
        ttk.Button(mid, text="Adicionar  →", style="Accent.TButton", command=self.add).pack(pady=4, fill="x")
        ttk.Button(mid, text="←  Remover", command=self.remove).pack(pady=4, fill="x")

        self.my_title = ttk.Label(body, text="", style="Title.TLabel")
        self.my_title.grid(row=0, column=2, sticky="w", pady=(0, 6))
        self.my_list = self._listbox(body, 1, 2)
        self.my_list.bind("<Double-Button-1>", lambda e: self.remove())
        self.my_list.bind("<Delete>", lambda e: self.remove())

        self.hint = ttk.Label(self, style="Muted.TLabel", wraplength=840, justify="left", text=(
            "Dê dois cliques num campeão para adicionar ou remover. A ordem não importa: "
            "a cada partida o programa ordena do melhor pro pior. Lista vazia = considera todos."))
        self.hint.pack(anchor="w", padx=14, pady=(0, 10))

        self.select_role("TOP")

    def _listbox(self, parent, row, col):
        frame = ttk.Frame(parent)
        frame.grid(row=row, column=col, sticky="nsew")
        lb = tk.Listbox(frame, bg=PANEL, fg=FG, selectbackground=ACCENT, selectforeground="#141414",
                        highlightthickness=0, borderwidth=0, activestyle="none",
                        font=("Segoe UI", 11), selectmode="extended")
        lb.pack(side="left", fill="both", expand=True)
        sb = ttk.Scrollbar(frame, orient="vertical", command=lb.yview)
        sb.pack(side="right", fill="y")
        lb.configure(yscrollcommand=sb.set)
        return lb

    def select_role(self, rota):
        self.rota = rota
        for p, b in self.role_buttons.items():
            b.configure(style="RoleOn.TButton" if p == rota else "Role.TButton")
        self.fill_all()
        self.fill_mine()

    def all_names(self):
        return sorted(self.app.champs.names.values(), key=str.lower)

    def fill_all(self):
        from champions import _normalize
        term = _normalize(self.search.get())
        mine = set(self.pool[self.rota])
        self.all_list.delete(0, "end")
        self.visible_all = [n for n in self.all_names()
                            if n not in mine and (not term or term in _normalize(n))]
        for n in self.visible_all:
            self.all_list.insert("end", n)
        if not self.app.champs.names:
            self.all_list.insert("end", "(sem internet: não deu pra baixar os nomes)")

    def fill_mine(self):
        self.my_list.delete(0, "end")
        names = sorted(self.pool[self.rota], key=str.lower)
        self.visible_mine = names
        for n in names:
            self.my_list.insert("end", n)
        self.my_title.config(text=f"Minha lista: {ROLE_SHORT[self.rota]} ({len(names)})")

    def save(self):
        from my_pool import save_pool_names
        save_pool_names(self.pool)
        self.fill_all()
        self.fill_mine()
        self.app.live_tab.refresh(force=True)

    def add(self):
        sel = [self.visible_all[i] for i in self.all_list.curselection() if i < len(self.visible_all)]
        if not sel:
            return
        for n in sel:
            if n not in self.pool[self.rota]:
                self.pool[self.rota].append(n)
        self.save()

    def add_first(self):
        if self.visible_all:
            self.all_list.selection_clear(0, "end")
            self.all_list.selection_set(0)
            self.add()
            self.search.set("")

    def remove(self):
        sel = {self.visible_mine[i] for i in self.my_list.curselection()}
        if not sel:
            return
        self.pool[self.rota] = [n for n in self.pool[self.rota] if n not in sel]
        self.save()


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
