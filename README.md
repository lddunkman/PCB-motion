# PCB Motion

[English](README.en.md) · [完整样片下载](docs/orbit.mp4) · [运行指南](references/workflow.md) · [分镜参数](references/storyboard.md) · [贡献指南](CONTRIBUTING.md)

把 PCB 工程做成一段 40 秒以内的展示视频。镜头跟着红蓝走线穿过焊盘与过孔，拉回整板，再切入铜层展开、器件落板、翻面和锡面扫光。可作为 Codex Skill 使用，也可以直接从命令行运行。

### 动画预览

| 二维走线 | 背面贴装 | 翻板与正面贴装 |
| :---: | :---: | :---: |
| ![红蓝走线动画](docs/routing.gif) | ![背面元件贴装动画](docs/assembly.gif) | ![翻板与正面贴装动画](docs/flip.gif) |

[下载完整 Orbit 样片](docs/orbit.mp4) · 33.50 秒 · 无声 · 背面 9 件，正面 11 件，20 个合成器件模型全部匹配。示例板与 STEP 由[生成器](examples/make_demo.py)创建，仅用于演示和测试。

**默认成片只有画面。** 自动分镜和三维镜头沿用 130 BPM 的节奏，正面整板展示后接一次 [GPT-6.3 Astra 黑底片尾](assets/astra.png)，片尾计入 40 秒上限。

## 安装 Skill

将项目链接发给支持 GitHub 的 Codex 或其他 AI 助手，让它安装并检查依赖。例如：

> 请从 https://github.com/lddunkman/PCB-motion 安装 pcb-motion Skill。请保留已有同名版本，检查运行依赖，并用项目自带示例验证安装。

安装完成后，在新对话中说“用 $pcb-motion 把当前 PCB 做成视频”。完整三维渲染目前支持 Windows x64，首次配置运行库和浏览器可能需要联网。安装 Skill 后还需要准备运行依赖。

## 先选一条路径

| 你有的输入 | 可以做什么 | 需要什么 |
| --- | --- | --- |
| 嘉立创专业版兼容 `.epro` | 查看网络、生成分镜、渲染二维走线 | Python、FFmpeg |
| `.epro` 和同版 Outfit STEP | 原生三维、混合成片、铜层展开、自动判面 | Windows x64 三维运行库 |
| 已打开的专业版 PCB | 从桌面活动页读取快照和真实装配模型 | 官方桌面 CLI，三维另需运行库 |
| 已有 `.kicad_pcb` | 二维与兼容三维渲染 | 二维可直接运行，三维另需运行库与模型 |

嘉立创原生路径**全程无需安装或导入 KiCad**。仅有 `.epro` 就能做二维。生成真实三维贴装需要带原始位号分组的 STEP。暂不直接解析 `.epro2`、`.eprj2`，可从打开的专业版活动页取得兼容快照。单独的 Gerber、BOM、STEP 或 PCB 照片不足以还原本流程所需的数据。

## 跑通第一个示例

在仓库根目录执行以下命令。准备 Python 3.10–3.12 和含 libx264 的 FFmpeg，把 `ffmpeg`、`ffprobe` 加入 PATH。缺少 ffprobe 时可用 `python -m pip install av`。建议先用 `python -m venv .venv` 建立独立环境并激活。

### 1. 二维走线

```sh
python -m pip install -r requirements.txt
python scripts/doctor.py
python scripts/motion.py examples/demo.epro --mode 2d --auto-plan --out work/routes.jpg
python scripts/motion.py examples/demo.epro --mode 2d --plan examples/plan.json --fps 30 --out work/routes.mp4
```

第一条渲染命令生成多帧预览图，第二条按示例分镜生成带 Astra 片尾的无声视频。运行过的路径会受到保护。再次渲染请换新输出文件名。

### 2. 完整双面样片

