"""Auto-detect uploads and adapt the user's >compound batch input convention.

This adapter is specific to the web service. The standalone retrieval CLI keeps
its explicit metadata requirements. Source prompts and label columns are never
forwarded to the analysis model.
"""
import csv
import io
import json
import re

from macfin.retrieval.inputs import text_rows


def detect_format(text):
    text=text.lstrip('\ufeff').strip()
    if text.startswith(('{','[')):return 'json'
    first=text.splitlines()[0] if text else ''
    header=next(csv.reader([first]),[])
    columns={key.strip().lower() for key in header}
    if columns & {'input','prompt'} or (len(header)>1 and columns & {'precursor_mz','spectrum_id'}):return 'csv'
    if re.search(r'(?im)^\s*BEGIN IONS\s*$',text):return 'mgf'
    return 'txt'


def clean_text(text):
    # Clipboard/Markdown line continuations are formatting, not peak values.
    text=text.replace('\r\n','\n').replace('\r','\n').replace('\\n','\n')
    lines=[]
    for line in text.splitlines():
        line=line.strip()
        if line.startswith('\\>'):line=line[1:]
        if line.endswith('\\'):line=line[:-1].rstrip()
        lines.append(line)
    return '\n'.join(lines)


def legacy_rows(text,fallback,overrides):
    text=clean_text(text)
    starts=list(re.finditer(r'(?im)^>compound\s+',text))
    if len(starts)>1:
        blocks=[text[m.start():starts[i+1].start() if i+1<len(starts) else len(text)] for i,m in enumerate(starts)]
    else:blocks=[text]
    for block in blocks:
        explicit_ms2=bool(re.search(r'(?im)^>ms2peaks\s*$',block))
        for row in text_rows(block,fallback):
            for key in ('ms_level','adduct','mass_convention'):
                row[key]=row.get(key) or overrides.get(key)
            if explicit_ms2 and not row.get('ms_level'):
                row['ms_level']=2
                row['_ms_level_source']='explicit >ms2peaks marker'
            if explicit_ms2 and not row.get('mass_convention'):
                # Compatibility with batch_测试二_input, NOT a declaration that
                # every parentmass value has been scientifically verified.
                row['mass_convention']='ion_mz'
                row['_parentmass_default']=True
            yield row


def read_rows(request):
    overrides=dict(ms_level=request.ms_level,mass_convention=request.mass_convention,adduct=request.adduct)
    if request.measurements is not None:
        raw_rows=request.measurements
    else:
        text=request.input_text.lstrip('\ufeff').strip()
        format_=detect_format(text) if request.input_format=='auto' else request.input_format
        if format_=='json':
            data=json.loads(text)
            if not isinstance(data,(dict,list)):raise ValueError('JSON必须是谱图对象或数组')
            raw_rows=data if isinstance(data,list) else data.get('spectra',[data])
        elif format_=='csv':
            csv.field_size_limit(2_000_000)
            raw_rows=list(csv.DictReader(io.StringIO(text)))
        else:
            return list(legacy_rows(text,'uploaded',overrides))
    if not isinstance(raw_rows,list):raise ValueError('spectra必须是谱图数组')
    rows=[]
    for index,row in enumerate(raw_rows,1):
        if not isinstance(row,dict):raise ValueError('每条谱图必须是对象或CSV记录')
        if row.get('input') or row.get('prompt'):
            defaults={key:row.get(key) or overrides.get(key) for key in overrides}
            rows.extend(legacy_rows(row.get('input') or row['prompt'],row.get('spectrum_id') or row.get('ID') or row.get('id') or f'sample-{index}',defaults))
        else:
            rows.append({**row,'spectrum_id':row.get('spectrum_id') or row.get('ID') or row.get('id') or f'sample-{index}'})
    return rows
