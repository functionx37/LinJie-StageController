# 临界舞台中控 {{VERSION}} · Windows x64

首个正式公开版本，提供本机节目播放、大屏输出、PowerPoint 放映及官方 QQ 弹幕和口令抽奖。

## 下载文件

- `install.exe`：安装程序。
- `LinJie-StageController-Windows.zip`：便携版，解压整个目录后启动 EXE。
- `LinJie-StageController-{{VERSION}}-source.zip`：源码发行包，开发环境和构建步骤见 docs/development.md。
- `SHA256SUMS.txt`：安装包、便携包与源码包的校验值。

普通使用不需要安装 Python、Node、uv 或 OBS。PPT 放映需要本机安装 Microsoft PowerPoint，并完成 Office 首次启动设置。

## 功能

- 图片、音频、视频和素材文件夹自动同步；重复节目、拖动排序、缺失修复和自动保存。
- 双解码槽切换，普通视频在大屏与中控直接显示；素材库试听使用独立声音输出。
- 节目结束时切回 PPT、续播、定格或循环；待机、黑屏及独立音量控制。
- PPT 导入预加载、动画与内嵌视频、原生翻页输入、缩略图跳页和外部修改同步。
- 副屏输出、显示器和音频设备断开保护；输出期间拦截 Win+Tab，保留 Alt+Tab。
- 官方 QQ 群消息弹幕、文字与表情混排、二维码展示。
- 多奖项口令抽奖、定时开始、手动或自动揭晓、参与者管理、重新抽选和结果导出。
- 播放异常提示、容量受限的运行日志、独立心跳看门狗和故障堆栈。

## 安装与数据

双击 install.exe，选择安装位置，可选创建桌面快捷方式和安装后启动。软件数据保存在安装目录下的 data，请选择有写入权限的位置。原始素材从原位置读取，不复制进安装包。

show.json 保存节目单，settings.json 保存设置及加密凭据，interaction 保存报名与结果，thumbs 和 cache 保存缓存，service.log、crash.log 与 logs 保存诊断。凭据绑定 Windows 用户，换用户或电脑后重新填写。

安装器保留版本比较、完整性校验和数据迁移保护，不允许覆盖已安装的更高版本。卸载保留 data。

## 使用说明

操作步骤见程序目录 README.md 和 docs/media-and-raffle.md。源码结构、本机接口与构建方式分别见 docs/architecture.md、docs/integration.md 和 docs/development.md。

PPT 音量与声音设备由 PowerPoint 管理；首次显示保护目前面向 64 位 Office，其他配置会记录原因并回退。高分辨率或关键帧间隔较长的视频在拖动后可能短暂追帧，随后恢复同步。Office、显卡、双屏、音响和 QQ 账号权限需结合实际使用环境确认。
