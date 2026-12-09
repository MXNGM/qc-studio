from qiskit import QuantumCircuit
from qiskit.quantum_info import Statevector
from matplotlib import pyplot as plt
import random
import time

N = 20  # liczba kubitów wejściowych (+1 pomocniczy)

# Losowy 20-bitowy sekret (kolejność: q19 ... q0)
SECRET = "".join(random.choice("01") for _ in range(N))
print(f"Sekret:        {SECRET}")

qc = QuantumCircuit(N + 1)

# Kubit pomocniczy w stan |->
qc.x(N)
qc.h(N)

# Superpozycja wszystkich 2^20 wejść
qc.h(range(N))
qc.barrier()

# Wyrocznia: f(x) = s·x mod 2
for i, bit in enumerate(reversed(SECRET)):
    if bit == "1":
        qc.cx(i, N)
qc.barrier()

# Interferencja
qc.h(range(N))

print(f"Kubity: {qc.num_qubits}, bramki: {qc.size()}, głębokość: {qc.depth()}")

# Symulacja: 2^21 ≈ 2,1 mln amplitud
t0 = time.time()
sv = Statevector(qc)
counts = sv.sample_counts(1000, qargs=range(N))  # mierzymy tylko 20 kubitów wejściowych
t1 = time.time()

print(f"Wynik pomiaru: {counts}")
print(f"Czas symulacji: {t1 - t0:.2f} s")

wynik = max(counts, key=counts.get)
print("SUKCES!" if wynik == SECRET else "Coś nie tak...")

qc.draw("mpl", fold=40)
plt.show()