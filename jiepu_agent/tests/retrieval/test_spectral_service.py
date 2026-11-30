import json
import threading
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from macfin.retrieval.inputs import measurement
from macfin.spectral_service.app import create_app,parse_request
from macfin.spectral_service.chemistry import normalize,validate_candidate
from macfin.spectral_service.contracts import JobRequest,Options
from macfin.spectral_service.jobs import Jobs
from macfin.spectral_service.pipeline import analyze_one
from macfin.spectral_service.settings import Settings
from macfin.spectral_service.synthesis import synthesize
from macfin.spectral_service.tools import ToolRunner

SMILES='Cn1cnc2c1c(=O)n(C)c(=O)n2C'


def settings(tmp_path,**extra):
    return Settings(data_dir=tmp_path/'data',tools_dir=tmp_path/'tools',cache_dir=tmp_path/'cache',
                    vendor_dir=tmp_path/'vendor',uv_path='uv',python_path='python',**extra)


def sample():
    return dict(spectrum_id='a',ms_level=2,mass_convention='ion_mz',precursor_mz=195.088,adduct='[M+H]+',
                peaks=[[83.0604,.002302],[110.0714,.023686],[138.0664,1],[151.0984,.006146],[163.0617,.004557],[177.0162,.008612]])


def test_declared_neutral_mass_converts_without_using_label():
    row={**sample(),'precursor_mz':344.082724,'mass_convention':'neutral_mass','smiles':'SECRET'}
    normalized=normalize(row)
    assert normalized['precursor_mz']==pytest.approx(345.090000466621)
    assert normalized['mass_input_provenance']['original_value']==344.082724
    assert 'smiles' not in normalized
    assert not validate_candidate('COc1ccc(-c2cc(=O)c3c(O)c(OC)c(O)cc3o2)cc1OC',normalized,10)['mass_pass']


def test_api_scope_requires_explicit_metadata_and_upload_consent():
    with pytest.raises(ValueError):
        Options(sources=['gnps'])
    with pytest.raises(ValueError):
        parse_request(JobRequest(measurements=[{**sample(),'mass_convention':None}]))
    with pytest.raises(ValueError):
        parse_request(JobRequest(measurements=[{**sample(),'adduct':'[M+Na]+'}]))


def test_candidate_structure_checks_connected_neutral_and_mass():
    q=measurement(sample())
    assert validate_candidate(SMILES,q,10)['mass_pass']
    assert not validate_candidate('CCO',q,10)['mass_pass']
    assert not validate_candidate('CCO.O',q,10)['valid']


def test_metfrag_uses_actual_sirius_bundled_java_layout(tmp_path):
    s=settings(tmp_path)
    java=s.tools_dir/'sirius/lib/runtime/bin/java'
    java.parent.mkdir(parents=True);java.touch()
    compatibility=s.tools_dir/'compat/lib'
    compatibility.mkdir(parents=True)
    env=ToolRunner(s).environment()
    assert env['JAVA_HOME']==str(java.parent.parent)
    assert env['PATH'].split(__import__('os').pathsep)[0]==str(java.parent)
    assert env['SIRIUS_OPTS']=='-Xms128m -Xmx1024m'
    assert env['LD_LIBRARY_PATH'].split(__import__('os').pathsep)[0]==str(compatibility)


class FakeTools:
    def check_cancelled(self):
        pass
    def run(self,name,args,output,**kwargs):
        if name=='sirius':
            data={'top_formula_candidate':'C8H10N4O2','status':'success'}
        elif name=='metfrag':
            data={'status':'success','candidates':[dict(smiles=SMILES,name='caffeine',fragmenter_score=1,score=1,num_explained_peaks=4)]}
        elif name=='magma':
            data={'status':'success','explained_peaks':[dict(mz=mz,fragment_formula='computed',fragment_smiles='C',bond_break_score=1) for mz in (110.0714,138.0664)]}
        else:
            data={'status':'success','matches':[]}
        return dict(status='completed',data=data)


def fake_retrieval(measurements,cfg,sources,directory,**kwargs):
    return [dict(spectrum_id='a',status='matched',incomplete=False,source_results=[dict(source='mona',status='completed',issues=[],candidates=[
        dict(smiles=SMILES,name='caffeine',source='mona',record_id='r1',score=1,algorithm='cosine',matched_peak_count=4,query_intensity_coverage=1)])])]


def test_full_pipeline_invokes_tools_without_inventing_final_model_selection(tmp_path):
    s=settings(tmp_path);s.initialize()
    result=analyze_one(measurement(sample()),Options(use_model=False,relative_cutoff=.001),s,tmp_path/'run',lambda *args:None,lambda:False,
                       tool_runner=FakeTools(),retrieval_runner=fake_retrieval)
    assert result['status']=='completed'
    assert result['tools']['sirius']['data']['top_formula_candidate']=='C8H10N4O2'
    assert result['candidates'][0]['magma']['coverage']['matched_peak_count']==2
    assert result['selected_candidate_id'] is None
    assert result['model']['status']=='not_run'