在 Windows x64 上另安装带 npm 的 Node.js 22 或更高版本。安装器读取仓库里的锁文件，把固定版本的 Node、Silk Reel、STEP 读取器和 esbuild 装到独立目录。首次安装及浏览器准备可能需要联网。已有运行库可通过 `PCB_MOTION_RUNTIME` 指定。

```powershell
python tools/install_runtime.py
python scripts/doctor.py --3d
python scripts/native.py examples/demo.epro --step examples/demo.step --work work/orbit
python scripts/motion.py work/orbit/current.pcb.json --inspect-3d --fps 30
python scripts/motion.py work/orbit/current.pcb.json --plan examples/plan.json --explode-layers --fps 30 --out work/orbit.mp4
```

预检会输出两面的位号、首件、模型覆盖和入镜检查结果。预期先看到 `B.Cu 9 hero U2`，再看到 `F.Cu 11 hero U1`。渲染默认 1920×1080、60 fps，示例选用 30 fps 以缩短试跑时间。

## 换成自己的板子

以下路径仅作示意。正式项目请在独立任务目录工作，用脚本绝对路径调用，避免把工程和缓存带进公开仓库。

**离线文件**可以先查看位号和网络，再生成分镜，修改后出片。多板项目加 `--select` 指定板名、UUID 或完整的 .epcb 条目。

```sh
python scripts/motion.py board.epro
python scripts/motion.py board.epro --write-plan work/my-plan.json
python scripts/motion.py board.epro --step outfit.step --plan work/my-plan.json --explode-layers --out outputs/board.mp4
```

**当前打开的 PCB** 要先在客户端切到目标板页，再根据列表选择对应窗口。将 `SESSION_ID` 替换成真实会话标识。第一次采集用尚不存在的目录。只抓二维时给 live.py 加 `--layout-only`，最后一条改用 `--mode 2d` 并去掉 `--explode-layers`。

```powershell
python scripts/live.py --list
python scripts/live.py --session "SESSION_ID" --work work/capture
python scripts/motion.py work/capture/current.pcb.json --auto-plan --explode-layers --out outputs/current.mp4
```

## 成片规则

| 条件 | 默认镜头 |
| --- | --- |
| 正面有件，背面 0–5 件 | 正面贴装，省去背面和翻板，报告中列出跳过的位号 |
| 正面有件，背面 ≥ 6 件 | **背面先贴，带着已装器件翻转 180°，正面接着贴，最后展示正面整板** |
| 只有背面有件 | 只拍背面，无最少数量限制 |

自动判面按嘉立创原生快照里的实装位号统计。定位孔、明确不装的器件和裸测试点会被过滤。模型缺失不等于未安装。每面优先选择有真实模型的 IC，检查 `assembly.json` 可核实缺失或省略的器件。翻板占 4 拍，双面净增约 8.31 秒，优先压缩二维。**40 秒是上限**，包含全部镜头、音轨和片尾。短片保持原长。

| 常用选项 | 作用 |
| --- | --- |
| `--auto-plan` / `--write-plan FILE` | 从已布线网络生成可用草稿，或单独保存为可编辑 JSON |
| `--plan FILE` | 按自定义起点、网络、倍率和权重编排。参见[样例](examples/plan.json) |
| `--mode 2d` / `--mode 3d` | 单独输出二维或三维。省略时为混合模式 |
| `--back-min 1` | 只要两面有实装件就拍两面。默认阈值为 6 |
| `--hero U1 --other-hero U2` | 明确指定第一面和第二面的主角，覆盖默认顺序 |
| `--lighting graphite` | 默认深灰侧光。另有 pearl、original。关闭锡面扫光用 `--no-tin` |
| `--explode-layers` | 原生混合模式插入真实铜层展开，自动分镜已配置相应停留 |
| `--mute` | 仅输出画面，默认已启用。不会带入缓存片段的声音 |
| `--astra` | 默认使用 GPT-6.3 Astra 片尾，时长 2.15 秒，按帧率取整 |
| `--end-card card.png --card-seconds 2.5` | 使用自备图片替换默认片尾 |
| `--no-end-card` | 直接停在成板画面 |

