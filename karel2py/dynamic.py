"""Bounded, explicit variable creation, naming and routine aliases."""
import re
from .extended import runtime, fail, outputs_checked, FUNCTIONS
from .reference_contracts import capture_location,same_location


NAMES={'CREATE_VAR','RENAME_VAR','RENAME_VARS'}
IDENTIFIER=r'[A-Z_][A-Z_0-9]{0,35}'
BYNAME_PATH = re.compile(IDENTIFIER+r'(?:\.[A-Z_][A-Z_0-9]*|\[[0-9]+(?:,[0-9]+)*\])*')
VARIABLE_SUFFIX=rf'(?:\.{IDENTIFIER}|\[ *[0-9]+(?: *, *[0-9]+)* *\])*'
VARIABLE_SELECTOR=rf'(?:\[({IDENTIFIER})\] *)?({IDENTIFIER})({VARIABLE_SUFFIX})'
REAL_LITERAL=r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?'
MAX_LEAVES=32767
UNKNOWN_CREATION_TYPE = object()
NAMED_GLOBAL_ROOT = re.compile(r'[A-Z_][A-Z_0-9]*')
_NAMED_FIELD = re.compile(r'\.([A-Z_][A-Z_0-9]*)')
_NAMED_INDEXES = re.compile(r'(?:\[[0-9]+(?:,[0-9]+)*\])+')
ARRAY_DIMENSION_TEXT = r'(?:[0-9]{1,5}|\*)'
ARRAY_TYPE_LAYER = re.compile(
    rf'ARRAY(?: +| *\[ *({ARRAY_DIMENSION_TEXT}(?: *, *{ARRAY_DIMENSION_TEXT}){{0,2}}) *\] *)OF +(.+)'
)


def named_path_step(rest):
    """Take one field or adjacent index groups from an uppercase named path."""
    field = _NAMED_FIELD.match(rest)
    if field:
        return 'field', field[1], field.end()
    indexes = _NAMED_INDEXES.match(rest)
    if indexes:
        return 'indexes', tuple(int(item) for item in re.findall(r'[0-9]+', indexes[0])), indexes.end()
    return None


def file_storage_cost(spec):
    """Validate bounded ARRAY containers; identify FILE allocation intent only."""
    rt=runtime();count=1;rank=0;depth=0;current=spec
    while True:
        if type(current) is not tuple or not current:
            raise ValueError('Created storage requires a concrete type')
        if current[0]!='ARRAY':return count if current==('FILE',) else None
        if len(current) not in (3,4):raise ValueError('Invalid created ARRAY schema')
        try:identity=rt.array_identity(current)
        except rt.KarelRuntimeError as exc:raise ValueError('Invalid created ARRAY identity') from exc
        if depth and identity is None:raise ValueError('Nested created ARRAY components require names')
        shape=rt.array_shape(current);rank+=len(shape);depth+=1
        if not shape or rank>3:raise ValueError('Created ARRAYs require one through three logical dimensions')
        for size in shape:
            if type(size) is not int or not 1<=size<=MAX_LEAVES:
                raise ValueError('Created ARRAY dimensions require INTEGER in 1..32767')
            count*=size
            if count>MAX_LEAVES:raise ValueError('Created ARRAY exceeds 32767 cells')
        current=current[2]


def file_storage_payload(spec,value):
    """Preflight every created descriptor before encoding allocation intent."""
    rt=runtime()
    if file_storage_cost(spec) is None:raise ValueError('Created FILE storage requires FILE descriptors')
    pending=[(spec,value)]
    while pending:
        schema,current=pending.pop()
        if schema==('FILE',):file_descriptor_payload(current);continue
        shape=rt.array_shape(schema);size=1
        for dimension in shape:size*=dimension
        if (type(current) is not rt.Array or current.spec!=schema or current.shape!=shape
                or type(current.values) is not list or len(current.values)!=size):
            raise ValueError('Created FILE ARRAY storage does not match its schema')
        pending.extend((schema[2],item) for item in current.values)
    return {'closed':True}


def restore_file_storage(spec,payload):
    """Restore fresh closed storage after schema, quota and marker validation."""
    rt=runtime()
    if file_storage_cost(spec) is None:raise ValueError('Created FILE storage requires FILE descriptors')
    if spec==('FILE',):return restore_file_descriptor(payload)
    _closed_file_payload(payload)
    with rt._numeric_scope('pythonic'):return rt.initial_value(spec)


