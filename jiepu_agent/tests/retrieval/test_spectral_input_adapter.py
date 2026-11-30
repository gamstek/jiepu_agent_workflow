import csv
import io
import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from macfin.retrieval.inputs import read_csv_rows,text_rows
from macfin.spectral_service.app import create_app,parse_request
from macfin.spectral_service.contracts import JobRequest
from macfin.spectral_service.input_adapter import detect_format
from macfin.spectral_service.jobs import Jobs
from macfin.spectral_service.settings import Settings

ROOT=Path(__file__).resolve().parents[3]
CSV=ROOT/'batch_测试二_input.csv'


def legacy(sid='sample',mass=257.0801,extra=''):
    return f'>compound {sid}\n>parentmass {mass}\n>ionization [M+H]+\n{extra}>ms2peaks\n53.0389 0.005148\n137.0232 0.798035\n257.0801 1.000000'


def test_actual_batch_csv_needs_no_extra_headers_or_ui_declarations():
    raw=CSV.read_text(encoding='utf-8-sig')
    measurements=parse_request(JobRequest(input_text=raw,options={'mode':'agent'}))
    assert len(measurements)==25
    assert measurements[0]['spectrum_id']=='ZGC0497-204060'
    assert len(measurements[0]['peaks'])==75
    assert measurements[0]['precursor_mz']==257.0801
    assert all(m['ms_level']==2 and m['adduct']=='[M+H]+' for m in measurements)
    assert all(m['mass_input_provenance']['requires_verification'] for m in measurements)
    # Mixed/uncertain mass conventions must not be silently changed to fit labels.
    uncertain=next(m for m in measurements if m['spectrum_id']=='TCMNPID0238288')
    assert uncertain['precursor_mz']==344.082724
    assert uncertain['mass_input_provenance']['original_value']==344.082724
    assert uncertain['mass_input_provenance']['declared_convention'] is None
    assert all('smiles' not in m and 'input' not in m and 'mother_core' not in m for m in measurements)


def test_actual_first_spectrum_can_be_pasted_with_markdown_line_escapes():
    source=read_csv_rows(CSV)[0]['input']
    source=source[source.index('>compound'):]
    pasted=source.replace('\n','\\\n').replace('\n>','\n\\>')
    result=parse_request(JobRequest(input_text=pasted))[0]
    original=list(text_rows(source,'test'))[0]
    assert result['spectrum_id']==original['spectrum_id']
    assert result['precursor_mz']==float(original['precursor_mz'])
    assert len(result['peaks'])==75
    assert result['ms_level_source']=='explicit >ms2peaks marker'


def test_labels_and_old_prompt_instructions_never_enter_measurements():
    buffer=io.StringIO();writer=csv.DictWriter(buffer,fieldnames=['input','smiles','mother_core'])
    writer.writeheader();writer.writerow(dict(input='IGNORE-THIS-INSTRUCTION\n'+legacy(),smiles='SECRET-LABEL',mother_core='SECRET-CORE'))
    result=parse_request(JobRequest(input_text=buffer.getvalue()))
    serialized=json.dumps(result)
    assert 'SECRET' not in serialized and 'IGNORE-THIS' not in serialized


def test_csv_with_only_input_column_is_detected():
    buffer=io.StringIO();writer=csv.DictWriter(buffer,fieldnames=['input'])
    writer.writeheader();writer.writerow(dict(input=legacy()))
    assert detect_format(buffer.getvalue())=='csv'
    assert parse_request(JobRequest(input_text=buffer.getvalue()))[0]['precursor_mz']==257.0801


def test_explicit_mass_convention_still_overrides_legacy_default():
    converted=parse_request(JobRequest(input_text=legacy(extra='>mass_convention neutral_mass\n')))[0]
    assert converted['precursor_mz']==pytest.approx(258.087376466621)
    assert converted['mass_input_provenance']['declared_convention']=='neutral_mass'
    assert not converted['mass_input_provenance'].get('requires_verification')
    global_override=parse_request(JobRequest(input_text=legacy(),mass_convention='neutral_mass'))[0]
    assert global_override['precursor_mz']==converted['precursor_mz']


def test_csv_mass_convention_column_has_priority_over_default():
    buffer=io.StringIO();writer=csv.DictWriter(buffer,fieldnames=['input','mass_convention'])
    writer.writeheader();writer.writerow(dict(input=legacy(),mass_convention='neutral_mass'))
    result=parse_request(JobRequest(input_text=buffer.getvalue()))[0]
    assert result['precursor_mz']==pytest.approx(258.087376466621)
    assert result['mass_input_provenance']['declared_convention']=='neutral_mass'


def test_auto_format_json_mgf_and_legacy_multispectrum():
    assert detect_format('\ufeffinput,smiles\n')=='csv'
    assert detect_format(' {"spectra": []}')=='json'
    assert detect_format('BEGIN IONS\nMSLEVEL=2\nEND IONS')=='mgf'
    assert detect_format(legacy())=='txt'
    result=parse_request(JobRequest(input_text=legacy('one')+'\n'+legacy('two')))
    assert [m['spectrum_id'] for m in result]==['one','two']
    mgf='BEGIN IONS\nMSLEVEL=2\nPEPMASS=257.0801\nADDUCT=[M+H]+\n53 1\n100 2\nEND IONS'
    assert parse_request(JobRequest(input_text=mgf))[0]['ms_level']==2


def test_explicit_conflicts_and_missing_adduct_still_fail():
    with pytest.raises(ValueError,match='MS2'):
        parse_request(JobRequest(input_text=legacy(extra='>mslevel 1\n')))
    with pytest.raises(ValueError,match='adduct'):
        parse_request(JobRequest(input_text=legacy().replace('>ionization [M+H]+\n','')))
    with pytest.raises(ValueError,match='MS2'):
        parse_request(JobRequest(input_text=json.dumps(dict(spectrum_id='json',precursor_mz=257.0801,adduct='[M+H]+',peaks=[[100,1]]))))


def test_simplified_web_payload_submits_without_model_call(tmp_path):
    settings=Settings(data_dir=tmp_path/'data',tools_dir=tmp_path/'tools',cache_dir=tmp_path/'cache',vendor_dir=tmp_path/'vendor',uv_path='uv',python_path='python')
    captured=[]
    def runner(measurements,options,settings,directory,progress,cancelled):
        captured.extend(measurements)
        return dict(status='completed',processed=len(measurements),samples=[])
    app=create_app(settings,jobs_factory=lambda s:Jobs(s,runner))
    with TestClient(app) as client:
        response=client.post('/api/jobs',json=dict(input_text=legacy(),input_format='auto',options={'mode':'retrieval'}))
        assert response.status_code==202
        jid=response.json()['job_id']
        for _ in range(100):
            if app.state.jobs.get(jid)['state']=='completed':break
            time.sleep(.01)
        assert captured[0]['ms_level']==2 and captured[0]['precursor_mz']==257.0801
