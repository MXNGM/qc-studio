# QC Studio

Edytor obwodów kwantowych: układasz bramki myszką (jak w Quirku) albo piszesz kod Qiskit, symulujesz obwód i uruchamiasz go na prawdziwych komputerach kwantowych IBM.

**Wersja online: [qcstudio.hoppe.org.pl](https://qcstudio.hoppe.org.pl)**. Działa w przeglądarce bez instalacji. Do uruchomień na IBM potrzebny jest własny klucz API.

Projekt ma dwie wersje, które używają tego samego formatu plików `.qc`:

- **aplikacja na komputer** (Python + Tkinter) w głównym folderze,
- **strona internetowa** w folderze [`web/`](web/), gotowa do wdrożenia na Vercelu.

## Co potrafi

- Edytor wizualny: przeciąganie bramek H, X, Y, Z, S, S†, T, T†, P(θ), √X, Rx/Ry/Rz(θ), sterowania i zamiany. Sterowanie (•) działa na wszystkie bramki w swojej kolumnie.
- Edytor kodu: kod Qiskit generuje się z obwodu i odwrotnie, obwód da się zbudować z kodu (pętle, zmienne i zwykły Python).
- Podgląd stanu na żywo podczas edycji.
- Symulacja: wiele serii pomiarów, wykres każdej serii i sumy, porównanie z wartościami oczekiwanymi.
- IBM Quantum: wycena zużycia (sekundy i RU) przed wysłaniem, wybór najmniej obciążonego komputera, pobranie rzeczywistego zużycia po zadaniu.
- Stan konta IBM: ile sekund i RU zostało w bieżącym okresie, ile zużyto i jaki jest limit (sprawdzenie nie zużywa RU).
- Zapis i wczytywanie obwodów `.qc`, zapis wyników (JSON, CSV), wykresów i logów.
- Przykłady: stan Bella, GHZ, teleportacja, Deutsch-Jozsa, Grover dla 16, 64 i 128 pudełek.

## Aplikacja na komputer

```bash
pip install qiskit qiskit-ibm-runtime matplotlib
python __init__.py                     # pusty obwód
python __init__.py przyklady/bell.qc   # otwiera plik
```

Żeby uruchamiać obwody na IBM, skopiuj `apikey.example.json` jako `apikey.json` i wpisz swój klucz API z [IBM Quantum Platform](https://quantum.cloud.ibm.com/). Plik `apikey.json` jest w `.gitignore` i nie trafia do repozytorium.

Logi zapisują się w folderze `logs/`.

## Strona internetowa (`web/`)

Wygląda i działa jak aplikacja. Symulacja i edycja działają w całości w przeglądarce. Kod Pythona uruchamia [Pyodide](https://pyodide.org) z małym zamiennikiem Qiskit, który obsługuje bramki z edytora.

Na IBM strona wysyła obwody **tylko z kluczem API wpisanym przez użytkownika**. Klucz jest przekazywany do funkcji serwerowej `web/api/ibm.py`, która łączy się z IBM i niczego nie zapisuje. Użytkownik sam decyduje, czy przeglądarka ma zapamiętać klucz.

### Wdrożenie na Vercelu

1. Na [vercel.com](https://vercel.com) wybierz **Add New → Project** i zaimportuj to repozytorium z GitHuba.
2. W polu **Root Directory** ustaw `web`.
3. Kliknij **Deploy**. Vercel sam zainstaluje zależności z `web/requirements.txt` dla funkcji `api/ibm.py`.

Funkcja potrzebuje ok. 250 MB miejsca (Qiskit z zależnościami), a limit Vercela dla Pythona to 500 MB. Każde zapytanie liczy się w osobnym procesie, bo biblioteki natywne Qiskit nie znoszą ponownego użycia procesu przez Vercel. Czas działania funkcji jest ustawiony na 120 s w `web/vercel.json`.

### Lokalnie

```bash
cd web
pip install -r requirements.txt
python dev_server.py      # http://localhost:8000
```

## Format pliku `.qc`

JSON z siatką obwodu w stylu Quirka. Każda kolumna to lista komórek, jedna na kubit:

```json
{
  "format": "qc",
  "version": 1,
  "num_qubits": 2,
  "mode": "visual",
  "cols": [["H", 1], ["•", "X"]],
  "code": "from qiskit import QuantumCircuit\n...",
  "runs": 10,
  "shots": 100
}
```

`1` oznacza puste pole, `"•"` sterowanie, a obroty zapisuje się z kątem w radianach, np. `"Rx(1.5707963267948966)"`.