def creation_cost(spec):
    """Validate a creation schema and count its immediately reserved storage."""
    rt=runtime()
    from .storage import collection_data_spec,collection_array_cost
    if type(spec) is not tuple or not spec: raise ValueError('Creation requires a concrete type')
    descriptors=file_storage_cost(spec)
    if descriptors is not None:return descriptors
    collections=collection_array_cost(spec)
    if collections is not None:return collections
    if spec==('QUEUE_TYPE',): return 1
    if spec[0]=='PATH':
        if len(spec)!=3: raise ValueError('Created PATH requires node and header schemas')
        header=0
        for index,component in enumerate(spec[1:],1):
            if component is None: continue
            if type(component) is not tuple or not component or component[0]!='STRUCTURE':
                raise ValueError('Created PATH components require named data STRUCTURE layouts')
            try: count=rt._validate_data_schema(component)
            except rt.KarelRuntimeError as exc: raise ValueError('Invalid created PATH data: '+str(exc)) from exc
            collection_data_spec(component)
            if index==2: header=count
        # Nodes allocate through the existing PATH operations, not CREATE_VAR.
        return 1+header
    try:count=rt._validate_data_schema(spec)
    except rt.KarelRuntimeError as exc:raise ValueError('Invalid created data schema: '+str(exc)) from exc
    collection_data_spec(spec)
    return count


def file_descriptor_payload(value):
    """Persist allocation intent only, never an open FILE or pending operation."""
    rt=runtime()
    if type(value) is not rt.FileHandle:
        raise ValueError('Created FILE descriptor requires exact FILE storage')
    if value.owner is not None or value._read_operation is not None or value._write_operation is not None:
        raise ValueError('Created FILE descriptor must be closed without pending I/O')
    return {'closed':True}


def _closed_file_payload(payload):
    if type(payload) is not dict or set(payload)!={'closed'} or payload['closed'] is not True:
        raise ValueError('Created FILE descriptor requires exactly closed: true')


def restore_file_descriptor(payload):
    """Create a fresh closed FILE, without restoring cursor or connection data."""
    _closed_file_payload(payload)
    return runtime().FileHandle()


def reserved(store):
    # Shared immutable schemas need validation once per accounting pass. Never
    # keep this cache across a callback/checkpoint or a later restore row.
    costs={};total=0
    for key in store.metadata:
        spec=store.bindings[key].spec;identity=id(spec)
        if identity not in costs: costs[identity]=creation_cost(spec)
        total+=costs[identity]
        if total>MAX_LEAVES: return MAX_LEAVES+1
    return total


def restore_metadata(store,program,path,metadata,spec):
    """Validate saved creation policy and aggregate allocation before decoding."""
    if (type(program) is not str or type(path) is not str
            or not re.fullmatch(IDENTIFIER,program) or not re.fullmatch(IDENTIFIER,path)
            or type(metadata) is not dict or set(metadata)!={'group','memory_pool'}
            or type(metadata['group']) is not int or not 0<=metadata['group']<=32
            or type(metadata['memory_pool']) is not int or metadata['memory_pool'] not in (-1,0)):
        raise ValueError('Invalid dynamic variable creation metadata')
    cost=creation_cost(spec)
    leaf=runtime().array_leaf_spec(spec) if spec[0]=='ARRAY' else spec
    if leaf[0] in ('POSITION','XYZWPR','XYZWPREXT','JOINTPOS') and metadata['group']==0:
        raise ValueError('Positional dynamic variables require a group in 1..32')
    if reserved(store)+cost>MAX_LEAVES:
        raise ValueError('Dynamic variables exceed 32767 reserved creation units')
    store.metadata[program,path]=metadata.copy()


def normalized_name(value, default=''):
    value = value.strip().upper() or default
    return value if re.fullmatch(IDENTIFIER, value) else None


def name(value,state,line,*,default=False):
    return normalized_name(runtime().ascii_string(value,line), state.program_name if default else '')


def roots(store,program):
    return {path for owner,path in store.bindings if owner==program}


def declared(context,state,program):
    owner=state if program==state.program_name else context.variables.programs.get(program)
    return owner.types if owner is not None else {}


def root_member(path, root):
    return path == root or path.startswith((root+'.', root+'['))


def conflict(paths,root):
    return any(root_member(path, root) for path in paths)


def _array_type_shape(text, slots):
    """Bind written wildcards from inner to outer, then prepend any unused slots."""
    shape = []
    while re.match(r'ARRAY\b', text):
        layer = ARRAY_TYPE_LAYER.fullmatch(text)
        if layer is None:
            return None
        dimensions = layer[1].split(',') if layer[1] is not None else ('*',)
        shape.extend(None if part.strip() == '*' else int(part.strip()) for part in dimensions)
        if len(shape) > 3:
            return None
        text = layer[2]

    consumed = 0
    for index in reversed(range(len(shape))):
        size = shape[index]
        if size is None:
            if consumed == len(slots):
                return None
            shape[index] = slots[consumed]
            consumed += 1
        elif not 1 <= size <= MAX_LEAVES:
            return None
    outer_shape = (*reversed(slots[consumed:]), *shape)
    return (text, outer_shape) if len(outer_shape) <= 3 else None


