{
  "num_qubits": 1,
  "mode": "code",
  "cols": [],
  "runs": 10,
  "shots": 100,
  "code": "from qiskit import QuantumCircuit\n\n# 50 par X-X: logicznie nic nie robi, na sprzęcie widać kumulowanie się błędów\nN = 50\nqc = QuantumCircuit(1)\nfor _ in range(N):\n    qc.x(0)\n    qc.barrier()\n    qc.x(0)\n    qc.barrier()\n",
  "format": "qc",
  "version": 1,
  "saved": "2026-12-09T00:18:23"
}