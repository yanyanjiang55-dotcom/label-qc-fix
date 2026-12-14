# label-qc-fix · 多边形标注质检与修复

[English](README.md) · [技能说明](SKILL.md) · [MIT 许可证](LICENSE)

检查 X-AnyLabeling 导出的 LabelMe 多边形标注，找出自交、重叠、疑似重复和面积异常。最初用于遥感影像中的相邻大棚，也可处理其他类别。可以在命令行独立使用，也可以作为 Codex 技能运行。

![三栋模拟大棚的修复前后对比](examples/comparison.png)

左图中，1 号和 2 号棚互相重叠，3 号棚左侧有一段折返的边。右图展示修复预览。黄色表示拟修改，绿色表示保持原样，红色表示需要复核。示例由代码生成，用来演示几何检查。

## 从示例开始

使用 Python 3.11–3.14。如果系统里的命令为 `python3`，创建虚拟环境时请用它代替 `python`。

```bash
git clone https://github.com/yanyanjiang55-dotcom/label-qc-fix.git
cd label-qc-fix
python -m venv .venv
```

在 PowerShell 运行 `.\.venv\Scripts\Activate.ps1`，在 Bash 运行 `source .venv/bin/activate`，激活后执行以下命令。

```bash
python -m pip install -r requirements.txt
python scripts/run_labels.py examples/demo.json
python scripts/run_labels.py examples/demo.json --mode fix
```

两次运行都保留原始标注。打开 `label-qc-results/<UTC时间戳>_fix/demo/` 下的 `comparison.png` 和 `report.txt`。默认配置下，示例中的 1 个无效多边形和 1 对重叠在预览中都降为 0。报告采用 JSON 格式，`written` 表示是否实际写回。

## 处理自己的图片

输入可以是单个 JSON，也可以是包含标注和对应图片的文件夹。目录模式会递归读取所有 JSON，请将配置文件放在输入目录之外。每个 JSON 须包含 `imageWidth`、`imageHeight`、`imagePath`（同目录 PNG 文件名）及 `shapes`。各形状须有 `label`、`shape_type` 和由有限数值组成的 `[x,y]` 坐标列表。整批先预检，缺图、尺寸不符或结构错误时停止。

以下三条命令分别用于检查、预览和写回。请逐条运行，看过第二步的对比图后再决定是否执行第三步。

```bash
python scripts/run_labels.py data/train --output results
python scripts/run_labels.py data/train --output results --mode fix
python scripts/run_labels.py data/train --output results --mode fix --apply
```

- **检查**生成多边形叠加图和报告。**预览**另有修复后图与左右对比图。每次运行新建目录，保留输入子目录结构。
- **写回**前逐字节核验备份，位置为 `<本次目录>/<相对路径去掉扩展名>/backup/<原文件名>`。恢复时关闭标注软件，把对应备份复制回原 JSON 路径。原 PNG 保持原样。备份可能包含嵌入图片，请妥善保管。每个文件单独替换，批次中断时已完成的文件会保留。
- 编号从 1 开始，始终对应输入 JSON 的原始顺序。默认保留各类别和非多边形。下例预览把所有普通多边形统一为 greenhouse，并删除标签以 AUTOLABEL 开头的所有提示形状。确认确实需要这两项操作后才加 `--apply`。

```bash
python scripts/run_labels.py data/train --mode fix --label greenhouse --drop-prompts
```

## 算法和阈值

Shapely 检查几何有效性，鞋带公式计算面积，单位为像素²。顶点取最近整数后用 OpenCV 生成掩膜。检查覆盖不同类别之间的重叠，自动分配像素只在相同目标类别内进行。共享像素归给内部欧氏距离较大的一方，等距时归给原编号较小者。自交修复保留 `make_valid` 生成的最大面，重叠处理保留最大连通块并简化外轮廓。洞和小碎片可能丢失。

| 配置项 | 默认值 | 作用 |
| --- | ---: | --- |
| overlap_pixels / overlap_ratio | 20 / 0.05 | 交集超过 20 像素，同时占较小掩膜超过 5% |
| duplicate_iou | 0.90 | IoU 超过此值时列入疑似重复，即使交集像素少也会提示 |
| min_area / large_factor | 30 / 4 | 标记面积小于 30 或超过中位数 4 倍的多边形 |
| max_area_change | 0.05 | 候选面积相对原始面积变化超过 5% 时保留原坐标 |
| epsilon | 0.7 | 轮廓简化容差，单位为像素 |

通过 `--config policy.json` 覆盖部分参数，例如 `{"overlap_ratio": 0.10}`。修改阈值后，应对全部已标注图重新检查。报告保存实际阈值、版本、原始与候选文件哈希、跳过原因和复检结果。[查看默认配置](scripts/config.json)

**如何判断结果。** 越界多边形保留待核，跳过掩膜比较。零面积、疑似重复或面积变化超限可能留下问题，请查看 `blocked` 和 `remaining_review`。算法依据几何关系分配像素，真实棚体边界还需对照原图。每次运行基于当前坐标，再次修复可能产生新变化。全图掩膜和两两比较更适合小图块。

## Codex 与开发

把 `SKILL.md`、`agents/`、`scripts/` 一起复制到独立技能目录，如 `~/.codex/skills/label-qc-fix-public/`。保留已有版本，告诉 Codex 使用安装了依赖的 Python 解释器。示例指令为“用 label-qc-fix 跑标注质检，检查 data/train，只报告问题”。

运行 `python -m unittest discover -s tests -v` 执行测试。在空目录执行 `python /项目路径/examples/generate.py` 可重新生成合成样例。欢迎提交能复现问题的合成数据和测试。
