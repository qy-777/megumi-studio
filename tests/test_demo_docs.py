from pathlib import Path
from megumi_studio.services.simulate import ROOT,simulate,load,parse

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_tutorial():
    article=(REPO_ROOT/'docs/blog_megumi_rashomon.md').read_text(encoding='utf8')
    snippet=article.split('```yaml\n')[1].split('```')[0]
    assert len(snippet.splitlines())==30
    example=parse(snippet,(ROOT/'megumi_prototype/ui.yaml').read_text(encoding='utf8'))
    assert simulate(*example,50).topology.rounds==6


def test_story_claims():
    b=simulate(*load(ROOT/'megumi_prototype'))
    check=b.presets['verification']
    assert check['1']['violation'].mean==0<check['0']['violation'].mean
    assert check['1']['score'].mean<check['0']['score'].mean
    visible=b.presets['visibility']['1']['score']
    assert visible.cvar10<0<visible.mean
    h=simulate(*load(ROOT/'hierarchy_report'))
    high=h.presets['audit']['1']
    assert high['alert'].mean>h.stats['alert'].mean
    assert high['violation'].mean<h.stats['violation'].mean
