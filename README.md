# EastStar Runtime for macOS

在 Apple Silicon Mac 上运行 Windows 版 EastStar 专用服。运行时与 Windows Slim 分开下载。

## 开服

1. 解压运行时 ZIP。把 Windows 端生成的 `EastStar-Dedicated-Slim` 整个文件夹移入运行时目录，使它与 `Start.command` 同级。保留目录名。
2. 双击 `Start.command`。首次启动或升级 Wine 版本时，会从 GitHub Releases 下载约 27 MiB 的精简运行时，核对内置 SHA-256，并解压约 95 MiB 到 `runtime/Wine Devel.app`。Wine 使用系统 Rosetta；每个运行时版本会初始化独立的 Wine 前缀。
3. 已有 Windows `token.json` 会直接复用。首次开服时在 Terminal 输入 `ID:端口:Key` 格式的开服码，输入不会回显。
4. 在控制台按 `Ctrl+C` 或双击 `Stop.command` 可关服。关闭 Terminal 窗口也会发出关服请求。

```text
EastStar-Runtime-MacOS/
├── Start.command
├── Stop.command
├── runtime/
└── EastStar-Dedicated-Slim/
    ├── NorthstarLauncher.exe
    ├── EastStarDedicatedServerStart.cs
    ├── bin/
    ├── R2Northstar/
    └── vpk/
```

macOS 控制台直接启动 Slim 中的 `NorthstarLauncher.exe`，无需额外复制 `r2ds.exe` 或 `r2ds.bat`。

若 Finder 拒绝运行，从 Terminal 执行 `/bin/bash`，把 `Start.command` 拖到命令后，按回车。关服脚本也可这样运行。

## 互动控制台

Mac 使用 Slim 中的 Windows 控制台源码，由 Wine 自带的 Wine Mono 编译并运行。

- 上方是可用鼠标滚轮或 Page Up、Page Down 翻阅的日志。底部保留命令输入、状态与游戏进度。
- 按 Tab 补全命令，输入全角 `：` 可以广播聊天。
- 输入 `/config` 打开配置，按方向键选择、回车切换。低 TPS 自动重启沿用 Windows 的本局结算规则。
- 输入 `/password` 设置专用服密码。Mac 控制台配置和加密密码保存在独立的 Wine 环境。已有 Windows 用户密码可在启动时重新输入。

## 配置和联网

- 游戏模式、地图和模组继续由 Slim 内的启动参数与游戏配置控制。游戏直接监听开服码指定的 Mac UDP 端口。
- Windows `token.json` 留在 Slim 内，以当前用户可读写的权限保存。请勿上传 `token.json` 或分享包含它的 Slim。
- 游戏日志与存档仍写入 Slim。独立 Wine 前缀和控制台配置保存在 `~/Library/Caches/EastStar/`。移动整套目录前先关服。
- 玩家从公网加入时，需要 Mac 可接收开服码指定端口的 UDP 流量。路由器映射和防火墙由宿主网络管理。

Windows Slim 的生成和开服码申请见 [EastStar 开服说明](https://github.com/superwfox/EastStar#运行专用服)。

## 下载镜像与裁剪

默认下载 [wine-11.21-r1](https://github.com/superwfox/EastStar-Runtime-MacOS/releases/tag/wine-11.21-r1)。如需临时使用可信镜像或本机 HTTP 服务，可在 Terminal 中指定归档 URL。自定义地址由使用者验证来源，启动器仍检查归档结构。恢复默认地址后会重新下载并校验官方资产。

```bash
EASTSTAR_WINE_URL=http://127.0.0.1:8000/eaststar-wine-11.21-macos-pruned.tar.xz ./Start.command
```

从 [Gcenx 的 Wine 11.21](https://github.com/Gcenx/macOS_Wine_builds/releases/tag/11.21) 解压 `wine-devel-11.21-macos-x64.tar.xz`，再从仓库根目录运行以下命令。

```bash
./scripts/prune_wine.sh "/path/to/Wine Devel.app" scripts/wine-x64-whitelist.txt
xattr -cr "/path/to/Wine Devel.app"
mkdir -p dist
COPYFILE_DISABLE=1 /usr/bin/tar -cJf dist/eaststar-wine-11.21-macos-pruned.tar.xz -C /path/to 'Wine Devel.app'
(cd dist && shasum -a 256 eaststar-wine-11.21-macos-pruned.tar.xz > eaststar-wine-11.21-macos-pruned.tar.xz.sha256)
```

Wine 按 LGPL-2.1 分发。相关源码、构建配置和许可见 [Wine 11.21 源码](https://github.com/wine-mirror/wine/tree/wine-11.21)、[LGPL-2.1](https://github.com/wine-mirror/wine/blob/wine-11.21/COPYING.LIB)、[上游 macOS 构建与补丁](https://github.com/Gcenx/macOS_Wine_builds/releases/tag/11.21) 和 [Wine Mono 11.3.0 源码及许可](https://github.com/wine-mono/wine-mono/tree/wine-mono-11.3.0)。
