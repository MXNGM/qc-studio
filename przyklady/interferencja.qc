{
  "num_qubits": 1,
  "mode": "visual",
  "cols": [
    [
      "H"
    ],
    [
      "H"
    ]
  ],
  "code": "from qiskit import QuantumCircuit\nfrom math import pi\n\nqc = QuantumCircuit(1)\n\n# kolumna 1\nqc.h(0)\n# kolumna 2\nqc.h(0)\n",
  "runs": 10,
  "shots": 100,
  "format": "qc",
  "version": 1,
  "saved": "2026-12-09T00:18:23"
}