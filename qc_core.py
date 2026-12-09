"""Logika programu: model obwodu (siatka jak w Quirku), konwersja kod <-> obwód,
pliki .qc, symulacja, uruchamianie na IBM, zapis wyników i logowanie do pliku."""

import csv
import json
import logging
import math
import re
import time
from datetime import datetime
from enum import Enum
from itertools import product
from math import gcd, pi
from pathlib import Path

import numpy as np
from qiskit import QuantumCircuit
from qiskit.circuit import ControlledGate
from qiskit.circuit.library import (HGate, XGate, YGate, ZGate, SGate, SdgGate,
                                    TGate, TdgGate, SXGate, RXGate, RYGate,
                                    RZGate, PhaseGate, SwapGate)
from qiskit.quantum_info import Statevector

BASE_DIR = Path(__file__).resolve().parent
APIKEY_FILE = BASE_DIR / "apikey.json"
LOG_DIR = BASE_DIR / "logs"
QC_FORMAT_VERSION = 1

# ======================= LOGOWANIE =======================

class Logtype(Enum):
    FATAL = logging.CRITICAL
    ERROR = logging.ERROR
    WARN = logging.WARNING
    INFO = logging.INFO
    DEBUG = logging.DEBUG
    TRACE = 5

logging.addLevelName(5, "TRACE")
logger = logging.getLogger("qc")
LOG_FILE = None


