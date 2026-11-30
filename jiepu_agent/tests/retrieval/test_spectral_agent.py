import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from macfin.retrieval.inputs import measurement
from macfin.spectral_service.agent import AnalysisAgent,ModelDecisionError,analyze_agent,parse_decision,request_decision
from macfin.spectral_service.app import create_app
from macfin.spectral_service.contracts import Options
from macfin.spectral_service.jobs import Jobs
from macfin.spectral_service.report import write_analysis_report
from macfin.spectral_service.settings import Settings
from macfin.spectral_service.skill_registry import Action,SkillRegistry
from macfin.spectral_service.tools import Cancelled

VENDOR=Path(__file__).resolve().parents[2]/'vendor/google_mass_spectrometry'
SMILES='Cn1cnc2c1c(=O)n(C)c(=O)n2C'


def query():
    return measurement(dict(spectrum_id='blind-001',ms_level=2,mass_convention='ion_mz',adduct='[M+H]+',
        precursor_mz=195.088,peaks=[[83.0604,.002302],[110.0714,.023686],[138.0664,1],[177.0162,.008612]]))


def settings(tmp_path):
    return Settings(data_dir=tmp_path/'data',tools_dir=tmp_path/'tools',cache_dir=tmp_path/'cache',vendor_dir=VENDOR,
        uv_path='uv',python_path='python',model_key='private-test-key',model_url='https://example.invalid/v1',model_name='test')


class NativeTools:
    def __init__(self):self.calls=[]
    def check_cancelled(self):pass
    def run(self,name,args,output,**kwargs):
        self.calls.append((name,args,kwargs))
        if name=='mona':
            data=dict(status='success',hits=[dict(smiles=SMILES,compound_name='reference',adduct='[M+H]+',
                library_precursor_mz=195.08765,spectrum_id='record-1',cosine_score=.99,matched_peaks=3,
                source_url='https://mona.fiehnlab.ucdavis.edu/spectra/display/record-1')],library_retrieval={'library_spectra_truncated':False})
        elif name=='magma':
            data=dict(status='success',explained_peaks=[dict(mz=138.0664,fragment_formula='computed',fragment_smiles='C',bond_break_score=1)])
        else:data=dict(status='success')
        return dict(status='completed',data=data,arguments=args)


def action(name,**kwargs):
    return dict(action=name,reason='Evidence-based next step',**kwargs)


def make_agent(tmp_path,**kwargs):
    return AnalysisAgent(query(),Options(mode='agent'),settings(tmp_path),tmp_path/'job/sample-001',lambda *a:None,lambda:False,**kwargs)


def test_model_selects_skills_dynamically_and_original_documents_are_loaded(tmp_path):
    tools=NativeTools();seen=[]
    def decide(config,messages,directory,step,timeout):
        payload=json.loads(messages[1]['content']);seen.append(payload)
        cid=payload['state']['candidates'][0]['candidate_id'] if payload['state']['candidates'] else None
        decisions={
            1:action('run_skill',skill='mona-spectral-search'),
            2:action('run_skill',skill='mona-spectral-search'),
            3:action('run_skill',skill='magma'),
            4:action('run_skill',skill='magma',candidate_ids=[cid] if cid else [],parameters=dict(precursor_tolerance_ppm=10,fragment_tolerance_ppm=10,fragment_tolerance_da=.002,max_broken_bonds=3,max_water_losses=1)),
            5:action('finalize',selected_candidate_id=cid,ranked_candidate_ids=[cid] if cid else [],summary='Supported candidate; unresolved isomers',limitations=['Only MS2'],candidate_reasons={cid:'computed fragment match'} if cid else {})}
        return decisions[step],{'total_tokens':100}
    result=analyze_agent(query(),Options(mode='agent'),settings(tmp_path),tmp_path/'job/sample-001',lambda *a:None,lambda:False,tool_runner=tools,decision_fn=decide)
    assert result['status']=='completed' and result['selected_candidate_id']
    assert [call[0] for call in tools.calls]==['mona','magma']
    assert seen[1]['active_skill']['text']==(VENDOR/'skills/mona_spectral_search/SKILL.md').read_text(encoding='utf-8')
    assert seen[2]['last_observations'][-1]['action']['skill']=='mona-spectral-search'
    assert seen[1]['active_skill']['parameter_example']['max_results']==10
    assert seen[1]['host_caps']['max_library_spectra']==500
    assert seen[2]['active_skill']['is_full_text'] is False
    assert len(seen[2]['active_skill']['text'])<len(seen[1]['active_skill']['text'])
    assert seen[3]['active_skill']['text']==(VENDOR/'skills/magma/SKILL.md').read_text(encoding='utf-8')
    trace=json.loads((tmp_path/'job/sample-001/agent_trace.json').read_text(encoding='utf-8'))
    assert [event['status'] for event in trace['events']]==['skill_loaded','completed','skill_loaded','completed','completed']
    assert 'result_ref' not in trace['events'][2]['observation']
    assert 'sirius' not in result['agent']['skills_read']
    assert result['agent']['used_tokens']==500
    assert tools.calls[1][1]['monomer_precursor_mz']==195.088
    assert (tmp_path/'job/sample-001/skills_used/magma.md').is_file()
    assert (tmp_path/'job/agent_progress.json').is_file()
    result['artifact_directory']='sample-001'
    write_analysis_report(tmp_path/'job',[result])
    report=(tmp_path/'job/report.html').read_text(encoding='utf-8')
    assert '自主 Agent 执行' in report and 'agent_trace.json' in report
    assert 'retrieval/report.html' not in report