def concrete_type(context,state,program,text,group,dimensions,line):
    owner=state if program==state.program_name else context.variables.programs.get(program)
    aliases=getattr(getattr(owner,'program',None),'variable_types',{})
    return creation_type(text, group, dimensions, aliases, line)


def creation_type(text, group, dimensions, aliases, line=None):
    """Resolve a concrete creation schema without allocating storage."""
    rt=runtime()
    text=rt.ascii_string(text,line).strip().upper()
    if (type(dimensions) not in (tuple,list) or len(dimensions)!=3
            or any(type(size) is not int or not 0<=size<=32767 for size in dimensions)):
        return None
    slots = tuple(size for size in dimensions if size)
    if tuple(dimensions[:len(slots)]) != slots:
        return None
    shape = tuple(reversed(slots))
    if rt._pythonic():
        parsed = _array_type_shape(text, slots)
        if parsed is None:
            return None
        text, shape = parsed
    if text in ('INTEGER','REAL','BOOLEAN','CONFIG','VECTOR','POSITION','XYZWPR','XYZWPREXT',*rt.ASSOCIATION_TYPES):
        spec=(text,)
    elif text in ('FILE','PATH','QUEUE_TYPE') and rt._pythonic():
        spec=('PATH',None,None) if text=='PATH' else (text,)
    elif text in ('BYTE','SHORT') and rt._pythonic():
        # Standalone narrow types are an explicit Pythonic extension, using the
        # same checked domains and initial markers as aggregate narrow leaves.
        spec=(text,)
    elif text in rt.PREDEFINED_STRUCTURES:
        spec=rt.PREDEFINED_STRUCTURES[text]
    elif re.fullmatch(r'STRING(?:\[[0-9]{1,3}\])?',text):
        spec=('STRING',12 if text=='STRING' else int(text[7:-1]))
    elif re.fullmatch(r'JOINTPOS[1-9]?',text):
        spec=('JOINTPOS',9 if text=='JOINTPOS' else int(text[-1]))
    elif text in ('ARRAY OF BYTE','ARRAY OF SHORT'):
        if not dimensions[0]: return None
        spec=(text.split()[-1],)
    else:
        if aliases is None:
            return UNKNOWN_CREATION_TYPE
        spec=aliases.get(text)
        if spec is None: return None
    if spec[0] in ('FILE','PATH','QUEUE_TYPE') and not rt._pythonic(): return None
    if shape:
        if spec[0]=='ARRAY' and (not rt._pythonic() or rt.array_identity(spec) is None):return None
        spec=('ARRAY',shape[0] if len(shape)==1 else shape,spec)
    if spec[0] in ('BYTE','SHORT') and not rt._pythonic(): return None
    if type(group) is not int or not 0<=group<=32: return None
    leaf=rt.array_leaf_spec(spec) if spec[0]=='ARRAY' else spec
    if leaf[0] in ('POSITION','XYZWPR','XYZWPREXT','JOINTPOS') and group==0: return None
    try:
        creation_cost(spec)
        if not rt._pythonic() and rt.file_storage_type(spec):return None
    except (ValueError,TypeError): return None
    return spec


def variable_checkpoint(state,line):
    rt=runtime()
    state.tick(line)
    for owner in (rt.task_root(state),state):
        if owner._aborted: raise rt.KarelAbort(owner._abort_line)
        if owner.task_state=='stopped': raise rt.KarelStop('Task is stopped')


def create(context,state,args,line):
    rt=runtime();store=context.variables
    program,var,type_program,text,group,inner,middle,outer,pool=args
    program=name(program,state,line,default=True);var=name(var,state,line)
    type_program=name(type_program,state,line,default=True)
    if program is None or var is None or type_program is None:return 2
    if conflict(roots(store,program)|set(declared(context,state,program)),var):return 3
    if type(pool) is not int or pool not in (-1,0):return 2
    spec=concrete_type(context,state,type_program,text,group,(inner,middle,outer),line)
    if spec is None:return 5
    cost=creation_cost(spec)
    if reserved(store)+cost>MAX_LEAVES:return 6
    # Budget checkpoint precedes the only allocation and mutation.
    variable_checkpoint(state,line)
    if context.variables is not store: fail('Variable store changed during CREATE_VAR',line)
    if conflict(roots(store,program)|set(declared(context,state,program)),var):return 3
    if reserved(store)+cost>MAX_LEAVES:return 6
    reference=rt.Reference(spec,{'value':rt.initial_value(spec)},'value')
    key=(program,var);store.bindings[key]=reference
    store.metadata[key]={'group':group,'memory_pool':pool}
    return 0


