"""
Build the Frame.io QR uploader GUI as a standalone Windows executable.

Run: python build_exe.py
Output: dist\\FrameIO_Uploader.exe

The build does NOT bundle credentials or a config file. On first run the app
creates data/config.json next to the executable; the operator enters the Adobe
credentials and selects the Frame.io folder in the Configuration tab.
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENTRY = ROOT / 'app.py'
NAME = 'FrameIO_Uploader'


def ensure_pyinstaller() -> None:
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print('[BUILD] PyInstaller not found. Install with: pip install pyinstaller')
        sys.exit(1)


def main() -> None:
    ensure_pyinstaller()
    spec = ROOT / f'{NAME}.spec'
    if spec.exists():
        spec.unlink()

    cmd = [
        sys.executable, '-m', 'PyInstaller',
        '--noconfirm',
        '--clean',
        '--onefile',
        '--windowed',
        '--name', NAME,
        '--hidden-import', 'PIL._tkinter_finder',
        '--collect-submodules', 'watchdog',
        str(ENTRY),
    ]
    print('[BUILD]', ' '.join(cmd))
    result = subprocess.run(cmd, cwd=ROOT)
    if result.returncode != 0:
        print('[ERROR] PyInstaller build failed.')
        sys.exit(result.returncode)

    print()
    print('[BUILD] Done:', ROOT / 'dist' / f'{NAME}.exe')
    runtime_data = ROOT / 'dist' / 'data'
    if runtime_data.exists():
        print('[WARN] dist/data exists and may contain credentials and recorded media.')
        print('[WARN] Distribute dist/FrameIO_Uploader.exe only, never dist/data.')
    print('[BUILD] First run creates data/config.json next to the exe.')


if __name__ == '__main__':
    main()