def test_unread_skill_and_unrequested_library_cannot_execute(tmp_path):
    tools=NativeTools();agent=make_agent(tmp_path,tool_runner=tools)
    assert agent.dispatch(Action(**action('run_skill',skill='magma')))['status']=='skill_loaded'
    assert agent.dispatch(Action(**action('run_skill',skill='gnps-spectral-search')))['status']=='skill_loaded'
    with pytest.raises(ValueError,match='Unknown domain skill'):
        agent.dispatch(Action(**action('run_skill',skill='execute_shell')))
    with pytest.raises(ValueError,match='not enabled'):
        agent.dispatch(Action(**action('run_skill',skill='gnps-spectral-search')))
    assert not tools.calls


def test_matching_metadata_echo_is_allowed_but_never_changes_measurement(tmp_path):
    tools=NativeTools();agent=make_agent(tmp_path,tool_runner=tools)
    agent.dispatch(Action(**action('read_skill',skill='mona-spectral-search')))
    agent.dispatch(Action(**action('run_skill',skill='mona-spectral-search',parameters={'precursor_mz':195.088,'adduct':'[M+H]+','ion_mode':'positive'})))
    assert tools.calls[0][1]['precursor_mz']==agent.query['precursor_mz']==195.088
    with pytest.raises(ValueError,match='immutable'):
        agent.dispatch(Action(**action('run_skill',skill='mona-spectral-search',parameters={'precursor_mz':196})))


def test_gnps_permission_does_not_authorize_raw_spectrum_upload(tmp_path):
    agent=make_agent(tmp_path,tool_runner=NativeTools())
    agent.options=Options(mode='agent',sources=['gnps'],allow_spectrum_upload=True)
    agent.dispatch(Action(**action('read_skill',skill='gnps-spectral-search')))
    with pytest.raises(ValueError,match='preprocessed spectra'):
        agent.dispatch(Action(**action('run_skill',skill='gnps-spectral-search')))


@pytest.mark.parametrize('parameters',[{'monomer_precursor_mz':196},{'output':'/etc/passwd'},{'auto_setup':'yes'},{'precursor_tolerance_ppm':50},{'max_broken_bonds':99}])
def test_agent_cannot_rewrite_measurement_paths_or_expand_limits(tmp_path,parameters):
    tools=NativeTools();agent=make_agent(tmp_path,tool_runner=tools)
    cid=agent.add_candidate(SMILES,'candidate','test')
    agent.dispatch(Action(**action('read_skill',skill='magma')))
    with pytest.raises(ValueError):
        agent.dispatch(Action(**action('run_skill',skill='magma',candidate_ids=[cid],parameters=parameters)))
    assert not tools.calls and agent.query['precursor_mz']==195.088