def rename_names(values, program):
    return tuple(normalized_name(value, program if index == 0 else '')
                 for index, value in enumerate(values))


def renamed_key(operation, names, key):
    owner, path = key
    if operation == 'RENAME_VAR':
        program, old, new = names
        if owner == program and root_member(path, old):
            return owner, new+path[len(old):]
    elif owner == names[0]:
        return names[1], path
    return key


def rename_plan(operation, names, paths, declarations, attached):
    """Resolve rename status and binding moves without mutating storage."""
    if None in names:
        return 2, {}
    if operation == 'RENAME_VAR':
        program, old, new = names
        declared_names = declarations(program)
        if old in declared_names:
            return 4, {}
        source = paths(program)
        if old not in source:
            return 1, {}
        if old == new:
            return 0, {}
        if conflict(source, new) or conflict(declared_names, new):
            return 3, {}
        keys = ((program, path) for path in source if root_member(path, old))
    else:
        old, new = names
        if attached(old):
            return 4, {}
        source = paths(old)
        if not source:
            return 1, {}
        if any(not re.fullmatch(IDENTIFIER, path) for path in source):
            return 4, {}
        if old == new:
            return 0, {}
        if attached(new) or paths(new):
            return 3, {}
        keys = ((old, path) for path in source)
    return 0, {key: renamed_key(operation, names, key) for key in keys}


def rename(context,state,operation,args,line):
    store=context.variables
    rt=runtime()
    names=rename_names((rt.ascii_string(value,line) for value in args),state.program_name)
    status, changes=rename_plan(operation,names,lambda program: roots(store,program),
                                lambda program: declared(context,state,program),
                                lambda program: program==state.program_name or program in store.programs)
    if not changes:return status
    bindings_before,programs_before=store.bindings.copy(),store.programs.copy()
    variable_checkpoint(state,line)
    if context.variables is not store or store.bindings!=bindings_before or store.programs!=programs_before:
        fail('Variable bindings changed during rename',line)
    bindings={changes.get(key,key):value for key,value in store.bindings.items()}
    metadata={changes.get(key,key):value for key,value in store.metadata.items()}
    entries={renamed_key(operation,names,key):value for key,value in context.entries.items()}
    store.bindings=bindings;store.metadata=metadata;context.entries=entries
    return status


def invoke(context,state,operation,args,line):
    if operation=='CREATE_VAR':
        code=create(context,state,(*args[:-2],args[-1]),line)
        args[-2].set(code,line)
    else:
        args[-1].set(rename(context,state,operation,args[:-1],line),line)


def detached_storage(state,targets):
    """Check that explicit roots are independent of the context's other live cells."""
    from .inspection import attached_programs
    from .variable_archives import cells, ordinary

    if not targets:return 0
    rt=runtime();context=state.execution;store=context.variables
    owners=attached_programs(context,state)
    selected=set();paths={}
    try:
        for (program,var),reference in targets.items():
            if any(var in owner.types for owner in owners.get(program,())):return 4
            record=context.program_attributes.record(program) if context.program_attributes is not None else None
            if record is not None and (record.get('active',False) or record['attributes'].get('AT_PROTECT',1)==2):
                return 4
            if not ordinary(reference):return 5
            occupied=cells(reference)
            if selected&occupied:return 4
            selected.update(occupied);paths.setdefault(program,set()).add(var)
        for key,other in store.bindings.items():
            if key in targets:continue
            program,path=key
            if (any(conflict((path,),var) for var in paths.get(program,()))
                    or not ordinary(other) or selected&cells(other)):
                return 4
        for claim in context._timer_claims.values():
            if type(claim) is not tuple or len(claim)!=4 or (id(claim[2]),claim[3]) in selected:return 4
        for instances in owners.values():
            for owner in instances:
                for declarations,values in ((owner.types,owner.values),*owner.local_frames):
                    for member,spec in declarations.items():
                        stored=values[member]
                        other=stored if type(stored) is rt.Reference else rt.Reference(spec,values,member)
                        if selected&cells(other):return 4
    except (ValueError,TypeError,KeyError,rt.KarelRuntimeError):return 5
    return 0


