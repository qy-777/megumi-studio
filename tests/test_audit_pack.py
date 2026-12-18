import sys
import subprocess


def test_audit_pack(tmp_path):
    path=tmp_path/'audit_pack.md'
    subprocess.run([sys.executable,'-m','megumi_studio.tools.audit_pack','--output',str(path)],check=True)
    data=path.read_text('utf8')
    assert path.stat().st_size<=30000
    assert 'Frozen directories: CLEAN' in data and 'class SolverSeat' in data
    assert 'test_mixed_private_retry|PASSED' in data and '## git diff --stat' in data
