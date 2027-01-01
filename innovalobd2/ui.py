"""Interfaccia grafica in italiano di InnovalOBD2."""

from __future__ import annotations

import queue
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from innovalobd2.decode import UNAVAILABLE, SignalReading, describe_dtc
from innovalobd2.obd_client import ObdClient
from innovalobd2.pcan_basic import PcanBasic
from innovalobd2.recorder import SIGNAL_ORDER, SessionRecorder, chart_limits
from innovalobd2.simulator import DemoSource

try:
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    from matplotlib.figure import Figure
except ImportError:  # pragma: no cover - l'avvio mostra l'errore
    FigureCanvasTkAgg = None
    Figure = None


BG = "#f4f1ea"
PANEL = "#ffffff"
INK = "#1c2430"
MUTED = "#5c6770"
ACCENT = "#0f5c4c"
ACCENT_DARK = "#0a3f35"
WARN = "#8a4b08"
WARN_BG = "#f3d7a1"
DANGER = "#8f1d1d"
CARD_BORDER = "#d9d3c7"


class InnovalApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("InnovalOBD2")
        self.geometry("1220x860")
        self.minsize(1040, 740)
        self.configure(bg=BG)

        self.pcan = PcanBasic()
        self.obd = ObdClient(self.pcan)
        self.demo: DemoSource | None = None
        self.mode = "veicolo"  # veicolo | simulazione
        self.recorder = SessionRecorder()
        self.latest: dict[str, SignalReading] = {}
        self._worker_stop = threading.Event()
        self._ui_queue: queue.Queue = queue.Queue()
        self._vehicle_readings: dict[str, SignalReading] | None = None
        self._poll_vehicle = False
        self._live_t0 = time.monotonic()
        self._record_t0 = 0.0
        self._busy = False

        self._build_style()
        self._build()
        self.refresh_adapter_status()
        self.after(120, self._poll_queue)
        self.after(400, self._tick_live)
        threading.Thread(target=self._vehicle_loop, daemon=True).start()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_style(self) -> None:
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("TFrame", background=BG)
        style.configure("Card.TFrame", background=PANEL)
        style.configure("TLabel", background=BG, foreground=INK, font=("Segoe UI", 10))
        style.configure("Title.TLabel", background=ACCENT_DARK, foreground="#ffffff", font=("Segoe UI", 18, "bold"))
        style.configure("Sub.TLabel", background=ACCENT_DARK, foreground="#d7efe8", font=("Segoe UI", 10))
        style.configure("Status.TLabel", background=BG, foreground=INK, font=("Segoe UI", 11, "bold"))
        style.configure("Muted.TLabel", background=PANEL, foreground=MUTED, font=("Segoe UI", 9))
        style.configure("CardTitle.TLabel", background=PANEL, foreground=MUTED, font=("Segoe UI", 10))
        style.configure("CardValue.TLabel", background=PANEL, foreground=ACCENT_DARK, font=("Segoe UI", 20, "bold"))
        style.configure("Missing.TLabel", background=PANEL, foreground=DANGER, font=("Segoe UI", 11, "bold"))
        style.configure("TNotebook", background=BG, borderwidth=0)
        style.configure("TNotebook.Tab", font=("Segoe UI", 11), padding=(16, 8))
        style.configure("Accent.TButton", font=("Segoe UI", 10, "bold"), padding=(12, 7))
        style.configure("TButton", font=("Segoe UI", 10), padding=(10, 6))
        style.configure("Treeview", font=("Segoe UI", 10), rowheight=26, background=PANEL, fieldbackground=PANEL)
        style.configure("Treeview.Heading", font=("Segoe UI", 10, "bold"))

    def _build(self) -> None:
        header = tk.Frame(self, bg=ACCENT_DARK)
        header.pack(fill="x")
        tk.Label(
            header,
            text="InnovalOBD2",
            bg=ACCENT_DARK,
            fg="#ffffff",
            font=("Segoe UI", 20, "bold"),
        ).pack(side="left", padx=18, pady=12)
        tk.Label(
            header,
            text="Diagnosi OBD-II con adattatore PEAK PCAN",
            bg=ACCENT_DARK,
            fg="#d7efe8",
            font=("Segoe UI", 11),
        ).pack(side="left", padx=8)

        self.banner = tk.Label(
            self,
            text="",
            bg=WARN_BG,
            fg=WARN,
            font=("Segoe UI", 11, "bold"),
            pady=6,
        )

        body = ttk.Frame(self)
        body.pack(fill="both", expand=True, padx=14, pady=10)

        status_row = ttk.Frame(body)
        status_row.pack(fill="x", pady=(0, 8))
        self.status_var = tk.StringVar(value="Controllo adattatore…")
        ttk.Label(status_row, textvariable=self.status_var, style="Status.TLabel").pack(side="left")
        ttk.Button(status_row, text="Aggiorna stato", command=self.refresh_adapter_status).pack(side="right")

        self.notebook = ttk.Notebook(body)
        self.notebook.pack(fill="both", expand=True)

        self.tab_link = ttk.Frame(self.notebook)
        self.tab_alarm = ttk.Frame(self.notebook)
        self.tab_live = ttk.Frame(self.notebook)
        self.tab_chart = ttk.Frame(self.notebook)
        self.tab_pinout = ttk.Frame(self.notebook)
        self.notebook.add(self.tab_link, text="Collegamento")
        self.notebook.add(self.tab_alarm, text="Allarmi")
        self.notebook.add(self.tab_live, text="Dati motore")
        self.notebook.add(self.tab_chart, text="Grafici e registrazione")
        self.notebook.add(self.tab_pinout, text="Cavo OBD-II")

        self._build_link_tab()
        self._build_alarm_tab()
        self._build_live_tab()
        self._build_chart_tab()
        self._build_pinout_tab()

    def _build_link_tab(self) -> None:
        card = tk.Frame(self.tab_link, bg=PANEL, highlightbackground=CARD_BORDER, highlightthickness=1)
        card.pack(fill="x", padx=8, pady=8)
        tk.Label(
            card,
            text="Collegamento al veicolo",
            bg=PANEL,
            fg=INK,
            font=("Segoe UI", 14, "bold"),
        ).pack(anchor="w", padx=16, pady=(14, 4))
        tk.Label(
            card,
            text=(
                "Il collegamento reale usa l'API PCAN-Basic e l'adattatore PEAK, di solito un PCAN-USB. "
                "Se l'adattatore o il driver mancano, l'app resta aperta e lo segnala. "
                "Nessun valore del veicolo viene inventato."
            ),
            bg=PANEL,
            fg=MUTED,
            font=("Segoe UI", 10),
            wraplength=980,
            justify="left",
        ).pack(anchor="w", padx=16, pady=(0, 10))

        buttons = tk.Frame(card, bg=PANEL)
        buttons.pack(anchor="w", padx=16, pady=(0, 14))
        self.connect_btn = ttk.Button(buttons, text="Collega adattatore", style="Accent.TButton", command=self.connect_vehicle)
        self.connect_btn.pack(side="left", padx=(0, 8))
        self.disconnect_btn = ttk.Button(buttons, text="Scollega", command=self.disconnect_vehicle)
        self.disconnect_btn.pack(side="left")

        sim = tk.Frame(self.tab_link, bg="#fff8ec", highlightbackground="#e2c48a", highlightthickness=1)
        sim.pack(fill="x", padx=8, pady=8)
        tk.Label(
            sim,
            text="Modalità simulazione — dati non reali",
            bg="#fff8ec",
            fg=WARN,
            font=("Segoe UI", 13, "bold"),
        ).pack(anchor="w", padx=16, pady=(12, 4))
        tk.Label(
            sim,
            text=(
                "La simulazione serve solo a provare schermate, registrazione e grafici senza auto. "
                "È separata dal collegamento all'adattatore. I numeri mostrati non sono letture del veicolo."
            ),
            bg="#fff8ec",
            fg=INK,
            font=("Segoe UI", 10),
            wraplength=980,
            justify="left",
        ).pack(anchor="w", padx=16, pady=(0, 8))
        sim_buttons = tk.Frame(sim, bg="#fff8ec")
        sim_buttons.pack(anchor="w", padx=16, pady=(0, 14))
        self.demo_start_btn = ttk.Button(sim_buttons, text="Avvia simulazione", command=self.start_demo)
        self.demo_start_btn.pack(side="left", padx=(0, 8))
        self.demo_stop_btn = ttk.Button(sim_buttons, text="Ferma simulazione", command=self.stop_demo)
        self.demo_stop_btn.pack(side="left")

        note = tk.Frame(self.tab_link, bg=PANEL, highlightbackground=CARD_BORDER, highlightthickness=1)
        note.pack(fill="both", expand=True, padx=8, pady=8)
        tk.Label(
            note,
            text="Cosa dipende dal veicolo",
            bg=PANEL,
            fg=INK,
            font=("Segoe UI", 13, "bold"),
        ).pack(anchor="w", padx=16, pady=(12, 6))
        tk.Label(
            note,
            text=(
                "• Giri motore: PID standard 0x0C, presente su quasi tutti i veicoli OBD-II.\n"
                "• Temperatura liquido di raffreddamento: PID standard 0x05.\n"
                "• Coppia erogata: PID 0x62 e 0x63. Se manca la coppia di riferimento, i N·m non vengono calcolati.\n"
                "• Pressione turbo: PID standard 0x70, solo se l'ECU dichiara il sensore. Molte auto non lo espongono.\n"
                "• Pressione olio motore: non esiste un PID OBD-II standard. L'app mostra che l'ECU non ha fornito il valore."
            ),
            bg=PANEL,
            fg=INK,
            font=("Segoe UI", 10),
            justify="left",
            anchor="w",
        ).pack(anchor="w", padx=16, pady=(0, 14))

    def _build_alarm_tab(self) -> None:
        intro = ttk.Frame(self.tab_alarm)
        intro.pack(fill="x", padx=8, pady=(8, 4))
        ttk.Label(
            intro,
            text="Codici di guasto memorizzati e in attesa. La cancellazione chiede sempre conferma.",
        ).pack(anchor="w")

        actions = ttk.Frame(self.tab_alarm)
        actions.pack(fill="x", padx=8, pady=6)
        self.read_dtc_btn = ttk.Button(actions, text="Leggi codici", style="Accent.TButton", command=self.read_alarms)
        self.read_dtc_btn.pack(side="left", padx=(0, 8))
        self.clear_dtc_btn = ttk.Button(actions, text="Cancella codici", command=self.clear_alarms)
        self.clear_dtc_btn.pack(side="left")

        self.alarm_status = tk.StringVar(value="Nessuna lettura eseguita.")
        ttk.Label(self.tab_alarm, textvariable=self.alarm_status).pack(anchor="w", padx=8, pady=(0, 6))

        lists = ttk.Frame(self.tab_alarm)
        lists.pack(fill="both", expand=True, padx=8, pady=4)
        lists.columnconfigure(0, weight=1)
        lists.columnconfigure(1, weight=1)
        lists.rowconfigure(1, weight=1)

        ttk.Label(lists, text="Codici memorizzati").grid(row=0, column=0, sticky="w", padx=(0, 8))
        ttk.Label(lists, text="Codici in attesa").grid(row=0, column=1, sticky="w", padx=(8, 0))

        self.stored_tree = self._dtc_tree(lists)
        self.pending_tree = self._dtc_tree(lists)
        self.stored_tree.grid(row=1, column=0, sticky="nsew", padx=(0, 8), pady=4)
        self.pending_tree.grid(row=1, column=1, sticky="nsew", padx=(8, 0), pady=4)

    def _dtc_tree(self, parent) -> ttk.Treeview:
        tree = ttk.Treeview(parent, columns=("codice", "descrizione"), show="headings", height=12)
        tree.heading("codice", text="Codice")
        tree.heading("descrizione", text="Descrizione")
        tree.column("codice", width=90, anchor="center")
        tree.column("descrizione", width=360, anchor="w")
        return tree

    def _build_live_tab(self) -> None:
        ttk.Label(
            self.tab_live,
            text="Valori letti dall'ECU. Se un dato non arriva, compare che l'ECU non lo ha fornito.",
        ).pack(anchor="w", padx=8, pady=(10, 6))

        grid = tk.Frame(self.tab_live, bg=BG)
        grid.pack(fill="both", expand=True, padx=8, pady=4)
        for col in range(3):
            grid.columnconfigure(col, weight=1)
        for row in range(2):
            grid.rowconfigure(row, weight=1)

        self.cards: dict[str, dict[str, tk.Label]] = {}
        specs = (
            ("rpm", "Giri motore"),
            ("torque", "Coppia erogata"),
            ("boost", "Pressione turbo"),
            ("coolant", "Temperatura liquido di raffreddamento"),
            ("oil", "Pressione olio motore"),
        )
        for index, (key, title) in enumerate(specs):
            row, col = divmod(index, 3)
            card = tk.Frame(grid, bg=PANEL, highlightbackground=CARD_BORDER, highlightthickness=1)
            card.grid(row=row, column=col, sticky="nsew", padx=6, pady=6)
            title_lbl = tk.Label(card, text=title, bg=PANEL, fg=MUTED, font=("Segoe UI", 11))
            title_lbl.pack(anchor="w", padx=14, pady=(14, 4))
            value_lbl = tk.Label(card, text="—", bg=PANEL, fg=ACCENT_DARK, font=("Segoe UI", 22, "bold"), wraplength=320, justify="left")
            value_lbl.pack(anchor="w", padx=14, pady=4)
            detail_lbl = tk.Label(card, text="", bg=PANEL, fg=MUTED, font=("Segoe UI", 9), wraplength=320, justify="left")
            detail_lbl.pack(anchor="w", padx=14, pady=(0, 14))
            self.cards[key] = {"value": value_lbl, "detail": detail_lbl}

        self._show_idle_readings("In attesa di collegamento. Nessun dato del veicolo.")

    def _build_chart_tab(self) -> None:
        actions = ttk.Frame(self.tab_chart)
        actions.pack(fill="x", padx=8, pady=8)
        self.record_btn = ttk.Button(actions, text="Avvia registrazione", style="Accent.TButton", command=self.toggle_record)
        self.record_btn.pack(side="left", padx=(0, 8))
        ttk.Button(actions, text="Salva grafico…", command=self.save_chart).pack(side="left", padx=(0, 8))
        ttk.Button(actions, text="Salva dati registrati…", command=self.save_data).pack(side="left")
        self.record_status = tk.StringVar(value="Registrazione ferma. Campioni: 0")
        ttk.Label(actions, textvariable=self.record_status).pack(side="right")

        if Figure is None or FigureCanvasTkAgg is None:
            ttk.Label(
                self.tab_chart,
                text="Per i grafici installare matplotlib: pip install matplotlib",
            ).pack(anchor="w", padx=8)
            self.chart_canvas = None
            self.figure = None
            return

        self.figure = Figure(figsize=(10, 6.4), dpi=100, facecolor=BG)
        self.chart_axes = self.figure.subplots(5, 1, sharex=True)
        self.figure.subplots_adjust(left=0.12, right=0.98, top=0.92, bottom=0.08, hspace=0.55)
        self.chart_canvas = FigureCanvasTkAgg(self.figure, master=self.tab_chart)
        self.chart_canvas.get_tk_widget().pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self._redraw_chart()

    def _build_pinout_tab(self) -> None:
        outer = ttk.Frame(self.tab_pinout)
        outer.pack(fill="both", expand=True, padx=8, pady=8)

        canvas = tk.Canvas(outer, bg=BG, highlightthickness=0)
        scroll = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)

        body = ttk.Frame(canvas)
        window_id = canvas.create_window((0, 0), window=body, anchor="nw")

        def _sync_scroll(_event=None) -> None:
            canvas.configure(scrollregion=canvas.bbox("all"))
            canvas.itemconfigure(window_id, width=canvas.winfo_width())

        body.bind("<Configure>", _sync_scroll)
        canvas.bind("<Configure>", _sync_scroll)

        def _wheel(event) -> None:
            if getattr(event, "delta", 0):
                canvas.yview_scroll(int(-event.delta / 120), "units")
            elif getattr(event, "num", None) == 4:
                canvas.yview_scroll(-1, "units")
            elif getattr(event, "num", None) == 5:
                canvas.yview_scroll(1, "units")

        def _bind_wheel(_event=None) -> None:
            canvas.bind_all("<MouseWheel>", _wheel)
            canvas.bind_all("<Button-4>", _wheel)
            canvas.bind_all("<Button-5>", _wheel)

        def _unbind_wheel(_event=None) -> None:
            canvas.unbind_all("<MouseWheel>")
            canvas.unbind_all("<Button-4>")
            canvas.unbind_all("<Button-5>")

        canvas.bind("<Enter>", _bind_wheel)
        canvas.bind("<Leave>", _unbind_wheel)

        ttk.Label(
            body,
            text="Cavo tra l'adattatore PEAK e la presa OBD-II — Audi A4 B9",
            font=("Segoe UI", 13, "bold"),
        ).pack(anchor="w", pady=(2, 4))
        ttk.Label(
            body,
            text=(
                "Per costruire il cavo: D-Sub pin 7 verso OBD pin 6 (CAN-High) e "
                "D-Sub pin 2 verso OBD pin 14 (CAN-Low). "
                "Sulla A4 B9 la diagnosi CAN usa questi due pin. "
                "Il pin 16 è +12 V e non va collegato al PEAK, che si alimenta dalla USB."
            ),
            wraplength=1080,
            justify="left",
        ).pack(anchor="w", pady=(0, 8))

        image_card = tk.Frame(body, bg=PANEL, highlightbackground=CARD_BORDER, highlightthickness=1)
        image_card.pack(fill="x", pady=(0, 10))
        self._pinout_photo = self._load_pinout_image(980)
        if self._pinout_photo is None:
            tk.Label(
                image_card,
                text="Immagine del cavo non trovata.",
                bg=PANEL,
                fg=DANGER,
                font=("Segoe UI", 11),
            ).pack(anchor="w", padx=12, pady=12)
        else:
            tk.Label(image_card, image=self._pinout_photo, bg=PANEL).pack(padx=8, pady=8)
        tk.Label(
            image_card,
            text=(
                "A sinistra il D-Sub del PEAK: pin 7 CAN-High e pin 2 CAN-Low. "
                "A destra la tua immagine della presa OBD-II: cerchio arancione sul pin 6, cerchio blu sul pin 14. "
                "Massa e alimentazione della presa restano fuori da questo cavo."
            ),
            bg=PANEL,
            fg=MUTED,
            font=("Segoe UI", 9),
            wraplength=1040,
            justify="left",
        ).pack(anchor="w", padx=12, pady=(0, 10))

        ttk.Label(body, text="Pinout del cavo", font=("Segoe UI", 12, "bold")).pack(anchor="w", pady=(4, 4))
        cable = ttk.Treeview(
            body,
            columns=("segnale", "dsub", "obd", "stato"),
            show="headings",
            height=9,
        )
        cable.heading("segnale", text="Segnale")
        cable.heading("dsub", text="Pin D-Sub PEAK")
        cable.heading("obd", text="Pin OBD-II")
        cable.heading("stato", text="Sul cavo di fabbrica")
        cable.column("segnale", width=220, anchor="w")
        cable.column("dsub", width=160, anchor="center")
        cable.column("obd", width=140, anchor="center")
        cable.column("stato", width=420, anchor="w")
        rows = (
            ("CAN-High", "7", "6", "Collegato: D-Sub 7 verso OBD 6"),
            ("CAN-Low", "2", "14", "Collegato: D-Sub 2 verso OBD 14"),
            ("Massa CAN dell'adattatore", "3 e 6", "—", "Non collegata da PEAK su questo cavo"),
            ("Alimentazione adattatore", "1", "—", "Non collegata. Pin 1 opzionale, non assegnato alla consegna"),
            ("Pin liberi sull'adattatore", "4, 5, 8, 9", "—", "Non collegati sul PCAN-USB FD"),
            ("Massa telaio del veicolo", "—", "4", "Presente sulla presa OBD, non assegnata da PEAK"),
            ("Massa segnale del veicolo", "—", "5", "Presente sulla presa OBD, non assegnata da PEAK"),
            ("+12 V del veicolo", "—", "16", "Presente sulla presa OBD, non assegnata da PEAK"),
            ("Altri contatti OBD-II", "—", "1–3, 7–13, 15", "Montati nella spina, non assegnati da PEAK"),
        )
        for row in rows:
            cable.insert("", "end", values=row)
        cable.pack(fill="x", pady=(0, 8))

        note = tk.Frame(body, bg=PANEL, highlightbackground=CARD_BORDER, highlightthickness=1)
        note.pack(fill="x", pady=(0, 12))
        tk.Label(
            note,
            text=(
                "Sull'adattatore PCAN-USB FD il pin D-Sub 2 è CAN-Low e il pin 7 è CAN-High. "
                "I pin 3 e 6 sono massa dell'adattatore, ma il cavo PEAK non li porta alla presa OBD-II. "
                "PEAK indica che tutti i 16 contatti della spina OBD sono montati e si possono assegnare a piacere: "
                "di fabbrica restano collegati solo il pin 6 e il pin 14."
            ),
            bg=PANEL,
            fg=INK,
            font=("Segoe UI", 10),
            wraplength=1040,
            justify="left",
        ).pack(anchor="w", padx=12, pady=10)

    def _load_pinout_image(self, max_width: int):
        path = Path(__file__).resolve().parent / "assets" / "collegamento-peak-a4b9.png"
        if not path.is_file():
            return None
        try:
            from PIL import Image, ImageTk

            image = Image.open(path)
            if image.width > max_width:
                height = max(1, int(image.height * max_width / image.width))
                image = image.resize((max_width, height), Image.Resampling.LANCZOS)
            return ImageTk.PhotoImage(image)
        except Exception:
            photo = tk.PhotoImage(file=str(path))
            factor = max(1, (photo.width() + max_width - 1) // max_width)
            if factor > 1:
                photo = photo.subsample(factor, factor)
            return photo

    def refresh_adapter_status(self) -> None:
        if self.mode == "simulazione":
            return
        if self.obd.connected:
            self.status_var.set("Collegato al veicolo. " + (self.obd.link.summary() if self.obd.link else ""))
            return
        status = self.pcan.probe()
        self.status_var.set(status.message)

    def connect_vehicle(self) -> None:
        if self.mode == "simulazione":
            messagebox.showinfo(
                "Simulazione attiva",
                "Fermare la simulazione prima di collegare l'adattatore reale.",
            )
            return
        if self._busy:
            return
        self._busy = True
        self.status_var.set("Collegamento in corso…")
        self.connect_btn.state(["disabled"])

        def work() -> None:
            ok, message = self.obd.connect()
            self._ui_queue.put(("connect", ok, message))

        threading.Thread(target=work, daemon=True).start()

    def disconnect_vehicle(self) -> None:
        if self.mode == "simulazione":
            return
        self._poll_vehicle = False
        self._vehicle_readings = None
        self.obd.disconnect()
        self._show_idle_readings("Adattatore scollegato. Nessun dato del veicolo.")
        self.refresh_adapter_status()

    def start_demo(self) -> None:
        if self.obd.connected:
            self._poll_vehicle = False
            self.obd.disconnect()
        self.demo = DemoSource()
        self.mode = "simulazione"
        self._live_t0 = time.monotonic()
        self.banner.configure(
            text="SIMULAZIONE ATTIVA — i valori e i codici mostrati non provengono dal veicolo"
        )
        self.banner.pack(fill="x", after=self.winfo_children()[0])
        self.status_var.set("Modalità simulazione. L'adattatore PEAK non viene usato.")
        self.alarm_status.set("Simulazione: premere Leggi codici per vedere i codici dimostrativi.")
        self._clear_trees()

    def stop_demo(self) -> None:
        if self.mode != "simulazione":
            return
        if self.recorder.recording:
            self.recorder.stop()
            self.record_btn.configure(text="Avvia registrazione")
        self.demo = None
        self.mode = "veicolo"
        self.banner.pack_forget()
        self._clear_trees()
        self.alarm_status.set("Nessuna lettura eseguita.")
        self._show_idle_readings("Simulazione fermata. Nessun dato del veicolo.")
        self.refresh_adapter_status()

    def read_alarms(self) -> None:
        if self.mode == "simulazione" and self.demo is not None:
            stored, pending, error = self.demo.read_dtcs()
            self._fill_dtcs(stored, pending, error, simulated=True)
            return
        if not self.obd.connected:
            self.alarm_status.set(self._not_connected_text() + " Nessun codice è stato letto.")
            self._clear_trees()
            return
        stored, pending, error = self.obd.read_dtcs()
        self._fill_dtcs(stored, pending, error, simulated=False)

    def _confirm_clear(self) -> bool:
        dialog = tk.Toplevel(self)
        dialog.title("Conferma cancellazione")
        dialog.transient(self)
        dialog.resizable(False, False)
        dialog.configure(bg=PANEL)
        dialog.grab_set()
        result = {"ok": False}

        tk.Label(
            dialog,
            text="Cancellare i codici di guasto?",
            bg=PANEL,
            fg=INK,
            font=("Segoe UI", 13, "bold"),
        ).pack(anchor="w", padx=18, pady=(16, 8))
        tk.Label(
            dialog,
            text=(
                "L'operazione chiede all'ECU di cancellare i codici memorizzati e in attesa, "
                "spegne la spia motore e azzera i controlli di prontezza."
            ),
            bg=PANEL,
            fg=INK,
            font=("Segoe UI", 10),
            wraplength=420,
            justify="left",
        ).pack(anchor="w", padx=18, pady=(0, 14))

        buttons = tk.Frame(dialog, bg=PANEL)
        buttons.pack(fill="x", padx=18, pady=(0, 16))

        def cancel() -> None:
            result["ok"] = False
            dialog.destroy()

        def accept() -> None:
            result["ok"] = True
            dialog.destroy()

        cancel_btn = ttk.Button(buttons, text="Annulla", command=cancel)
        cancel_btn.pack(side="right", padx=(8, 0))
        ttk.Button(buttons, text="Cancella codici", command=accept).pack(side="right")
        dialog.protocol("WM_DELETE_WINDOW", cancel)
        dialog.bind("<Escape>", lambda _event: cancel())
        cancel_btn.focus_set()
        dialog.update_idletasks()
        x = self.winfo_rootx() + (self.winfo_width() - dialog.winfo_width()) // 2
        y = self.winfo_rooty() + (self.winfo_height() - dialog.winfo_height()) // 2
        dialog.geometry(f"+{x}+{y}")
        self.wait_window(dialog)
        return result["ok"]

    def clear_alarms(self) -> None:
        if self.mode != "simulazione" and not self.obd.connected:
            self.alarm_status.set(self._not_connected_text() + " Nessun codice è stato cancellato.")
            return
        if not self._confirm_clear():
            self.alarm_status.set("Cancellazione annullata.")
            return
        if self.mode == "simulazione" and self.demo is not None:
            ok, message = self.demo.clear_dtcs()
        else:
            ok, message = self.obd.clear_dtcs()
        self.alarm_status.set(message)
        if ok:
            self.read_alarms()

    def toggle_record(self) -> None:
        if self.recorder.recording:
            self.recorder.stop()
            self.record_btn.configure(text="Avvia registrazione")
            self.record_status.set(f"Registrazione fermata. Campioni: {len(self.recorder.samples)}")
            return
        if self.mode == "veicolo" and not self.obd.connected:
            messagebox.showwarning(
                "Registrazione",
                self._not_connected_text() + "\nLa registrazione parte solo con dati reali o con la simulazione attiva.",
            )
            return
        self.recorder.start(self.mode)
        self._record_t0 = time.monotonic()
        self.record_btn.configure(text="Ferma registrazione")
        self.record_status.set("Registrazione in corso. Campioni: 0")

    def save_chart(self) -> None:
        if not self.recorder.samples:
            messagebox.showinfo("Salva grafico", "Non ci sono campioni registrati da disegnare.")
            return
        path = filedialog.asksaveasfilename(
            title="Salva grafico",
            defaultextension=".png",
            filetypes=[("Immagine PNG", "*.png"), ("Tutti i file", "*.*")],
            initialfile="innovalobd2-grafico.png",
        )
        if not path:
            return
        try:
            self.recorder.save_chart(path)
        except OSError as exc:
            messagebox.showerror("Salva grafico", f"Salvataggio non riuscito:\n{exc}")
            return
        messagebox.showinfo("Salva grafico", f"Grafico salvato in:\n{path}")

    def save_data(self) -> None:
        if not self.recorder.samples:
            messagebox.showinfo("Salva dati", "Non ci sono dati registrati da salvare.")
            return
        path = filedialog.asksaveasfilename(
            title="Salva dati registrati",
            defaultextension=".csv",
            filetypes=[("File CSV", "*.csv"), ("Tutti i file", "*.*")],
            initialfile="innovalobd2-sessione.csv",
        )
        if not path:
            return
        try:
            self.recorder.save_csv(path)
        except OSError as exc:
            messagebox.showerror("Salva dati", f"Salvataggio non riuscito:\n{exc}")
            return
        messagebox.showinfo("Salva dati", f"Dati salvati in:\n{path}")

    def _tick_live(self) -> None:
        try:
            readings = self._current_readings()
            if readings is not None:
                self.latest = readings
                self._render_readings(readings)
                if self.recorder.recording:
                    self.recorder.add(time.monotonic() - self._record_t0, readings)
                    self.record_status.set(
                        f"Registrazione in corso. Campioni: {len(self.recorder.samples)}"
                    )
                    if len(self.recorder.samples) % 2 == 0:
                        self._redraw_chart()
        finally:
            self.after(400, self._tick_live)

    def _current_readings(self) -> dict[str, SignalReading] | None:
        if self.mode == "simulazione" and self.demo is not None:
            return self.demo.read_live()
        if self.obd.connected:
            return self._vehicle_readings
        return None

    def _vehicle_loop(self) -> None:
        while not self._worker_stop.is_set():
            if self._poll_vehicle and self.mode == "veicolo" and self.obd.connected:
                try:
                    readings = self.obd.read_live()
                except Exception as exc:  # noqa: BLE001 - il thread non deve chiudere l'app
                    self._ui_queue.put(("read_error", str(exc)))
                    readings = None
                self._vehicle_readings = readings
                time.sleep(0.25)
            else:
                time.sleep(0.1)

    def _render_readings(self, readings: dict[str, SignalReading]) -> None:
        for key, widgets in self.cards.items():
            reading = readings.get(key)
            if reading is None or not reading.available:
                widgets["value"].configure(text=UNAVAILABLE, fg=DANGER, font=("Segoe UI", 12, "bold"))
                widgets["detail"].configure(text="" if reading is None else reading.detail)
            else:
                widgets["value"].configure(text=reading.display(), fg=ACCENT_DARK, font=("Segoe UI", 22, "bold"))
                prefix = "SIMULAZIONE — " if self.mode == "simulazione" else ""
                widgets["detail"].configure(text=prefix + reading.detail)

    def _show_idle_readings(self, detail: str) -> None:
        for widgets in self.cards.values():
            widgets["value"].configure(text="—", fg=MUTED, font=("Segoe UI", 22, "bold"))
            widgets["detail"].configure(text=detail)

    def _redraw_chart(self) -> None:
        if self.figure is None or self.chart_canvas is None:
            return
        samples = self.recorder.samples
        for axis, (key, label, unit) in zip(self.chart_axes, SIGNAL_ORDER):
            axis.clear()
            axis.set_ylabel(unit, fontsize=8)
            axis.grid(True, alpha=0.3)
            axis.tick_params(labelsize=8)
            axis.set_title("")
            xs = []
            ys = []
            for sample in samples:
                reading = sample.readings.get(key)
                if reading is not None and reading.value is not None:
                    xs.append(sample.elapsed_s)
                    ys.append(reading.value)
            if ys:
                axis.plot(xs, ys, color="#0f5c4c", linewidth=1.4)
                axis.set_ylim(*chart_limits(ys))
                axis.set_title(label, loc="left", fontsize=9)
            else:
                axis.set_title(f"{label} — nessun dato", loc="left", fontsize=9)
                axis.set_yticks([])
        self.chart_axes[-1].set_xlabel("Tempo (s)", fontsize=8)
        title = "Andamento registrato"
        if self.recorder.mode == "simulazione" or self.mode == "simulazione":
            title += " — SIMULAZIONE, dati non reali"
        self.figure.suptitle(title, fontsize=11)
        self.figure.subplots_adjust(left=0.12, right=0.98, top=0.92, bottom=0.08, hspace=0.55)
        self.chart_canvas.draw_idle()

    def _fill_dtcs(self, stored: list[str], pending: list[str], error: str, simulated: bool) -> None:
        self._clear_trees()
        if error:
            self.alarm_status.set(error)
            return
        for code in stored:
            self.stored_tree.insert("", "end", values=(code, describe_dtc(code)))
        for code in pending:
            self.pending_tree.insert("", "end", values=(code, describe_dtc(code)))
        prefix = "Simulazione, dati non reali. " if simulated else ""
        self.alarm_status.set(
            f"{prefix}Memorizzati: {len(stored)}. In attesa: {len(pending)}."
        )

    def _clear_trees(self) -> None:
        for tree in (self.stored_tree, self.pending_tree):
            for item in tree.get_children():
                tree.delete(item)

    def _not_connected_text(self) -> str:
        status = self.pcan.probe()
        if not status.adapter_present:
            return status.message
        return "Adattatore rilevato ma veicolo non collegato."

    def _poll_queue(self) -> None:
        try:
            while True:
                item = self._ui_queue.get_nowait()
                if item[0] == "read_error":
                    self.status_var.set(f"Errore di lettura: {item[1]}")
                elif item[0] == "connect":
                    _, ok, message = item
                    self._busy = False
                    self.connect_btn.state(["!disabled"])
                    self.status_var.set(message)
                    if not ok:
                        self._poll_vehicle = False
                        self._show_idle_readings(message)
                    else:
                        self._live_t0 = time.monotonic()
                        self._poll_vehicle = True
        except queue.Empty:
            pass
        self.after(120, self._poll_queue)

    def _on_close(self) -> None:
        self._worker_stop.set()
        self._poll_vehicle = False
        try:
            self.obd.disconnect()
        finally:
            self.destroy()


def main() -> None:
    if Figure is None:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(
            "InnovalOBD2",
            "Manca matplotlib, necessario per i grafici.\n\nAprire il prompt e lanciare:\npip install -r requirements.txt",
        )
        root.destroy()
        return
    app = InnovalApp()
    app.mainloop()
