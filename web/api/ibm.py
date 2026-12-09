"""Funkcja serwerowa (Vercel, Python): pośrednik między stroną a IBM Quantum.

Klucz API przychodzi od użytkownika w każdym zapytaniu, jest używany tylko do
połączenia z IBM i nigdzie nie jest zapisywany ani logowany.

POST /api/ibm  {"action": "quote" | "submit" | "status" | "account", ...}
"""

import json
import math
import os
import re
import subprocess
import sys
from http.server import BaseHTTPRequestHandler

# Biblioteki natywne Qiskit (Rust, BLAS) nie znoszą ponownego użycia procesu
# przez środowisko Vercela (SIGSEGV przy drugim zapytaniu), więc każde zapytanie
# liczy się w świeżym procesie potomnym, z jednym wątkiem.
for _v in ("RAYON_NUM_THREADS", "OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_v, "1")
CHILD_TIMEOUT_S = 110

MAX_QUBITS = 12
MAX_RUNS = 100
MAX_SHOTS = 100_000
MAX_COLS = 400
SEED = 1234

# model zużycia (sekundy QPU), jak w aplikacji desktopowej
EST_BASE_S = 1.2
EST_PER_PUB_S = 0.05

_PARAM_RE = re.compile(r"^(Rx|Ry|Rz|P)\((-?[0-9.eE+-]+)\)$")
_FIXED = {"H", "X", "Y", "Z", "S", "Sdg", "T", "Tdg", "SX"}


class BadRequest(Exception):
    pass


# ---------------- obwód z siatki (ten sam format co pliki .qc) ----------------

def _gate(name, theta):
    from qiskit.circuit import library as L
    fixed = {"H": L.HGate, "X": L.XGate, "Y": L.YGate, "Z": L.ZGate, "S": L.SGate,
             "Sdg": L.SdgGate, "T": L.TGate, "Tdg": L.TdgGate, "SX": L.SXGate}
    param = {"Rx": L.RXGate, "Ry": L.RYGate, "Rz": L.RZGate, "P": L.PhaseGate}
    return param[name](theta) if name in param else fixed[name]()


def build_circuit(n, cols):
    from qiskit import QuantumCircuit
    from qiskit.circuit.library import SwapGate

    if not isinstance(n, int) or not 1 <= n <= MAX_QUBITS:
        raise BadRequest(f"liczba kubitów musi być od 1 do {MAX_QUBITS}")
    if not isinstance(cols, list) or len(cols) > MAX_COLS:
        raise BadRequest("nieprawidłowy obwód")
    qc = QuantumCircuit(n)
    for col in cols:
        if not isinstance(col, list):
            raise BadRequest("nieprawidłowa kolumna obwodu")
        col = (col + [1] * n)[:n]
        ctrls, swaps, gates = [], [], []
        for q, cell in enumerate(col):
            if cell in (None, 1, "", "1"):
                continue
            if cell == "•":
                ctrls.append(q)
            elif cell == "Swap":
                swaps.append(q)
            elif cell in _FIXED:
                gates.append((q, cell, None))
            else:
                m = _PARAM_RE.match(str(cell))
                if not m:
                    raise BadRequest(f"nieznana bramka: {str(cell)[:20]}")
                gates.append((q, m.group(1), float(m.group(2))))
        for q, name, theta in gates:
            g = _gate(name, theta)
            if ctrls:
                g = g.control(len(ctrls))
            qc.append(g, ctrls + [q])
        if len(swaps) == 2:
            g = SwapGate()
            if ctrls:
                g = g.control(len(ctrls))
            qc.append(g, ctrls + swaps)
    return qc


# ---------------- IBM ----------------

def _service(apikey, instance=None):
    from qiskit_ibm_runtime import QiskitRuntimeService
    if not apikey or not isinstance(apikey, str) or len(apikey) > 200:
        raise BadRequest("brak klucza API IBM")
    kwargs = {"channel": "ibm_quantum_platform", "token": apikey.strip()}
    if instance:
        kwargs["instance"] = str(instance).strip()
    return QiskitRuntimeService(**kwargs)


def _isa(qc, backend):
    from qiskit.transpiler.preset_passmanagers import generate_preset_pass_manager
    mqc = qc.copy()
    mqc.measure_all()
    pm = generate_preset_pass_manager(backend=backend, optimization_level=1, seed_transpiler=SEED)
    return pm.run(mqc)


def _fidelity(isa, target):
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


def _limits(body):
    try:
        runs, shots = int(body.get("runs", 10)), int(body.get("shots", 100))
    except (TypeError, ValueError):
        raise BadRequest("serie i pomiary muszą być liczbami")
    if not 1 <= runs <= MAX_RUNS or not 1 <= shots <= MAX_SHOTS:
        raise BadRequest(f"serie 1–{MAX_RUNS}, pomiary 1–{MAX_SHOTS}")
    return runs, shots


def action_quote(body):
    runs, shots = _limits(body)
    qc = build_circuit(body.get("n"), body.get("cols"))
    service = _service(body.get("apikey"), body.get("instance"))
    backend = service.least_busy(operational=True, simulator=False, min_num_qubits=qc.num_qubits)
    isa = _isa(qc, backend)
    ops = isa.count_ops()
    two_q = sum(v for k, v in ops.items() if k in ("cz", "ecr", "cx", "rzz"))
    try:
        dur = isa.estimate_duration(backend.target, unit="s")
    except Exception:
        dur = isa.depth() * 100e-9
    rep_delay = getattr(backend.configuration(), "default_rep_delay", None) or 250e-6
    per_shot = rep_delay + dur
    try:
        u = service.usage()
    except Exception:
        u = {}
    lim_s, lim_ru = u.get("usage_limit_seconds"), u.get("usage_limit_ru")
    try:
        instance = service.active_instance()
    except Exception:
        instance = body.get("instance")
    return {
        "backend": backend.name, "queue": backend.status().pending_jobs, "instance": instance,
        "depth": isa.depth(), "gates": sum(ops.values()), "two_qubit_gates": two_q,
        "shot_time_s": per_shot, "runs": runs, "shots": shots,
        "estimated_raw_s": EST_BASE_S + EST_PER_PUB_S * runs + runs * shots * per_shot,
        "ru_per_s": (lim_ru / lim_s) if lim_s and lim_ru else 1 / 60,
        "remaining_s": u.get("usage_remaining_seconds"), "remaining_ru": u.get("usage_remaining_ru"),
        "limit_s": lim_s, "limit_ru": lim_ru, "fidelity": _fidelity(isa, backend.target),
    }


def action_submit(body):
    from qiskit_ibm_runtime import SamplerV2
    runs, shots = _limits(body)
    qc = build_circuit(body.get("n"), body.get("cols"))
    service = _service(body.get("apikey"), body.get("instance"))
    name = body.get("backend")
    if not name:
        raise BadRequest("brak nazwy komputera (najpierw wycena)")
    backend = service.backend(str(name))
    job = SamplerV2(mode=backend).run([_isa(qc, backend)] * runs, shots=shots)
    return {"job_id": job.job_id(), "backend": backend.name}


def action_status(body):
    service = _service(body.get("apikey"), body.get("instance"))
    job_id = str(body.get("job_id") or "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{6,64}", job_id):
        raise BadRequest("nieprawidłowy identyfikator zadania")
    job = service.job(job_id)
    status = job.status()
    status = getattr(status, "name", str(status))
    out = {"status": status}
    if status == "DONE":
        result = job.result()
        out["counts"] = [{str(k): int(v) for k, v in r.data.meas.get_counts().items()} for r in result]
        try:
            out["usage"] = job.metrics().get("usage") or {}
        except Exception:
            out["usage"] = {}
    elif status == "ERROR":
        try:
            out["error"] = str(job.error_message())[:300]
        except Exception:
            out["error"] = ""
    return out


def action_account(body):
    """Stan konta: zużycie i limit w bieżącym okresie. Nie zużywa RU."""
    service = _service(body.get("apikey"), body.get("instance"))
    u = service.usage()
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


ACTIONS = {"quote": action_quote, "submit": action_submit, "status": action_status,
           "account": action_account}


def handle(body):
    """Zwraca (kod_http, odpowiedź). Nigdy nie umieszcza klucza w odpowiedzi."""
    try:
        fn = ACTIONS.get(body.get("action"))
        if fn is None:
            raise BadRequest("nieznana akcja")
        return 200, fn(body)
    except BadRequest as e:
        return 400, {"error": str(e)}
    except Exception as e:  # błędy IBM: bez szczegółów, które mogłyby zawierać dane konta
        msg = str(e)
        key = body.get("apikey")
        if key:
            msg = msg.replace(str(key), "***")
        low = msg.lower()
        auth = ("401" in msg or "unauthorized" in low or "invalidaccount" in type(e).__name__.lower()
                or "valid api token" in low or ("invalid" in low and ("key" in low or "token" in low)))
        if auth:
            return 401, {"error": "IBM odrzucił klucz API. Sprawdź, czy jest poprawny i aktywny."}
        if "no backend" in low or "least_busy" in low:
            return 503, {"error": "IBM nie ma teraz dostępnego komputera dla tego obwodu. Spróbuj później."}
        return 502, {"error": f"Błąd po stronie IBM: {type(e).__name__}: {msg[:300]}"}


class handler(BaseHTTPRequestHandler):
    def _send(self, code, data):
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        self._send(200, {"ok": True, "info": "POST z polem action: quote, submit, status albo account"})

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if length > 1_000_000:
                return self._send(413, {"error": "za duże zapytanie"})
            body = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(body, dict):
                raise ValueError
        except ValueError:
            return self._send(400, {"error": "zapytanie musi być w formacie JSON"})
        code, data = handle_isolated(body)
        self._send(code, data)

    def log_message(self, fmt, *args):  # nie zapisujemy nic (zapytania zawierają klucz)
        pass


def handle_isolated(body):
    """Jak handle(), ale w osobnym procesie. Klucz idzie przez stdin, nie przez argumenty."""
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(p for p in sys.path if p))
    try:
        out = subprocess.run([sys.executable, os.path.abspath(__file__)],
                             input=json.dumps(body).encode("utf-8"), capture_output=True,
                             timeout=CHILD_TIMEOUT_S, env=env)
    except subprocess.TimeoutExpired:
        return 504, {"error": "IBM odpowiada zbyt długo. Spróbuj ponownie za chwilę."}
    if out.returncode != 0:
        return 500, {"error": f"Funkcja serwerowa przerwała pracę (kod {out.returncode}). Spróbuj ponownie."}
    try:
        last = out.stdout.decode("ascii", "replace").strip().splitlines()[-1]
        code, data = json.loads(last)
        return int(code), data
    except (ValueError, TypeError, IndexError):
        return 500, {"error": "Funkcja serwerowa zwróciła nieczytelną odpowiedź."}


if __name__ == "__main__":  # proces potomny: zapytanie na stdin, [kod, odpowiedź] na stdout
    _body = json.loads(sys.stdin.buffer.read() or b"{}")
    _res = handle(_body if isinstance(_body, dict) else {})
    sys.stdout.write(chr(10) + json.dumps(list(_res), ensure_ascii=True) + chr(10))
    sys.stdout.flush()
