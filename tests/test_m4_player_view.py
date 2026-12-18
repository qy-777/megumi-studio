"""Physical cross-checks for author packaging and private presentation."""
import io
import zipfile

import pytest
import yaml
from megumi.replay.bundle import history_fingerprint, import_bundle, replay_bundle
from megumi.runtime.session import Session
from megumi.policies.seats import ScriptSeat
from megumi.runtime.files import read_folder
from megumi_studio.registry import ROOT, compile_docs, load
from tests.test_single_mod import client
from tests.test_flagship import advance, begin


def compressed(root):
    buffer=io.BytesIO()
    with zipfile.ZipFile(buffer,'w') as archive:
        for path in root.rglob('*.yaml'):
            archive.write(path,path.relative_to(root))
    return buffer.getvalue()


@pytest.mark.parametrize('name',['afterglow','council_1627'])
def test_module_archive_flat_and_skin_replay_same_physics(name,tmp_path):
    docs=read_folder(ROOT/name,'test')
    s,b,ops,digest=compile_docs(docs)
    game=Session(b,{i:ScriptSeat() for i in b.actors},20261215,ops)
    list(game.events(auto=True))
    assert game.state=='FINISHED'
    bundle=game.report(name,digest)['bundle']
    packed=tmp_path/'packed.zip'
    packed.write_bytes(compressed(ROOT/name))
    cases=[packed]
    for layout in ('classic','chat_feed','desk_panel'):
        ui=yaml.safe_load(docs['ui'])
        ui['protocol']={'layout_preset':layout,'theme':{'accent':'#aa0022'}}
        if layout=='classic':
            del ui['stage']
        ui['title']='other name'
        target=tmp_path/(layout+'.yaml')
        target.write_text(yaml.safe_dump({**yaml.safe_load(docs['scenario']),'ui':ui},
                          allow_unicode=True,sort_keys=False),encoding='utf8')
        cases.append(target)
    for target in cases:
        other,bindings,_,cfg=load(target)
        assert other==s and bindings.meta['physics_hash']==b.meta['physics_hash']
        other_game=Session(bindings,{i:ScriptSeat() for i in bindings.actors},20261215,ops)
        list(other_game.events(auto=True))
        other_bundle=other_game.report(name,cfg)['bundle']
        assert other_bundle['actions']==bundle['actions']
        if target==packed:
            assert cfg==digest
        else:
            # Installation integrity and identical physical histories are distinct.
            assert cfg!=digest
            with pytest.raises(ValueError):
                replay_bundle(import_bundle(bundle),bindings,config_hash=cfg)
        replay=replay_bundle(import_bundle(other_bundle),bindings,config_hash=cfg)
        assert history_fingerprint(replay)==bundle['fingerprint']
    changed=tmp_path/'changed.yaml'
    changed.write_text(docs['scenario'].replace('rounds: '+str(s.rounds),'rounds: '+str(s.rounds+1)),encoding='utf8')
    _,bindings,_,cfg=load(changed)
    assert cfg!=digest
    with pytest.raises(ValueError):
        replay_bundle(import_bundle(bundle),bindings,config_hash=cfg)


def test_module_sources_and_reference_diagnostics(tmp_path):
    parts=tmp_path/'parts'
    parts.mkdir()
    world=tmp_path/'world.yaml'
    part=parts/'actor.yaml'
    world.write_text('rounds: 1\nmodules: [parts/actor.yaml]\n',encoding='utf8')
    for body,needle in [
        ('actors: {p: {budget: -1}}',r'parts/actor.yaml: actors.p.budget'),
        ('rounds: 1','parts/actor.yaml'),
        ('definitions: {a: 1}\nactors: {p: {budget: {$ref: b}}}',r'parts/actor.yaml: actors.p.budget invalid'),
        ('modules: [parts/actor.yaml]','nested modules')]:
        part.write_text(body,encoding='utf8')
        with pytest.raises(ValueError,match=needle):
            load(tmp_path)
    world.write_text('modules: [parts/../world.yaml]',encoding='utf8')
    with pytest.raises(ValueError,match='expected parts'):
        load(tmp_path)


def test_event_projection_and_receipt_noninterference(client):
    def play(action):
        sid=begin(client,story=True)
        advance(client,sid)
        return advance(client,sid,{0:[action]},command='auto')['info']
    a=play('credit')
    b=play('pledge')
    assert a['previous']!=b['previous']
    assert a['events']==b['events'] and a['events']
    assert len({e['id'] for e in a['events']})==len(a['events'])
    assert all([e['turn'],e['sender'],e['symbol']]==obs for e,obs in zip(a['events'],a['observations'],strict=True))
    assert any(e['symbol']=='⊥' for e in a['events'])
    assert all(not {'text','status','action_id','truth','event_idx'}&e.keys() for e in a['events'])