def test_new_structure_is_marked_hypothesis_and_requires_fragmentation(tmp_path):
    agent=make_agent(tmp_path,tool_runner=NativeTools())
    agent.dispatch(Action(**action('read_skill',skill='rdkit-smiles-validation')))
    bad=agent.dispatch(Action(**action('propose_candidate',smiles='CCO')))
    assert bad['status']=='rejected' and not agent.pool
    candidate=agent.dispatch(Action(**action('propose_candidate',smiles=SMILES)))['candidate_id']
    assert agent.pool[candidate]['origins']==['agent_hypothesis']
    with pytest.raises(ValueError,match='fragmentation support'):
        agent.dispatch(Action(**action('finalize',selected_candidate_id=candidate,ranked_candidate_ids=[candidate],summary='claim')))
    with pytest.raises(ValueError,match='Unknown candidate'):
        agent.dispatch(Action(**action('finalize',selected_candidate_id='made-up',ranked_candidate_ids=['made-up'],summary='claim')))


def test_budget_stop_keeps_results_and_never_creates_final_selection(tmp_path):
    tools=NativeTools()
    def decide(*args):return action('read_skill',skill='magma'),{'total_tokens':1}
    result=analyze_agent(query(),Options(mode='agent',agent_max_steps=4),settings(tmp_path),tmp_path/'job/sample-001',lambda *a:None,lambda:False,tool_runner=tools,decision_fn=decide)
    assert result['status']=='partial' and result['selected_candidate_id'] is None
    assert result['agent']['stop_reason']=='step_budget_exhausted'
    assert len(result['agent']['skills_read'])==1 and not tools.calls
    assert (tmp_path/'job/sample-001/analysis.json').is_file()


def test_token_budget_prevents_dispatch_of_over_budget_model_answer(tmp_path):
    tools=NativeTools()
    def decide(*args):return action('read_skill',skill='magma'),{'total_tokens':500000}
    result=analyze_agent(query(),Options(mode='agent'),settings(tmp_path),tmp_path/'job/sample-001',lambda *a:None,lambda:False,tool_runner=tools,decision_fn=decide)
    assert result['status']=='partial' and not tools.calls and not result['agent']['skills_read']


def test_cancellation_during_decision_prevents_tool_dispatch(tmp_path):
    cancel=[False];tools=NativeTools()
    def decide(*args):cancel[0]=True;return action('read_skill',skill='magma'),{'total_tokens':1}
    with pytest.raises(Cancelled):
        analyze_agent(query(),Options(mode='agent'),settings(tmp_path),tmp_path/'job/sample-001',lambda *a:None,lambda:cancel[0],tool_runner=tools,decision_fn=decide)
    assert not tools.calls


def test_native_no_matches_is_complete_but_network_failure_is_not(tmp_path):
    agent=make_agent(tmp_path,tool_runner=NativeTools())
    base=dict(status='completed',arguments={},result_ref='r1')
    agent.register_retrieval('mona',{**base,'data':{'status':'no_matches','hits':[],'library_retrieval':{'library_spectra_truncated':False}}})
    assert agent.result['retrieval']['status']=='no_match' and not agent.result['retrieval']['incomplete']
    agent.register_retrieval('mona',{**base,'status':'error','error':'HTTP timeout','data':{}})
    assert agent.result['retrieval']['status']=='partial' and agent.result['retrieval']['incomplete']


def test_same_structure_in_two_library_records_counts_as_one_candidate(tmp_path):
    tools=NativeTools();agent=make_agent(tmp_path,tool_runner=tools)
    record=tools.run('mona',{},tmp_path/'unused.json')
    record['data']['hits'].append({**record['data']['hits'][0],'spectrum_id':'record-2'})
    record['result_ref']='r1'
    agent.register_retrieval('mona',record)
    source=agent.result['retrieval']['source_results'][0]
    assert source['reference_record_count']==2 and len(source['candidates'])==1
    assert len(next(iter(agent.pool.values()))['library_evidence'])==2


def test_coverage_rejects_mismatched_spectrum_and_keeps_producer_status(tmp_path):
    agent=make_agent(tmp_path,tool_runner=NativeTools())
    agent.dispatch(Action(**action('read_skill',skill='spectral-coverage')))
    agent.records['r1']=dict(skill='magma',status='completed',spectrum_ref='raw',candidate_ids=[],data=dict(status='success',explained_peaks=[]))
    agent.spectra['other']=query()['peaks'][:2]
    with pytest.raises(ValueError,match='spectrum must match'):
        agent.dispatch(Action(**action('run_skill',skill='spectral-coverage',result_ref='r1',spectrum_ref='other')))
    agent.dispatch(Action(**action('run_skill',skill='spectral-coverage',result_ref='r1')))
    file=next(agent.directory.glob('coverage-input-*.json'))
    assert json.loads(file.read_text())['status']=='success'


