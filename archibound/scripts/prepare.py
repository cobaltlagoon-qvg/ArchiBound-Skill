"""Compile a local-XY building case into a reproducible candidate plan, never an approval."""
import argparse, json, math, re, sys, hashlib, csv
from pathlib import Path
if __package__:
    from .ifc_schema import normalize_schema
else:
    from ifc_schema import normalize_schema
A = Path(__file__).resolve().parents[1] / 'assets'
TYPES = ('办公','学校','医院','商业','旅馆')
KEY = {'shape.outline','file.schema','space.contact','route.outside'}

def read(p):
    return json.loads(Path(p).read_text(encoding='utf-8-sig'))

def save(p, data):
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)+'\n',encoding='utf-8')

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def pos(n):
    return type(n) in (int,float) and math.isfinite(n) and n>0

def compile_case(source, out):
    task = read(source)
    errors=[]
    kind=task.get('type')
    ident=task.get('id','')
    if not isinstance(ident,str) or not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,59}',ident):
        errors.append('请给出图源编号，可用字母、数字、下划线和短横线。')
    if kind not in TYPES:
        errors.append('请明确建筑用途。内置五类为办公、学校、医院、商业和旅馆，混合用途需分区配置。')
    floors=task.get('storeys')
    if not isinstance(floors,list) or not floors or not all(type(i)==int and i>=1 for i in floors) or len(floors)!=len(set(floors)):
        errors.append('请提供去重的地上层数列表，例如 [3,5]。地下层在扩展任务中另列。')
    for key,prompt in [('layouts','布局数量'),('max_checks','每个模型的最大核验轮次')]:
        if type(task.get(key))!=int or task[key]<1: errors.append('请指定正整数形式的'+prompt+'。')
    if not pos(task.get('height_m')): errors.append('请指定标准层层高（米）或提供分层标高表由建模者另行解析。')
    task['schema']=normalize_schema(task.get('schema'))
    geom=task.get('footprint')
    p=source.parent/geom if isinstance(geom,str) and geom else None
    if not p or not p.is_file(): errors.append('请提供边界文件，或提供图纸以先提取外轮廓和中庭，再保存为本地平面 GeoJSON。')
    if not pos(task.get('metres_per_unit')) and not pos(task.get('target_area_m2')):
        errors.append('请确认图纸单位、已知参照长度或扣除中庭后的标准层目标面积（m²）。')
    if 'metres_per_unit' in task and 'target_area_m2' in task:
        errors.append('请选定校准尺度或按目标面积缩放其一。若两者同时给出，先核对差异并明确采用值。')
    room=task.get('room_file')
    if room and not (source.parent/room).is_file():errors.append('请附上所指定的房间功能或命名文件，或确认允许自主拟定。')
    if not room and not task.get('program') and task.get('autoplan') is not True:
        errors.append('有指定功能需求吗？可给房间表、自然语言需求，或同意自主配置。')
    if errors: raise ValueError('\n'.join(errors))
    if out.exists():raise ValueError('输出目录已存在，请另用新版本目录。')
    from shapely.geometry import shape,mapping
    from shapely.affinity import scale
    from shapely.validation import explain_validity
    g=read(p)
    if g.get('type')=='FeatureCollection':
        if len(g['features'])!=1:raise ValueError('请先明确多幢、连廊和洞口的关系，按图源合成为单个 Polygon 或 MultiPolygon。')
        g=g['features'][0]
    if g.get('type')=='Feature':g=g['geometry']
    if g.get('type') not in ('Polygon','MultiPolygon'):raise ValueError('只接受本地平面多边形，请先投影或提取轮廓。')
    for poly in ([g['coordinates']] if g['type']=='Polygon' else g['coordinates']):
        for ring in poly:
            if len(ring)<4 or ring[0]!=ring[-1] or any(len(pt)!=2 or not all(math.isfinite(v) for v in pt) for pt in ring):
                raise ValueError('环须为有限二维坐标且首尾闭合。')
            if len({tuple(pt) for pt in ring[:-1]})!=len(ring)-1:raise ValueError('有重复点，请核查输入边界。')
    shp=shape(g)
    if shp.is_empty or not shp.is_valid or not pos(shp.area):raise ValueError('请核查边界 '+explain_validity(shp))
    factor=task.get('metres_per_unit') or math.sqrt(task['target_area_m2']/shp.area)
    metric=scale(shp,xfact=factor,yfact=factor,origin=(0,0))
    candidates=[]
    for x in read(A/'indicators.json'):
        if kind not in x['types']:continue
        if x['id']=='egress.exits':x['category']='竖向交通' if kind=='办公' else '房间通达性'
        candidates.append(dict(x,key_check=x['id'] in KEY,scope='待确认',basis=''))
    assumptions=[]
    if not task.get('location') or not task.get('standard_version'):
        assumptions.append('缺少地点或规范版本。先按任务条件筛选，补齐前不作当地规范判定。')
    if not room:assumptions.append('无外部房间表，基于需求建立独立房间清单并记录自行推定的内容。')
    if not task.get('tolerances'):assumptions.append('生成前按图源精度及几何内核校准并冻结容差。')
    thermal=[]
    if task.get('thermal'):
        thermal=[t for t in read(A/'thermal.json') if t['building_type']==kind and t['climate']==task.get('climate')]
        if not thermal:assumptions.append('请提供适用气候区或热工参数表，热工暂缺。')
    manifest=dict(task=task,source_sha256=sha(p),scale_m_per_unit=factor,area_m2=metric.area,
                  rules_sha256=sha(A/'indicators.json'),pending=assumptions,
                  sample_count=len(floors)*task['layouts'])
    if room:manifest['room_list_sha256']=sha(source.parent/room)
    out.mkdir(parents=True)
    save(out/'task.json',manifest)
    save(out/'boundary_m.geojson',dict(type='Feature',geometry=mapping(metric),properties={'units':'m','local_xy':True}))
    save(out/'scope_draft.json',candidates)
    if task.get('use_shanghai_details'):
        save(out/'details.json',[x for x in read(A/'shanghai.json') if x['building_type']==kind])
    if thermal:save(out/'thermal_candidates.json',thermal)
    with (out/'plan.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f);w.writerow(['Model_ID','Type','Source','Layout','Storeys','Schema','State'])
        for i in range(1,task['layouts']+1):
            for n in sorted(floors):
                w.writerow([f'{ident}_L{i:02}_F{n:02}',kind,ident,f'L{i:02}',n,task['schema'],'待生成'])
    print(f"生成计划 {manifest['sample_count']} 份，候选指标 {len(candidates)} 项，尚未建模或判定。")
    for a in assumptions:print(a)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('case',type=Path);p.add_argument('out',type=Path)
    a=p.parse_args()
    try:compile_case(a.case,a.out)
    except (OSError,ValueError,KeyError,TypeError,ImportError) as e:sys.exit(str(e))