def detached_namespaces(state,programs):
    from .inspection import attached_programs

    store=state.execution.variables
    if programs.intersection(attached_programs(state.execution,state)):return 4,{}
    targets={key:ref for key,ref in store.bindings.items() if key[0] in programs}
    if any(not re.fullmatch(IDENTIFIER,path) for _,path in targets):return 4,{}
    return detached_storage(state,targets),targets


def check_detached_removal(targets):
    rt=runtime()
    for reference in targets.values():
        if rt.file_storage_type(reference.spec):
            try:file_storage_payload(reference.spec,reference.raw())
            except (ValueError,TypeError,rt.KarelRuntimeError):return 4
    return 0


def remove_detached_bindings(context,targets,programs):
    store=context.variables
    for key in targets:
        del store.bindings[key];store.metadata.pop(key,None)
    for key in tuple(context.entries):
        owner,path=key
        root=re.split(r'[.\[]',path,maxsplit=1)[0]
        if owner in programs or (owner,root) in targets:
            del context.entries[key]


def remove_detached(state,program,var,line):
    """Remove an independent root or a complete unattached ordinary namespace."""
    from .inspection import attached_programs

    rt=runtime();context=state.execution
    program=name(program,state,line,default=True)
    if program is None:return 2
    if var is not None:
        var=name(var,state,line)
        if var is None:return 2
    variable_checkpoint(state,line)
    store=context.variables
    owners=attached_programs(context,state).get(program,())
    if var is None:
        if owners:return 4
        targets={key:reference for key,reference in store.bindings.items() if key[0]==program}
        if any(not re.fullmatch(IDENTIFIER,path) for _,path in targets):return 4
    else:
        if any(var in owner.types for owner in owners):return 4
        key=(program,var);reference=store.bindings.get(key)
        targets={} if reference is None else {key:reference}
    if not targets:return 1
    code=detached_storage(state,targets) or check_detached_removal(targets)
    if code:return code
    remove_detached_bindings(context,targets,{program} if var is None else set())
    return 0


def kcl_data_reference(context,reference,suffix,line=None,*,path_nodes=False,defer_node_data=False):
    """Locate selected original cells without copying prefix data before charges."""
    rt=runtime()
    target=context.descend(reference,suffix,line,path_nodes=path_nodes,prefixes=rt._pythonic(),
                           resources='collections' if rt._pythonic() else False,defer_prefix_data=rt._pythonic(),
                           defer_node_data=defer_node_data)
    return rt.array_prefix_reference(target,line) if type(target) is rt._ArrayPrefixTarget else target


def same_kcl_data_target(target,current,selected):
    """Re-resolved prefixes must select the same original cells after charging."""
    rt=runtime()
    try:
        if type(current) is not type(target) or current.spec!=target.spec or target.raw() is not selected:return False
        if (type(target) is rt.Reference and type(selected) is rt.Array
                and type(selected.values) is rt._ArrayWindow):
            return rt.same_array_storage(selected,current.raw())
        return current.storage is target.storage and current.key==target.key and current.raw() is selected
    except (ValueError,TypeError,KeyError,IndexError,AttributeError,rt.KarelRuntimeError):return False


def kcl_data_value(reference,line=None):
    """Detach a selected window before the unchanged complete-data copy check."""
    rt=runtime();value=reference.raw()
    if type(value) is rt.Array and type(value.values) is rt._ArrayWindow:
        value=rt._aggregate_value(reference.spec,value,line,allow_partial=True)
    return value


def kcl_collection_window(reference):
    rt=runtime();value=reference.raw()
    return type(value) is rt.Array and type(value.values) is rt._ArrayWindow


def kcl_collection_snapshot(context,reference,suffix,line):
    """Validate/copy the charged owner, then select independent prepared cells."""
    rt=runtime();spec=reference.spec
    snapshot=rt.collection_array_source_value if spec[0]=='ARRAY' else rt.collection_source_value
    value=snapshot(spec,reference.raw(),line)
    if suffix:
        value=kcl_data_reference(context,rt.Reference(spec,{'value':value},'value'),suffix,line,path_nodes=True).raw()
    return value


def kcl_collection_source(context,state,program,root,rest,line,*,defer_node_data=False):
    """Resolve global logical data with explicit-path precedence and prefix owners."""
    rt=runtime();root=root.upper();rest=rest.replace(' ','').upper()
    selected=context.resolve(state,program,root+rest,line,path_nodes=True,prefixes=True,
                             resources='collections',defer_prefix_data=True,defer_node_data=defer_node_data)
    if not kcl_collection_window(selected):return selected,selected,''
    containing=context.resolve(state,program,root,line,path_nodes=True)
    current=kcl_data_reference(context,containing,rest,line,path_nodes=True,defer_node_data=defer_node_data)
    if not rt.same_array_storage(selected.raw(),current.raw()):raise ValueError('Collection source prefix is detached from its named owner')
    return selected,containing,rest


