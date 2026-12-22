"""Translate authored examples afresh and compare independent expected fixtures."""
import argparse
import json
from pathlib import Path
import struct
import sys
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from karel2py import translate,load_project
from karel2py.lexer import TranslationError
from karel2py.includes import IncludeLibrary
from karel2py.runtime import KarelAbort, TextInput, NumericRegisters, ExecutionContext, snapshot_value, DeviceFiles


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def check_variable_expectations(context,path,label):
    """Compare selected complete saved-variable rows with authored expectations."""
    if not path.exists():return
    expected=read_json(path)
    assert type(expected) is list and expected,label+': variable expectations require rows'
    keys=[(row['program'],row['path']) for row in expected]
    assert len(keys)==len(set(keys)),label+': duplicate variable expectation'
    actual={(row['program'],row['path']):row for row in context.to_config().get('variables',[])}
    for key,row in zip(keys,expected):assert actual.get(key)==row,label+': saved variable '+str(key)


def check_translation_expectations(context,path,label):
    """Version-independent artifact hash tags; exact remaining config/input hashes."""
    if not path.exists():return
    assert context.source_translations is not None,label+': translation service required'
    observed=context.source_translations.to_config()
    for row in observed['history']:
        for field in ('python_sha256','listing_sha256'):
            digest=row[field]
            if digest is not None:
                assert type(digest) is str and len(digest)==64 and all(c in '0123456789abcdef' for c in digest)
                row[field]='sha256'
    assert observed==read_json(path),label+': translation settings/history and input hashes'


def service_snapshot(services):
    observed = {}
    if services.predefined_files:observed['predefined_files']=services.predefined_files
    if services.serial_streams is not None: observed['serial_streams']=services.serial_streams.to_config()
    if services.serial_ports is not None: observed['serial_ports']=services.serial_ports.to_config()
    if services.group_locks is not None: observed['group_locks']=services.group_locks.to_config()
    if services.acquisition is not None: observed['acquisition']=services.acquisition.to_config()
    if services.variable_archives is not None: observed['variable_archives']=services.variable_archives.to_config()
    if services.diagnostics is not None: observed['diagnostics']=services.diagnostics.to_config()
    if services.kcl is not None: observed['kcl']=services.kcl.to_config()
    if services.controller is not None: observed['controller']=services.controller.to_config()
    if services.vision is not None: observed['vision']=services.vision.to_config()
    if services.forms is not None: observed['forms']=services.forms.to_config()
    if services.table_controls is not None: observed['table_controls']=services.table_controls.to_config()
    if services.keyboard is not None: observed['keyboard']=services.keyboard.to_config()
    if services.dynamic_display is not None: observed['dynamic_display']=services.dynamic_display.to_config()
    if services.dictionaries is not None: observed['dictionaries']=services.dictionaries.to_config()
    if services.pendant is not None: observed['pendant']=services.pendant.to_config()
    if services.remote_messages is not None: observed['remote_messages']=services.remote_messages.to_config()
    if services.pc_exchange is not None: observed['pc_exchange']=services.pc_exchange.to_config()
    if services.messaging is not None: observed['messaging']=services.messaging.to_config()
    if services.file_pipes is not None: observed['file_pipes']=services.file_pipes.to_config()
    for kind in ('strings','positions','ports','files','semaphores'):
        service=getattr(services,kind)
        if service is None: continue
        if kind=='files' and type(service) is DeviceFiles:
            observed['device_files']=service.to_config();continue
        observed[kind]={(':'.join(str(part) for part in key) if type(key) is tuple else str(key)):
                        ({'hex':value.hex()} if type(value) is bytes else snapshot_value(value))
                        for key,value in service.snapshot().items()}
    if services.errors is not None: observed['errors']=services.errors.snapshot()
    if services.calendar is not None: observed['calendar']=services.calendar.to_config()
    if services.programs is not None: observed['programs']=services.programs.to_config()
    if services.config_text is not None: observed['config_text']=services.config_text.to_config()
    if services.motion is not None: observed['motion']=services.motion.to_config()
    if services.program_attributes is not None: observed['program_attributes']=services.program_attributes.to_config()
    if services.peers is not None: observed['peers']=services.peers.to_config()
    if services.teach_programs is not None: observed['teach_programs']=services.teach_programs.to_config()
    return observed


