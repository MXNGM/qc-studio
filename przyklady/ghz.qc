{
  "num_qubits": 3,
  "mode": "visual",
  "cols": [
    [
      "H",
      1,
      1
    ],
    [
      "•",
      "X",
      1
    ],
    [
      1,
      "•",
      "X"
    ]
  ],
  "code": "from qiskit import QuantumCircuit\nfrom math import pi\n\nqc = QuantumCircuit(3)\n\n# kolumna 1\nqc.h(0)\n# kolumna 2\nqc.cx(0, 1)\n# kolumna 3\nqc.cx(1, 2)\n",
  "runs": 10,
  "shots": 100,
  "format": "qc",
  "version": 1,
  "saved": "2026-12-09T00:18:23"
}