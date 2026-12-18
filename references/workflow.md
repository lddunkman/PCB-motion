# 输入、环境与排错

## 安装和运行

下方命令从源码根目录执行。使用已安装的 Skill 时，请用各脚本的绝对路径，从工程外的独立任务目录执行。包含空格的路径加引号。建议使用虚拟环境和 Python 3.10–3.12。确保 `ffmpeg`、`ffprobe` 在 PATH，或在缺少 ffprobe 时安装 `av`。FFmpeg 应包含 libx264、xfade 和 overlay。仅显式添加音频时需要 AAC 编码器。Windows 下先在终端验证 `ffmpeg -version`。

```sh
python -m pip install -r requirements.txt
python scripts/doctor.py
```

当前完整三维链路使用 **Windows x64**，需要可写的运行库和支持 WebGL 的渲染环境。新装时先安装带 npm 的 Node.js 22 或更高版本，再执行以下命令。

```powershell
python tools/install_runtime.py
python scripts/doctor.py --3d
```

安装器会在 `%LOCALAPPDATA%/pcb-motion/runtime-0.1.0` 旁的临时目录中按两份锁文件运行 `npm ci --ignore-scripts`，校验通过才移动到目标目录。可用 `PCB_MOTION_RUNTIME` 指向自定义绝对路径。已有运行库通过校验时复用，有残缺时改用新的空路径。不要直接在已安装的目录执行 npm ci。首次安装、首次下载 Chromium 可能需要网络。doctor 不会启动浏览器或访问编辑器，仅检查本机依赖。首次试跑可用 30 fps。

## 选取目标板

**活动页**需要已登录且支持官方 CLI 的嘉立创或 EasyEDA 专业版桌面端。打开目标 PCB，切换到该标签页后再执行只读快照。使用专用目录，它必须尚不存在。

```powershell
python scripts/doctor.py --3d --live
python scripts/live.py --list
python scripts/live.py --session "SESSION_ID" --work work/capture-01
```

把 `SESSION_ID` 换为对应窗口返回的 sessionId。脚本调用客户端导出工程并读取当前位号、坐标、旋转和安装面，检查前后是否匹配。多板先按 UUID，再尝试按完整位号布局唯一匹配。如果仅需二维，可省去 doctor 的 `--3d` 并给采集命令加 `--layout-only`。导出进行中不要编辑工程。仅核对器件位置无法发现全部走线、层叠或材料变更。编辑过工程时用新目录重新抓取。

**离线工程**可以一次转换，多次渲染。选择器可用板名、UUID、文件名或压缩包内的完整路径。重名时优先完整路径。输入为专业版兼容的 ZIP 结构 `.epro`，内容应包括 `.epcb` 与对应的 `.efoo` 或内嵌封装。STEP 应为同一版本的 Outfit 装配体，保留 Board、位号分组、元件模型、坐标和单位。

```sh
python scripts/native.py board.epro --select "PCB/main.epcb" --step "assembly.step" --work work/snap
python scripts/motion.py work/snap/current.pcb.json --inspect-3d
python scripts/motion.py work/snap/current.pcb.json --auto-plan --out outputs/film.mp4
```

只需要二维可在第一个命令中移除 `--step`，跳过第二个命令，并为最后一条加 `--mode 2d`。直接把 .epro 传给 motion.py 时，同样可用 `--select` 和 `--step`。无输出路径时默认打印板信息，`--inspect-3d` 专门生成报告，`--write-plan` 单独保存分镜。单独检查二维时不会处理 STEP。

**KiCad** 用户可直接传入已有工程。二维解析使用随附的 sexpdata，三维兼容路径可传多个 `--models` 本地搜索目录。仅在明确允许近似时加 `--passive-library` 指向 KiCad 的 3dmodels 目录以匹配标准阻容。自动判面和连续翻板依赖嘉立创原生场景。KiCad 兼容模式不保证双面贴装完整，弧形走线也可能遗漏。

```sh
python scripts/motion.py design.kicad_pcb --mode 2d --auto-plan --out outputs/routes.mp4
python scripts/motion.py design.kicad_pcb --mode 3d --models "models" --out outputs/classic.mp4
```

只有用户明确要求旧转换流程时才使用 `live.py --kicad "kicad-cli.exe"`，仅适合支持导入的单板工程。旧路径使用 current.kicad_pcb，分层需额外的 KiCad CLI 和 PyMuPDF。不要混用两种快照缓存。

## 如何读报告

| 文件 | 查看内容 |
| --- | --- |
| current.pcb.json | 工程摘要、外形、铜层、封装、警告和源文件摘要 |
| native.json、native.step | 对应位号、安装面和装配体。离线文件的几何匹配无法证明两个文件来自同一版本 |
| bodies.json.report.json | STEP 按位号映射的实体与缺失项，可能包含未装件 |
| current.motion.json | PCB、STEP、网格、清单、报告的 SHA-256。只防止误用缓存，不能担保来源可信 |
| assembly.json | 每面主角、预期位号、落件数、缺少的模型和主动省略的背面位号 |
| trace.scene.json、opposite.scene.json | 每面使用的模型 usedRefs、估算模型 approximate。skipped 可能包括另一面 |
| trace.json、opposite.json、turn-plan.json | 落件事件、镜头范围和翻板衔接参数。仅实际生成的片段有对应报告 |
| auto-plan.json、layout-plan.json | 自动草案和按全片预算调整后的分镜。保留用户原计划 |

## 常见问题

| 症状 | 处理 |
| --- | --- |
| 找不到窗口、权限受限、文档不是 PCB | 检查官方 CLI、登录状态、当前标签和 session。需要人工授权时由用户在客户端完成。也可改用已获授权的离线导出 |
| 选择歧义、缺失封装、缓存铺铜为空、板框不闭合 | 依据提示检查目标工程、板框和导出状态。只展示实际读到的几何。不要凭空补画铜皮 |
| STEP 无 Board、器件组重名、安装面不匹配 | 重新导出同版带元件的 Outfit STEP。不要强行平移、改位号或把另一面的模型算作已覆盖 |
| 本地三角化中断 | 若已完整生成 native.step 和 native.json，用 `python scripts/live.py --resume --work work/snap` 重试本地转换。若校验失败或版本变更，重新抓取 |
| 缺少走线或起点焊盘 | 查阅网络列表，修改 from 和 nets。无可跟踪网络时用 `--mode 3d` 展示装配或说明缺失 |
| 图形驱动故障、显存不足 | 本次会话可设 `SILK_REEL_GL=swangle` 或 `SILK_REEL_CONCURRENCY=2` 再试。完成后还原环境变量 |
| 屏蔽罩顶面有强烈同心高光 | 保持锡面效果开启，尝试本次运行设置 `PCB_SATIN_LID=1`，比较扫光前后。默认关闭 |
| 中文标签缺字 | 设置 `PCB_MOTION_FONT` 为本机已安装、含相应字形的 TTF/TTC 文件绝对路径。长标签会截短 |
| 输出已存在或渲染中断 | 保存已有产物，换新输出文件名和任务目录。仅在最终校验通过后交付 |

## 表达边界

曲线采样、复杂焊盘、开槽、盲埋孔、异形开窗、丝印文字与层间距可能简化。分层为基于铜层图形的投影演示，单色模型的陶瓷、金属、玻璃和塑料分区可能按位置估算。未标记的 DNP 或特殊机械位号需结合 BOM 人工复核。适合视频展示，不应用于生产、设计规则检查或电气仿真。