def png_fixture_chunks(hex_data):
    """Read PNG chunks, replacing compressed IDAT bytes with their scanlines."""
    data = bytes.fromhex(hex_data)
    if not data.startswith(b'\x89PNG\r\n\x1a\n'):
        raise ValueError('Missing PNG signature')
    chunks = []
    offset = 8
    while offset < len(data):
        size, kind = struct.unpack_from('>I4s', data, offset)
        start = offset + 8
        end = start + size
        payload = data[start:end]
        checksum, = struct.unpack_from('>I', data, end)
        if checksum != zlib.crc32(kind + payload):
            raise ValueError('Incorrect PNG chunk checksum')
        if kind == b'IDAT':
            decoder = zlib.decompressobj()
            payload = decoder.decompress(payload)
            if not decoder.eof or decoder.unused_data:
                raise ValueError('Invalid PNG compressed data')
        chunks.append((kind, payload))
        offset = end + 4
    return chunks


def service_states_match(observed, expected):
    if observed == expected:
        return True
    observed_files = observed.get('files')
    expected_files = expected.get('files')
    if not isinstance(observed_files, dict) or not isinstance(expected_files, dict):
        return False

    files = observed_files.copy()
    for name, fixture in expected_files.items():
        actual = observed_files.get(name)
        if (not name.lower().endswith('.png') or actual == fixture
                or not isinstance(actual, dict) or not isinstance(fixture, dict)
                or actual.keys() != {'hex'} or fixture.keys() != {'hex'}):
            continue
        try:
            if png_fixture_chunks(actual['hex']) == png_fixture_chunks(fixture['hex']):
                files[name] = fixture
        except (TypeError, ValueError, struct.error, zlib.error):
            return False
    return {**observed, 'files': files} == expected


