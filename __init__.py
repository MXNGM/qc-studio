"""QC Studio - uruchomienie programu.

    python __init__.py              # pusty obwód
    python __init__.py plik.qc      # otwiera zapisany obwód

Logika (symulacja, IBM, pliki .qc, logi) jest w qc_core.py, okno w qc_gui.py.
Logi lądują w folderze logs/, przykładowe obwody są w folderze przyklady/.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from qc_gui import main

if __name__ == "__main__":
    main()
