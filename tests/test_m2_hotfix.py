import pytest
import yaml

from tests.session_driver import make
from megumi_studio.registry import load
from megumi.replay.bundle import import_bundle, replay_bundle
from megumi.runtime.files import read_folder
from megumi_studio.services.simulate import parse
from megumi_studio.services.lint import lint


@pytest.fixture
def lab(tmp_path):
    path=tmp_path/'signal_lab'
    path.mkdir()
    (path/'world.yaml').write_text("""rounds: 1
actors:
  sender: {budget: {cash: 0, slot: 2}}
  receiver: {budget: {cash: 0, slot: 0}, actions: [idle]}
actions:
  - {id: announce, signal: 1, cost: {slot: 1}}
  - {id: deny, signal: 0, cost: {slot: 1}}
  - {id: pay, signal: 0, cost: {cash: 1}}
edges: [{source: sender, target: receiver, detection: 1}]
noise: [1, 1, 1]
controls: {visibility: 1, verification: 0, audit: 0}
""",encoding='utf8')
    return path


def test_heterogeneous_signals_and_replay(lab):
    env=make(lab,'sender')
    env.reset()
    env.step(('announce','deny'))
    record=env.game.line.history[0]
    assert record.budgets[0].values==(0,0)
    for event,truth in zip(record.events[0],[1,0],strict=True):
        key=(0,1,event.event_idx)
        assert record.channel_trace[key]==(truth,)*4
        assert record.event_observations[key]==truth
    replay_bundle(import_bundle(env.replay()),env.bindings,config_hash=env.digest)


def test_real_menu_lint_and_compact_ui(lab):
    (lab/'ui.yaml').write_text('layout_preset: chat_feed\nnarrative: {background: sample}\n',encoding='utf8')
    d=read_folder(lab,'local')
    s,u=parse(d['scenario'],d['ui'])
    assert u.narrative.background=='sample'
    report=lint(s,u,paths=2)
    assert report['dead_actions']==[dict(actor='sender',action='pay',locked=1.)]


@pytest.mark.parametrize('key',['joint_det_corr','meta_fp','source_attrition','open_exit','time_weight'])
def test_inert_condition_refused(lab,key):
    path=lab/'world.yaml'
    data=yaml.safe_load(path.read_text('utf8'))
    data['theory']={key:True if key=='open_exit' else .5}
    path.write_text(yaml.safe_dump(data),'utf8')
    with pytest.raises(ValueError,match='theory.'+key):
        load(lab)
