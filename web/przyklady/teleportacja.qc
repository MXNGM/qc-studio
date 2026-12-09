{
  "num_qubits": 3,
  "mode": "visual",
  "cols": [
    [
      "Ry(1.0471975511965976)",
      "H",
      1
    ],
    [
      1,
      "•",
      "X"
    ],
    [
      "•",
      "X",
      1
    ],
    [
      "H",
      1,
      1
    ],
    [
      1,
      "•",
      "X"
    ],
    [
      "•",
      1,
      "Z"
    ]
  ],
  "code": "from qiskit import QuantumCircuit\nfrom math import pi\n\nqc = QuantumCircuit(3)\n\n# kolumna 1\nqc.ry(pi/3, 0)\nqc.h(1)\n# kolumna 2\nqc.cx(1, 2)\n# kolumna 3\nqc.cx(0, 1)\n# kolumna 4\nqc.h(0)\n# kolumna 5\nqc.cx(1, 2)\n# kolumna 6\nqc.cz(0, 2)\n",
  "runs": 10,
  "shots": 100,
  "format": "qc",
  "version": 1,
  "saved": "2026-12-09T00:18:23"
}