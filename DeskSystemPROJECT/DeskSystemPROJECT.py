"""Visual Studio start file: runs the backend from the repository root."""
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
# This file has the same name as its package; make "DeskSystemPROJECT" mean the package.
sys.path = [str(here.parent)] + [p for p in sys.path if Path(p or ".").resolve() != here]

if __name__ == "__main__":
    import uvicorn

    uvicorn.run("DeskSystemPROJECT.main:app", port=8000)
