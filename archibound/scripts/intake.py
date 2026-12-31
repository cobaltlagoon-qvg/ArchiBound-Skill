"""Agent-side intake. Require a drawing, target use and storey count for new models. No interactive terminal prompts."""
import argparse, hashlib, json, math, re, sys
from pathlib import Path
if __package__:
    from .ifc_schema import normalize_schema
else:
    from ifc_schema import normalize_schema
if __package__:
    from .prepare import read, pos, TYPES
else:
    from prepare import read, pos, TYPES

UNITS={'m':1,'米':1,'metre':1,'metres':1,'meter':1,'meters':1,'cm':.01,'厘米':.01,
       'mm':.001,'毫米':.001,'ft':.3048,'feet':.3048,'foot':.3048}
KINDS={'office':'办公','school':'学校','hospital':'医院','commercial':'商业','hotel':'旅馆'}
for kind in TYPES:
    KINDS[kind]=KINDS[kind+'建筑']=kind

def parse_drawing(p):
    if not p or not p.is_file():
        return {'questions':['请发一张建筑外轮廓图、图纸或一组边界坐标。已有文字尺寸能确定外形时也可以直接描述。']}
    filehash=hashlib.sha256(p.read_bytes()).hexdigest()
    case={'id':'B'+filehash[:10].upper(),'layouts':1,'max_checks':3,'autoplan':True,'schema':normalize_schema()}
    facts={};questions=[];todo=[]
    if p.suffix.lower() in ('.geojson','.json'):
        obj=read(p)
        if not isinstance(obj,dict):return {'agent_actions':['先将外轮廓坐标整理为本地平面 Polygon。保留中庭，检查单位。']}
        feat=obj
        if obj.get('type')=='FeatureCollection':
            if len(obj.get('features',[]))!=1:
                return {'agent_actions':['先检查各要素对应的单体、内环和连廊，分栋或合成后再解析。不得静默取第一栋。']}
            feat=obj['features'][0]
        g=feat.get('geometry',feat)
        prop=feat.get('properties') or {}
        if not isinstance(g,dict) or g.get('type') not in ('Polygon','MultiPolygon'):
            return {'agent_actions':['请智能体先提取并核实闭合外边界与洞口。']}
        from shapely.geometry import shape
        from shapely.validation import explain_validity
        for poly in ([g['coordinates']] if g['type']=='Polygon' else g['coordinates']):
            for ring in poly:
                if not ring or ring[0]!=ring[-1] or len(ring)<4 or any(len(pt)!=2 for pt in ring):
                    return {'agent_actions':['请智能体先核查未闭合或非二维环，确认投影及闭合后重试。']}
        poly=shape(g)
        if poly.is_empty or not poly.is_valid or not pos(poly.area):
            return {'agent_actions':['先检查无效轮廓。'+explain_validity(poly)]}
        parts=list(poly.geoms) if g['type']=='MultiPolygon' else [poly]
        facts.update(parts=len(parts),holes=sum(len(q.interiors) for q in parts),area_in_coordinate_units=poly.area)
        if len(parts)>1:todo.append('先从上下文核对多体量连接及是否分栋。')
        case['footprint']=p.name
        label=str(prop.get('ID',prop.get('id','')))
        if re.fullmatch('[A-Za-z0-9][A-Za-z0-9_-]{0,59}',label):case['id']=label
        k=str(prop.get('building_type',prop.get('建筑类型',prop.get('building','')))).strip().lower()
        if k in KINDS:case['type']=KINDS[k]
        n=prop.get('storeys',prop.get('building:levels',prop.get('层数')))
        if isinstance(n,str) and n.isascii() and n.isdigit():n=int(n)
        if type(n)==int and n>0:case['storeys']=[n]
        if pos(prop.get('storey_height_m')):case['height_m']=prop['storey_height_m']
        unit=str(prop.get('units',prop.get('unit',obj.get('units','')))).strip().lower()
        local=str(prop.get('coordinates','')).strip().lower()
        factor=UNITS.get(unit)
        if not unit and local=='local xy metres, unreferenced':factor=1
        crs=str(obj.get('crs') or feat.get('crs') or prop.get('crs') or '')
        if crs or 'longitude' in local or '经纬' in local or unit in ('degrees','degree','deg','°'):
            todo.append('先确认坐标系、投影到本地平面并记录转换，不能把角度当作长度。')
            case.pop('footprint')
        elif factor:
            case['metres_per_unit']=factor
            facts['area_m2']=round(poly.area*factor**2,6)
        elif pos(prop.get('target_area_m2')):case['target_area_m2']=prop['target_area_m2']
    else:
        return {'source':p.name,'agent_actions':['由智能体先读图或提取矢量边界、尺寸及标注，检查中庭和外轮廓。转为本地 XY GeoJSON 后重新运行。不要要求用户自行转换。']}
    if 'footprint' in case and 'metres_per_unit' not in case and 'target_area_m2' not in case:
        questions.append('轮廓的单位是什么？也可以给一段已知长度，或扣除中庭后的标准层目标面积。')
    if 'height_m' not in case:todo.append('从任务补入层高。无指定时按用途与层高约束选取并标明假设，有冲突再问。')
    return dict(observed=facts,draft=case,questions=questions,agent_actions=todo,
                source_sha256=filehash)

def intake(p=None, building_type=None, storeys=None, schema=None):
    missing=[];questions=[]
    usable=bool(p and p.is_file() and p.stat().st_size)
    if not usable:
        missing.append('drawing')
        questions.append('请上传能看清建筑外轮廓的图纸，无需标出内部布局。')
    kind=KINDS.get(str(building_type or '').strip().lower())
    if kind is None:
        missing.append('type')
        questions.append('请说明目标建筑类型，例如办公、学校、医院、商业或旅馆。' if not building_type else '请说明该用途的子类型或分区，以便选择专项规则。')
    valid=bool(storeys and all(type(n)==int and n>0 for n in storeys))
    if not valid:
        missing.append('storeys')
        questions.append('请说明目标建筑层数，例如 5 层。')
    out=parse_drawing(p) if usable else {}
    draft=out.setdefault('draft',{})
    draft['schema']=normalize_schema(schema)
    source={k:draft.pop(k) for k in ('type','storeys') if k in draft}
    if source:out['drawing_hints']=source
    if kind:draft['type']=kind
    if valid:draft['storeys']=list(dict.fromkeys(storeys))
    secondary=out.get('questions',[])
    out['missing_required']=missing
    out['questions']=questions if missing else secondary
    if missing:
        out['stage']='待补首次输入'
    elif 'footprint' not in draft:
        out['stage']='待智能体提取或核实轮廓'
    elif secondary:
        out['stage']='待补尺度'
    else:
        out['stage']='准备建模任务'
    return out

if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('drawing',type=Path,nargs='?')
    a.add_argument('--type',dest='building_type')
    a.add_argument('--storeys',type=int,nargs='+')
    a.add_argument('--schema',type=normalize_schema,choices=['IFC2X3','IFC4'],help='新建默认 IFC2X3，支持 IFC2-3、IFC2.3 和 IFC4')
    args=a.parse_args()
    try:print(json.dumps(intake(args.drawing,args.building_type,args.storeys,args.schema),ensure_ascii=False,indent=2))
    except (ImportError,ValueError,KeyError,OSError,TypeError) as e:sys.exit('预检未完成，请智能体检查文件格式、几何及依赖。'+str(e))
