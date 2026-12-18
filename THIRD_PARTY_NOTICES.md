# 第三方代码与运行时

本项目新增代码、原创示例和文档采用 [Apache License 2.0](LICENSE)。分发时请一并保留 [NOTICE](NOTICE)、下列许可和原有署名。[Apache 许可证原文](https://www.apache.org/licenses/LICENSE-2.0)列出了适用条件。

## 仓库内的代码

| 来源 | 位置 | 许可与修改 |
| --- | --- | --- |
| [Silk Reel](https://github.com/hridaya423/silkreel) | [scripts/director/silkreel](scripts/director/silkreel) | [Apache-2.0](scripts/director/silkreel/LICENSE)，保留选用的 TypeScript 源文件。修改了场景数据、封装筛选、原生网格接入、渲染适配和打包入口。修改文件带有行首说明。 |
| [sexpdata](https://github.com/tkf/sexpdata) | [scripts/sexpdata.py](scripts/sexpdata.py) | [BSD-2-Clause](scripts/sexpdata.LICENSE)，保留 Takafumi Arakaki 和 Joshua Boyd 的原版权与条款。 |

Silk Reel 源码基线按原始移植记录为 `bf3bcecf127717257fabdc6de8034cda871eefea`。渲染器另外使用 npm 发布的 `silk-reel@0.1.0` WebGL 包。两个版本来源分别记录，便于排查着色器及接口变动。

## 开发时使用或查阅的 Skill

感谢以下四个上游项目。开发时参考了它们的说明和工作流程。运行包内未收录这四个 Skill，安装本项目无需安装这些 Skill。

- [kajisho5 / FFmpeg Skill](https://github.com/kajisho5/ffmpeg-skill) 用于参考视频分析、剪辑节奏和导出检查。
- [EasyEDA / EasyEDA API Skill](https://github.com/easyeda/easyeda-api-skill) 提供 PCB 及导出 API 的查阅资料。
- [zhoushoujianwork / EasyEDA Agent](https://github.com/zhoushoujianwork/easyeda-agent) 提供桌面交互和工程读取的参考。
- [OpenAI / Skill Creator](https://github.com/openai/skills/blob/main/skills/.system/skill-creator/SKILL.md) 用于技能组织、指令编写和格式验证。

## 用户自行安装的依赖

发行包不附带 Node、浏览器、FFmpeg、KiCad、嘉立创客户端或 npm/Python 依赖的二进制文件。依赖清单见 [requirements.txt](requirements.txt)、[运行库锁文件](runtime/package-lock.json)与[编译器锁文件](runtime/director-build/package-lock.json)。

- 使用 [Remotion](https://www.remotion.dev/docs/license) 前请按使用主体和场景核对其单独的许可条件。项目的 Apache-2.0 不替代这些条款。
- STEP 读取使用 [occt-import-js](https://github.com/kovacsv/occt-import-js)，相关软件保留各自的许可。使用 [FFmpeg](https://ffmpeg.org/legal.html) 时请核对所选构建及编码器的许可。
- 如需再分发运行库、浏览器、字体、模型或配乐，请单独检查来源、许可和署名要求。用户工程与配乐不随此项目授权。

## 示例和片尾

示例工程与几何由 [make_demo.py](examples/make_demo.py) 生成，仅用于软件演示和自动测试。公开样片只有画面，没有音频轨道。发行包不附带音乐文件。

[GPT-6.3 Astra 片尾](assets/astra.png) 沿用本项目原有的图文设计。其中的 OpenAI 标识归相应权利人所有，项目代码许可不授予标识或商标使用权。请参阅 [OpenAI 品牌指南](https://openai.com/brand/)。该文字是用户选定的片尾文案，不是对实际使用模型版本的认证。PCB Motion 为独立项目，不代表 OpenAI、嘉立创、EasyEDA、KiCad 或 Silk Reel 的官方出品或背书。
