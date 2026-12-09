// Uruchamianie kodu Pythona w przeglądarce (Pyodide) z małym zamiennikiem modułu qiskit,
// który tylko zapisuje bramki. Prawdziwy Qiskit nie działa w przeglądarce.

const PYODIDE_URL = "https://cdn.jsdelivr.net/pyodide/v0.27.7/full/pyodide.mjs";

const SHIM_LIBRARY = String.raw`
import math

class Gate:
    def __init__(self, name, params=(), num_qubits=1, num_ctrl_qubits=0):
        self.name = name
        self.params = [float(p) for p in params]
        self.num_qubits = num_qubits
        self.num_ctrl_qubits = num_ctrl_qubits

    def control(self, num_ctrl_qubits=1, *args, **kwargs):
        if kwargs.get("ctrl_state") not in (None, (1 << num_ctrl_qubits) - 1, "1" * num_ctrl_qubits):
            raise NotImplementedError("sterowanie stanem |0> nie jest obsługiwane")
        return Gate(self.name, self.params, self.num_qubits + num_ctrl_qubits,
                    self.num_ctrl_qubits + num_ctrl_qubits)

def _fixed(name, nq=1):
    class G(Gate):
        def __init__(self, label=None):
            super().__init__(name, (), nq)
    G.__name__ = name
    return G

def _param(name):
    class G(Gate):
        def __init__(self, theta, label=None):
            super().__init__(name, (theta,))
    G.__name__ = name
    return G

HGate, XGate, YGate, ZGate = _fixed("H"), _fixed("X"), _fixed("Y"), _fixed("Z")
SGate, SdgGate, TGate, TdgGate, SXGate = _fixed("S"), _fixed("Sdg"), _fixed("T"), _fixed("Tdg"), _fixed("SX")
RXGate, RYGate, RZGate, PhaseGate = _param("Rx"), _param("Ry"), _param("Rz"), _param("P")
SwapGate = _fixed("Swap", 2)
CXGate = lambda: XGate().control(1)
CZGate = lambda: ZGate().control(1)
CCXGate = lambda: XGate().control(2)
MCXGate = lambda n: XGate().control(n)
`;

const SHIM_QISKIT = String.raw`
from qiskit.circuit.library import Gate, HGate, XGate, YGate, ZGate, SGate, SdgGate, TGate, \
    TdgGate, SXGate, RXGate, RYGate, RZGate, PhaseGate, SwapGate

_WARN = []

class QuantumRegister:
    def __init__(self, size, name=None):
        self.size = size
        self.name = name
        self._offset = None
    def __len__(self):
        return self.size
    def __getitem__(self, i):
        if self._offset is None:
            raise ValueError("rejestr nie jest dodany do obwodu")
        if isinstance(i, slice):
            return [self._offset + j for j in range(self.size)[i]]
        if i < 0: i += self.size
        if not 0 <= i < self.size: raise IndexError("indeks kubitu poza rejestrem")
        return self._offset + i
    def __iter__(self):
        return iter(self[j] for j in range(self.size))

class ClassicalRegister:
    def __init__(self, size, name=None):
        self.size = size
    def __len__(self):
        return self.size
    def __getitem__(self, i):
        return i

class QuantumCircuit:
    def __init__(self, *regs, name=None, global_phase=0, metadata=None):
        self.num_qubits = 0
        self.ops = []
        self.name = name
        ints = [r for r in regs if isinstance(r, int)]
        if ints:
            self.num_qubits = ints[0]          # QuantumCircuit(kubity, bity_klasyczne)
        for r in regs:
            if isinstance(r, QuantumRegister):
                r._offset = self.num_qubits
                self.num_qubits += r.size

    # ----- pomocnicze -----
    def _q(self, a):
        if isinstance(a, QuantumRegister):
            return list(a)
        if isinstance(a, (list, tuple, range)):
            out = []
            for x in a: out += self._q(x)
            return out
        if hasattr(a, "__index__"):
            q = int(a)
            if q < 0: q += self.num_qubits
            if not 0 <= q < self.num_qubits:
                raise IndexError(f"kubit {a} nie istnieje (obwód ma {self.num_qubits})")
            return [q]
        raise TypeError(f"nieprawidłowy kubit: {a!r}")

    def _add(self, gate, theta, ctrls, targets):
        qs = list(ctrls) + list(targets)
        if len(set(qs)) != len(qs):
            raise ValueError("ta sama bramka nie może użyć jednego kubitu dwa razy")
        self.ops.append({"gate": gate, "theta": None if theta is None else float(theta),
                         "ctrls": list(ctrls), "targets": list(targets)})
        return self

    def _broadcast(self, *args):
        lists = [self._q(a) for a in args]
        m = max(len(l) for l in lists)
        for l in lists:
            if len(l) not in (1, m):
                raise ValueError("listy kubitów mają różne długości")
        return [[l[i] if len(l) > 1 else l[0] for l in lists] for i in range(m)]

    def _one(self, gate, q, theta=None):
        for (t,) in self._broadcast(q): self._add(gate, theta, [], [t])
        return self

    def _ctrl(self, gate, c, t, theta=None):
        for cc, tt in self._broadcast(c, t): self._add(gate, theta, [cc], [tt])
        return self

    # ----- bramki -----
    def h(self, q): return self._one("H", q)
    def x(self, q): return self._one("X", q)
    def y(self, q): return self._one("Y", q)
    def z(self, q): return self._one("Z", q)
    def s(self, q): return self._one("S", q)
    def sdg(self, q): return self._one("Sdg", q)
    def t(self, q): return self._one("T", q)
    def tdg(self, q): return self._one("Tdg", q)
    def sx(self, q): return self._one("SX", q)
    def id(self, q): return self
    def rx(self, theta, q): return self._one("Rx", q, theta)
    def ry(self, theta, q): return self._one("Ry", q, theta)
    def rz(self, theta, q): return self._one("Rz", q, theta)
    def p(self, theta, q): return self._one("P", q, theta)
    def cx(self, c, t): return self._ctrl("X", c, t)
    def cy(self, c, t): return self._ctrl("Y", c, t)
    def cz(self, c, t): return self._ctrl("Z", c, t)
    def ch(self, c, t): return self._ctrl("H", c, t)
    def cs(self, c, t): return self._ctrl("S", c, t)
    def csdg(self, c, t): return self._ctrl("Sdg", c, t)
    def csx(self, c, t): return self._ctrl("SX", c, t)
    def crx(self, theta, c, t): return self._ctrl("Rx", c, t, theta)
    def cry(self, theta, c, t): return self._ctrl("Ry", c, t, theta)
    def crz(self, theta, c, t): return self._ctrl("Rz", c, t, theta)
    def cp(self, theta, c, t): return self._ctrl("P", c, t, theta)
    def ccx(self, a, b, t):
        for aa, bb, tt in self._broadcast(a, b, t): self._add("X", None, [aa, bb], [tt])
        return self
    def ccz(self, a, b, t):
        for aa, bb, tt in self._broadcast(a, b, t): self._add("Z", None, [aa, bb], [tt])
        return self
    def mcx(self, ctrls, t):
        return self._add("X", None, self._q(ctrls), self._q(t))
    def swap(self, a, b):
        for aa, bb in self._broadcast(a, b): self._add("Swap", None, [], [aa, bb])
        return self
    def cswap(self, c, a, b):
        for cc, aa, bb in self._broadcast(c, a, b): self._add("Swap", None, [cc], [aa, bb])
        return self
    def append(self, gate, qargs, cargs=None):
        if not isinstance(gate, Gate):
            raise TypeError("append() przyjmuje tylko bramki z qiskit.circuit.library")
        qs = self._q(qargs)
        if len(qs) != gate.num_qubits:
            raise ValueError(f"bramka {gate.name} potrzebuje {gate.num_qubits} kubitów, podano {len(qs)}")
        k = gate.num_ctrl_qubits
        return self._add(gate.name, gate.params[0] if gate.params else None, qs[:k], qs[k:])

    # ----- ignorowane / nieobsługiwane -----
    def barrier(self, *a, **k): return self
    def measure(self, *a, **k):
        if "pomiar" not in " ".join(_WARN):
            _WARN.append("pomiary w kodzie są pomijane (i tak mierzymy wszystkie kubity na końcu)")
        return self
    def measure_all(self, *a, **k): return self
    def reset(self, *a, **k): raise NotImplementedError("reset nie jest obsługiwany")
    def size(self): return len(self.ops)
    def __len__(self): return len(self.ops)
    def draw(self, *a, **k): return f"<obwód: {self.num_qubits} kubitów, {len(self.ops)} bramek>"
    def __getattr__(self, name):
        raise NotImplementedError(f"qc.{name}() nie jest dostępne w wersji przeglądarkowej")
`;

