"""Aggregate documented object-level checks within one project scope."""
import json,sys,re,hashlib,argparse
from pathlib import Path
from collections import defaultdict
from prepare import KEY,read,A,TYPES

def ratio(p,n):
    return dict(passed=p,total=n,percent=round(100*p/n,6) if n else None)

# Accept older scope and evidence files without exporting legacy IDs in new plans.
_LEGACY_GROUPS = {
    2: ('void.keep', 'shape.extent', 'shape.outline', 'file.schema', 'file.units', 'program.uses', 'space.identity', 'object.fields', 'levels.stack', 'route.height', 'object.dimensions', 'solid.validity', 'space.coverage', 'solid.clash', 'object.duplicate', 'opening.host', 'route.bottleneck', 'route.rooms', 'egress.exits', 'egress.doors', 'stairs.under', 'stairs.headroom', 'levels.slab', 'stairs.width', 'stairs.steps', 'route.outside', 'space.contact'),
    3: ('egress.capacity', 'route.corridor', 'egress.doorcount', 'stairs.enclosure', 'lift.quantity', 'program.capacity', 'route.detour'),
    4: ('office.program', 'office.meeting', 'office.headroom', 'office.cell', 'office.support', 'school.program', 'school.separation', 'school.area', 'school.roomsize', 'school.crossing', 'school.endroom', 'school.access', 'school.distance', 'school.lift', 'hospital.consult', 'hospital.headroom', 'hospital.lift', 'shop.hall', 'shop.zones', 'hotel.support', 'hotel.headroom', 'hotel.area', 'hotel.wetzone', 'hotel.zones', 'hotel.doors', 'hotel.corridor', 'hotel.entry', 'hotel.lift'),
}

def _key(value):
    found = re.fullmatch(r"B([234])-(\d{2})", value)
    if found:
        keys = _LEGACY_GROUPS[int(found[1])]
        pos = int(found[2])
        if 1 <= pos <= len(keys):
            return keys[pos - 1]
    return value

def _migrate(model):
    current = model['checks']
    replaced = {_key(k): v for k, v in current.items()}
    if len(current) != len(replaced):
        raise ValueError('同一规则使用了多个标识')
    return dict(model, checks=replaced)

def aggregate(scope,models):
    if not models or not scope: raise ValueError('需完整指标清单及至少一份模型记录')
    scope=[dict(x, id=_key(x['id'])) for x in scope]
    models=[_migrate(x) for x in models]
    ids={x['id'] for x in scope}
    kind=models[0]['type']
    ref={x['id']:x for x in read(A/'indicators.json') if kind in x['types']}
    if kind not in TYPES or len(ids)!=len(scope) or ids!=set(ref):
        raise ValueError('请使用对应类型生成的完整候选清单，不可删行或重复指标')
    use={}
    for row in scope:
        code=row['id']
        if row['scope'] not in ('适用','不适用','仅记录') or not str(row.get('basis') or '').strip():
            raise ValueError('须先明确适用性和依据 '+code)
        if row['scope']=='适用':
            cat=ref[code]['category']
            if code=='egress.exits':cat='竖向交通' if kind=='办公' else '房间通达性'
            use[code]=cat
    results=[];seen=set();tot=defaultdict(lambda:[0,0])
    for m in models:
        mid=m['model_id']
        if not mid or mid in seen or m['type']!=kind or not re.fullmatch('[0-9a-fA-F]{64}',m['sha256']):
            raise ValueError('请核对模型编号、类型或 SHA256')
        seen.add(mid)
        if set(m['checks'])-ids:raise ValueError('未知规则编号')
        status={}
        for code,cat in use.items():
            entry=m['checks'].get(code,{})
            observations=entry.get('instances',[])
            objects=set(); states=[]
            for x in observations:
                key=x['object']
                if not key or key in objects:raise ValueError('实例标识为空或重复 '+code)
                objects.add(key)
                if x['status'] not in ('通过','未通过','无法判断','未检查'): raise ValueError('无效状态 '+code)
                if x['status'] in ('通过','未通过') and not str(x.get('evidence') or '').strip():
                    raise ValueError('缺少判定证据 '+code)
                states.append(x['status'])
            if '未通过' in states:s='未通过'
            elif not states:s='未检查'
            elif entry.get('complete') is True and all(x=='通过' for x in states):s='通过'
            else:s='无法判断'
            status[code]=s
            tot[cat][0]+=int(s=='通过');tot[cat][1]+=1
        p=sum(x=='通过' for x in status.values())
        joint=all(status.get(k)=='通过' for k in KEY) if KEY<=set(use) else None
        results.append(dict(model_id=mid,sha256=m['sha256'],indicators=status,overall=ratio(p,len(use)),
                            required_open=[i for i,v in status.items() if ref[i]['required'] and v!='通过'],
                            pending=[i for i,v in status.items() if v in ('未检查','无法判断')],joint=joint))
    n=len(results)
    return dict(type=kind,models=results,by_category={cat:ratio(p,d) for cat,(p,d) in tot.items()},
                joint=ratio(sum(x['joint'] is True for x in results),n) if KEY<=set(use) else None,
                mean_percent=round(sum(100*x['overall']['passed']/len(use) for x in results)/n,6) if use else None)

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scope',type=Path);parser.add_argument('records',type=Path);parser.add_argument('output',type=Path)
    opts=parser.parse_args()
    try:
        result=aggregate(read(opts.scope),read(opts.records))
        result['scope_sha256']=hashlib.sha256(opts.scope.read_bytes()).hexdigest()
        with opts.output.open('x',encoding='utf-8') as fp:json.dump(result,fp,ensure_ascii=False,indent=2)
        print('已汇总',len(result['models']),'份。仅汇总所提供证据，未独立执行条文检查。')
    except (OSError,ValueError,KeyError,TypeError) as e:sys.exit(str(e))
