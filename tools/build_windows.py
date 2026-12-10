"""Build a portable Windows x64 desktop executable with PyInstaller."""
import argparse
import os
from pathlib import Path
import platform
import runpy
import struct
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
ICON_SIZES = (16, 20, 24, 32, 48, 64, 128, 256)
ICON_ROOT = ROOT / 'karel2py' / 'assets' / 'icons'


def write_icon(target):
    images = [(size, (ICON_ROOT / f'karel_to_python_icon_{size}x{size}.png').read_bytes()) for size in ICON_SIZES]
    offset = 6 + 16 * len(images)
    directory = [struct.pack('<HHH', 0, 1, len(images))]
    for size, image in images:
        dimension = size % 256
        directory.append(struct.pack('<BBBBHHII', dimension, dimension, 0, 0, 1, 32, len(image), offset))
        offset += len(image)
    target.write_bytes(b''.join(directory + [image for _, image in images]))


def write_version(target, version):
    year, date, time = version.split('.')
    number = int(year), int(date), int(time[:2]), int(time[2:])
    target.write_text(f"""VSVersionInfo(
    ffi=FixedFileInfo(filevers={number}, prodvers={number}, flags=0x0, OS=0x40004, fileType=0x1),
    kids=[
        StringFileInfo([StringTable('040904B0', [
            StringStruct('FileDescription', 'KarelToPython desktop workbench'),
            StringStruct('FileVersion', '{version}'),
            StringStruct('ProductName', 'KarelToPython'),
            StringStruct('ProductVersion', '{version}'),
            StringStruct('OriginalFilename', 'KarelToPython-Windows-x64.exe'),
            StringStruct('LegalCopyright', 'Copyright (c) 2026 votecoffee'),
        ])]),
        VarFileInfo([VarStruct('Translation', [1033, 1200])]),
    ],
)
""", encoding='utf-8', newline='\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path, help='New directory for the executable and build files')
    args = parser.parse_args()
    if sys.platform != 'win32' or platform.machine() not in ('AMD64', 'x86_64') or struct.calcsize('P') != 8:
        parser.error('Use 64-bit x64 Python on Windows')
    directory = args.directory.resolve()
    directory.mkdir(parents=True)
    version = runpy.run_path(str(ROOT / 'karel2py' / '__init__.py'))['__version__']
    launcher = directory / 'launch.py'
    launcher.write_text("from karel2py.gui import main\n\nif __name__ == '__main__':\n    raise SystemExit(main())\n",
                        encoding='utf-8', newline='\n')
    icon, version_file = directory / 'app.ico', directory / 'version.txt'
    write_icon(icon)
    write_version(version_file, version)
    subprocess.run([
        sys.executable, '-B', '-m', 'PyInstaller', '--onefile', '--windowed', '--noupx',
        '--name', 'KarelToPython-Windows-x64', '--paths', str(ROOT), '--collect-data', 'karel2py',
        '--add-data', f"{ROOT / 'LICENSE'}:.", '--icon', str(icon), '--version-file', str(version_file),
        '--workpath', str(directory / 'work'), '--distpath', str(directory),
        '--specpath', str(directory), str(launcher),
    ], cwd=ROOT, check=True, env=os.environ | {
        'PYINSTALLER_CONFIG_DIR': str(directory / 'cache'),
        'PYTHONDONTWRITEBYTECODE': '1',
    })
    print(directory / 'KarelToPython-Windows-x64.exe')


if __name__ == '__main__':
    main()
