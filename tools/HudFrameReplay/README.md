# HUD 识别回归

Mac 和 Windows 均可运行快筛。用 .NET 8 构建后，以已安装 Pillow 的 Python 原位解码 JPEG。数字签名、色块判断和两档缩放调用生产 ScanHudPixels。程序只输出汇总和漏检帧号。
另用 2026-12-03 B 服 2.8.01 的规程 12 与极速首店截图检查休整期没有被快速判成战斗。

```sh
dotnet build tools/HudFrameReplay -p:EnableWindowsTargeting=true
python3 tools/HudFrameReplay/replay.py
```

Windows 的完整 OCR 测试复用同一个 EconomyReader 和 CollectionHudReader，按购买后、战斗、再次开店、升级、战斗、收店的顺序逐字段断言。战斗帧的商店等级和资金须为空，仍可读本帧血量。收店帧可有资金和血量，等级可未知。

```sh
dotnet test src/StrongholdAssistant.Tests --filter FullyQualifiedName~HudTransitionTests
```

| 输入 | 版本锁定与更新 |
|---|---|
| 游戏画面 | 两张首轮样本来自 2026-12-03 B 服客户端 2.8.01，规程 12 与极速分别记录。live398 使用仓库既有人工标注 truth.tsv，来源见 ASSETS.md；未记录客户端构建号。旧样本目录 Git tree 为 0d0c9039d4838c782a8d3022880736e39561306d。新版本新增独立样本行，保留旧帧与原真值。 |
| 识别模型与布局 | 本次 data/model/ocr 的 Git tree 为 143ad4985c30f4e92cce987e0fd3d730c4c2f002。像素布局随 ScanHudPixels.cs 提交锁定。更换模型或布局时独立复跑新旧样本，比较每个字段及未知率。 |
| 规则数据 | 宿主从 strategies.json 的 season 取得策略规则版本。本轮该文件 Git blob 为 31cc2dc3f82fa6a2cbf79ef8a88f4254dca40b0d。回合、塔血、资金和等级读数测试不以策略规则推算真值。更新规则时另行核对同赛季的模型门禁与决策回放。 |

像素快筛漏检仍由原扫描器的后续识别处理。完整 OCR 断言需 Windows Desktop Runtime 和项目随附的本地依赖。

2026-12-05 补查：第 33 帧处于过渡画面，战斗金币图标被遮住；第 41 帧的首领战顶栏与普通战斗不同。现有样本各只有一张，不据此放宽战斗像素判定。扫描器遇到截不到画面、无法解码的画面或扫描异常时，现会先撤下上一帧商店建议和标记，再等待下一帧重读；这条失效路径只完成源码编译，尚无 Windows 游戏内耗时验证。
