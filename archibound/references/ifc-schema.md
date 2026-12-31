# IFC 版本选择与原生写出

新建任务缺省为 IFC2X3。`intake.py`、`prepare.py`、`ifc_schema.Model` 共用版本解析，`IFC2-3`、`IFC2.3`、`IFC 2×3`、`IFC2X3` 等同。显式要求 IFC4 时从输入到交付均保持 IFC4。未知版本报错，不能静默回退。仅检查既有文件时自动识别其版本。扩层按原模型模式操作，除非要求更换版本。

## 在项目生成器中接入

将技能的 scripts 目录加入项目脚本的模块搜索路径。从 prepare.py 写出的 task.json 取目标版本。以下是接入片段，单位、几何、层级、关系及核验仍由项目生成器构造。

```python
from ifc_schema import Model

model = Model(manifest["task"]["schema"])
f = model.file
project = model.root("IfcProject", project_name, UnitsInContext=units,
                     RepresentationContexts=[context])
```

其中 units 和 context 必须先在同一个 f 中创建。IfcRoot 子类，包括空间、属性集、关系、门窗和类型，都通过 `model.root("Ifc类名", 名称或None, **属性)` 创建。非根对象可用 `f.create_entity`。`model.surface(name, (r,g,b), transparency)` 接收 0–1 颜色和透明度，返回可放入 IfcStyledItem.Styles 的条目。最后调用一次 `model.write(新文件路径)`，在写出前建立类型关联并检查所有权。直接调用 f.write 会漏掉上述步骤。

## IFC2X3 对应关系

- 已创建 IfcPerson、IfcOrganization、IfcPersonAndOrganization、IfcApplication、IfcOwnerHistory。默认采用工具标识，用户提供署名时传 author 和 organization。仅新建对象使用新增记录，编辑原对象沿用其历史并正确记录修改。
- 室内外空间使用 InteriorOrExteriorSpace。楼梯使用 ShapeType，梯段使用 NumberOfRiser，电梯使用 OperationType。辅助类兼容这些字段的 IFC4 写法。对 IFC4 特有空间类别先明确室内外属性，再把用途存入 ObjectType 和功能属性。
- IfcDoor、IfcWindow 的开启或分格类型通过 IfcDoorStyle、IfcWindowStyle 关联。墙体、梯段按对应类型对象关联。洞口保留 IfcRelVoidsElement 和 IfcRelFillsElement。IFC2X3 的样式经 IfcPresentationStyleAssignment 关联。
- 优先使用可在目标版本表达的 SweptSolid、Brep、闭合剖面与局部定位。辅助类处理常用建筑对象，不是通用 IFC4 转档器。跨版本交付优先从原任务和布局重建。无法直接映射的实体要明确转换或记录，不可只换文件头、忽略属性或臆造值。

## 回读

```bash
python scripts/readback.py building.ifc check.json --schema IFC2X3 --storeys 6 --geometry --express --strict
```

示例中的层数与版本要换成任务值。核对 schema_matches、ownership、alerts、express_log 和 mesh_scan。缺失 OwnerHistory、创建链不完整、版本不符等进入 alerts。严格模式写出报告后，存在警报或模式日志则退出码为 2。未启用的检查仍为 null。仅核验且无目标版本时省略 --schema。跨版本重建还应比对楼层、构件 ID、几何、属性、洞口、边界和通行链。没有模式错误不代表已满足所有工程要求。