def set_detached_collection(state,key,reference,root_location,target,suffix,source,line):
    """Copy exact owned logical data after charging both current selections."""
    from .variable_archives import replace_collections,schema

    rt=runtime();context=state.execution;store=context.variables
    spec=target.spec;original=target.raw()
    target_owner=reference if kcl_collection_window(target) else target
    target_original=target_owner.raw()
    def resolve_source():
        owner,root,rest=source.groups()
        return kcl_collection_source(context,state,owner or key[0],root,rest,line)
    try:
        source_ref,source_owner,source_suffix=resolve_source();source_schema=source_owner.spec
        if source_ref.spec!=spec:return 5
        source_units=schema(source_schema,source_owner.raw())
        target_units=schema(target_owner.spec,target_original)
    except (ValueError,TypeError,KeyError,IndexError,AttributeError,rt.KarelRuntimeError):return 5
    # No payload encoding/copying before admission. Checkpoints remain outside
    # data-error handling so budget exhaustion keeps its normal command status.
    for _ in range(source_units+target_units):variable_checkpoint(state,line)
    if (context.variables is not store or store.bindings.get(key) is not reference
            or not same_location(reference,root_location)):return 4
    try:
        if target_owner.raw() is not target_original:return 4
    except (TypeError,KeyError,IndexError,AttributeError,rt.KarelRuntimeError):return 4
    code=detached_storage(state,{key:reference})
    if code:return code
    try:current=kcl_data_reference(context,reference,suffix,line,path_nodes=True)
    except (ValueError,TypeError,KeyError,IndexError,AttributeError,rt.KarelRuntimeError):return 4
    if not same_kcl_data_target(target,current,original):return 4
    try:
        source_ref,source_owner,source_suffix=resolve_source()
        if (source_ref.spec!=spec or source_owner.spec!=source_schema
                or schema(source_schema,source_owner.raw())!=source_units
                or schema(target_owner.spec,target_original)!=target_units):return 5
        # Exact bounded codecs validate all contents and ownership on both sides.
        value=kcl_collection_snapshot(context,source_owner,source_suffix,line)
        kcl_collection_snapshot(context,target_owner,'',line)
    except (ValueError,TypeError,KeyError,IndexError,AttributeError,rt.KarelRuntimeError):return 5
    target.storage[target.key]=replace_collections(original,value)
    return 0


