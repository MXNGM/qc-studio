{
  "num_qubits": 3,
  "mode": "visual",
  "cols": [
    [
      1,
      1,
      "X"
    ],
    [
      "H",
      "H",
      "H"
    ],
    [
      "•",
      1,
      "X"
    ],
    [
      1,
      "•",
      "X"
    ],
    [
      "H",
      "H",
      1
    ]
  ],
  "code": "from qiskit import QuantumCircuit\nfrom math import pi\n\nqc = QuantumCircuit(3)\n\n# kolumna 1\nqc.x(2)\n# kolumna 2\nqc.h(0)\nqc.h(1)\nqc.h(2)\n# kolumna 3\nqc.cx(0, 2)\n# kolumna 4\nqc.cx(1, 2)\n# kolumna 5\nqc.h(0)\nqc.h(1)\n",
  "runs": 10,
  "shots": 100,
  "format": "qc",
  "version": 1,
  "saved": "2026-12-09T00:18:23"
}