def test_module_web_import_and_protocol(client):
    from megumi_studio.server import worlds
    installed=worlds.import_package('panel.zip',compressed(ROOT/'council_1627'))
    assert installed['ui']['protocol']['layout_preset']=='desk_panel'
    assert compile_docs(worlds.read('panel'))[-1]==load('council_1627')[-1]


def test_protocol_conflict_rejected(tmp_path):
    (tmp_path/'world.yaml').write_text('rounds: 1\nactors: {a: {budget: 1}}',encoding='utf8')
    (tmp_path/'ui.yaml').write_text('layout_preset: classic\nprotocol: {layout_preset: desk_panel}',encoding='utf8')
    with pytest.raises(ValueError,match='duplicate protocol'):
        load(tmp_path)


def test_dual_signal_same_sender_and_actual_cost(client):
    from pathlib import Path
    from megumi_studio.server import worlds
    fixture=Path(__file__).resolve().parents[1]/'vendor'/'communication.yaml'
    worlds.import_package('dual_signal.yaml',fixture.read_bytes())
    sid=begin(client,template='dual_signal',seats={0:'human',1:'human',2:'script',3:'script'})
    wait=advance(client,sid)
    assert wait['info']['actor']==0
    bundle=next(x for x in wait['legal'] if set(x)=={'release','ferry'})
    order=wait['info']['resource_names']
    assert sum(wait['costs'][a][order.index('oil')] for a in bundle)==3
    assert not any(set(x)=={'release','seal'} for x in wait['legal'])
    wait=advance(client,sid,{0:bundle})
    assert wait['info']['actor']==1 and wait['info']['events']==[]
    advance(client,sid,{1:['idle']})
    wait=advance(client,sid)
    wait=advance(client,sid,{0:['idle']})
    pair=[e for e in wait['info']['events'] if e['sender']==0]
    assert len(pair)==2 and pair[0]['id']!=pair[1]['id']
    assert [e['symbol'] for e in pair]==[v for _,i,v in wait['info']['observations'] if i==0]
    assert all(e['route']=='hall' for e in pair)


def test_protocol_export_roundtrip(client):
    from megumi_studio.server import worlds
    exported=worlds.package('council_1627')
    with zipfile.ZipFile(io.BytesIO(exported)) as mod:
        assert yaml.safe_load(mod.read('ui/protocol.yaml'))['layout_preset']=='desk_panel'
    flat=worlds.read('council_1627')
    assert 'modules' not in yaml.safe_load(flat['ui'])
    assert 'modules' not in yaml.safe_load(flat['scenario'])


@pytest.mark.parametrize('slot,why',[
    ({'poses':{'zhou':{'signed':{'1':'leak.webp'}}}},'owner-visible'),
    ({'backgrounds':{99:'later.webp'}},'invalid time'),
    ({'reactions':{'zhou':{'87':'wrong.jpg'}}},'invalid stage.reactions'),
    ({'backgrounds':{1:'../hidden.jpg'}},'backgrounds'),
])
def test_asset_slots_reject_hidden_state_and_invalid_assets(slot,why):
    from megumi.runtime.loader import parse
    docs=read_folder(ROOT/'afterglow','test')
    ui=yaml.safe_load(docs['ui'])
    ui['stage'].update(slot)
    with pytest.raises(ValueError,match=why):
        parse(docs['scenario'],yaml.safe_dump(ui,allow_unicode=True,sort_keys=False))


def test_asset_slots_do_not_participate_in_replay():
    docs=read_folder(ROOT/'afterglow','test')
    _,b,ops,digest=compile_docs(docs)
    game=Session(b,{i:ScriptSeat() for i in b.actors},20261215,ops)
    list(game.events(auto=True))
    bundle=game.report('afterglow',digest)['bundle']
    ui=yaml.safe_load(docs['ui'])
    del ui['stage']['backgrounds'],ui['stage']['poses'],ui['stage']['reactions']
    forms=dict(docs,ui=yaml.safe_dump(ui,allow_unicode=True,sort_keys=False))
    _,bare,_,cfg=compile_docs(forms)
    assert cfg==digest
    h=replay_bundle(import_bundle(bundle),bare,config_hash=cfg)
    assert history_fingerprint(h)==bundle['fingerprint']
