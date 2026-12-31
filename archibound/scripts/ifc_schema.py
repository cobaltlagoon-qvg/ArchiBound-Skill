"""ArchiBound schema selection and native IFC authoring support.

Geometry, spatial hierarchy and project-specific properties belong to the project
generator. This helper creates a new model. It is not a general IFC file converter.
"""
from collections import defaultdict
from pathlib import Path
import re
import time
import unicodedata

DEFAULT_SCHEMA = 'IFC2X3'


def normalize_schema(value=None):
    """Normalize explicit version names. Never downgrade an unknown schema."""
    if value is None:
        return DEFAULT_SCHEMA
    if isinstance(value, str):
        token = unicodedata.normalize('NFKC', value).upper().replace('×', 'X')
        token = re.sub(r'\s+', '', token)
        token = token.removeprefix('IFC')
        if token in {'2X3', '2-3', '2.3', '2X3TC1', '2X3_TC1'}:
            return 'IFC2X3'
        if token == '4':
            return 'IFC4'
    raise ValueError(f'不支持的 IFC 版本 {value!r}。请选择 IFC2X3 或 IFC4。')


class Model:
    """Build native IFC2X3 or IFC4 entities. Use write() to finish type links."""

    def __init__(self, schema=None, *, author='ArchiBound', organization='ArchiBound'):
        import ifcopenshell as ifc
        self.ifc = ifc
        self.schema = normalize_schema(schema)
        self.file = ifc.file(schema=self.schema)
        self.legacy = self.schema == 'IFC2X3'
        self._types = defaultdict(list)
        self._saved = False
        c = self.file.create_entity
        self.history = None
        header = self.file.header.file_name
        header.author = (author,)
        header.organization = (organization,)
        header.originating_system = 'ArchiBound / IfcOpenShell ' + ifc.version
        if self.legacy:
            person = c('IfcPerson', FamilyName=author)
            org = c('IfcOrganization', Name=organization)
            user = c('IfcPersonAndOrganization', person, org, None)
            developer = org if organization == 'ArchiBound' else c('IfcOrganization', Name='ArchiBound')
            app = c('IfcApplication', developer, '1.0', 'ArchiBound', 'ArchiBound')
            self.history = c('IfcOwnerHistory', OwningUser=user, OwningApplication=app,
                             ChangeAction='ADDED', CreationDate=int(time.time()))

    @staticmethod
    def _rename(attrs, old, new):
        if old in attrs:
            value = attrs.pop(old)
            if new in attrs and attrs[new] != value:
                raise ValueError(f'版本属性冲突 {old} / {new}')
            attrs[new] = value

    def _adapt(self, cls, attrs):
        """Map common building occurrences; unknown fields remain errors."""
        if cls == 'IfcSpace':
            self._rename(attrs, 'PredefinedType', 'InteriorOrExteriorSpace')
            attrs.setdefault('InteriorOrExteriorSpace', 'NOTDEFINED')
        elif cls == 'IfcStair':
            self._rename(attrs, 'PredefinedType', 'ShapeType')
            attrs.setdefault('ShapeType', 'NOTDEFINED')
        elif cls == 'IfcTransportElement':
            self._rename(attrs, 'PredefinedType', 'OperationType')
        elif cls in ('IfcDoor', 'IfcWindow'):
            expected = 'DOOR' if cls == 'IfcDoor' else 'WINDOW'
            if attrs.pop('PredefinedType', expected) not in (expected, 'NOTDEFINED', None):
                raise ValueError(f'{cls} 特殊子类需在项目中明确映射。')
            op = attrs.pop('OperationType' if cls == 'IfcDoor' else 'PartitioningType', None)
            if op:
                return cls + 'Style', op
        elif cls in ('IfcStairFlight', 'IfcWall'):
            if cls == 'IfcStairFlight':
                self._rename(attrs, 'NumberOfRisers', 'NumberOfRiser')
            variant = attrs.pop('PredefinedType', None)
            if variant:
                return cls + 'Type', variant
        elif cls == 'IfcOpeningElement':
            value = attrs.pop('PredefinedType', None)
            if value:
                if value != 'OPENING' and attrs.get('ObjectType', value) != value:
                    raise ValueError('洞口类型与 ObjectType 冲突。')
                attrs.setdefault('ObjectType', value)

    def root(self, cls, name=None, **attrs):
        """Create an IfcRoot-derived object or relationship with a real GUID."""
        if self._saved:
            raise RuntimeError('模型已写出。新任务请创建新的 Model 实例。')
        attrs.setdefault('GlobalId', self.ifc.guid.new())
        if self.legacy and not attrs.get('OwnerHistory'):
            attrs['OwnerHistory'] = self.history
        key = self._adapt(cls, attrs) if self.legacy else None
        obj = self.file.create_entity(cls, Name=name, **attrs)
        if key:
            self._types[key].append(obj)
        return obj

    def surface(self, name, rgb, transparency=0.0):
        """Return an entry for IfcStyledItem.Styles, including IFC2X3 wrapping."""
        c = self.file.create_entity
        col = c('IfcColourRgb', name, *map(float, rgb))
        shade = c('IfcSurfaceStyleRendering', SurfaceColour=col,
                  Transparency=float(transparency), ReflectanceMethod='NOTDEFINED')
        style = c('IfcSurfaceStyle', name, 'BOTH', [shade])
        return c('IfcPresentationStyleAssignment', [style]) if self.legacy else style

    def _finish_types(self):
        for (cls, value), objects in self._types.items():
            if cls in ('IfcDoorStyle', 'IfcWindowStyle'):
                args = dict(OperationType=value, ConstructionType='NOTDEFINED',
                            ParameterTakesPrecedence=False, Sizeable=True)
            elif cls == 'IfcWallType' and value in ('PARTITIONING','MOVABLE','PARAPET','SOLIDWALL'):
                args = dict(PredefinedType='USERDEFINED', ElementType=value)
            else:
                args = dict(PredefinedType=value)
            typ = self.root(cls, cls[3:] + ' ' + value, **args)
            self.root('IfcRelDefinesByType', RelatedObjects=objects, RelatingType=typ)
        self._types.clear()

    def write(self, path):
        """Save a fresh version only. Refuse unowned IFC2X3 roots."""
        path = Path(path)
        if self._saved or path.exists():
            raise FileExistsError('请使用新版本路径和未写出的 Model 实例。')
        if self.file.schema != self.schema:
            raise ValueError('文件模式与任务不一致。')
        self._finish_types()
        if self.legacy:
            missing = [o.id() for o in self.file.by_type('IfcRoot') if not o.OwnerHistory]
            if missing:
                raise ValueError(f'IFC2X3 缺少 OwnerHistory 的对象数 {len(missing)}，首个 #{missing[0]}')
        self.file.header.file_name.name = path.name
        self.file.write(str(path))
        self._saved = True
        return path