def test_pubchem_fallback_uses_computed_formula_and_rejects_mass_conflicts(tmp_path):
    calls=[]
    class FallbackTools(FakeTools):
        def run(self,name,args,output,**kwargs):
            calls.append((name,args,kwargs))
            result=super().run(name,args,output,**kwargs)
            if name=='metfrag':
                result['data']['candidates'].append(dict(smiles='CCO',name='wrong mass'))
            return result
    def no_hits(*args,**kwargs):
        result=fake_retrieval(*args,**kwargs)
        result[0]['source_results'][0]['candidates']=[]
        return result
    s=settings(tmp_path);s.initialize()
    result=analyze_one(measurement(sample()),Options(use_model=False),s,tmp_path/'run',lambda *args:None,lambda:False,
                       tool_runner=FallbackTools(),retrieval_runner=no_hits)
    metfrag=next(call for call in calls if call[0]=='metfrag')
    assert metfrag[2]['subcommand']=='database-search'
    assert metfrag[1]['formula']=='C8H10N4O2'
    assert metfrag[1]['database']=='PubChem'
    assert len(result['candidates'])==1
    assert result['rejected_candidates'][0]['name']=='wrong mass'


def test_model_receives_all_retained_peaks_and_can_select_computed_candidate(tmp_path,monkeypatch):
    import macfin.spectral_service.synthesis as module
    actual_client=httpx.Client
    response=dict(choices=[dict(finish_reason='stop',message=dict(content=json.dumps(dict(
        selected_candidate_id='c1',ranked_candidate_ids=['c1'],summary='candidate evidence',limitations=['isomers unresolved'],candidate_reasons={'c1':'computed matches'}))))])
    monkeypatch.setattr(module.httpx,'Client',lambda **kwargs:actual_client(transport=httpx.MockTransport(lambda request:httpx.Response(200,json=response))))
    candidate=dict(candidate_id='c1',smiles=SMILES,validation={'mass_pass':True},library_evidence=[],metfrag=None,magma=None)
    query={**sample(),'peaks':[[float(i),1.] for i in range(1,101)]}
    result=synthesize(settings(tmp_path,model_key='test',model_url='https://model.invalid/v1',model_name='test'),query,[candidate],{},tmp_path)
    assert result['status']=='completed' and result['selected_candidate_id']=='c1'
    body=json.loads((tmp_path/'model_request.json').read_text(encoding='utf-8'))
    payload=json.loads(body['messages'][1]['content'])
    assert len(payload['observed_fragments'])==100
    assert payload['observed_fragments'][-1]==[100.,1.]


def test_model_cannot_select_unknown_candidate(tmp_path,monkeypatch):
    import macfin.spectral_service.synthesis as module
    actual_client=httpx.Client
    response=dict(choices=[dict(finish_reason='stop',message=dict(content=json.dumps(dict(
        selected_candidate_id='invented',ranked_candidate_ids=['invented'],summary='x',limitations=[],candidate_reasons={}))))])
    monkeypatch.setattr(module.httpx,'Client',lambda **kwargs:actual_client(transport=httpx.MockTransport(lambda request:httpx.Response(200,json=response))))
    candidate=dict(candidate_id='c1',smiles=SMILES,validation={'mass_pass':True},library_evidence=[],metfrag=None,magma=None)
    result=synthesize(settings(tmp_path,model_key='not-a-real-key',model_url='https://model.invalid/v1',model_name='test'),sample(),[candidate],{},tmp_path)
    assert result['status']=='error' and result['selected_candidate_id'] is None
    assert 'not-a-real-key' not in (tmp_path/'model_request.json').read_text(encoding='utf-8')


def wait_job(jobs,jid):
    for _ in range(100):
        record=jobs.get(jid)
        if record['state'] not in ('queued','running','cancelling'):
            return record
        time.sleep(.01)
    raise AssertionError('job did not finish')


def test_api_submission_poll_artifact_and_auth(tmp_path):
    s=settings(tmp_path,api_token='test-token')
    def runner(measurements,options,settings,directory,progress,cancelled):
        progress('test','a')
        (directory/'report.html').write_text('report')
        return dict(status='completed',processed=1,samples=[])
    app=create_app(s,jobs_factory=lambda cfg:Jobs(cfg,runner))
    with TestClient(app) as client:
        assert client.get('/health').status_code==200
        assert client.get('/api/jobs').status_code==401
        headers={'Authorization':'Bearer test-token'}
        response=client.post('/api/jobs',json=dict(measurements=[{**sample(),'smiles':'HIDDEN-LABEL'}],options={'mode':'retrieval'}),headers=headers)
        assert response.status_code==202
        jid=response.json()['job_id']
        assert wait_job(app.state.jobs,jid)['state']=='completed'
        saved=(s.data_dir/jid/'request.json').read_text()
        assert 'HIDDEN-LABEL' not in saved
        assert client.get(f'/api/jobs/{jid}/artifacts/report.html',headers=headers).text=='report'
        with pytest.raises(FileNotFoundError):
            app.state.jobs.artifact(jid,'../jobs.sqlite')


def test_queue_cancellation_and_restart_state(tmp_path):
    s=settings(tmp_path)
    started=threading.Event()
    def runner(measurements,options,settings,directory,progress,cancelled):
        from macfin.spectral_service.tools import Cancelled
        started.set()
        for _ in range(200):
            if cancelled():raise Cancelled('cancelled')
            time.sleep(.01)
        return {'status':'completed'}
    jobs=Jobs(s,runner)
    try:
        job=jobs.submit([measurement(sample())],Options(mode='retrieval'))
        assert started.wait(2)
        jobs.cancel(job['job_id'])
        assert wait_job(jobs,job['job_id'])['state']=='cancelled'
    finally:jobs.close()
    second=Jobs(s,runner)
    try:assert second.get(job['job_id'])['state']=='cancelled'
    finally:second.close()
