"""GUI: edytor obwodów w stylu Quirka (przeciągnij i upuść), edytor kodu,
symulacja / IBM, wyniki i logi."""

import logging
import os
import queue
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import ttk, filedialog, messagebox, simpledialog

import matplotlib
matplotlib.use("TkAgg")
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
from qiskit.quantum_info import Statevector

import qc_core as core
from qc_core import LOG, Logtype

APP_NAME = "QC Studio"
MAX_QUBITS = 12
CELL = 54          # rozmiar komórki siatki
GATE = 40          # rozmiar kafelka bramki
GX, GY = 64, 24    # początek siatki na płótnie

GATE_COLORS = {
    "H": "#fde7b0", "X": "#f9c6c6", "Y": "#f9c6c6", "Z": "#f9c6c6",
    "S": "#cfe3fb", "Sdg": "#cfe3fb", "T": "#cfe3fb", "Tdg": "#cfe3fb", "P": "#cfe3fb",
    "SX": "#d9f2d9", "Rx": "#d9f2d9", "Ry": "#d9f2d9", "Rz": "#d9f2d9",
}
PALETTE = [
    ("Podstawowe", ["H", "X", "Y", "Z"]),
    ("Fazy", ["S", "Sdg", "T", "Tdg", "P"]),
    ("Obroty", ["SX", "Rx", "Ry", "Rz"]),
    ("Sterowanie", [core.CONTROL, core.SWAP]),
]
DEFAULT_ANGLE = {"Rx": "pi/2", "Ry": "pi/2", "Rz": "pi/2", "P": "pi/4"}
LEVEL_COLORS = {"CRITICAL": "#c00000", "ERROR": "#d03030", "WARNING": "#b07000",
                "INFO": "#202020", "DEBUG": "#707070", "TRACE": "#a0a0a0"}


class QueueLogHandler(logging.Handler):
    def __init__(self, q):
        super().__init__(level=logging.DEBUG)
        self.q = q
        self.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%H:%M:%S"))

    def emit(self, record):
        self.q.put(("log", (record.levelname, self.format(record))))


# =====================================================================
#  Edytor wizualny
# =====================================================================

