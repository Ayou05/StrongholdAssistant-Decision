# 卫戍协议决策助手：桌面端源码

基于[高效雅雅·卫戍协议助手](https://github.com/LBEILC/StrongholdAssistant)的 Windows 玩家工具。它从游戏画面读取开局、商店与场上信息，给出买牌、升本、转阵和站位建议。手操决策仍在实机验证；自动刷角标使用本仓库的 BadgeNight 测试器与单独的 MAA 分支，尚未证明稳定完成六次。

## 构建

需要 Node.js 22、npm 和 .NET 8 WindowsDesktop SDK。Windows 上依次运行：

```sh
npm ci --prefix src/ui
npm run build --prefix src/ui
dotnet restore src/StrongholdAssistant.Host/StrongholdAssistant.Host.csproj -r win-x64
dotnet build src/StrongholdAssistant.Host/StrongholdAssistant.Host.csproj -c Release -r win-x64 --no-restore
dotnet build src/StrongholdAssistant.BadgeNight/StrongholdAssistant.BadgeNight.csproj -c Release -r win-x64
dotnet build src/StrongholdAssistant.OpeningRecognizer/StrongholdAssistant.OpeningRecognizer.csproj -c Release -r win-x64
```

维护或回放时可另构建命令行工具：`dotnet build src/StrongholdAssistant.Cli/StrongholdAssistant.Cli.csproj -c Release`。

界面构建完成后也可运行 `dotnet build StrongholdAssistant.sln -c Release`。公开仓库的 Windows 检查会运行不依赖私有样本的商店决策、战斗模拟、图鉴边界和资金测试。PRTS 新干员可以先进入图鉴；在身份、识别与战斗资料核实前，不会自动进入摆位计算。完整测试集包含未公开的实战截图和模型样本，源码包可编译测试工程，但不能独立跑完这些用例；公开检查通过不代表完整识别回归通过。

Mac 可交叉编译，但不能代替 Windows 启动和游戏内验收。`SOURCE-MANIFEST.json` 列出所有文件的 SHA-256 和来源提交。这份桌面源码不含原仓库历史、玩家实录、游戏截图测试夹具、网站和服务器部署配置；图像回归测试需要另备夹具。MAA 的代码在其[上游仓库](https://github.com/MaaAssistantArknights/MaaAssistantArknights)，本项目对它的修改保存在 `patches/maa/`；BadgeNight 源码和打包脚本随这份快照保留，完整自动玩法仍需要按补丁构建 MAA 本体。

## 构建补丁版 MAA

在 Windows x64 安装 Git、Git Bash、Python、CMake、.NET 8 SDK 和带 C++ 工具的 Visual Studio 2026。CMake 需要支持 `Visual Studio 18 2026` 生成器。然后在 PowerShell 运行 `./scripts/build-patched-maa-local.ps1`。脚本固定检出 MAA v6.23.2，按 `patches/maa/windows-bundle-manifest.json` 应用补丁，构建 MaaCore，核对官方包摘要，并生成可携带的 BadgeNight 包。完整构建还需要下载上游依赖。

私有实战截图未随源码公开；缺图时脚本会跳过开局图像识别烟测，仍运行不依赖该图的商店桥接检查。这不表示开局识别已在你的 Windows 游戏画面通过。

## 来源与许可

助手代码按 [Apache-2.0](LICENSE) 发布，保留[上游许可](LICENSE.upstream)和[修改说明](NOTICE)。MAA 的改动补丁适用其 AGPL-3.0 许可，见 [MAA 许可](third_party_licenses/MAA-v6.23.2-AGPL-3.0.txt)。游戏美术、数据、识别模型和字体有各自的来源与许可，见 [ASSETS.md](ASSETS.md) 和 `third_party_licenses/`；这些资料不因代码开源而变成 Apache-2.0。
