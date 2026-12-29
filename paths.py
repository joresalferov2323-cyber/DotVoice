"""Per-user data is separate from application files."""
from pathlib import Path
import os,sys
APP_ROOT=Path(__file__).resolve().parent
ROOT=Path(os.environ.get('DOTVOICE_DATA_DIR',str(Path(os.environ.get('LOCALAPPDATA',str(Path.home()))) / 'DotVoice'))).resolve()
ROOT.mkdir(parents=True,exist_ok=True)
PYTHON=Path(sys.executable).with_name('python.exe')
PYTHONW=Path(sys.executable).with_name('pythonw.exe')
MODEL_ROOT=APP_ROOT