const RUNNER = String.raw`
import json, qiskit, sys
qiskit._WARN.clear()
ns = {"__name__": "__qc_code__"}
exec(compile(__user_code, "<kod>", "exec"), ns)
qc = ns.get("qc")
if not isinstance(qc, qiskit.QuantumCircuit):
    raise ValueError("Kod musi utworzyć zmienną qc (QuantumCircuit).")
json.dumps({"n": qc.num_qubits, "ops": qc.ops, "warnings": list(qiskit._WARN)})
`;

let pyodidePromise = null;

export function pyodideReady() {
  return pyodidePromise !== null;
}

async function load(onStatus) {
  onStatus?.("Ładowanie Pythona w przeglądarce (ok. 10 MB, tylko za pierwszym razem)…");
  const { loadPyodide } = await import(PYODIDE_URL);
  const py = await loadPyodide();
  py.FS.mkdirTree("/home/pyodide/qiskit/circuit/library");
  py.FS.writeFile("/home/pyodide/qiskit/circuit/library/__init__.py", SHIM_LIBRARY);
  py.FS.writeFile("/home/pyodide/qiskit/circuit/__init__.py", "from qiskit.circuit.library import Gate\n");
  py.FS.writeFile("/home/pyodide/qiskit/__init__.py", SHIM_QISKIT);
  py.runPython("import sys; sys.path.insert(0, '/home/pyodide')");
  return py;
}

export async function runCode(code, onStatus) {
  if (!pyodidePromise) pyodidePromise = load(onStatus).catch((e) => { pyodidePromise = null; throw e; });
  const py = await pyodidePromise;
  py.globals.set("__user_code", code);
  try {
    return JSON.parse(py.runPython(RUNNER));
  } catch (e) {
    // z błędu Pythona zostawiamy tylko ostatnią, czytelną linijkę
    const lines = String(e.message || e).trim().split("\n");
    const lineInfo = lines.find((l) => l.includes('File "<kod>"'));
    const last = lines[lines.length - 1];
    const ln = lineInfo && /line (\d+)/.exec(lineInfo);
    throw new Error(ln ? `linia ${ln[1]}: ${last}` : last);
  }
}
