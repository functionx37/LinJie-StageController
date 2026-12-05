# 临界舞台中控 {{VERSION}} · Windows x64

本次修复连续点击 GO、从 PPT 切回视频时，偶尔短暂闪现更早视频画面的问题。

## 本次更新

- 修复连续点击 GO 并从 PPT 切回视频时，偶尔闪现旧视频画面的问题。

## 下载文件

- `install.exe`：安装程序。
- `README.md`：本次更新与使用说明。
- `LICENSE`：开源许可证。

普通使用不需要安装 Python、Node、uv 或 OBS。PPT 放映需要本机安装 Microsoft PowerPoint，并完成 Office 首次启动设置。

## 安装与数据

双击 install.exe，选择安装位置，可选创建桌面快捷方式和安装后启动。软件数据保存在安装目录下的 data，请选择有写入权限的位置。原始素材从原位置读取，不复制进安装包。

show.json 保存节目单，settings.json 保存设置及加密凭据，interaction 保存报名与结果，thumbs 和 cache 保存缓存，service.log、crash.log 与 logs 保存诊断。凭据绑定 Windows 用户，换用户或电脑后重新填写。

安装器保留版本比较、完整性校验和数据迁移保护，不允许覆盖已安装的更高版本。卸载保留 data。

## 使用说明

操作步骤见程序目录 README.md，源码运行与构建步骤见源码包中的 packaging/README.md。

PPT 声音设备由 PowerPoint 管理，内嵌音视频可在中控预览内单独调整音量；首次显示保护目前面向 64 位 Office，其他配置会记录原因并回退。高分辨率或关键帧间隔较长的视频在拖动后可能短暂追帧，随后恢复同步。Office、显卡、双屏、音响和 QQ 账号权限需结合实际使用环境确认。