def setup_logging():
    """Tworzy plik logu logs/qc_<data>.log. Zwraca jego ścieżkę."""
    global LOG_FILE
    if LOG_FILE:
        return LOG_FILE
    LOG_DIR.mkdir(exist_ok=True)
    LOG_FILE = LOG_DIR / f"qc_{datetime.now():%Y-%m-%d_%H-%M-%S}.log"
    fh = logging.FileHandler(LOG_FILE, encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
    fh.setLevel(5)
    logger.setLevel(5)
    logger.addHandler(fh)
    # ostrzeżenia z biblioteki IBM też idą do pliku
    ibm_log = logging.getLogger("qiskit_ibm_runtime")
    ibm_log.setLevel(logging.WARNING)
    ibm_log.addHandler(fh)
    return LOG_FILE


def LOG(type, message):
    logger.log(type.value, message)


# ======================= BRAMKI =======================
# Komórka siatki to napis: "H", "X", ..., "Rx(1.5707963267948966)", "•" (sterowanie),
# "Swap", albo 1 / None = pusto (jak w Quirku).

FIXED_GATES = {
    "H": HGate, "X": XGate, "Y": YGate, "Z": ZGate,
    "S": SGate, "Sdg": SdgGate, "T": TGate, "Tdg": TdgGate, "SX": SXGate,
}
PARAM_GATES = {"Rx": RXGate, "Ry": RYGate, "Rz": RZGate, "P": PhaseGate}
CONTROL = "•"
SWAP = "Swap"

LABELS = {"Sdg": "S†", "Tdg": "T†", "SX": "√X"}
METHOD = {"H": "h", "X": "x", "Y": "y", "Z": "z", "S": "s", "Sdg": "sdg",
          "T": "t", "Tdg": "tdg", "SX": "sx", "Rx": "rx", "Ry": "ry",
          "Rz": "rz", "P": "p"}
ONE_CTRL_METHOD = {"H": "ch", "X": "cx", "Y": "cy", "Z": "cz", "S": "cs",
                   "Sdg": "csdg", "SX": "csx", "Rx": "crx", "Ry": "cry",
                   "Rz": "crz", "P": "cp"}
QISKIT_TO_CELL = {v: k for k, v in METHOD.items()}
QISKIT_TO_CELL["swap"] = SWAP

_PARAM_RE = re.compile(r"^(Rx|Ry|Rz|P)\((.+)\)$")


class UnsupportedCircuit(Exception):
    pass


def is_empty(cell):
    return cell in (None, 1, "", "1")


def parse_cell(cell):
    """Zwraca (nazwa, kąt|None) albo None dla pustej komórki."""
    if is_empty(cell):
        return None
    m = _PARAM_RE.match(cell)
    if m:
        return m.group(1), float(m.group(2))
    if cell in FIXED_GATES or cell in (CONTROL, SWAP):
        return cell, None
    raise ValueError(f"Nieznana bramka: {cell!r}")


def make_cell(name, theta=None):
    return f"{name}({float(theta)!r})" if name in PARAM_GATES else name


def fmt_angle(theta, unicode=False):
    """1.5707963 -> 'pi/2' (albo 'π/2')."""
    s = None
    if abs(theta) < 1e-12:
        s = "0"
    else:
        for den in (1, 2, 3, 4, 6, 8, 12, 16):
            num = theta * den / pi
            if abs(num - round(num)) < 1e-9:
                num = int(round(num))
                g = gcd(abs(num), den)
                num, d = num // g, den // g
                sign = "-" if num < 0 else ""
                n = abs(num)
                s = sign + ("pi" if n == 1 else f"{n}*pi") + (f"/{d}" if d != 1 else "")
                break
    if s is None:
        s = f"{theta:.4g}"
    return s.replace("*pi", "π").replace("pi", "π") if unicode else s


def parse_angle(text):
    """Wylicza kąt z wyrażenia typu 'pi/2', '3*pi/4', '0.5'."""
    ns = {"__builtins__": {}, "pi": pi, "π": pi, "sqrt": math.sqrt,
          "sin": math.sin, "cos": math.cos, "asin": math.asin,
          "acos": math.acos, "atan": math.atan, "e": math.e}
    return float(eval(text.replace("π", "pi"), ns))


def cell_label(cell):
    p = parse_cell(cell)
    if p is None:
        return ""
    name, theta = p
    if theta is not None:
        return f"{name}\n{fmt_angle(theta, unicode=True)}"
    return LABELS.get(name, name)


def make_gate(name, theta=None):
    if name in PARAM_GATES:
        return PARAM_GATES[name](theta)
    if name == SWAP:
        return SwapGate()
    return FIXED_GATES[name]()


def _norm_col(col, n):
    col = list(col)[:n]
    return col + [1] * (n - len(col))


def _col_parts(col):
    ctrls, swaps, gates = [], [], []
    for q, cell in enumerate(col):
        p = parse_cell(cell)
        if p is None:
            continue
        if p[0] == CONTROL:
            ctrls.append(q)
        elif p[0] == SWAP:
            swaps.append(q)
        else:
            gates.append((q, p[0], p[1]))
    return ctrls, swaps, gates


def normalize_cols(cols, n):
    cols = [_norm_col(c, n) for c in cols]
    while cols and all(is_empty(c) for c in cols[-1]):
        cols.pop()
    return cols


# ======================= SIATKA -> OBWÓD / KOD =======================

def build_circuit(n, cols):
    """Siatka -> QuantumCircuit. Sterowania (•) w kolumnie sterują każdą bramką
    z tej kolumny (tak jak w Quirku)."""
    qc = QuantumCircuit(n)
    for col in cols:
        ctrls, swaps, gates = _col_parts(_norm_col(col, n))
        for q, name, theta in gates:
            g = make_gate(name, theta)
            if ctrls:
                g = g.control(len(ctrls))
            qc.append(g, ctrls + [q])
        if len(swaps) == 2:
            g = SwapGate()
            if ctrls:
                g = g.control(len(ctrls))
            qc.append(g, ctrls + swaps)
    return qc


def generate_code(n, cols):
    """Siatka -> czytelny kod Pythona (Qiskit)."""
    body, imports = [], set()
    for ci, col in enumerate(cols):
        ctrls, swaps, gates = _col_parts(_norm_col(col, n))
        lines = []
        for q, name, theta in gates:
            arg = f"{fmt_angle(theta)}, " if theta is not None else ""
            k = len(ctrls)
            if k == 0:
                lines.append(f"qc.{METHOD[name]}({arg}{q})")
            elif k == 1 and name in ONE_CTRL_METHOD:
                lines.append(f"qc.{ONE_CTRL_METHOD[name]}({arg}{ctrls[0]}, {q})")
            elif k == 2 and name in ("X", "Z"):
                lines.append(f"qc.cc{name.lower()}({ctrls[0]}, {ctrls[1]}, {q})")
            elif name == "X":
                lines.append(f"qc.mcx({ctrls}, {q})")
            else:
                cls = (PARAM_GATES.get(name) or FIXED_GATES[name]).__name__
                imports.add(cls)
                garg = fmt_angle(theta) if theta is not None else ""
                lines.append(f"qc.append({cls}({garg}).control({k}), {ctrls + [q]})")
        if len(swaps) == 2:
            a, b = swaps
            if not ctrls:
                lines.append(f"qc.swap({a}, {b})")
            elif len(ctrls) == 1:
                lines.append(f"qc.cswap({ctrls[0]}, {a}, {b})")
            else:
                imports.add("SwapGate")
                lines.append(f"qc.append(SwapGate().control({len(ctrls)}), {ctrls + swaps})")
        if lines:
            body.append(f"# kolumna {ci + 1}")
            body.extend(lines)

    head = ["from qiskit import QuantumCircuit", "from math import pi"]
    if imports:
        head.append(f"from qiskit.circuit.library import {', '.join(sorted(imports))}")
    return "\n".join(head + ["", f"qc = QuantumCircuit({n})", ""] + body) + "\n"


# ======================= KOD / OBWÓD -> SIATKA =======================

def run_code(code):
    """Wykonuje kod użytkownika. Kod musi utworzyć zmienną `qc` (QuantumCircuit)."""
    ns = {"QuantumCircuit": QuantumCircuit, "pi": pi, "np": np, "math": math,
          "__name__": "__qc_code__"}
    exec(compile(code, "<kod>", "exec"), ns)
    qc = ns.get("qc")
    if not isinstance(qc, QuantumCircuit):
        raise ValueError("Kod musi utworzyć zmienną `qc` typu QuantumCircuit.")
    return qc


def circuit_to_cols(qc):
    """QuantumCircuit -> (n, cols, ostrzeżenia). Rzuca UnsupportedCircuit, jeśli
    obwodu nie da się pokazać w edytorze wizualnym."""
    n = qc.num_qubits
    cols, warnings = [], []
    for inst in qc.data:
        op = inst.operation
        qs = [qc.find_bit(b).index for b in inst.qubits]
        if op.name in ("barrier", "delay", "id"):
            continue
        if op.name == "measure":
            if "pomiar" not in " ".join(warnings):
                warnings.append("pomiary w kodzie są pomijane (i tak mierzymy wszystkie kubity na końcu)")
            continue

        if isinstance(op, ControlledGate):
            k = op.num_ctrl_qubits
            if op.ctrl_state != (1 << k) - 1:
                raise UnsupportedCircuit(f"{op.name}: sterowanie stanem |0⟩ nie jest obsługiwane")
            base = op.base_gate
            ctrls, targets = qs[:k], qs[k:]
        else:
            base, ctrls, targets = op, [], qs

        name = QISKIT_TO_CELL.get(base.name)
        if name is None:
            raise UnsupportedCircuit(f"bramka '{op.name}' nie jest dostępna w edytorze wizualnym")
        theta = None
        if name in PARAM_GATES:
            try:
                theta = float(base.params[0])
            except TypeError:
                raise UnsupportedCircuit(f"{op.name}: parametry symboliczne nie są obsługiwane")

        col = [1] * n
        for c in ctrls:
            col[c] = CONTROL
        for t in targets:
            col[t] = make_cell(name, theta)

        # zwykłą bramkę 1-kubitową dosuwamy do poprzedniej kolumny, jeśli się da
        prev = cols[-1] if cols else None
        if (prev is not None and not ctrls and len(targets) == 1 and name != SWAP
                and is_empty(prev[targets[0]])
                and not any(c in (CONTROL, SWAP) for c in prev)):
            prev[targets[0]] = col[targets[0]]
        else:
            cols.append(col)
    return n, cols, warnings


# ======================= PLIKI .qc =======================

def save_qc(path, data):
    data = dict(data)
    data["format"] = "qc"
    data["version"] = QC_FORMAT_VERSION
    data["saved"] = datetime.now().isoformat(timespec="seconds")
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    LOG(Logtype.INFO, f"Zapisano obwód: {path}")


def load_qc(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("format") != "qc":
        raise ValueError("To nie jest plik obwodu .qc")
    data.setdefault("mode", "visual")
    data.setdefault("cols", [])
    data.setdefault("num_qubits", 2)
    data.setdefault("code", "")
    LOG(Logtype.INFO, f"Wczytano obwód: {path}")
    return data


# ======================= SYMULACJA / IBM =======================

def prepare(qc):
    """Usuwa końcowe pomiary (mierzymy zawsze wszystkie kubity na końcu)."""
    return qc.remove_final_measurements(inplace=False)


def expected_probs(qc):
    return Statevector(prepare(qc)).probabilities_dict()


def _new_result(qc, source, runs, shots):
    return {"source": source, "backend": None, "job_id": None,
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "num_qubits": qc.num_qubits, "runs": runs, "shots": shots,
            "counts": [], "expected": {str(k): float(v) for k, v in expected_probs(qc).items()}}


def _clean(counts):
    return {str(k): int(v) for k, v in counts.items()}


def simulate(qc, runs=10, shots=100):
    LOG(Logtype.INFO, f"Symulacja: {runs} serii x {shots} pomiarów...")
    res = _new_result(qc, "symulacja", runs, shots)
    sv = Statevector(prepare(qc))
    for i in range(runs):
        c = _clean(sv.sample_counts(shots))
        LOG(Logtype.DEBUG, f"Seria {i + 1}: {c}")
        res["counts"].append(c)
    LOG(Logtype.INFO, "Symulacja zakończona.")
    return res


USAGE_HISTORY = BASE_DIR / "logs" / "ibm_usage_history.json"
# Model zużycia (sekundy QPU), dopasowany do Twoich pierwszych zadań
# (10 serii x 100 pomiarów na małym obwodzie = 2 s = 0.033 RU):
#   czas ≈ STAŁA + NA_SERIĘ * serie + serie * pomiary * (rep_delay + czas obwodu)
EST_BASE_S = 1.2
EST_PER_PUB_S = 0.05


def _usage_correction():
    """Średni stosunek rzeczywiste / szacowane z poprzednich zadań (samouczenie)."""
    try:
        hist = json.loads(USAGE_HISTORY.read_text(encoding="utf-8"))[-10:]
        # sekundy z IBM są zaokrąglane w górę do pełnych, więc dokładniej liczyć z RU (1 RU = 60 s)
        ratios = sorted((h["actual_ru"] * 60 if h.get("actual_ru") else h["actual_s"])
                        / h["estimated_raw_s"] for h in hist
                        if (h.get("actual_ru") or h.get("actual_s")) and h.get("estimated_raw_s"))
        return ratios[len(ratios) // 2] if ratios else 1.0
    except (OSError, ValueError, KeyError):
        return 1.0


def _record_usage(entry):
    try:
        hist = json.loads(USAGE_HISTORY.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        hist = []
    hist.append(entry)
    USAGE_HISTORY.parent.mkdir(exist_ok=True)
    USAGE_HISTORY.write_text(json.dumps(hist, indent=2), encoding="utf-8")


def _circuit_fidelity(isa, target):
    """Szansa, że żadna bramka ani odczyt się nie pomylą (z kalibracji backendu)."""
    logf = 0.0
    for inst in isa.data:
        name = inst.operation.name
        if name in ("barrier", "delay"):
            continue
        qargs = tuple(isa.find_bit(q).index for q in inst.qubits)
        try:
            props = target[name][qargs]
        except KeyError:
            continue
        if props is not None and props.error:
            logf += math.log(1 - min(props.error, 0.999))
    return math.exp(logf)


def ibm_quote(qc, runs=10, shots=100, status=lambda s: None):
    """Łączy się z IBM, kompiluje obwód i szacuje zużycie. Niczego nie wysyła."""
    from qiskit_ibm_runtime import QiskitRuntimeService
    from qiskit.transpiler.preset_passmanagers import generate_preset_pass_manager

    token = json.loads(APIKEY_FILE.read_text(encoding="utf-8"))["apikey"]
    status("Łączenie z IBM Quantum...")
    LOG(Logtype.INFO, "Łączenie z IBM Quantum (wycena)...")
    service = QiskitRuntimeService(channel="ibm_quantum_platform", token=token)
    backend = service.least_busy(operational=True, simulator=False,
                                 min_num_qubits=qc.num_qubits)
    queue_len = backend.status().pending_jobs
    LOG(Logtype.INFO, f"Wybrany backend: {backend.name} (kolejka: {queue_len})")

    status(f"Kompilacja obwodu pod {backend.name}...")
    mqc = prepare(qc)
    mqc.measure_all()
    isa = generate_preset_pass_manager(backend=backend, optimization_level=1).run(mqc)

    ops = isa.count_ops()
    two_q = sum(v for k, v in ops.items() if k in ("cz", "ecr", "cx", "rzz"))
    try:
        dur = isa.estimate_duration(backend.target, unit="s")
    except Exception:
        dur = isa.depth() * 100e-9
    rep_delay = getattr(backend.configuration(), "default_rep_delay", 250e-6) or 250e-6
    per_shot = rep_delay + dur
    raw = EST_BASE_S + EST_PER_PUB_S * runs + runs * shots * per_shot
    corr = _usage_correction()
    est_s = raw * corr

    try:
        u = service.usage()
    except Exception as e:
        LOG(Logtype.WARN, f"Nie udało się pobrać limitu zużycia: {e}")
        u = {}
    lim_s, lim_ru = u.get("usage_limit_seconds"), u.get("usage_limit_ru")
    ru_per_s = (lim_ru / lim_s) if lim_s and lim_ru else 1 / 60
    fidelity = _circuit_fidelity(isa, backend.target)

    quote = {
        "service": service, "backend": backend, "isa": isa,
        "backend_name": backend.name, "queue": queue_len,
        "depth": isa.depth(), "two_qubit_gates": two_q, "gates": sum(ops.values()),
        "shot_time_s": per_shot, "runs": runs, "shots": shots,
        "estimated_raw_s": raw, "correction": corr,
        "estimated_s": est_s, "estimated_ru": est_s * ru_per_s, "ru_per_s": ru_per_s,
        "remaining_s": u.get("usage_remaining_seconds"),
        "remaining_ru": u.get("usage_remaining_ru"),
        "limit_s": lim_s, "limit_ru": lim_ru, "fidelity": fidelity,
    }
    LOG(Logtype.INFO, f"Wycena: ~{est_s:.1f} s = ~{quote['estimated_ru']:.3f} RU "
                      f"(głębokość {quote['depth']}, bramek 2q {two_q}, "
                      f"wierność ~{100 * fidelity:.1f}%, pozostało {quote['remaining_ru']} RU)")
    return quote


def ibm_account(status=lambda s: None):
    """Stan konta IBM: zużycie i limit w bieżącym okresie. Nie zużywa RU."""
    from qiskit_ibm_runtime import QiskitRuntimeService

    token = json.loads(APIKEY_FILE.read_text(encoding="utf-8"))["apikey"]
    status("Łączenie z IBM Quantum...")
    LOG(Logtype.INFO, "Pobieranie stanu konta IBM...")
    service = QiskitRuntimeService(channel="ibm_quantum_platform", token=token)
    u = service.usage()
    acc = account_info(service, u)
    LOG(Logtype.INFO, f"Konto IBM: zużyto {acc['consumed_ru']} RU, zostało {acc['remaining_ru']} RU "
                      f"z {acc['limit_ru']} RU")
    return acc


def account_info(service, u):
    """Wspólne dla aplikacji i strony: wybiera z odpowiedzi IBM to, co pokazujemy."""
    name = plan = None
    try:
        crn = service.active_instance()
        for inst in service.instances():
            if inst.get("crn") == crn:
                name, plan = inst.get("name"), inst.get("plan")
    except Exception:
        pass
    period = u.get("usage_period") or {}
    return {
        "instance": name, "plan": plan,
        "consumed_s": u.get("usage_consumed_seconds"), "consumed_ru": u.get("usage_consumed_ru"),
        "limit_s": u.get("usage_limit_seconds"), "limit_ru": u.get("usage_limit_ru"),
        "remaining_s": u.get("usage_remaining_seconds"), "remaining_ru": u.get("usage_remaining_ru"),
        "limit_reached": bool(u.get("usage_limit_reached")),
        "period_start": period.get("start_time"), "period_end": period.get("end_time"),
    }


def _fmt_ru(v):
    return "?" if v is None else f"{v:.3f}".rstrip("0").rstrip(".")


def account_text(a):
    lines = [f"Instancja: {a['instance'] or '?'}" + (f" (plan {a['plan']})" if a["plan"] else "")]
    if a["remaining_ru"] is not None:
        lines += ["",
                  f"ZOSTAŁO: {a['remaining_s']} s = {_fmt_ru(a['remaining_ru'])} RU",
                  f"Zużyte:  {a['consumed_s']} s = {_fmt_ru(a['consumed_ru'])} RU",
                  f"Limit:   {a['limit_s']} s = {_fmt_ru(a['limit_ru'])} RU"]
        if a["limit_ru"]:
            pct = 100 * (a["consumed_ru"] or 0) / a["limit_ru"]
            filled = round(pct / 5)
            lines.append(f"[{'#' * filled}{'.' * (20 - filled)}] {pct:.0f}% zużyte")
    else:
        lines.append("IBM nie podał limitu dla tej instancji (płatny plan bez limitu?).")
    if a["period_start"]:
        lines += ["", f"Okres rozliczeniowy: {a['period_start'][:10]} – {(a['period_end'] or '')[:10]}",
                  "Plan Open liczy ostatnie 28 dni: stare zużycie stopniowo wraca do puli."]
    if a["limit_reached"]:
        lines += ["", "!!! Limit wyczerpany. Nowe zadania poczekają do zwolnienia puli !!!"]
    try:
        hist = json.loads(USAGE_HISTORY.read_text(encoding="utf-8"))
        ru = sum(h.get("actual_ru") or 0 for h in hist)
        lines += ["", f"Zadania wysłane z tej aplikacji: {len(hist)}, razem {_fmt_ru(ru)} RU"]
    except (OSError, ValueError):
        pass
    return "\n".join(lines)


def quote_text(q):
    lines = [
        f"Komputer: {q['backend_name']} (w kolejce: {q['queue']} zadań)",
        f"Obwód po kompilacji: głębokość {q['depth']}, bramek {q['gates']}, "
        f"w tym 2-kubitowych {q['two_qubit_gates']}",
        f"Czas jednego pomiaru: ~{q['shot_time_s'] * 1e6:.0f} µs",
        f"Pomiary: {q['runs']} serii x {q['shots']} = {q['runs'] * q['shots']}",
        "",
        f"SZACOWANE ZUŻYCIE: ~{q['estimated_s']:.1f} s  ≈  {q['estimated_ru']:.3f} RU",
        f"   (realnie między {q['estimated_s'] * 0.6:.1f} a {q['estimated_s'] * 1.6:.1f} s)",
    ]
    if q["remaining_ru"] is not None:
        after = q["remaining_ru"] - q["estimated_ru"]
        lines.append(f"Pozostało w tym okresie: {q['remaining_s']} s = {q['remaining_ru']:.3f} RU "
                     f"z {q['limit_ru']} RU  →  po zadaniu ~{max(after, 0):.3f} RU")
        if after < 0:
            lines.append("!!! To zadanie prawdopodobnie przekroczy Twój limit !!!")
    lines += ["", f"Szansa, że obwód przejdzie bez żadnego błędu: ~{100 * q['fidelity']:.1f}%"]
    if q["fidelity"] < 0.05:
        lines.append("   → wynik będzie praktycznie losowym szumem (za dużo bramek dla dzisiejszego sprzętu)")
    elif q["fidelity"] < 0.5:
        lines.append("   → spodziewaj się wyraźnego szumu w wynikach")
    return "\n".join(lines)


def ibm_submit(qc, quote, status=lambda s: None):
    from qiskit_ibm_runtime import SamplerV2 as Sampler

    runs, shots = quote["runs"], quote["shots"]
    res = _new_result(qc, "IBM", runs, shots)
    backend = quote["backend"]
    res["backend"] = backend.name
    job = Sampler(mode=backend).run([quote["isa"]] * runs, shots=shots)
    res["job_id"] = job.job_id()
    LOG(Logtype.INFO, f"Job wysłany: {job.job_id()} na {backend.name}")
    status(f"Czekam na wyniki z {backend.name} (job {job.job_id()})...")
    result = job.result()
    for i, r in enumerate(result):
        c = _clean(r.data.meas.get_counts())
        LOG(Logtype.DEBUG, f"IBM seria {i + 1}: {c}")
        res["counts"].append(c)
    LOG(Logtype.INFO, "Wyniki z IBM odebrane.")

    # rzeczywiste zużycie (IBM liczy je chwilę po zakończeniu zadania)
    status("Pobieranie rzeczywistego zużycia...")
    usage = {}
    for _ in range(15):
        try:
            usage = job.metrics().get("usage", {}) or {}
        except Exception:
            usage = {}
        if usage.get("status") == "complete":
            break
        time.sleep(2)
    actual_s, actual_ru = usage.get("qpu_charge_time_seconds"), usage.get("value")
    res["usage"] = {"estimated_s": round(quote["estimated_s"], 3),
                    "estimated_ru": round(quote["estimated_ru"], 5),
                    "actual_s": actual_s, "actual_ru": actual_ru}
    if actual_s is not None:
        LOG(Logtype.INFO, f"Zużycie: {actual_s} s = {actual_ru} RU "
                          f"(szacowane {quote['estimated_s']:.1f} s = {quote['estimated_ru']:.3f} RU)")
        _record_usage({"time": res["timestamp"], "job": job.job_id(), "backend": backend.name,
                       "runs": runs, "shots": shots, "depth": quote["depth"],
                       "two_qubit_gates": quote["two_qubit_gates"],
                       "estimated_raw_s": quote["estimated_raw_s"],
                       "actual_s": actual_s, "actual_ru": actual_ru})
    else:
        LOG(Logtype.WARN, f"IBM jeszcze nie policzył zużycia joba {job.job_id()}.")
    return res


# ======================= WYNIKI =======================

def totals(res):
    t = {}
    for c in res["counts"]:
        for k, v in c.items():
            t[k] = t.get(k, 0) + v
    return t


def save_results(path, res, circuit=None):
    path = Path(path)
    if path.suffix.lower() == ".csv":
        n, runs, shots = res["num_qubits"], res["runs"], res["shots"]
        tot = totals(res)
        states = sorted(set(tot) | {k for k, v in res["expected"].items() if v > 1e-12})
        with path.open("w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["źródło", res["source"], "backend", res["backend"] or "",
                        "job", res["job_id"] or "", "czas", res["timestamp"]])
            w.writerow(["stan"] + [f"seria {i + 1}" for i in range(runs)]
                       + ["suma", "oczekiwane"])
            for s in states:
                exp = res["expected"].get(s, 0) * runs * shots
                w.writerow([s] + [c.get(s, 0) for c in res["counts"]]
                           + [tot.get(s, 0), f"{exp:.2f}".replace(".", ",")])
    else:
        data = dict(res)
        data.pop("_circuit", None)
        data["total"] = totals(res)
        if circuit is not None:
            data["circuit"] = circuit
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    LOG(Logtype.INFO, f"Zapisano wyniki: {path}")


COLORS = ["#257de0", "#f47230", "#00b894", "#f2a600",
          "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]


def _style(ax):
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", color="#e5e5e5", linewidth=0.8)
    ax.set_axisbelow(True)


def plot_results(fig, res):
    fig.clear()
    n, runs, shots = res["num_qubits"], res["runs"], res["shots"]
    probs = res["expected"]
    tot = totals(res)
    title = "Symulacja" if res["source"] == "symulacja" else f"IBM: {res['backend']}"
    fig.suptitle(title)

    if 2 ** n <= len(COLORS):
        # od najczęstszego wyniku; kolor zostaje przypisany do stanu
        states = sorted(("".join(b) for b in product("01", repeat=n)),
                        key=lambda s: (-tot.get(s, 0), -probs.get(s, 0), s))
        colors = [COLORS[int(s, 2)] for s in states]
        ax1, ax2 = fig.subplots(1, 2, gridspec_kw={"width_ratios": [3, 1]})
        x = np.arange(1, runs + 1)
        width = 0.8 / len(states)
        for i, s in enumerate(states):
            values = [r.get(s, 0) for r in res["counts"]]
            offset = (i - (len(states) - 1) / 2) * width
            ax1.bar(x + offset, values, width * 0.9, color=colors[i], label=f"|{s}⟩")
            exp = probs.get(s, 0) * shots
            if exp > 0:
                ax1.axhline(exp, color="#666666", linestyle="--", linewidth=1)
        ax1.set_xticks(x)
        ax1.set_xlabel("Numer serii")
        ax1.set_ylabel(f"Liczba wyników (na {shots} pomiarów)")
        ax1.set_title("Wyniki w każdej serii")
        ax1.legend(frameon=False, fontsize=8)
        totals_l = [tot.get(s, 0) for s in states]
        ax2.bar(states, totals_l, color=colors, width=0.6)
        for s, t in zip(states, totals_l):
            ax2.text(s, t, str(t), ha="center", va="bottom", color="#191919", fontsize=8)
        ax2.set_title(f"Suma ({runs * shots} pomiarów)")
        ax2.tick_params(axis="x", rotation=45 if n == 3 else 0)
        axes = (ax1, ax2)
    else:
        # za dużo stanów na wykres serii - pokazujemy najczęstsze stany łącznie
        states = sorted(set(tot) | {k for k, v in probs.items() if v > 1e-9},
                        key=lambda s: -max(tot.get(s, 0), probs.get(s, 0) * runs * shots))[:24]
        ax = fig.subplots()
        xs = np.arange(len(states))
        ax.bar(xs, [tot.get(s, 0) for s in states], color=COLORS[0], width=0.6, label="zmierzone")
        ax.scatter(xs, [probs.get(s, 0) * runs * shots for s in states],
                   color="#191919", marker="_", s=200, label="oczekiwane", zorder=3)
        ax.set_xticks(xs, states, rotation=60, fontsize=7, family="monospace")
        ax.set_title(f"Najczęstsze stany - suma ({runs * shots} pomiarów)")
        ax.legend(frameon=False)
        axes = (ax,)
    for ax in axes:
        _style(ax)
    fig.tight_layout()


def _usage_line(res):
    u = res.get("usage")
    if not u:
        return None
    act = (f"{u['actual_s']} s = {u['actual_ru']:.4f} RU" if u.get("actual_s") is not None
           else "jeszcze nieznane")
    return f"Zużycie:  {act} (szac. {u['estimated_s']:.1f} s = {u['estimated_ru']:.4f} RU)"


def summary_text(res):
    runs, shots = res["runs"], res["shots"]
    N = runs * shots
    tot = totals(res)
    lines = [f"Źródło:   {res['source']}" + (f" ({res['backend']})" if res["backend"] else ""),
             f"Job:      {res['job_id']}" if res["job_id"] else None,
             f"Czas:     {res['timestamp']}",
             f"Pomiary:  {runs} serii x {shots} = {N}",
             _usage_line(res), "",
             f"{'stan':<{max(6, res['num_qubits'] + 2)}} {'wynik':>8} {'%':>7} {'oczek. %':>9}"]
    states = sorted(set(tot) | {k for k, v in res["expected"].items() if v > 1e-12},
                    key=lambda s: -tot.get(s, 0))
    for s in states[:64]:
        lines.append(f"{s:<{max(6, res['num_qubits'] + 2)}} {tot.get(s, 0):>8} "
                     f"{100 * tot.get(s, 0) / N:>6.2f}% {100 * res['expected'].get(s, 0):>8.2f}%")
    if len(states) > 64:
        lines.append(f"... i {len(states) - 64} innych stanów")
    return "\n".join(l for l in lines if l is not None)