class CircuitEditor(ttk.Frame):
    """Siatka kubitów x kolumn. Bramki przeciąga się z palety na siatkę,
    przeciągnięcie bramki poza siatkę ją usuwa, prawy przycisk - menu."""

    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        self.drag = None
        self.locked_text = None   # gdy obwód z kodu nie da się pokazać jako siatka

        self.palette = tk.Canvas(self, height=78, bg="#f6f6f6", highlightthickness=0)
        self.palette.pack(fill="x")
        self.pal_items = []   # (x0, y0, x1, y1, cell_name)
        self._draw_palette()

        frame = ttk.Frame(self)
        frame.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(frame, bg="white", highlightthickness=0)
        xs = ttk.Scrollbar(frame, orient="horizontal", command=self.canvas.xview)
        ys = ttk.Scrollbar(frame, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(xscrollcommand=xs.set, yscrollcommand=ys.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns")
        xs.grid(row=1, column=0, sticky="ew")
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)

        for w in (self.palette, self.canvas):
            w.bind("<ButtonPress-1>", self.on_press)
            w.bind("<B1-Motion>", self.on_motion)
            w.bind("<ButtonRelease-1>", self.on_release)
        self.canvas.bind("<Double-Button-1>", self.on_double)
        self.canvas.bind("<Button-3>", self.on_menu)

    # ---------- rysowanie ----------
    def _draw_tile(self, cv, cx, cy, cell, tag=None, ghost=False):
        p = core.parse_cell(cell)
        if p is None:
            return
        name = p[0]
        tags = (tag,) if tag else ()
        if name == core.CONTROL:
            cv.create_oval(cx - 7, cy - 7, cx + 7, cy + 7, fill="black", tags=tags)
        elif name == core.SWAP:
            d = 8
            cv.create_line(cx - d, cy - d, cx + d, cy + d, width=2, tags=tags)
            cv.create_line(cx - d, cy + d, cx + d, cy - d, width=2, tags=tags)
        else:
            h = GATE / 2
            cv.create_rectangle(cx - h, cy - h, cx + h, cy + h,
                                fill=GATE_COLORS.get(name, "white"),
                                outline="#2060c0" if ghost else "#404040",
                                width=2 if ghost else 1, dash=(3, 2) if ghost else None,
                                tags=tags)
            label = core.cell_label(cell)
            font = ("Segoe UI", 12, "bold") if "\n" not in label else ("Segoe UI", 8, "bold")
            cv.create_text(cx, cy, text=label, font=font, justify="center", tags=tags)

    def _draw_palette(self):
        cv = self.palette
        cv.delete("all")
        self.pal_items.clear()
        x = 10
        for group, cells in PALETTE:
            cv.create_text(x, 10, text=group, anchor="w", font=("Segoe UI", 8), fill="#606060")
            for c in cells:
                cx, cy = x + GATE / 2, 48
                label_cell = core.make_cell(c, 0) if c in core.PARAM_GATES else c
                if c in core.PARAM_GATES:
                    h = GATE / 2
                    cv.create_rectangle(cx - h, cy - h, cx + h, cy + h,
                                        fill=GATE_COLORS[c], outline="#404040")
                    cv.create_text(cx, cy, text=f"{c}(θ)", font=("Segoe UI", 9, "bold"))
                elif c in (core.CONTROL, core.SWAP):
                    h = GATE / 2
                    cv.create_rectangle(cx - h, cy - h, cx + h, cy + h, fill="white", outline="#c0c0c0")
                    self._draw_tile(cv, cx, cy, label_cell)
                else:
                    self._draw_tile(cv, cx, cy, label_cell)
                self.pal_items.append((cx - GATE / 2, cy - GATE / 2, cx + GATE / 2, cy + GATE / 2, c))
                x += GATE + 6
            x += 22
        cv.create_text(x, 48, anchor="w", fill="#808080", font=("Segoe UI", 8),
                       text="Przeciągnij bramkę na kubit. • steruje bramkami w swojej kolumnie.\n"
                            "Upuść poza siatką = usuń. Prawy klik = menu.\n"
                            "Dwuklik na obrocie = zmień kąt.")

    def redraw(self):
        cv = self.canvas
        cv.delete("all")
        app = self.app
        if self.locked_text is not None:
            cv.create_text(16, 16, anchor="nw", fill="#b04000", font=("Segoe UI", 10, "bold"),
                           text="Ten obwód pochodzi z kodu i zawiera elementy, których nie da się "
                                "edytować wizualnie.\nEdytuj go w zakładce 'Kod' (podgląd poniżej).")
            cv.create_text(16, 64, anchor="nw", font=("Consolas", 10), text=self.locked_text)
            bbox = cv.bbox("all") or (0, 0, 100, 100)
            cv.configure(scrollregion=(0, 0, bbox[2] + 20, bbox[3] + 20))
            return

        n, cols = app.n, app.cols
        ncols = max(len(cols) + 4, 14)
        width = GX + ncols * CELL + 20
        # kolumny (tło co druga)
        for c in range(ncols):
            x0 = GX + c * CELL
            if c % 2 == 0:
                cv.create_rectangle(x0, GY - 14, x0 + CELL, GY + n * CELL, fill="#fafafa", outline="")
            cv.create_text(x0 + CELL / 2, GY - 7, text=str(c + 1), fill="#b0b0b0", font=("Segoe UI", 7))
        # przewody
        for q in range(n):
            y = GY + q * CELL + CELL / 2
            cv.create_text(GX - 10, y, text=f"q{q}", anchor="e", font=("Consolas", 11))
            cv.create_line(GX, y, width - 10, y, fill="#909090", width=1)
        # bramki
        for c, col in enumerate(cols):
            col = list(col) + [1] * (n - len(col))
            ctrls, swaps, gates = core._col_parts(col)
            involved = ctrls + swaps + [g[0] for g in gates]
            cx = GX + c * CELL + CELL / 2
            if (ctrls or len(swaps) == 2) and len(involved) > 1:
                y0 = GY + min(involved) * CELL + CELL / 2
                y1 = GY + max(involved) * CELL + CELL / 2
                cv.create_line(cx, y0, cx, y1, width=2)
            for q, cell in enumerate(col[:n]):
                if not core.is_empty(cell):
                    self._draw_tile(cv, cx, GY + q * CELL + CELL / 2, cell)
        cv.configure(scrollregion=(0, 0, width, GY + n * CELL + 20))

    # ---------- pomocnicze ----------
    def _grid_xy(self, event):
        """Współrzędne kursora na płótnie siatki (także gdy przeciągamy z palety)."""
        x = self.canvas.canvasx(event.x_root - self.canvas.winfo_rootx())
        y = self.canvas.canvasy(event.y_root - self.canvas.winfo_rooty())
        return x, y

    def _over_grid(self, event):
        cv = self.canvas
        return (0 <= event.x_root - cv.winfo_rootx() < cv.winfo_width()
                and 0 <= event.y_root - cv.winfo_rooty() < cv.winfo_height())

    def _cell_at(self, x, y):
        c = int((x - GX) // CELL)
        q = int((y - GY) // CELL)
        if x >= GX and y >= GY and 0 <= q < self.app.n and c >= 0:
            return q, c
        return None

    def _get(self, q, c):
        cols = self.app.cols
        if c < len(cols) and q < len(cols[c]):
            return cols[c][q]
        return 1

    def _set(self, q, c, cell):
        cols = self.app.cols
        while len(cols) <= c:
            cols.append([1] * self.app.n)
        cols[c] = list(cols[c]) + [1] * (self.app.n - len(cols[c]))
        cols[c][q] = cell

    # ---------- przeciąganie ----------
    def on_press(self, event):
        if self.locked_text is not None or self.app.busy:
            return
        if event.widget is self.palette:
            for x0, y0, x1, y1, c in self.pal_items:
                if x0 <= event.x <= x1 and y0 <= event.y <= y1:
                    self.drag = {"cell": c, "from": None, "moved": False}
                    return
        else:
            x, y = self._grid_xy(event)
            pos = self._cell_at(x, y)
            if pos and not core.is_empty(self._get(*pos)):
                self.drag = {"cell": self._get(*pos), "from": pos, "moved": False,
                             "start": (event.x_root, event.y_root)}

    def on_motion(self, event):
        if not self.drag:
            return
        d = self.drag
        if d["from"] and not d["moved"]:
            sx, sy = d["start"]
            if abs(event.x_root - sx) + abs(event.y_root - sy) < 5:
                return
            # podnosimy bramkę z siatki
            self._set(*d["from"], 1)
            self.redraw()
        d["moved"] = True
        cv = self.canvas
        cv.delete("ghost")
        if self._over_grid(event):
            x, y = self._grid_xy(event)
            pos = self._cell_at(x, y)
            if pos:
                q, c = pos
                cv.create_rectangle(GX + c * CELL + 2, GY + q * CELL + 2,
                                    GX + (c + 1) * CELL - 2, GY + (q + 1) * CELL - 2,
                                    outline="#2060c0", width=2, tags="ghost")
            cell = d["cell"]
            if cell in core.PARAM_GATES:   # z palety: kąt jeszcze nieznany
                cell = core.make_cell(cell, 0)
            self._draw_tile(cv, x, y, cell, tag="ghost", ghost=True)

    def on_release(self, event):
        d, self.drag = self.drag, None
        self.canvas.delete("ghost")
        if not d:
            return
        if d["from"] and not d["moved"]:
            return  # zwykłe kliknięcie
        pos = None
        if self._over_grid(event):
            pos = self._cell_at(*self._grid_xy(event))
        if pos is None:
            if d["from"]:
                LOG(Logtype.DEBUG, f"Usunięto bramkę {d['cell']} z q{d['from'][0]}")
                self.app.circuit_changed()
            return
        cell = d["cell"]
        if d["from"] is None and cell in core.PARAM_GATES:
            theta = self.ask_angle(cell, DEFAULT_ANGLE[cell])
            if theta is None:
                return
            cell = core.make_cell(cell, theta)
        self._set(*pos, cell)
        LOG(Logtype.DEBUG, f"Bramka {cell} -> q{pos[0]}, kolumna {pos[1] + 1}")
        self.app.circuit_changed()

    def ask_angle(self, name, initial):
        while True:
            s = simpledialog.askstring("Kąt obrotu", f"Kąt dla {name} (np. pi/2, 3*pi/4, 0.5):",
                                       initialvalue=initial, parent=self)
            if s is None:
                return None
            try:
                return core.parse_angle(s)
            except Exception as e:
                messagebox.showerror("Zły kąt", f"Nie rozumiem '{s}': {e}", parent=self)

    def _edit_angle(self, q, c):
        p = core.parse_cell(self._get(q, c))
        if p and p[1] is not None:
            theta = self.ask_angle(p[0], core.fmt_angle(p[1]))
            if theta is not None:
                self._set(q, c, core.make_cell(p[0], theta))
                self.app.circuit_changed()

    def on_double(self, event):
        if self.locked_text is not None or self.app.busy:
            return
        pos = self._cell_at(*self._grid_xy(event))
        if pos:
            self._edit_angle(*pos)

    def on_menu(self, event):
        if self.locked_text is not None or self.app.busy:
            return
        pos = self._cell_at(*self._grid_xy(event))
        if not pos:
            return
        q, c = pos
        cell = self._get(q, c)
        m = tk.Menu(self, tearoff=0)
        p = core.parse_cell(cell)
        if p:
            m.add_command(label=f"Usuń bramkę {core.cell_label(cell).replace(chr(10), ' ')}",
                          command=lambda: (self._set(q, c, 1), self.app.circuit_changed()))
            if p[1] is not None:
                m.add_command(label="Zmień kąt...", command=lambda: self._edit_angle(q, c))
            m.add_separator()
        m.add_command(label=f"Wstaw pustą kolumnę przed {c + 1}", command=lambda: self._insert_col(c))
        if c < len(self.app.cols):
            m.add_command(label=f"Usuń kolumnę {c + 1}", command=lambda: self._delete_col(c))
        m.add_separator()
        m.add_command(label="Wyczyść cały obwód", command=self.app.clear_circuit)
        m.tk_popup(event.x_root, event.y_root)

    def _insert_col(self, c):
        if c < len(self.app.cols):
            self.app.cols.insert(c, [1] * self.app.n)
            self.app.circuit_changed()

    def _delete_col(self, c):
        del self.app.cols[c]
        self.app.circuit_changed()


# =====================================================================
#  Główne okno
# =====================================================================

class App:
    def __init__(self, root, open_path=None):
        self.root = root
        self.q = queue.Queue()
        self.busy = False
        self.n = 2
        self.cols = []
        self.mode = "visual"       # "visual" albo "code" (źródłem prawdy jest kod)
        self.code_qc = None        # obwód z kodu (tryb "code")
        self.code_modified = False
        self.current_file = None
        self.dirty = False
        self.last_result = None
        self._preview_job = None
        self._setting_code = False
        self.applied_code = ""

        log_file = core.setup_logging()
        core.logger.addHandler(QueueLogHandler(self.q))

        root.geometry("1250x820")
        root.minsize(900, 600)
        self._build_menu()
        self._build_toolbar()
        self._build_tabs()
        self.status = ttk.Label(root, text="", anchor="w", relief="sunken", padding=(6, 2))
        self.status.pack(fill="x", side="bottom")

        root.protocol("WM_DELETE_WINDOW", self.on_close)
        LOG(Logtype.INFO, f"Start {APP_NAME}. Log zapisywany do: {log_file}")

        if open_path:
            self.open_file(open_path)
        else:
            self.new_file(ask=False)
        self.root.after(100, self._poll)

    # ---------- budowa okna ----------
    def _build_menu(self):
        mb = tk.Menu(self.root)
        f = tk.Menu(mb, tearoff=0)
        f.add_command(label="Nowy", accelerator="Ctrl+N", command=self.new_file)
        f.add_command(label="Otwórz...", accelerator="Ctrl+O", command=self.open_dialog)
        f.add_command(label="Zapisz", accelerator="Ctrl+S", command=self.save)
        f.add_command(label="Zapisz jako...", accelerator="Ctrl+Shift+S", command=self.save_as)
        f.add_separator()
        f.add_command(label="Zapisz wyniki...", command=self.save_results)
        f.add_command(label="Zapisz wykres wyników...", command=self.save_plot)
        f.add_separator()
        f.add_command(label="Otwórz folder logów", command=lambda: self._open_path(core.LOG_DIR))
        f.add_separator()
        f.add_command(label="Wyjście", command=self.on_close)
        mb.add_cascade(label="Plik", menu=f)
        r = tk.Menu(mb, tearoff=0)
        r.add_command(label="Symuluj", accelerator="F5", command=self.simulate)
        r.add_command(label="Uruchom na IBM...", accelerator="F6", command=self.run_ibm)
        r.add_separator()
        r.add_command(label="Stan konta IBM...", command=self.ibm_account)
        mb.add_cascade(label="Uruchom", menu=r)
        self.root.config(menu=mb)
        b = self.root.bind_all
        b("<Control-n>", lambda e: self.new_file())
        b("<Control-o>", lambda e: self.open_dialog())
        b("<Control-s>", lambda e: self.save())
        b("<Control-S>", lambda e: self.save_as())
        b("<F5>", lambda e: self.simulate())
        b("<F6>", lambda e: self.run_ibm())

    def _build_toolbar(self):
        tb = ttk.Frame(self.root, padding=(6, 4))
        tb.pack(fill="x")
        ttk.Label(tb, text="Kubity:").pack(side="left")
        self.n_var = tk.IntVar(value=self.n)
        self.n_spin = ttk.Spinbox(tb, from_=1, to=MAX_QUBITS, width=4, textvariable=self.n_var,
                                  command=self.on_qubits_change)
        self.n_spin.pack(side="left", padx=(2, 12))
        self.n_spin.bind("<Return>", lambda e: self.on_qubits_change())
        self.n_spin.bind("<FocusOut>", lambda e: self.on_qubits_change())
        ttk.Label(tb, text="Serie:").pack(side="left")
        self.runs_var = tk.IntVar(value=10)
        ttk.Spinbox(tb, from_=1, to=100, width=5, textvariable=self.runs_var).pack(side="left", padx=(2, 12))
        ttk.Label(tb, text="Pomiary na serię:").pack(side="left")
        self.shots_var = tk.IntVar(value=100)
        ttk.Spinbox(tb, from_=1, to=100000, increment=100, width=7,
                    textvariable=self.shots_var).pack(side="left", padx=(2, 12))
        self.sim_btn = ttk.Button(tb, text="▶ Symuluj (F5)", command=self.simulate)
        self.sim_btn.pack(side="left", padx=4)
        self.ibm_btn = ttk.Button(tb, text="⚛ Uruchom na IBM (F6)", command=self.run_ibm)
        self.ibm_btn.pack(side="left", padx=4)
        self.acc_btn = ttk.Button(tb, text="Konto IBM", command=self.ibm_account)
        self.acc_btn.pack(side="left", padx=4)
        self.progress = ttk.Progressbar(tb, mode="determinate", length=120)
        self.progress.pack(side="left", padx=8)

    def _build_tabs(self):
        self.nb = ttk.Notebook(self.root)
        self.nb.pack(fill="both", expand=True)

        # --- obwód ---
        tab = ttk.Frame(self.nb)
        pw = ttk.PanedWindow(tab, orient="vertical")
        pw.pack(fill="both", expand=True)
        self.editor = CircuitEditor(pw, self)
        pw.add(self.editor, weight=3)
        pf = ttk.Frame(pw)
        self.prev_fig = Figure(figsize=(8, 2.2), dpi=90)
        self.prev_canvas = FigureCanvasTkAgg(self.prev_fig, master=pf)
        self.prev_canvas.get_tk_widget().pack(fill="both", expand=True)
        pw.add(pf, weight=2)
        self.nb.add(tab, text="  Obwód  ")

        # --- kod ---
        tab = ttk.Frame(self.nb)
        bar = ttk.Frame(tab, padding=4)
        bar.pack(fill="x")
        ttk.Button(bar, text="Zastosuj kod (Ctrl+Enter)", command=self.apply_code).pack(side="left")
        ttk.Button(bar, text="Odtwórz kod z obwodu", command=self.regen_code).pack(side="left", padx=6)
        ttk.Label(bar, foreground="#606060",
                  text="Kod musi utworzyć zmienną qc (QuantumCircuit). Dostępne: QuantumCircuit, pi, np, math."
                  ).pack(side="left", padx=10)
        tf = ttk.Frame(tab)
        tf.pack(fill="both", expand=True)
        self.code = tk.Text(tf, font=("Consolas", 11), undo=True, wrap="none", tabs=("1c",))
        ys = ttk.Scrollbar(tf, orient="vertical", command=self.code.yview)
        self.code.configure(yscrollcommand=ys.set)
        self.code.pack(side="left", fill="both", expand=True)
        ys.pack(side="right", fill="y")
        self.code.bind("<<Modified>>", self._on_code_modified)
        self.code.bind("<Control-Return>", lambda e: (self.apply_code(), "break")[1])
        for key, fn in (("<Control-o>", self.open_dialog), ("<Control-n>", self.new_file)):
            self.code.bind(key, lambda e, fn=fn: (fn(), "break")[1])
        self.code.bind("<Tab>", lambda e: (self.code.insert("insert", "    "), "break")[1])
        self.nb.add(tab, text="  Kod  ")
        self.code_tab = tab

        # --- wyniki ---
        tab = ttk.Frame(self.nb)
        pw2 = ttk.PanedWindow(tab, orient="horizontal")
        pw2.pack(fill="both", expand=True)
        ff = ttk.Frame(pw2)
        self.res_fig = Figure(figsize=(9, 5), dpi=90)
        self.res_canvas = FigureCanvasTkAgg(self.res_fig, master=ff)
        NavigationToolbar2Tk(self.res_canvas, ff).update()
        self.res_canvas.get_tk_widget().pack(fill="both", expand=True)
        pw2.add(ff, weight=3)
        sf = ttk.Frame(pw2)
        bb = ttk.Frame(sf, padding=4)
        bb.pack(fill="x")
        ttk.Button(bb, text="Zapisz wyniki...", command=self.save_results).pack(side="left")
        ttk.Button(bb, text="Zapisz wykres...", command=self.save_plot).pack(side="left", padx=4)
        self.res_text = tk.Text(sf, font=("Consolas", 10), width=42, state="disabled")
        self.res_text.pack(fill="both", expand=True)
        pw2.add(sf, weight=1)
        self.nb.add(tab, text="  Wyniki  ")
        self.res_tab = tab

        # --- logi ---
        tab = ttk.Frame(self.nb)
        bb = ttk.Frame(tab, padding=4)
        bb.pack(fill="x")
        ttk.Label(bb, text=f"Plik logu: {core.LOG_FILE}").pack(side="left")
        ttk.Button(bb, text="Otwórz folder logów",
                   command=lambda: self._open_path(core.LOG_DIR)).pack(side="right")
        self.log_text = tk.Text(tab, font=("Consolas", 9), state="disabled", wrap="word")
        for lvl, color in LEVEL_COLORS.items():
            self.log_text.tag_configure(lvl, foreground=color)
        self.log_text.pack(fill="both", expand=True)
        self.nb.add(tab, text="  Logi  ")

        self.nb.bind("<<NotebookTabChanged>>", self._on_tab_changed)
        self._last_tab = self.nb.select()

    # ---------- obwód / kod ----------
    def active_circuit(self):
        if self.mode == "code" and self.code_qc is not None:
            return self.code_qc
        return core.build_circuit(self.n, self.cols)

    def circuit_changed(self):
        """Wywoływane po każdej edycji wizualnej - siatka staje się źródłem prawdy."""
        self.cols = core.normalize_cols(self.cols, self.n)
        self.mode = "visual"
        self.code_qc = None
        self._set_code(core.generate_code(self.n, self.cols))
        self.editor.locked_text = None
        self.editor.redraw()
        self.n_spin.state(["!disabled"])
        self.set_dirty()
        self.schedule_preview()

    def clear_circuit(self):
        self.cols = []
        self.circuit_changed()

    def on_qubits_change(self):
        try:
            n = int(self.n_var.get())
        except (tk.TclError, ValueError):
            n = self.n
        n = max(1, min(MAX_QUBITS, n))
        self.n_var.set(n)
        if n == self.n:
            return
        lost = any(not core.is_empty(c) for col in self.cols for c in col[n:])
        if lost and not messagebox.askyesno(APP_NAME, "Usunięcie kubitów skasuje stojące na nich bramki. Kontynuować?"):
            self.n_var.set(self.n)
            return
        self.n = n
        LOG(Logtype.DEBUG, f"Liczba kubitów: {n}")
        self.circuit_changed()

    def _set_code(self, text):
        self._setting_code = True
        self.code.delete("1.0", "end")
        self.code.insert("1.0", text)
        self.code.edit_modified(False)
        self.code.edit_reset()
        self.applied_code = text
        self.code_modified = False
        self._setting_code = False

    def _on_code_modified(self, _e=None):
        if self.code.edit_modified() and not self._setting_code:
            self.code_modified = True
            self.set_dirty()

    def regen_code(self):
        if self.mode == "code" and self.editor.locked_text is not None:
            messagebox.showinfo(APP_NAME, "Tego obwodu nie da się przedstawić jako siatkę, więc kodu nie można odtworzyć.")
            return
        self._set_code(core.generate_code(self.n, self.cols))

    def apply_code(self, quiet=False):
        """Wykonuje kod. Zwraca True, jeśli się udało."""
        text = self.code.get("1.0", "end-1c")
        try:
            qc = core.run_code(text)
        except Exception as e:
            LOG(Logtype.ERROR, f"Błąd w kodzie: {type(e).__name__}: {e}")
            messagebox.showerror("Błąd w kodzie", f"{type(e).__name__}: {e}")
            return False
        self.mode = "code"
        self.code_qc = qc
        self.applied_code = text
        self.code_modified = False
        self.code.edit_modified(False)
        try:
            n, cols, warns = core.circuit_to_cols(qc)
            for w in warns:
                LOG(Logtype.WARN, w)
            if n > MAX_QUBITS:
                raise core.UnsupportedCircuit(f"edytor wizualny obsługuje do {MAX_QUBITS} kubitów")
            self.n, self.cols = n, cols
            self.n_var.set(n)
            self.editor.locked_text = None
            self.n_spin.state(["!disabled"])
            LOG(Logtype.INFO, f"Zastosowano kod: {n} kubitów, {len(cols)} kolumn (edytowalny wizualnie)")
        except core.UnsupportedCircuit as e:
            LOG(Logtype.WARN, f"Obwód tylko w trybie kodu: {e}")
            self.n = qc.num_qubits
            self.n_var.set(self.n)
            self.editor.locked_text = f"Powód: {e}\n\n{qc.draw('text', fold=-1)}"
            self.n_spin.state(["disabled"])
        self.editor.redraw()
        self.set_dirty()
        self.schedule_preview()
        return True

    def _on_tab_changed(self, _e=None):
        prev, self._last_tab = self._last_tab, self.nb.select()
        if prev == self._last_tab:
            return
        if prev == str(self.code_tab) and self.code_modified:
            ans = messagebox.askyesnocancel(APP_NAME, "Kod został zmieniony. Zastosować zmiany?\n"
                                                      "(Nie = przywróć kod zgodny z obwodem)")
            if ans is None:
                self.nb.select(self.code_tab)
                self._last_tab = str(self.code_tab)
            elif ans:
                if not self.apply_code():
                    self.nb.select(self.code_tab)
                    self._last_tab = str(self.code_tab)
            else:
                self._set_code(self.applied_code)

    # ---------- podgląd na żywo ----------
    def schedule_preview(self):
        if self._preview_job:
            self.root.after_cancel(self._preview_job)
        self._preview_job = self.root.after(120, self.update_preview)

    def update_preview(self):
        self._preview_job = None
        fig = self.prev_fig
        fig.clear()
        ax = fig.subplots()
        try:
            qc = core.prepare(self.active_circuit())
            n = qc.num_qubits
            if n > 16:
                raise ValueError("podgląd dla maks. 16 kubitów")
            probs = Statevector(qc).probabilities()
            # od najbardziej prawdopodobnego; przy remisie w kolejności stanów
            order = sorted(range(len(probs)), key=lambda i: (-round(probs[i], 12), i))
            if n <= 5:
                labels = [format(i, f"0{n}b") for i in order]
                ax.bar(range(len(order)), [probs[i] for i in order], color=core.COLORS[0])
                ax.set_xticks(range(len(order)), labels, rotation=90 if n >= 4 else 0,
                              fontsize=7 if n >= 4 else 9, family="monospace")
                ax.set_title(f"Prawdopodobieństwa stanów |q{n - 1}…q0⟩ (podgląd na żywo, bez szumu)", fontsize=9)
            else:
                top = order[:16]
                ax.bar(range(len(top)), [probs[i] for i in top], color=core.COLORS[0])
                ax.set_xticks(range(len(top)), [format(i, f"0{n}b") for i in top],
                              rotation=90, fontsize=7, family="monospace")
                ax.set_title(f"16 najbardziej prawdopodobnych z {2 ** n} stanów |q{n - 1}…q0⟩ "
                             "(podgląd na żywo, bez szumu)", fontsize=9)
            ax.set_ylim(0, 1.05)
            core._style(ax)
        except Exception as e:
            ax.axis("off")
            ax.text(0.5, 0.5, f"Brak podglądu: {e}", ha="center", va="center", color="#b04000")
        fig.tight_layout()
        self.prev_canvas.draw_idle()

    # ---------- pliki ----------
    def set_dirty(self, value=True):
        self.dirty = value
        name = Path(self.current_file).name if self.current_file else "bez nazwy"
        self.root.title(f"{APP_NAME} - {name}{' *' if value else ''}")

    def _confirm_discard(self):
        if not self.dirty:
            return True
        ans = messagebox.askyesnocancel(APP_NAME, "Zapisać zmiany w obwodzie?")
        if ans is None:
            return False
        return self.save() if ans else True

    def new_file(self, ask=True):
        if ask and not self._confirm_discard():
            return
        self.n, self.cols = 2, []
        self.n_var.set(2)
        self.current_file = None
        self.circuit_changed()
        self.set_dirty(False)
        LOG(Logtype.INFO, "Nowy obwód")

    def open_dialog(self):
        if not self._confirm_discard():
            return
        path = filedialog.askopenfilename(title="Otwórz obwód", initialdir=core.BASE_DIR,
                                          filetypes=[("Obwód kwantowy", "*.qc"), ("Wszystkie pliki", "*.*")])
        if path:
            self.open_file(path)

    def open_file(self, path):
        try:
            data = core.load_qc(path)
        except Exception as e:
            LOG(Logtype.ERROR, f"Nie udało się wczytać {path}: {e}")
            messagebox.showerror(APP_NAME, f"Nie udało się wczytać pliku:\n{e}")
            return
        self.current_file = str(path)
        self.runs_var.set(data.get("runs", self.runs_var.get()))
        self.shots_var.set(data.get("shots", self.shots_var.get()))
        if data["mode"] == "code":
            self._set_code(data["code"])
            if not self.apply_code():
                self.nb.select(self.code_tab)
        else:
            self.n = max(1, min(MAX_QUBITS, int(data["num_qubits"])))
            self.n_var.set(self.n)
            self.cols = data["cols"]
            self.circuit_changed()
        self.set_dirty(False)

    def _qc_data(self):
        if self.code_modified:
            self.apply_code()
        data = {"num_qubits": self.n, "mode": self.mode, "cols": self.cols,
                "code": self.code.get("1.0", "end-1c"),
                "runs": self.runs_var.get(), "shots": self.shots_var.get()}
        if self.mode == "code" and self.code_qc is not None:
            data["num_qubits"] = self.code_qc.num_qubits
        return data

    def save(self):
        if not self.current_file:
            return self.save_as()
        try:
            core.save_qc(self.current_file, self._qc_data())
        except Exception as e:
            LOG(Logtype.ERROR, f"Błąd zapisu: {e}")
            messagebox.showerror(APP_NAME, f"Błąd zapisu:\n{e}")
            return False
        self.set_dirty(False)
        self.status.config(text=f"Zapisano {self.current_file}")
        return True

    def save_as(self):
        path = filedialog.asksaveasfilename(title="Zapisz obwód", defaultextension=".qc",
                                            initialdir=core.BASE_DIR,
                                            filetypes=[("Obwód kwantowy", "*.qc")])
        if not path:
            return False
        self.current_file = path
        return self.save()

    def save_results(self):
        if not self.last_result:
            messagebox.showinfo(APP_NAME, "Brak wyników - najpierw uruchom symulację albo IBM.")
            return
        src = "ibm" if self.last_result["source"] == "IBM" else "sym"
        path = filedialog.asksaveasfilename(
            title="Zapisz wyniki", defaultextension=".json", initialdir=core.BASE_DIR,
            initialfile=f"wyniki_{src}_{self.last_result['timestamp'].replace(':', '-')}",
            filetypes=[("JSON (pełne dane + obwód)", "*.json"), ("CSV (Excel)", "*.csv")])
        if path:
            try:
                core.save_results(path, self.last_result, self.last_result.get("_circuit"))
                self.status.config(text=f"Zapisano wyniki: {path}")
            except Exception as e:
                LOG(Logtype.ERROR, f"Błąd zapisu wyników: {e}")
                messagebox.showerror(APP_NAME, str(e))

    def save_plot(self):
        if not self.last_result:
            messagebox.showinfo(APP_NAME, "Brak wykresu - najpierw uruchom symulację albo IBM.")
            return
        path = filedialog.asksaveasfilename(title="Zapisz wykres", defaultextension=".png",
                                            initialdir=core.BASE_DIR,
                                            filetypes=[("PNG", "*.png"), ("SVG", "*.svg"), ("PDF", "*.pdf")])
        if path:
            self.res_fig.savefig(path, dpi=150, bbox_inches="tight")
            LOG(Logtype.INFO, f"Zapisano wykres: {path}")

    def _open_path(self, p):
        Path(p).mkdir(exist_ok=True)
        os.startfile(p)

    # ---------- uruchamianie ----------
    def _prepare_run(self):
        if self.busy:
            return None
        if self.code_modified and not self.apply_code():
            return None
        try:
            qc = self.active_circuit()
            runs, shots = int(self.runs_var.get()), int(self.shots_var.get())
        except Exception as e:
            messagebox.showerror(APP_NAME, str(e))
            return None
        if qc.size() == 0:
            LOG(Logtype.WARN, "Obwód jest pusty - wynikiem będą same zera.")
        return qc, runs, shots

    def _start_worker(self, label, fn, kind="result"):
        self.busy = True
        self.sim_btn.state(["disabled"])
        self.ibm_btn.state(["disabled"])
        self.acc_btn.state(["disabled"])
        self.progress.configure(mode="indeterminate")
        self.progress.start(12)
        self.status.config(text=label)
        circuit = self._qc_data()

        def work():
            try:
                res = fn()
                if kind == "result":
                    res["_circuit"] = circuit
                self.q.put((kind, res))
            except Exception as e:
                LOG(Logtype.ERROR, f"{type(e).__name__}: {e}")
                self.q.put(("error", f"{type(e).__name__}: {e}"))
        threading.Thread(target=work, daemon=True).start()

    def simulate(self):
        p = self._prepare_run()
        if p:
            qc, runs, shots = p
            self._start_worker("Symulacja...", lambda: core.simulate(qc, runs, shots))

    def run_ibm(self):
        """Krok 1: wycena (łączy się z IBM, kompiluje, liczy RU). Nic nie wysyła."""
        p = self._prepare_run()
        if not p:
            return
        qc, runs, shots = p
        if not core.APIKEY_FILE.exists():
            messagebox.showerror(APP_NAME, f"Brak pliku z kluczem: {core.APIKEY_FILE}")
            return
        status = lambda s: self.q.put(("status", s))
        self._start_worker("Wycena zadania na IBM...",
                           lambda: (qc, core.ibm_quote(qc, runs, shots, status)), kind="quote")

    def ibm_account(self):
        """Pokazuje, ile zostało na koncie IBM. Nic nie wysyła i nie zużywa RU."""
        if self.busy:
            return
        if not core.APIKEY_FILE.exists():
            messagebox.showerror(APP_NAME, f"Brak pliku z kluczem: {core.APIKEY_FILE}")
            return
        status = lambda s: self.q.put(("status", s))
        self._start_worker("Pobieranie stanu konta IBM...",
                           lambda: core.ibm_account(status), kind="account")

    def _confirm_ibm(self, qc, quote):
        """Krok 2: pokazuje wycenę i po potwierdzeniu wysyła zadanie."""
        self.status.config(text=f"Wycena: ~{quote['estimated_s']:.1f} s ≈ {quote['estimated_ru']:.3f} RU")
        warn = quote["remaining_ru"] is not None and quote["estimated_ru"] > quote["remaining_ru"]
        ask = messagebox.askyesno if not warn else (
            lambda t, m: messagebox.askyesno(t, m, icon="warning", default="no"))
        if not ask("Wysłać na IBM?", core.quote_text(quote) + "\n\nWysłać zadanie?"):
            LOG(Logtype.INFO, "Wysyłanie na IBM anulowane.")
            return
        status = lambda s: self.q.put(("status", s))
        self._start_worker(f"Wysyłanie na {quote['backend_name']}...",
                           lambda: core.ibm_submit(qc, quote, status))

    def _finish_worker(self):
        self.busy = False
        self.sim_btn.state(["!disabled"])
        self.ibm_btn.state(["!disabled"])
        self.acc_btn.state(["!disabled"])
        self.progress.stop()
        self.progress.configure(mode="determinate", value=0)

    def show_result(self, res):
        self.last_result = res
        try:
            core.plot_results(self.res_fig, res)
        except Exception as e:
            LOG(Logtype.ERROR, f"Błąd rysowania wykresu: {e}")
        self.res_canvas.draw_idle()
        self.res_text.configure(state="normal")
        self.res_text.delete("1.0", "end")
        self.res_text.insert("1.0", core.summary_text(res))
        self.res_text.configure(state="disabled")
        self.nb.select(self.res_tab)
        where = "symulacji" if res["source"] == "symulacja" else f"IBM ({res['backend']})"
        self.status.config(text=f"Gotowe: wyniki z {where}. Zapisz je przez Plik > Zapisz wyniki.")

    def _poll(self):
        try:
            while True:
                kind, payload = self.q.get_nowait()
                if kind == "log":
                    lvl, msg = payload
                    self.log_text.configure(state="normal")
                    self.log_text.insert("end", msg + "\n", lvl)
                    self.log_text.see("end")
                    self.log_text.configure(state="disabled")
                elif kind == "status":
                    self.status.config(text=payload)
                elif kind == "result":
                    self._finish_worker()
                    self.show_result(payload)
                elif kind == "account":
                    self._finish_worker()
                    self.status.config(text=f"Konto IBM: zostało {payload['remaining_ru']} RU")
                    messagebox.showinfo("Stan konta IBM", core.account_text(payload))
                elif kind == "quote":
                    self._finish_worker()
                    self._confirm_ibm(*payload)
                elif kind == "error":
                    self._finish_worker()
                    self.status.config(text="Błąd - szczegóły w zakładce Logi")
                    messagebox.showerror(APP_NAME, payload)
        except queue.Empty:
            pass
        self.root.after(100, self._poll)

    def on_close(self):
        if self.busy and not messagebox.askyesno(
                APP_NAME, "Zadanie wciąż trwa (zadanie na IBM i tak się wykona). Zamknąć?"):
            return
        if not self._confirm_discard():
            return
        LOG(Logtype.INFO, "Zamykanie programu.")
        self.root.destroy()


def main():
    try:   # ostre czcionki na ekranach HiDPI w Windows
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    root = tk.Tk()
    path = sys.argv[1] if len(sys.argv) > 1 else None
    App(root, path)
    root.mainloop()


if __name__ == "__main__":
    main()