def set_detached_value(state,program,path,literal,group,line):
    """Assign a literal, captured source value or recorded pose to an independent cell."""
    from .inspection import attached_programs

    rt=runtime();context=state.execution
    program=name(program,state,line,default=True)
    if program is None:return 2
    selector=re.match(IDENTIFIER,path)
    if selector is None:return 2
    var=selector[0]
    variable_checkpoint(state,line)
    if any(var in owner.types for owner in attached_programs(context,state).get(program,())):return 4
    key=(program,var);reference=context.variables.bindings.get(key)
    if reference is None:return 1
    root_location=capture_location(reference)
    code=detached_storage(state,{key:reference})
    if code:return code
    try:
        target=kcl_data_reference(context,reference,path[len(var):],line,path_nodes=True)
    except (ValueError,TypeError,rt.KarelRuntimeError):return 5
    if type(target) is not rt.Reference:return 4
    kind=target.spec[0]
    poses=('POSITION','XYZWPR','XYZWPREXT')
    records=(*poses,'JOINTPOS','VECTOR','CONFIG')
    if kind in records and target.raw() is not rt.UNINITIALIZED:
        try:rt.checked(target.spec,target.raw(),line)
        except (ValueError,TypeError,rt.KarelRuntimeError):return 5
    if literal is None:
        if kind not in (*poses,'JOINTPOS'):return 5
        robot=context.require('robot',line).for_group(group,line)
        value=robot.current_value('CURJPOS' if kind=='JOINTPOS' else 'CURPOS',line)
        try:
            if kind=='JOINTPOS':value=rt.convert_joint_width(target.spec,value,line)
            elif value.spec!=target.spec:value=rt.convert_position(target.spec,value,line)
            target.set(value,line)
        except rt.KarelRuntimeError:return 5
        return 0
    source=re.fullmatch(VARIABLE_SELECTOR,literal,re.IGNORECASE)
    if (source and literal.upper() not in ('TRUE','FALSE')
            and (rt.collection_type(target.spec) or rt.collection_array_type(target.spec))):
        return set_detached_collection(state,key,reference,root_location,target,path[len(var):],source,line)
    if source and literal.upper() not in ('TRUE','FALSE') and kind in ('ARRAY','STRUCTURE'):
        # Charge before validating/copying data. Checkpoints may change a binding,
        # parent container, protection or timer claim; retain the selected target.
        spec=target.spec;root_spec=reference.spec;original=target.raw()
        try:units=rt._validate_data_schema(spec,line)
        except rt.KarelRuntimeError:return 5
        for _ in range(units):variable_checkpoint(state,line)
        if (context.variables.bindings.get(key) is not reference or reference.spec!=root_spec
                or not same_location(reference,root_location)):return 4
        code=detached_storage(state,{key:reference})
        if code:return code
        try:current=kcl_data_reference(context,reference,path[len(var):],line,path_nodes=True)
        except (ValueError,TypeError,rt.KarelRuntimeError):return 4
        if current.spec!=spec or not same_kcl_data_target(target,current,original):return 4
        try:
            source_owner,root,suffix=source.groups()
            source_ref=context.resolve(state,source_owner or program,(root+suffix.replace(' ','')).upper(),line,path_nodes=True,prefixes=rt._pythonic(),defer_prefix_data=rt._pythonic())
            if source_ref.spec!=spec:return 5
            rt.checked(spec,original,line)
            value=rt._aggregate_value(spec,kcl_data_value(source_ref,line),line,allow_partial=False)
            target.set(value,line)
        except (ValueError,TypeError,KeyError,IndexError,AttributeError,rt.KarelRuntimeError):return 5
        return 0
    try:
        if source and literal.upper() not in ('TRUE','FALSE'):
            source_owner,root,suffix=source.groups()
            source_path=(root+suffix.replace(' ','')).upper()
            source_ref=context.resolve(state,source_owner or program,source_path,line,path_nodes=True,prefixes=rt._pythonic(),defer_prefix_data=rt._pythonic())
            if kind not in ('INTEGER','BYTE','SHORT','REAL','BOOLEAN','STRING',*records):return 5
            if source_ref.spec!=target.spec and (kind!='STRING' or source_ref.spec[0]!='STRING'):return 5
            value=source_ref.raw()
            if kind=='STRING' and len(rt.ascii_string(value,line))>target.spec[1]:return 5
            if kind in (*poses,'JOINTPOS','CONFIG'):
                value=rt.positional_value(target.spec,value,line)
            elif kind=='VECTOR':value=rt.vector_value(value,line)
            target.set(value,line)
            return 0
        if kind in records:
            target.set(kcl_record_literal(rt,target.spec,literal,line),line)
            return 0
    except (ValueError,TypeError,rt.KarelRuntimeError):return 5
    return assign_scalar_literal(target,literal,line)


def kcl_string_literal(literal):
    if len(literal)<2 or literal[0] not in ('"',"'"):
        raise ValueError('Expected a quoted KCL string')
    quote=literal[0]
    if not re.fullmatch(quote+r'(?:[^'+quote+r']|'+quote*2+r')*'+quote,literal):
        raise ValueError('Malformed KCL string literal')
    return literal[1:-1].replace(quote*2,quote)


def kcl_record_literal(rt,spec,literal,line):
    kind=spec[0]
    if kind=='CONFIG':return rt._parse_config_text(kcl_string_literal(literal),line)
    width={'VECTOR':3,'XYZWPREXT':9}.get(kind,6)
    if kind=='JOINTPOS':width=rt.joint_width(spec)
    fields=[field.strip() for field in literal.split(',',width)]
    if len(fields)<width or any(not re.fullmatch(REAL_LITERAL,field) for field in fields[:width]):
        raise ValueError('KCL record literal requires the declared number of finite components')
    components=[rt.real(float(field),line) for field in fields[:width]]
    if kind in ('JOINTPOS','VECTOR'):
        if len(fields)!=width:raise ValueError('Unexpected KCL record field')
        if kind=='VECTOR':return rt.builtin('VEC',components,line)
        result=rt.JointPosition(spec);result.values[:]=components
        return result
    config=rt._parse_config_text(kcl_string_literal(fields[-1]) if len(fields)>width else 'N R D B',line)
    pose=rt.builtin('POS',(*components[:6],config),line)
    if kind=='POSITION':return rt.convert_position(spec,pose,line)
    if kind=='XYZWPR':return pose
    result=rt.Structure(spec);result.values.update(pose.values)
    result.values.update(zip(('EXT1','EXT2','EXT3'),components[6:]))
    return result


