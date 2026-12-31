# ArchiBound Skill

ArchiBound is an agent skill for generating editable BIM models of public buildings from a footprint, building type and storey count. The agent plans the interior layout and circulation, generates IFC geometry and checks the saved model. The source drawing need not specify the interior layout.

[中文说明](#中文说明) · [Skill instructions](archibound/SKILL.md) · [Example footprint](archibound/assets/example.geojson)

## Getting started

1. Download the repository ZIP and extract it. Copy the **inner** `archibound` folder, including `SKILL.md`, to your agent's skills directory. Keep the folder structure intact.
2. Give the agent a writable project folder and a Python 3.10+ environment with Shapely 2 and IfcOpenShell 0.8 or later in the 0.x series.
3. Attach a drawing with a readable outline or use the bundled GeoJSON. In Codex, try `$archibound Generate a five-storey office building from the attached footprint.`

Supported uses include offices, schools, hospitals, commercial buildings and hotels. If the drawing lacks a reliable scale, provide a known length or a target floor area when prompted. IFC2X3 is the default. IFC4 can be requested.

## 中文说明

将仓库解压，把包含 `SKILL.md` 的 `archibound` 文件夹完整复制到智能体的技能目录。为智能体提供可写的工作目录和 Python 环境。首次使用时，上传能看清建筑外轮廓的图纸，并说明建筑类型和层数。例如：

> $archibound 根据所附轮廓生成一栋五层办公楼，保留中庭，输出 IFC2X3 模型和核验记录。

无需预先绘制内部布局。图纸缺少可靠尺度时，按提示补充一段已知边长或标准层目标面积。支持办公、学校、医院、商业和旅馆建筑。

## Example check / 示例预检

Run the following from the repository root in a virtual environment. Use a new output directory for each run.

```sh
python -m pip install "shapely>=2,<3" "ifcopenshell>=0.8,<1"
python archibound/scripts/intake.py archibound/assets/example.geojson --type 办公 --storeys 5
python archibound/scripts/prepare.py archibound/assets/example.json work/demo
```

The example has one courtyard and a net footprint of 1,056 m². The second script prepares four modeling tasks from two layouts and two storey counts. These commands test intake and planning only. The agent writes or adapts the project-specific generator. Full IFC generation requires that step.

示例包含一个中庭，扣除中庭后的平面面积为 1,056 m²。预检生成两种布局与两种层数组合的四项建模计划。具体布局决策和 IFC 构造由智能体编写或适配项目脚本完成。内置规则和热工参数均需结合项目适用条件复核。未实施的检查不得计作实测通过。

- [Modeling rules / 建模规则使用指南](archibound/references/modeling-guide.md)
- [Workflow / 建模流程](archibound/references/generation.md)
- [Tools / 工具说明](archibound/references/tools.md)
- [Verification / 核验与反馈](archibound/references/verification.md)
- [IFC schema / IFC 版本](archibound/references/ifc-schema.md)

The model library is distributed separately. Check local requirements and applicable standards before using the outputs in a project.