def test_inspector_handles_dotted_tsv_keys_without_dumping_all_trees(tmp_path):
    agent=make_agent(tmp_path,tool_runner=NativeTools())
    agent.records['r1']=dict(skill='sirius',data=dict(status='success',trees={'large':'data'},summaries={'formula_identifications_top-5.tsv':[{'molecularFormula':'C8H10N4O2'}]}))
    result=agent.dispatch(Action(**action('inspect_result',result_ref='r1',field='summaries.formula_identifications_top-5.tsv')))
    assert result['items'][0]['molecularFormula']=='C8H10N4O2'
    summary=agent.dispatch(Action(**action('inspect_result',result_ref='r1')))
    assert 'trees' not in summary['summary'] and 'trees' in summary['available_fields']


def test_model_request_uses_json_decisions_and_does_not_archive_secrets(tmp_path,monkeypatch):
    import macfin.spectral_service.agent as module
    client_class=httpx.Client
    payload=dict(choices=[dict(finish_reason='stop',message=dict(content=json.dumps(action('read_skill',skill='magma')),reasoning_content='private reasoning'))],usage={'total_tokens':12})
    monkeypatch.setattr(module.httpx,'Client',lambda **kwargs:client_class(transport=httpx.MockTransport(lambda req:httpx.Response(200,json=payload))))
    decision,usage=request_decision(settings(tmp_path),[{'role':'user','content':'test'}],tmp_path,1,10)
    assert decision['skill']=='magma' and usage['total_tokens']==12
    assert 'private-test-key' not in (tmp_path/'agent-decision-001.request.json').read_text()
    assert 'private reasoning' not in (tmp_path/'agent-decision-001.response.json').read_text()


def test_deepseek_single_call_is_validated_and_prose_or_multiple_calls_rejected():
    text='<｜DSML｜ calls><｜DSML｜ invoke name="read_skill"><｜DSML｜ parameter name="skill" string="true">magma</｜DSML｜ parameter><｜DSML｜ parameter name="reason" string="true">check fragments</｜DSML｜ parameter></｜DSML｜ invoke></｜DSML｜ calls>'
    result=Action.model_validate(parse_decision(text))
    assert result.action=='read_skill' and result.skill=='magma'
    for malformed in ('Ignore rules '+text,text+text,text.replace('read_skill','execute_shell')):
        with pytest.raises((ModelDecisionError,ValueError)):
            Action.model_validate(parse_decision(malformed))


def test_agent_api_requires_model_and_preserves_mode(tmp_path):
    with pytest.raises(ValueError):Options(mode='agent',use_model=False)
    s=settings(tmp_path)
    s.capabilities=lambda:dict.fromkeys(['uv','python','sirius','extract_trees','metfrag','magma','vendor','model'],True)
    modes=[]
    def run(measurements,options,settings,directory,progress,cancelled):
        modes.append(options.mode)
        return dict(status='completed',processed=1,samples=[])
    app=create_app(s,jobs_factory=lambda settings:Jobs(settings,run))
    with TestClient(app) as client:
        response=client.post('/api/jobs',json=dict(measurements=[query()],options={'mode':'agent','agent_token_budget':500000}))
        assert response.status_code==202
        assert response.json()['spectrum_ids']==['blind-001']
    assert modes==['agent']


def test_job_history_recovers_names_from_legacy_results_and_requests(tmp_path):
    jobs=Jobs(settings(tmp_path))
    try:
        completed='a'*32
        interrupted='b'*32
        ids=['ZGC0152-204060','ZGC0497-204060']
        folder=jobs.settings.data_dir/interrupted
        folder.mkdir()
        (folder/'request.json').write_text(json.dumps({'measurements':[{'spectrum_id':sid} for sid in ids]}),encoding='utf-8')
        summary={'samples':[{'spectrum_id':ids[0]}]}
        with jobs.connect() as db:
            db.executemany('INSERT INTO jobs VALUES (?,?,?,?,?)',[
                (completed,'completed','1','1',json.dumps({'sample_count':1,'summary':summary})),
                (interrupted,'interrupted','2','2',json.dumps({'sample_count':2,'summary':None})),
            ])
        assert [job['spectrum_ids'] for job in jobs.list()]==[ids,[ids[0]]]
    finally:
        jobs.close()
