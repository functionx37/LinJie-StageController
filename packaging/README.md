# 源码运行与 Windows 发布构建

普通使用者下载安装包即可，使用说明见项目根目录的 README.md。

## 环境

* Windows x64、Python 3.12 或 3.13，以及 `uv`
* x64 MinGW-w64 的 `gcc`，需加入 PATH，用于构建 PPT 首次显示保护组件
* Windows 内置的 .NET Framework 4.x 编译器和 NSIS，用于生成安装包；构建脚本在需要时下载并校验 NSIS
* 使用 PPT 放映需要安装 Microsoft PowerPoint，并完成首次启动设置；首次显示保护目前面向 64 位 Office

## 源码运行

在项目根目录依次执行：

```powershell
uv sync --locked
uv run --locked python packaging/build_ppt_guard.py
uv run --locked python desktop.py
```

程序默认将节目单、设置、互动记录和缓存保存在程序目录下的 `data` 中。

## 构建发布文件

在项目根目录执行：

```powershell
.\build-windows.ps1
```

脚本按锁文件准备运行和打包依赖，编译 PPT 保护组件，构建程序，再生成安装包、便携 ZIP、源码 ZIP、发布说明和 `SHA256SUMS.txt` 校验文件。结果位于 `release/v版本号/`，版本号读取自 `pyproject.toml`。

源码包保留运行源码、资源、许可证、使用说明和构建脚本。程序数据、虚拟环境、测试、临时检查脚本、开发记录和构建产物不随源码分发。从源码 ZIP 解压后，也可使用以上步骤重新构建。
