from pathlib import Path
import os
import sys
import tomllib
from PyInstaller.utils.hooks import collect_submodules, collect_data_files
from PyInstaller.utils.win32.versioninfo import (
    VSVersionInfo, FixedFileInfo, StringFileInfo, StringTable, StringStruct, VarFileInfo, VarStruct
)

root = Path(SPECPATH).parent
app_version = tomllib.loads((root / 'pyproject.toml').read_text(encoding='utf-8'))['project']['version']
version_numbers = tuple(int(n) for n in app_version.split('.')) + (0,)
version_info = VSVersionInfo(
    ffi=FixedFileInfo(filevers=version_numbers, prodvers=version_numbers,
                     mask=0x3f, flags=0, OS=0x40004, fileType=1, subtype=0, date=(0,0)),
    kids=[StringFileInfo([StringTable('080404B0', [
        StringStruct('CompanyName', 'LinJie'),
        StringStruct('FileDescription', '临界舞台中控'),
        StringStruct('FileVersion', app_version),
        StringStruct('ProductName', 'LinJie Stage Controller'),
        StringStruct('ProductVersion', app_version),
        StringStruct('OriginalFilename', 'LinJie-StageController.exe'),
    ])]), VarFileInfo([VarStruct('Translation', [2052, 1200])])])
# 构建机的 PATH 可能有 Poppler 等第三方 DLL；禁止它们覆盖 Windows/Qt 的依赖。
os.environ['PATH'] = os.pathsep.join([str(Path(sys.base_prefix)),
    str(Path(sys.base_prefix)/'DLLs'), str(Path(os.environ['SystemRoot'])/'System32'),
    os.environ['SystemRoot']])
hidden = collect_submodules('nonebot') + collect_submodules('nonebot.adapters.qq')
hidden += ['linjie_stage.bot.plugin', 'nonebot.drivers.fastapi', 'nonebot.drivers.httpx',
           'nonebot.drivers.websockets', 'uvicorn.logging', 'uvicorn.loops.auto',
           'uvicorn.protocols.http.auto', 'uvicorn.protocols.websockets.auto',
           'uvicorn.lifespan.on', 'uvicorn.lifespan.off']
data = [(str(root / 'src/linjie_stage/desktop/qml'), 'linjie_stage/desktop/qml'),
        (str(root / 'src/linjie_stage/bot/plugin.py'), 'linjie_stage/bot'),
        (str(root / 'src/linjie_stage/interfaces/web'), 'linjie_stage/interfaces/web')]
data += [(str(root / 'src/linjie_stage/desktop/assets'), 'linjie_stage/desktop/assets')]
data += collect_data_files('nonebot')
a = Analysis([str(root / 'desktop.py')], pathex=[str(root/'src')],
             binaries=[], datas=data, hiddenimports=hidden,
             hookspath=[str(root / 'packaging/hooks')], runtime_hooks=[], excludes=['PySide6.QtPdf',
                 'PySide6.QtPdfWidgets','PySide6.Qt3DCore','PySide6.QtCharts',
                 'tkinter','IPython','pytest'], noarchive=False)
# Qt 使用 Windows 的 ICU 接口；不分发构建环境中其他软件的同名 DLL。
a.binaries = [entry for entry in a.binaries if Path(entry[0]).name.lower() != 'icuuc.dll']
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='LinJie-StageController',
          debug=False, bootloader_ignore_signals=False, strip=False, upx=False,
          console=False, disable_windowed_traceback=False,
          icon=str(root/'src/linjie_stage/desktop/qml/icons/brand.ico'),
          version=version_info)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='LinJie-StageController')
