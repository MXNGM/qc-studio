{
  "num_qubits": 2,
  "mode": "visual",
  "cols": [
    [
      "H",
      1
    ],
    [
      "•",
      "X"
    ]
  ],
  "code": "from qiskit import QuantumCircuit\nfrom math import pi\n\nqc = QuantumCircuit(2)\n\n# kolumna 1\nqc.h(0)\n# kolumna 2\nqc.cx(0, 1)\n",
  "runs": 10,
  "shots": 100,
  "format": "qc",
  "version": 1,
  "saved": "2026-12-09T00:18:23"
}