## 作为 Codex Skill 使用

将完整 `pcb-motion` 文件夹放入项目的 `.agents/skills/`，或者个人目录 `~/.agents/skills/`。确保 `SKILL.md`、脚本和资源一起安装，不要只复制 Markdown 文件。已有同名定制版时先保留原目录。参见 [Codex 技能指南](https://learn.chatgpt.com/docs/build-skills)。

Codex 的 `skill-installer` 可安装仓库根目录的 Skill。让 AI 助手使用根路径 `.` 和安装名称 `pcb-motion` 即可。运行依赖和首次 3D 环境配置见前文。

> 用 $pcb-motion 把当前打开的嘉立创 PCB 做成展示视频。用深灰侧光和铜层展开，按实际器件数判断双面，40 秒以内，先检查模型覆盖和转场。

## 已知限制与验证

- 二维和离线解析已在 Linux 验证。完整原生渲染在 Windows x64 验证。当前未提供 macOS 或 Linux 三维运行库。KiCad 兼容模式不包含原生双面自动翻板。
- 自动分镜依据真实位号和网络名选取镜头，建议按电路功能复核。铺铜缺失、复杂开槽、盲埋孔、异形焊盘、丝印文字及单色材质可能简化。分层为可视化演示，不能作为生产或电气仿真依据。
- 真实工程、STEP、音频、日志和工作目录可能含敏感资料。发布前阅读 [安全与隐私](SECURITY.md)。发生异常时查看[运行与排错](references/workflow.md)。
- 运行 `python -m unittest discover -s tests -v` 做离线回归。运行 `python tools/package.py --out dist` 生成 GitHub 源码包、可安装的 Skill 包及 SHA-256 清单。打包采用明确的文件清单，详情见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 项目来源与致谢

**三维渲染基于 [hridaya423 / Silk Reel](https://github.com/hridaya423/silkreel)。** PCB Motion 复用了其中的场景编排和渲染代码，并针对嘉立创原生数据、STEP 位号匹配、双面贴装和连续翻板做了适配。KiCad 文件解析还使用了 [sexpdata](https://github.com/tkf/sexpdata)。随包源码、修改范围与许可见[第三方说明](THIRD_PARTY_NOTICES.md)。

开发时还用到以下四个 Skill。感谢各位维护者。运行 PCB Motion 无需另外安装这四个 Skill。

| Skill 与维护者 | 在开发中的用途 |
| --- | --- |
| [FFmpeg Skill · kajisho5](https://github.com/kajisho5/ffmpeg-skill) | 分析参考样片的画面、声音和剪辑节奏，检查导出结果 |
| [EasyEDA API Skill · EasyEDA](https://github.com/easyeda/easyeda-api-skill) | 查阅专业版 API、PCB 对象和导出接口 |
| [EasyEDA Agent · zhoushoujianwork](https://github.com/zhoushoujianwork/easyeda-agent) | 参考桌面端交互与工程读取流程，评估接入方式 |
| [Skill Creator · OpenAI](https://github.com/openai/skills/blob/main/skills/.system/skill-creator/SKILL.md) | 整理技能目录、编写使用指引并校验 Skill 格式 |

实际出片调用本机 FFmpeg。活动板快照通过专业版官方 CLI 读取，仓库不包含上述四个 Skill 的安装包、桥接服务或后台进程。

## 许可

新增代码采用 [Apache-2.0](LICENSE)。项目包含修改过的 [Silk Reel](https://github.com/hridaya423/silkreel) 源码和 BSD-2-Clause 的 sexpdata。保留 [NOTICE](NOTICE) 及[第三方许可说明](THIRD_PARTY_NOTICES.md)。Astra 片尾是项目自选画面，不代表 OpenAI 官方出品、背书或模型版本证明。图形标识的使用请参阅 [OpenAI 品牌指南](https://openai.com/brand/)。运行时的 [Remotion](https://www.remotion.dev/docs/license) 等软件各自适用其许可，使用前请核对。
