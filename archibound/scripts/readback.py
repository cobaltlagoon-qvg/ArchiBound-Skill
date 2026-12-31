"""Read the saved model. Structural observations are not whole-rule verdicts."""
from pathlib import Path
import argparse, hashlib, json, collections, sys, math

if __package__:
    from .ifc_schema import normalize_schema
else:
    from ifc_schema import normalize_schema

def inspect(path, schema=None, storeys=None, express=False, geometry=False):
    import ifcopenshell
    import ifcopenshell.util.unit as units
    import ifcopenshell.util.element as elements
    token=hashlib.sha256(path.read_bytes()).hexdigest()
    f=ifcopenshell.open(str(path))
    issues=[]
    if schema is not None:
        schema=normalize_schema(schema)
    def tag(o):
        return getattr(o,'GlobalId',None) or '#'+str(o.id())
    def note(code,o,reason):
        issues.append(dict(indicator=code,object=tag(o) if o else None,reason=reason))
    if schema and f.schema!=schema: note('file.schema',None,'所需模式 '+schema+'，实际 '+f.schema)
    levels=f.by_type('IfcBuildingStorey')
    if storeys is not None and len(levels)!=storeys:note('levels.stack',None,'楼层数与预期不符')
    scale=None
    try:
        if units.get_project_unit(f,'LENGTHUNIT') is None:raise ValueError('未找到显式长度单位')
        scale=units.calculate_unit_scale(f)
    except Exception as e:note('file.units',None,str(e))
    types=['IfcBuildingStorey','IfcSpace','IfcWall','IfcDoor','IfcWindow','IfcSlab',
           'IfcOpeningElement','IfcStair','IfcStairFlight','IfcTransportElement','IfcRelSpaceBoundary']
    counts={t:len(f.by_type(t)) for t in types}
    ownership=None
    if f.schema=='IFC2X3':
        roots=f.by_type('IfcRoot')
        missing=0
        incomplete=0
        for obj in roots:
            owner=obj.OwnerHistory
            if not owner:
                missing+=1
                note('file.schema',obj,'IFC2X3 根对象缺少 OwnerHistory')
                continue
            user=owner.OwningUser
            app=owner.OwningApplication
            if (not user or not user.ThePerson or not user.TheOrganization or not app
                or not app.ApplicationDeveloper or not app.ApplicationFullName
                or owner.CreationDate is None or not owner.ChangeAction):
                incomplete+=1
                note('file.schema',obj,'IFC2X3 人员、组织、应用或创建记录不完整')
        ownership=dict(roots=len(roots),owner_histories=len(f.by_type('IfcOwnerHistory')),
                       missing=missing,incomplete=incomplete)
    if not levels:note('levels.stack',None,'未找到楼层')
    if not counts['IfcSpace']:note('space.identity',None,'无 IfcSpace，请核对应建对象')
    gids=collections.Counter(o.GlobalId for o in f.by_type('IfcRoot'))
    for guid,n in gids.items():
        if n>1:note('file.schema',None,f'重复 GlobalId {guid} × {n}')
    rooms=[]
    for s in f.by_type('IfcSpace'):
        parent=elements.get_aggregate(s)
        seen=set()
        while parent and not parent.is_a('IfcBuildingStorey') and parent.id() not in seen:
            seen.add(parent.id());parent=elements.get_aggregate(parent)
        level=parent if parent and parent.is_a('IfcBuildingStorey') else None
        if not level:note('space.identity',s,'未找到楼层聚合路径，核对跨层或分解声明')
        if not s.Representation:note('solid.validity',s,'缺空间几何表示')
        if not s.BoundedBy:note('space.contact',s,'空间缺边界关系，核对适用范围')
        rooms.append(dict(guid=tag(s),name=s.Name,long_name=s.LongName,object_type=s.ObjectType,
                          level_guid=tag(level) if level else None,boundaries=len(s.BoundedBy)))
    for rel in f.by_type('IfcRelSpaceBoundary'):
        if rel.PhysicalOrVirtualBoundary=='PHYSICAL':
            if not rel.RelatedBuildingElement:note('space.contact',rel,'物理边界缺关联对象')
            if not rel.ConnectionGeometry:note('space.contact',rel,'物理边界未记录连接几何')
    for o in f.by_type('IfcDoor')+f.by_type('IfcWindow'):
        fills=list(o.FillsVoids)
        if len(fills)!=1:note('opening.host',o,f'直接填充关系数 {len(fills)}，核对幕墙等例外')
        for link in fills:
            opening=link.RelatingOpeningElement
            if not opening or len(opening.VoidsElements)!=1:
                note('opening.host',o,'未找到唯一开洞宿主')
            else:
                host=opening.VoidsElements[0].RelatingBuildingElement
                if not host or not host.is_a('IfcWall'):note('opening.host',o,'非普通墙宿主，核对适用条件')
    schema_log=None
    if express:
        import ifcopenshell.validate as val
        logger=val.json_logger()
        val.validate(str(path),logger,express_rules=True)
        schema_log=[{k:str(v) for k,v in m.items()} for m in logger.statements]
    meshes=None
    if geometry:
        import ifcopenshell.geom as geom
        settings=geom.settings()
        settings.set(settings.USE_WORLD_COORDS,True)
        meshes={'attempted':0,'readable':0,'no_representation':0}
        for o in f.by_type('IfcElement')+f.by_type('IfcSpace'):
            if not o.Representation:
                meshes['no_representation']+=1
                continue
            meshes['attempted']+=1
            try:
                result=geom.create_shape(settings,o)
                xyz=result.geometry.verts
                if not result.geometry.faces or not xyz or not all(math.isfinite(x) for x in xyz):
                    raise ValueError('无有效三角面或坐标异常')
                meshes['readable']+=1
            except Exception as e:note('solid.validity',o,str(e)[:300])
    if hashlib.sha256(path.read_bytes()).hexdigest()!=token:raise ValueError('核验过程中 IFC 已变更，请重读')
    return dict(file=path.name,sha256=token,schema=f.schema,expected_schema=schema,
                schema_matches=(schema==f.schema if schema else None),ownership=ownership,tool=ifcopenshell.version,metres_per_unit=scale,
                counts=counts,storeys=[dict(guid=tag(o),name=o.Name,elevation_file_units=o.Elevation) for o in levels],
                spaces=rooms,alerts=issues,express_log=schema_log,mesh_scan=meshes,
                scope='只记录结构线索。null 表示相应检查未执行。无警报不能证明围合、接触、通行、规范或整体通过。')

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('ifc',type=Path);ap.add_argument('report',type=Path)
    ap.add_argument('--schema',type=normalize_schema,choices=['IFC2X3','IFC4']);ap.add_argument('--storeys',type=int)
    ap.add_argument('--express',action='store_true');ap.add_argument('--geometry',action='store_true')
    ap.add_argument('--strict',action='store_true',help='写出报告后，有结构警报或模式校验日志则返回 2。')
    a=ap.parse_args()
    if a.report.exists():sys.exit('报告已存在，请改用新路径。')
    try:
        obj=inspect(a.ifc,a.schema,a.storeys,a.express,a.geometry)
        with a.report.open('x',encoding='utf-8') as fp:json.dump(obj,fp,ensure_ascii=False,indent=2,allow_nan=False)
        print(obj['schema'],obj['counts'],'待核线索',len(obj['alerts']),'EXPRESS 日志',len(obj['express_log']) if a.express else '未执行',obj['mesh_scan'])
        if a.strict and (obj['alerts'] or obj['express_log']):sys.exit(2)
    except Exception as e:sys.exit('回读未完成，不可计为通过。'+str(e))
