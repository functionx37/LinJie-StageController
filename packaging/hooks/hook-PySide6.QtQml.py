"""Keep Qt's dependency hooks, without collecting QML modules the app does not use.

The stock hook collects every installed QML plugin. Their native dependencies
otherwise bring in 3D engines, charting, maps and every Controls style. Filter
before binary dependency analysis so those DLLs are not pulled into the payload.
"""

from pathlib import PurePath

from PyInstaller.utils.hooks.qt import add_qt6_dependencies, pyside6_library_info

hiddenimports, binaries, datas = add_qt6_dependencies(__file__)
qml_binaries, qml_datas = pyside6_library_info.collect_qtqml_files()

UNUSED_MODULES = {
    "Qt3D", "QtCharts", "QtDataVisualization", "QtGraphs", "QtLocation", "QtPositioning",
    "QtQuick3D", "QtRemoteObjects", "QtScxml", "QtSensors", "QtTest", "QtTextToSpeech",
    "QtWebView",
}
UNUSED_STYLES = {
    "FluentWinUI3", "Fusion", "Imagine", "Material", "Native", "Universal", "Windows",
    "designer",
}


def used(entry):
    # Hook destinations are directories, with native separators on Windows.
    parts = PurePath(entry[1]).parts
    if "qml" not in parts:
        return True
    module = parts[parts.index("qml") + 1:]
    if module and module[0] in UNUSED_MODULES:
        return False
    if (len(module) >= 3 and module[:2] == ("QtQuick", "Controls")
            and module[2] in UNUSED_STYLES):
        return False
    return True


binaries += [entry for entry in qml_binaries if used(entry)]
datas += [entry for entry in qml_datas if used(entry)]
