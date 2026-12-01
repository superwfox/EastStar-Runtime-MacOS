# EastStar Runtime for macOS

在 Apple Silicon Mac 上运行 Windows 版 EastStar 专用服。运行时与 Windows Slim 分开下载。

## 开服

1. 解压运行时 ZIP。把 Windows 端生成的 `EastStar-Dedicated-Slim` 整个文件夹移入运行时目录，使它与 `Start.command` 同级。保留目录名。
2. 双击 `Start.command`。首次启动需联网，脚本会下载安装到用户的 Library，并初始化专用 Linux 虚拟机和 Wine 镜像。系统缺少 Apple 命令行工具或 Rosetta 时，按系统提示完成安装后再次启动。
3. 已有 Windows `token.json` 会直接复用。首次开服时在 Terminal 输入 `ID:端口:Key` 格式的开服码，输入不会回显。等待 Terminal 提示游戏进程已监听。
4. 双击 `Stop.command` 关服并关闭专用虚拟机。按 `Ctrl+C` 或关闭 `Start.command` 的 Terminal 窗口会退出日志查看，服务器继续运行。再次双击 `Start.command` 可重新打开日志。

```text
EastStar-Runtime-MacOS/
├── Start.command
├── Stop.command
├── runtime/
└── EastStar-Dedicated-Slim/
    ├── NorthstarLauncher.exe
    ├── bin/
    ├── R2Northstar/
    └── vpk/
```

若 Finder 拒绝运行，从 Terminal 执行 `/bin/bash`，把 `Start.command` 拖到命令后，按回车。关服脚本也可这样运行。

## 配置和联网

- 游戏模式、地图和模组继续由 Slim 内的启动参数与游戏配置控制。游戏端口和 Mac 转发端口使用开服码指定的同一个 UDP 端口。
- Windows `token.json` 留在 Slim 内，以当前用户可读写的权限保存。请勿上传 `token.json` 或分享包含它的 Slim。
- 游戏日志与存档仍写入 Slim。运行时文件与虚拟机保存在 `~/Library/Caches/EastStar/`，默认给虚拟机分配 4 核与 4 GiB 内存。移动整套目录前先关服。
- Mac 终端显示普通游戏日志。Windows 的 `/config` 面板、DPAPI 密码和低 TPS 后自动重启功能需要 Windows 启动器。
- 玩家从公网加入时，需要 Mac 可接收开服码指定端口的 UDP 流量。路由器映射和防火墙由宿主网络管理。

Windows Slim 的生成和开服码申请见 [EastStar 开服说明](https://github.com/superwfox/EastStar#运行专用服)。
