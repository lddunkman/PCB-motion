# 参与贡献

建议先在 Issue 描述可复现的问题，并说明期望的画面。涉及客户图纸、登录信息或可被滥用的安全问题，请先阅读 [SECURITY.md](SECURITY.md)。在 PR 中说明输入类型、系统、版本、命令、实际结果与验证范围。

## 开发流程

1. 创建独立 Python 3.10+ 环境，安装 requirements.txt 和 FFmpeg。运行 `python scripts/doctor.py`。
2. 修改代码并补回归测试。优先复用 examples 内的合成板，新增样例请提供可审查的生成代码。不要在仓库中运行真实项目。
3. 执行 `python -m unittest discover -s tests -v`。改动三维、贴装顺序或时间轴时，另在 Windows x64 运行 README 的预检和完整样片，确认翻板、模型覆盖与 40 秒上限。CI 只覆盖离线测试和二维编码。
4. 保留第三方来源、许可、变更标记和 NOTICE。请确认有权提交相关代码与素材。新增贡献随项目采用 Apache-2.0。

## 模块索引

- `native.py`、`native_view.py` 负责原生档案与二维、分层数据转换，`live.py`、`assembly.cjs` 负责活动页快照及 STEP 实体匹配。
- `plans.py`、`eda.py` 负责分镜和走线跟踪，`sides.py`、`timing.py` 负责选面、入镜审计与按帧预算。
- `director/` 负责三维镜头，`layers.py` 负责铜层展开，`motion.py` 负责调度、合成和校验。

## 示例与发布

示例为合成数据，生成器保留原始文件并拒绝覆盖。重建二维档案只需要 Python 标准库。重建 STEP 需在单独的开发环境安装提供 OCP 的 `cadquery-ocp-novtk`，本样例使用 8.0.1.1.0。读者运行示例无需此依赖。

```sh
python examples/make_demo.py --out work/rebuilt.epro --step work/rebuilt.step
python tools/package.py --out dist
```

打包严格读取 `tools/release-files.txt` 中排序后的相对路径。新增文件请逐个检查后更新清单。修改示例、片尾或演示视频需复核来源、画面和元数据，确认公开样片只有视频流，再按文件名顺序更新 `tools/demo.sha256`。发布前比较 Git 文件列表和清单，生成到新目录并解压试跑。GitHub 包保留开发资料、CI 与预览，Skill 包只保留运行、示例、参考资料和许可。命令不会上传或发布任何文件。