def run_example(source, *, inject_write=False):
    name = source.stem
    fixture = source.parent
    context_file = fixture / f'{name}.translation_context.json'
    translation_context = read_json(context_file) if context_file.exists() else {}
    array_context_file=fixture/f'{name}.array.context.json'
    if array_context_file.exists():translation_context['array_context']=read_json(array_context_file)
    translation_context.setdefault('includes',IncludeLibrary.from_directories([source.parent]))
    result = translate(source.read_text(encoding='utf-8'),
                       filename=source.relative_to(ROOT).as_posix(), **translation_context)
    namespace = {'__name__': 'checked_example'}
    exec(compile(result.python_source, name + '.generated.py', 'exec'), namespace)
    delays, texts, inputs = [], [], []
    input_file = fixture / f'{name}.read.values.json'
    batches = read_json(input_file) if input_file.exists() else []
    text_file = fixture / f'{name}.input.txt'
    assert not (input_file.exists() and text_file.exists()), name + ': ambiguous input fixture'
    text_input = TextInput(text_file.read_text(encoding='utf-8')) if text_file.exists() else None
    responses = iter(batches)
    def reader(request):
        inputs.append(request)
        return text_input(request) if text_input is not None else next(responses)
    context_file = fixture / f'{name}.context.expected.json'
    context = read_json(context_file) if context_file.exists() else {}
    registers_file = fixture / f'{name}.registers.initial.json'
    registers = NumericRegisters.from_config(read_json(registers_file)) if registers_file.exists() else None
    services_file = fixture / f'{name}.services.initial.json'
    services = ExecutionContext.from_config(read_json(services_file)) if services_file.exists() else None
    provider=services
    external_file=fixture/f'{name}.external.collections.json';data_file=fixture/f'{name}.external.values.json'
    if external_file.exists() or data_file.exists():
        from karel2py.runtime import load_external_bindings
        if provider is None:provider=ExecutionContext()
        provider.externals.update(load_external_bindings(values=data_file if data_file.exists() else None,collections=external_file if external_file.exists() else None))
    sleeper=delays.append
    clock_file=fixture/f'{name}.clock.initial.json'
    if clock_file.exists():
        supplied=read_json(clock_file)
        assert type(supplied) is dict and set(supplied)=={'microseconds'},name+': clock fixture requires microseconds'
        assert type(supplied['microseconds']) is int and supplied['microseconds']>=0,name+': clock fixture requires nonnegative INTEGER'
        assert 'clock_us' not in context,name+': ambiguous clock adapters'
        elapsed=[supplied['microseconds']]
        context=dict(context,clock_us=lambda:elapsed[0])
        def sleeper(seconds):delays.append(seconds);elapsed[0]+=round(seconds*1000000)
    program = namespace['Program'](sleep=sleeper,
                                  read=reader if input_file.exists() or text_input is not None else None,
                                  write=texts.append if inject_write else None, registers=registers, context=provider, **context)
    termination_file = fixture / f'{name}.termination.expected.json'
    try:
        snapshot = program.run()
    except KarelAbort:
        if not termination_file.exists():
            raise
        assert program.abort_info == read_json(termination_file), name + ': ABORT evidence'
        snapshot = program.snapshot()
    else:
        assert not termination_file.exists(), name + ': expected ABORT'
        assert program.abort_info is None, name + ': unexpected termination state'
    assert snapshot == read_json(fixture / f'{name}.expected.json'), name + ': snapshot'
    check_variable_expectations(program._state.execution,fixture/f'{name}.variables.expected.json',name)
    check_translation_expectations(program._state.execution,fixture/f'{name}.translation.expected.json',name)
    registers_expected = fixture / f'{name}.registers.expected.json'
    if registers is not None:
        assert {str(key):value for key,value in registers.snapshot().items()} == read_json(registers_expected), name + ': register state'
    else:
        assert not registers_expected.exists(), name + ': register expectation requires explicit initial context'
    services_expected = fixture / f'{name}.services.expected.json'
    if services is not None:
        assert service_states_match(service_snapshot(services), read_json(services_expected)), name + ': offline service state'
    else:
        assert not services_expected.exists(), name + ': service expectation requires explicit initial context'
    robot_expected=fixture/f'{name}.robot.expected.json'
    if robot_expected.exists():
        assert services is not None and services.robot is not None, name+': robot expectation requires explicit context'
        assert services.robot.to_config()==read_json(robot_expected), name+': robot tables'
    assert program._state.local_frames == [] and program._state.call_depth == 0, name + ': frames'
    sleep_file = fixture / f'{name}.sleep.expected.json'
    assert delays == (read_json(sleep_file) if sleep_file.exists() else []), name + ': delays'
    write_file = fixture / f'{name}.write.expected.json'
    expected_texts = read_json(write_file) if write_file.exists() else []
    assert [row['text'] for row in program.write_requests] == expected_texts, name + ': WRITE records'
    outcome = 'callback_completed' if inject_write else 'recorded'
    assert all(row['adapter_outcome'] == outcome for row in program.write_requests), name + ': WRITE outcomes'
    assert texts == (expected_texts if inject_write else []), name + ': WRITE callback'
    read_file = fixture / f'{name}.read.expected.json'
    expected_reads = read_json(read_file) if read_file.exists() else []
    assert json.loads(json.dumps(program.read_requests)) == expected_reads, name + ': READ records'
    if text_input is not None:
        assert text_input.position == read_json(fixture / f'{name}.input.expected.json'), name + ': text cursor'
    else:
        assert len(inputs) == len(batches), name + ': consumed input batches'
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args(argv)
    count = 0
    for source in sorted((ROOT / 'examples').glob('*.kl')):
        if source.stem == 'unsupported_motion':
            try:
                translate(source.read_text(encoding='utf-8'), filename=source.name)
            except TranslationError:
                continue
            raise AssertionError('Unsupported-motion example unexpectedly translated')
        run_example(source)
        if (source.parent / f'{source.stem}.write.expected.json').exists():
            run_example(source, inject_write=True)
        count += 1
        print('PASS ' + source.stem)
    assert count == 609, 'Update the expected example count when adding examples'
    projects=sorted(folder for folder in (ROOT/'examples').iterdir() if folder.is_dir() and (folder/'expected.json').is_file())
    assert len(projects)==250, 'Update the expected project count when adding projects'
    for folder in projects:
        initial=folder/'services.initial.json'
        services=ExecutionContext.from_config(read_json(initial)) if initial.exists() else None
        translation_context=folder/'translation_context.json'
        options=read_json(translation_context) if translation_context.exists() else {}
        array_context_file=folder/'array.context.json'
        if array_context_file.exists():options['array_context']=read_json(array_context_file)
        provider=services
        external_file=folder/'external.collections.json';data_file=folder/'external.values.json'
        if external_file.exists() or data_file.exists():
            from karel2py.runtime import load_external_bindings
            if provider is None:provider=ExecutionContext()
            provider.externals.update(load_external_bindings(values=data_file if data_file.exists() else None,collections=external_file if external_file.exists() else None))
        instance=load_project(folder,**options).instantiate(context=provider)
        assert instance.run('MAIN')==read_json(folder/'expected.json'), folder.name+': linked project snapshot'
        check_variable_expectations(instance.context,folder/'variables.expected.json',folder.name)
        check_translation_expectations(instance.context,folder/'translation.expected.json',folder.name)
        expected_services=folder/'services.expected.json'
        if services is not None:
            assert service_states_match(service_snapshot(services), read_json(expected_services)), folder.name + ': service state'
        else: assert not expected_services.exists(), folder.name+': service state requires context'
        robot_expected=folder/'robot.expected.json'
        if robot_expected.exists():
            assert services is not None and services.robot is not None, folder.name+': robot expectation requires explicit context'
            assert services.robot.to_config()==read_json(robot_expected), folder.name+': robot tables'
        print('PASS '+folder.name+' (linked source project)')
    print(f'{count} examples and {len(projects)} linked projects passed; unsupported motion-local clause rejected; no generated files written')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
