"""Screen metric layout polygons before exporting IFC. Input is not read-back evidence."""
import argparse,sys,hashlib,json,math
from pathlib import Path
from itertools import combinations
from shapely.geometry import shape
from shapely import normalize
from shapely.validation import explain_validity
from prepare import read

def screen(boundary, layouts, tol):
    if not math.isfinite(tol) or tol<0:raise ValueError('需要非负面积容差，单位 m²')
    envelope=shape(boundary.get('geometry',boundary))
    if envelope.is_empty or not envelope.is_valid or envelope.geom_type not in ('Polygon','MultiPolygon'):
        raise ValueError('建筑边界无效')
    seen={};problems=[];records=[]
    for path,layout in layouts:
        spaces=[];names=set();signature=[]
        for f in layout['features']:
            props=f['properties'];name=props['id'];use=props['use']
            if not name or not use or name in names:raise ValueError(f'{path} 编号重复或信息不完整 {name}')
            names.add(name)
            g=shape(f['geometry'])
            if g.is_empty or not g.is_valid or g.geom_type!='Polygon' or g.area<=0:
                raise ValueError(f'{path} {name} 请提供独立净域 Polygon '+explain_validity(g))
            delta=g.difference(envelope).area
            if delta>tol:problems.append([path,'越界或侵入中庭',name,delta])
            spaces.append((name,g))
            signature.append(normalize(g).wkb_hex)
        if not spaces:raise ValueError(f'{path} 没有独立净域')
        for (i,a),(j,b) in combinations(spaces,2):
            area=a.intersection(b).area
            if area>tol:problems.append([path,'交叠',i,j,area])
        digest=hashlib.sha256('|'.join(sorted(signature)).encode()).hexdigest()
        if digest in seen:problems.append([path,'分隔几何完全重复，核对功能差异',seen[digest]])
        seen[digest]=path
        records.append(dict(layout=path,count=len(spaces),area_sum_m2=sum(g.area for _,g in spaces),geometry_id=digest))
    return dict(issues=problems,layouts=records,area_tolerance_m2=tol)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('boundary',type=Path);p.add_argument('layouts',nargs='+',type=Path)
    p.add_argument('--tol-m2',type=float,required=True)
    a=p.parse_args()
    try:
        obj=screen(read(a.boundary),[(f.name,read(f)) for f in a.layouts],a.tol_m2)
        print(json.dumps(obj,ensure_ascii=False,indent=2))
        if obj['issues']:sys.exit(2)
    except (OSError,TypeError,KeyError,ValueError) as e:sys.exit(str(e))
