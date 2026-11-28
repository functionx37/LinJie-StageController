# 开发与构建

本文面向 0.1.0 源码。程序运行和发布目标为 Windows x64；普通使用者直接下载安装包，无需准备开发环境。

## 环境

- Python 3.12 或 3.13，以及 uv。
- 构建 PowerPoint 原生钩子需要 x64 MinGW-w64 GCC，`gcc` 必须在 PATH 中。
- Windows 安装包构建使用系统 .NET Framework 4.x C# 编译器和 NSIS。构建脚本会检查 NSIS 下载包的 SHA-256。
- 使用 PPT 放映需要本机安装 Microsoft PowerPoint，并完成 Office 首次启动设置。当前原生首次显示保护面向 64 位 Office；其他环境会记录保护不可用并回退原有路径。

## 源码运行

在项目根目录执行：

```powershell
uv sync --locked
uv run python packaging/build_ppt_guard.py
uv run python desktop.py
```

最后一条命令会显示中控窗口。程序默认在项目下生成 data；开发时可传 `--data-dir <目录>` 使用独立数据，避免混用实际演出设置。根目录 start.bat 提供日常启动入口；首次运行前仍应完成依赖安装与钩子构建。

生成的 ppt_window_guard64.dll 不纳入 Git，C 源码位于 packaging/ppt_window_guard.c。安装版和便携版会携带编译后的 DLL，最终用户无需安装 GCC。根目录 README 为人工维护文件。

## 构建发布文件

```powershell
.\build-windows.ps1
```

脚本按锁文件准备依赖，构建原生钩子和 PyInstaller 目录程序，附带文档与第三方许可证，然后生成便携 ZIP、源码 ZIP、安装包和校验文件。结果位于 release/v0.1.0：

| 文件 | 用途 |
| --- | --- |
| `install.exe` | Windows x64 安装程序 |
| `LinJie-StageController-Windows.zip` | 便携目录压缩包 |
| `LinJie-StageController-0.1.0-source.zip` | 按源码发布范围整理的源码包 |
| `SHA256SUMS.txt` | 安装包、便携包和源码包的 SHA-256 |
| `README.md` | 从发布说明模板生成的发行说明 |

版本号由 pyproject.toml 提供，并与 uv.lock 中当前项目版本保持一致；Windows 文件版本、安装器版本和 release 目录使用同一版本号。数据格式版本 3 和本机接口 v1 不随应用版本编号重置。

安装器保留版本比较与数据保护逻辑，不允许覆盖已安装的更高版本。

## 发布范围与检查

Git 和源码包不包含 data、构建目录、release、虚拟环境、测试文件、诊断脚本、日志、转储及凭据。本地 tests 和 tools 可保留供维护使用，但不在源码发行包中，也不作为公开构建流程的依赖。

QQ 表情、QML 图标以及内嵌抽奖网页的编译 JS/CSS 是运行资源，需要随源码保留；它们的来源和许可说明见 THIRD_PARTY_NOTICES.md。docs/images 被根目录 README 引用，同样保留。

发布前检查版本、Git 候选文件、文档链接、程序资源、许可证和 SHA-256。源码检查可使用：

```powershell
uv run ruff check src
uv run python -m compileall -q src
```

界面、视频和真实 Office 验证会显示窗口，必须安排在允许使用桌面的时段，并在结束或失败时关闭测试窗口。不同 Office、显卡、双屏和音频设备组合仍需按实际环境验证；本轮编号与文档整理不改变已确认的播放实现。