def assign_scalar_literal(target,literal,line):
    rt=runtime()
    if type(target) not in (rt.Reference,rt.ConfigFieldReference,rt.AssociationFieldReference):return 4
    try:
        if type(target) is not rt.Reference:target.validate_storage(line)
        kind=target.spec[0]
        if kind in ('INTEGER','BYTE','SHORT') and re.fullmatch(r'[+-]?[0-9]+',literal):
            value=int(literal)
        elif kind=='REAL' and re.fullmatch(REAL_LITERAL,literal):
            value=float(literal)
        elif kind=='BOOLEAN' and literal.upper() in ('TRUE','FALSE'):
            value=literal.upper()=='TRUE'
        elif kind=='STRING':
            value=kcl_string_literal(literal)
            if len(value)>target.spec[1]:return 5
        else:return 5
        target.set(value,line)
    except (ValueError,TypeError,rt.KarelRuntimeError):return 5
    return 0


def edit_detached_path(state,operation,program,var,index,line):
    """Edit an explicit PATH without invalidating a compiled or retained alias."""
    from .inspection import attached_programs
    from .storage import collection_payload
    from .variable_archives import ordinary

    rt=runtime();context=state.execution
    program=name(program,state,line,default=True)
    var=name(var,state,line)
    if program is None or var is None:return 2
    variable_checkpoint(state,line)
    store=context.variables;key=(program,var)
    owners=attached_programs(context,state)
    if any(var in owner.types for owner in owners.get(program,())):return 4
    reference=store.bindings.get(key)
    if reference is None:return 1
    if not ordinary(reference) or reference.spec[0]!='PATH':return 5
    value=reference.raw()
    if type(value) is not rt.PathValue or value.spec!=reference.spec or type(value.nodes) is not list:
        return 5
    spec=reference.spec
    storage,member=reference.storage,reference.key
    nodes,header=value.nodes,value.data
    count=len(nodes)
    try:
        node_size=rt._validate_data_schema(value.node_spec)
        header_size=rt._validate_data_schema(spec[2]) if spec[2] is not None else 0
    except (ValueError,TypeError,rt.KarelRuntimeError):return 5
    current_size=header_size+count*node_size
    if count>MAX_LEAVES or current_size>MAX_LEAVES:return 6
    if operation!='APPEND_NODE' and not 1<=index<=count:return 2
    growing=operation!='DELETE_NODE'
    cost=current_size+node_size if growing else current_size
    if growing and (count>=MAX_LEAVES or cost>MAX_LEAVES):return 6
    anchor=nodes[index-1] if operation!='APPEND_NODE' else None

    for _ in range(cost):variable_checkpoint(state,line)
    if (context.variables is not store or store.bindings.get(key) is not reference
            or reference.storage is not storage or reference.key!=member or reference.spec!=spec
            or not ordinary(reference) or reference.raw() is not value or value.spec!=spec
            or value.nodes is not nodes or value.data is not header or len(nodes)!=count
            or operation!='APPEND_NODE' and nodes[index-1] is not anchor):
        fail('Detached PATH changed during node edit preparation',line)
    try:
        collection_payload(spec,value)
    except (ValueError,TypeError,rt.KarelRuntimeError):return 5
    code=detached_storage(state,{key:reference})
    if code:return code
    if not growing:
        del nodes[index-1]
        return 0
    return value.append(index,line,reference=reference)


def byname(state,expected,program,path,entry,line=None):
    """Resolve an ordinary exact formal-compatible reference, without copying."""
    rt=runtime()
    if not rt._pythonic(): fail('BYNAME requires Pythonic mode',line)
    row={'operation':'BYNAME','line':line,'outcome':'requested'};state.service_requests.append(row)
    try:
        outputs_checked(FUNCTIONS['BYNAME'][0],(program,path,entry),line)
        program=rt.ascii_string(program,line).strip().upper() or rt.task_root(state).program_name
        path=rt.ascii_string(path,line).upper()
        if not BYNAME_PATH.fullmatch(path):
            fail('BYNAME requires an ordinary static variable path; system variables are excluded',line)
        context=state.execution;target=context.resolve(state,program,path,line,prefixes=True,resources=True)
        if type(target) is rt._ArrayPrefixTarget:target=rt.array_prefix_reference(target,line)
        if type(target) is not rt.Reference: fail('BYNAME requires ordinary writable storage',line)
        if not rt.parameter_accepts(expected,target.spec): fail('BYNAME variable type does not match the routine parameter',line)
        if rt._reference_cells(target,queue_buffers=True)&rt._reference_cells(entry): fail('BYNAME variable overlaps entry output',line)
        key=(program,path)
        if key not in context.entries: context.entries[key]=max(context.entries.values(),default=0)+1
        entry.set(context.entries[key],line)
    except Exception:
        row['outcome']='failed';raise
    row['outcome']='completed';return target
