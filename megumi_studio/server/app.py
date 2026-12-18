"""Local HTTP API for MEGUMI Studio. No PyWebView bridge is required or used."""
from collections import OrderedDict
import asyncio
import base64
import secrets
from typing import Literal

import yaml
from megumi.runtime.files import DOCUMENT_LIMIT
from fastapi import FastAPI, HTTPException, Request as HTTPRequest, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import Field

from megumi_studio.desktop import paths
from . import storage, worlds
from .play import AIConfig, Step, SessionRef, Session, register, access
from megumi.schemas import Model, Key, SimulationBundle, Controls
from megumi_studio.services.linter import lint
from megumi_studio.services.policies import BestResponsePolicy, EquilibriumReference
from megumi_studio.services.simulate import parse, simulate

from megumi.runtime import adapter as engine_adapter
from megumi.kernel import sandbox as engine_sandbox
from megumi.kernel.guards import format_diagnostics
from megumi.schemas.ui_schema import (ACTION_TAGS, DEFAULT_PROTOCOL, EXAMPLES,
                              LAYOUT_PRESETS, REQUIRED_FIELDS, THEME_KEYS,
                              validate_ui_protocol)

app = FastAPI()

# Public-network sandbox switch: MEGUMI_SANDBOX_MODE=1 at service start.
sandbox_mode: bool = engine_sandbox.configure_from_env()


@app.exception_handler(engine_sandbox.SandboxLimitError)
async def sandbox_error(_request, exc: engine_sandbox.SandboxLimitError):
    return JSONResponse(status_code=exc.status, content={'detail': exc.detail})


_libraries=OrderedDict()


@app.middleware('http')
async def sandbox_deadline(request, call_next):
    if not engine_sandbox.effective(sandbox_mode):
        return await call_next(request)
    transfer=request.url.path in ('/api/worlds/import','/api/worlds/export','/api/worlds/identity')
    if request.url.path.startswith('/mods/') or (not transfer and request.method=='POST' and
            request.url.path.startswith(('/api/worlds/', '/api/ai-presets','/api/llm/'))):
        return JSONResponse({'detail':'local only'},403)
    import time
    engine_sandbox.deadline.set(time.monotonic()+engine_sandbox.LIMITS.request_timeout_s)
    token=request.cookies.get('megumi_mods')
    fresh=request.url.path in ('/api/worlds/import','/api/seats/save') and token not in _libraries
    if fresh:
        token=secrets.token_urlsafe(24)
        _libraries[token]=({}, {})
        if len(_libraries)>32:
            _libraries.popitem(last=False)
    library,saves=_libraries.get(token,(None,None))
    scope=worlds.temporary_library.set(library)
    save_scope=storage.temporary_saves.set(saves)
    try:
        response=await asyncio.wait_for(
            call_next(request), timeout=engine_sandbox.LIMITS.request_timeout_s)
        if fresh:
            response.set_cookie('megumi_mods',token,httponly=True,samesite='strict')
        return response
    except asyncio.TimeoutError:
        return JSONResponse(status_code=400, content={'detail': dict(
            code='sandbox_request_timeout', sandbox=True, status=400,
            message='request exceeded the sandbox deadline',
            field_path='request.timeout_s',
            violated_invariant='wall clock <= request_timeout_s',
            expected_example={'paths': 32})})

    finally:
        worlds.temporary_library.reset(scope)
        storage.temporary_saves.reset(save_scope)

def sandbox_limits(**limits):
    try:
        return engine_sandbox.enforce_limits(sandbox_mode=sandbox_mode, **limits)
    except engine_sandbox.SandboxLimitError as exc:
        raise HTTPException(exc.status, exc.detail) from exc


def _world_docs(req):
    entry = worlds.read(req.template) if not (req.scenario and req.ui) else None
    entry = entry or {}
    return dict(scenario=req.scenario or entry.get('scenario', ''),
                ui=req.ui or entry.get('ui', ''),
                manifest=entry.get('manifest', {}), folder=entry.get('path'))

class Request(Model):
    template: Key = 'saekano_shuraba'
    scenario: str | None = Field(default=None, max_length=DOCUMENT_LIMIT)
    ui: str | None = Field(default=None, max_length=DOCUMENT_LIMIT)
    overrides: dict[str, float] = Field(default_factory=dict)
    settings: dict[str,float] = Field(default_factory=dict)
    paths: int = Field(default=1024, ge=10, le=8192)
    seed: int = Field(default=20261215, ge=0, le=2**32-1)


@app.get('/api/health')
def health():
    return dict(status='ok', static=dist.is_dir(), worlds=len(worlds.listing()),
                sandbox=sandbox_mode, limits=(dict(
                    max_turns=engine_sandbox.LIMITS.max_turns,
                    max_episodes=engine_sandbox.LIMITS.max_episodes,
                    max_solver_iters=engine_sandbox.LIMITS.max_solver_iters,
                    request_timeout_s=engine_sandbox.LIMITS.request_timeout_s)
                    if sandbox_mode else None))


@app.get('/api/templates')
def templates():
    return worlds.listing()


def checked(req):
    docs = []
    for key in ('scenario', 'ui'):
        raw = getattr(req, key)
        if raw is None:
            entry = worlds.read(req.template)
            if entry is None:
                raise HTTPException(422, 'Unknown template')
            raw = entry[key]
        try:
            list(yaml.parse(raw))
        except (yaml.YAMLError, RecursionError) as exc:
            raise HTTPException(422, f'{key}.yaml: {exc}') from exc
        docs.append(raw)
    try:
        s, u = parse(*docs)
        if engine_sandbox.effective(sandbox_mode):
            engine_sandbox.enforce_shape(s)
        from megumi.runtime.world import tune
        s=tune(s,u,req.settings)
        Controls.model_validate({**s.controls.model_dump(), **req.overrides})
        return s, u
    except (ValueError, yaml.YAMLError, RecursionError, TypeError, OverflowError) as exc:
        raise HTTPException(422, str(exc)) from exc


def effective(req):
    s, u = checked(req)
    s.controls = Controls.model_validate({**s.controls.model_dump(), **req.overrides})
    return s, u


@app.post('/api/worlds/identity')
def world_identity(req: Request):
    ctx=_replay_context(world_id=req.template,settings=req.settings,overrides=req.overrides)
    b=ctx['bindings']
    return dict(physics=b.meta['physics_hash'],identities=[str(i) for i in b.meta['stable_ids']])


@app.post('/api/validate')
def validate(req: Request):
    s,u=effective(req)
    from megumi.runtime.capabilities import wiring
    rejected={k:v for k,v in wiring(s).items() if v['status']=='UNSUPPORTED'}
    if rejected:
        raise HTTPException(422,dict(wiring=rejected))
    return {'valid': True}


def _engine_ctx(req):
    """Resolve (scenario, manifest, folder) for engine-backed worlds."""
    s, _ = checked(req)
    entry = worlds.read(req.template) if not (req.scenario and req.ui) else None
    manifest = (entry or {}).get('manifest', {})
    folder = (entry or {}).get('path')
    engine_sandbox.assert_no_external_code(folder, sandbox_mode=sandbox_mode)
    from megumi.runtime.world import apply_overrides as apply
    apply(s,req.overrides)
    return s, manifest, folder


@app.post('/api/simulate', response_model=SimulationBundle)
def simulation(req: Request):
    s0, manifest, folder = _engine_ctx(req)
    sandbox_limits(turns=s0.rounds, episodes=req.paths)
    from megumi.runtime.capabilities import static_batch
    from megumi.runtime.world import require_supported
    from megumi.runtime.loader import compile_docs
    from megumi.kernel.sandbox import call_with_timeout
    try:
        require_supported(s0)
        if static_batch(s0,manifest):
            return simulate(s0,checked(req)[1],req.paths,req.seed)
        from megumi.runtime.bridge import engine_summary
        report=call_with_timeout(engine_summary,s0,manifest,folder,seed=req.seed,paths=req.paths,
                                 sandbox=sandbox_mode,sandbox_mode=sandbox_mode)
        if report['contract']['violations']:
            raise HTTPException(422,report['contract'])
        return JSONResponse(dict(engine=report))
    except engine_sandbox.SandboxLimitError as exc:
        raise HTTPException(exc.status, exc.detail) from exc
    except (ValueError, ImportError, TypeError, AttributeError, OSError) as exc:
        raise HTTPException(422, str(exc)) from exc


class CounterfactualRequest(Request):
    from_step: int = Field(default=0, ge=0, le=24)
    interventions: list[dict] = Field(default_factory=list)
    actor: str | None = None


@app.post('/api/engine/counterfactual')
def engine_counterfactual(req: CounterfactualRequest):
    """Replay a custom Mod from a step under do() operators (native CRN)."""
    try:
        from megumi.runtime.bridge import engine_counterfactual as run_cf
        s, manifest, folder = _engine_ctx(req)
        sandbox_limits(turns=s.rounds, episodes=req.paths if "paths" in req.model_fields_set else 1)
        if not engine_adapter.has_custom_engine(manifest) and not req.interventions:
            raise HTTPException(422, 'world declares no engine semantics')
        hooks = engine_adapter.load_hooks(folder, sandbox=sandbox_mode)
        ops = (engine_adapter._parse_interventions(req.interventions, hooks,
                                                  sandbox=sandbox_mode).ops
               if req.interventions else ())
        return run_cf(s, manifest, folder, seed=req.seed,
                      from_step=req.from_step, interventions=ops, actor=req.actor,
                      sandbox=sandbox_mode)
    except HTTPException:
        raise
    except engine_sandbox.SandboxLimitError as exc:
        raise HTTPException(exc.status, exc.detail) from exc
    except (ValueError, ImportError, TypeError, AttributeError, OSError) as exc:
        raise HTTPException(422, f'engine counterfactual: {exc}') from exc


class Start(Request, AIConfig):
    human_role: Key
    ai_roles: list[Key] | dict[Key, AIConfig] = Field(default_factory=list)


class Solve(Request):
    target_role: Key


class EquilibriumRequest(Request):
    iterations: int = Field(default=200, ge=2, le=2000)


class Branch(SessionRef):
    round: int = Field(ge=0, le=24)


class LintRequest(Request):
    paths: int = Field(default=256, ge=32, le=1024)
    contract_check: bool = False
    format: Literal['json', 'llm_fix'] = 'json'
    ui_protocol: dict | None = None


class ExportRequest(Request):
    name: Key = 'my_world'
    format: Literal['megumi','zip','yaml'] = 'megumi'


class SaveRequest(Model):
    name: Key = 'my_world'
    scenario: str | None = Field(default=None, max_length=DOCUMENT_LIMIT)
    ui: str | None = Field(default=None, max_length=DOCUMENT_LIMIT)
    assets: list[dict] | dict = Field(default_factory=list)


class PresetUpdate(Model):
    id: Key
    label: str | None = None
    base_url: str | None = None
    model: str | None = None
    api_key: str | None = None


def configured(req, role):
    s, u = effective(req)
    from megumi.runtime.capabilities import static_batch
    if not static_batch(s,_world_docs(req)['manifest']):
        raise HTTPException(422,'This world requires /api/seats with an explicit seat roster')
    if role not in s.actors:
        raise HTTPException(422, '未知角色')
    return s, u


@app.post('/api/play/start')
def start(req: Start):
    s, u = configured(req, req.human_role)
    sandbox_limits(turns=s.rounds, episodes=1)
    if engine_sandbox.effective(sandbox_mode) and req.ai_roles:
        raise HTTPException(403,'local AI only')
    if set(req.ai_roles) - s.actors.keys() or req.human_role in req.ai_roles:
        raise HTTPException(422, '只能指定其他角色为 NPC')
    seed = req.seed if 'seed' in req.model_fields_set else secrets.randbits(32)
    entry = worlds.read(req.template)
    session = Session(s, u, req.human_role, seed, req.ai_roles, req)
    session.scenario_yaml = req.scenario or (entry or {}).get('scenario', '')
    session.ui_yaml = req.ui or (entry or {}).get('ui', '')
    return register(session)


@app.post('/api/play/step')
def step(req: Step):
    return access(req)


@app.post('/api/play/reveal')
def reveal(req: SessionRef):
    return access(req)


@app.post('/api/play/branch')
def branch(req: Branch):
    from .play import sessions, registry, BranchSession
    if req.round < 1:
        raise HTTPException(422, '回合需为正整数')
    with registry:
        origin = sessions.get(req.session_id)
        if origin is None:
            raise HTTPException(404, '对局不存在或已过期')
        if not storage.session(req.session_id):
            raise HTTPException(404, '该对局没有可读取的快照')
    saved = storage.branch(req.session_id, req.round)
    if saved is None:
        raise HTTPException(404, '该回合没有快照')
    s, u = parse(saved['scenario'], saved['ui'])
    session = BranchSession(s, u, saved)
    return register(session)


@app.post('/api/solve/best_response')
def solve(req: Solve):
    s, _ = configured(req, req.target_role)
    sandbox_limits(turns=s.rounds, episodes=req.paths)
    return BestResponsePolicy.solve(s, req.target_role, req.seed, req.paths)


@app.post('/api/solve/equilibrium')
def solve_equilibrium(req: EquilibriumRequest):
    s, _ = effective(req)
    sandbox_limits(turns=s.rounds, episodes=req.paths, solver_iters=req.iterations)
    from megumi.runtime.capabilities import static_batch
    if not static_batch(s,_world_docs(req)['manifest']):
        raise HTTPException(422,'use explicit solver seats for this world')
    return EquilibriumReference.solve(s, req.seed, req.paths, req.iterations)


@app.post('/api/lint')
def world_lint(req: LintRequest):
    try:
        s, u = effective(req)
    except HTTPException as exc:
        if req.format != "llm_fix":
            raise
        detail=str(exc.detail)
        is_ui='ui.yaml' in detail or 'UITemplate' in detail or 'ui.' in detail
        return format_diagnostics(dict(violations=[dict(code="invalid_yaml_or_schema",
            file="ui.yaml" if is_ui else "scenario.yaml", field_path=detail.splitlines()[1] if len(detail.splitlines())>1 else "root",
            message=detail, violated_invariant="valid YAML and matching scenario/UI fields",
            expected_example={"roles":{"a":"A"}} if is_ui else {"rounds":4})]),"llm_fix")
    sandbox_limits(turns=s.rounds, episodes=req.paths)
    try:
        _, manifest, folder = _engine_ctx(req)
        result = lint(s, u, req.seed, req.paths, manifest=manifest, folder=folder)
    except ValueError as exc:
        if req.format != 'llm_fix':
            raise HTTPException(422,str(exc)) from exc
        return format_diagnostics(dict(violations=[dict(
            code='invalid_runtime',file='world.yaml',field_path='runtime',
            message=str(exc),violated_invariant=str(exc),expected_example={})]),'llm_fix')
    if req.contract_check or req.format == 'llm_fix':
        # Engine-level contract audit: probe every injectable slot AND execute
        # a short guarded run so custom hook outputs / do() operators are
        # checked, with locatable (module/function/t) diagnostics.
        try:
            from megumi.runtime.bridge import engine_contract
            s2, manifest, folder = _engine_ctx(req)
            audit = engine_contract(s2, manifest, folder, seed=req.seed,
                                    sandbox=sandbox_mode)
            result['contract'] = audit
            if audit['status'] == 'error':
                result['status'] = 'error'
        except engine_sandbox.SandboxLimitError as exc:
            result['contract'] = dict(status='error', checks=[], violations=[exc.detail])
            result['status'] = 'error'
        except (ValueError, ImportError, TypeError, AttributeError, OSError) as exc:
            result['contract'] = dict(status='error', checks=[],
                                      violations=[dict(code='resolution_error', message=str(exc))])
            result['status'] = 'error'
    if req.ui_protocol is not None:
        proto, violations = validate_ui_protocol(req.ui_protocol, strict=True)
        result['ui_protocol'] = proto.to_dict()
        result['ui_protocol_violations'] = violations
        if violations:
            result['status'] = 'error'
    if req.format == 'llm_fix':
        combined = dict(result)
        combined['violations'] = (list(result.get('violations') or [])
                                  + list(result.get('ui_protocol_violations') or []))
        return format_diagnostics(combined, 'llm_fix')
    return result


@app.get('/api/ui/schema')
def ui_schema():
    """The closed declarative UI vocabulary handed to LLM Mod generators."""
    return dict(layout_presets=list(LAYOUT_PRESETS), theme_keys=list(THEME_KEYS),
                action_tags=list(ACTION_TAGS), required_fields=list(REQUIRED_FIELDS),
                default=DEFAULT_PROTOCOL, examples=EXAMPLES,
                protocol_file='ui/protocol.yaml')


@app.get('/api/endings')
def endings(template: Key = 'saekano_shuraba'):
    entry = worlds.read(template)
    if entry is None:
        raise HTTPException(404, 'Unknown template')
    u = parse(entry['scenario'], entry['ui'])[1]
    keys = [e.title for e in (u.theatre.endings if u.theatre else [])]
    if u.theatre:
        keys.append(u.theatre.fallback)
    return dict(template=template, **storage.ending_progress(template, keys))


@app.get('/api/ai-presets')
def presets():
    return storage.ai_presets()


@app.post('/api/ai-presets')
def update_preset(req: PresetUpdate):
    if req.api_key:
        raise HTTPException(400, '密钥仅限单次请求')
    row = storage.put_ai_preset(req.id, label=req.label, base_url=req.base_url,
                                model=req.model, api_key=req.api_key)
    if row is None:
        raise HTTPException(404, '未知预设')
    return next(x for x in storage.ai_presets() if x['id'] == req.id)


class CloneRequest(Model):
    source_id: Key
    new_id: Key
    new_title: str = Field(min_length=1, max_length=120)


@app.get('/api/worlds/info')
def worlds_info():
    return dict(path=str(worlds.init().resolve()))


@app.get('/api/worlds/ui')
def worlds_ui(template: Key = 'saekano_shuraba'):
    """Declarative theme/labels plus the optional custom UI script for a world.

    The script is returned as text for the browser to evaluate in isolation;
    the server never executes it. Errors are surfaced as diagnostics so the
    Play view can fall back to the default interface.
    """
    return worlds.ui_config(template)


@app.post('/api/worlds/reload')
def worlds_reload():
    # Audit exactly the snapshot used to render the list. Paths stay server-side.
    entries = []
    result = worlds.scan(audit_entries=entries)
    # Re-resolve and re-audit any custom engine declarations after a hot reload.
    try:
        from .worlds import scan_contracts
        result['engine'] = scan_contracts(entries, sandbox=sandbox_mode)
    except (ValueError, ImportError, TypeError, AttributeError) as exc:
        result['engine'] = dict(worlds=[], errors=[dict(error=str(exc))])
    return result


@app.post('/api/worlds/clone')
def worlds_clone(req: CloneRequest):
    try:
        return worlds.clone(req.source_id, req.new_id, req.new_title)
    except FileExistsError as e:
        raise HTTPException(409, str(e)) from e
    except (OSError, ValueError, TypeError, yaml.YAMLError) as e:
        raise HTTPException(422, str(e)) from e


@app.post('/api/worlds/open_dir')
def worlds_open(request: HTTPRequest):
    return _open_local_folder(request,dict(**worlds_info(), opened=False))


def _open_local_folder(request,info):
    import os
    import subprocess
    import sys
    if (not getattr(app.state, 'desktop', False) or os.getenv('CI')
            or not request.client or request.client.host not in ('127.0.0.1', '::1')
            or request.headers.get('origin', str(request.base_url).rstrip('/')) != str(request.base_url).rstrip('/')):
        return info
    try:
        if sys.platform == 'win32':
            os.startfile(info['path'])
        elif sys.platform == 'darwin' or os.getenv('DISPLAY') or os.getenv('WAYLAND_DISPLAY'):
            subprocess.Popen(['open' if sys.platform == 'darwin' else 'xdg-open', info['path']])
        else:
            return info
        info['opened'] = True
    except OSError:
        info['opened'] = False
    return info


@app.get('/api/worlds')
def world_list():
    items = worlds.listing()
    return [{k: v for k, v in x.items() if k not in ('scenario', 'ui')} for x in items]


@app.post('/api/worlds/export')
def export(req: ExportRequest):
    scenario = req.scenario
    ui = req.ui
    source=worlds.read(req.template)
    name=req.name if 'name' in req.model_fields_set else req.template
    if source and source.get('single') and source['manifest'].get('hook_file'):
        raise HTTPException(422,'此世界依赖本地 Python，请手动保留 YAML 和钩子文件')
    if scenario is None or ui is None:
        if source is None:
            raise HTTPException(422, 'Unknown template')
        scenario = scenario or source['scenario']
        ui = ui or source['ui']
    try:
        if req.format=='yaml' or (req.format=='zip' and source and source.get('single')):
            data=worlds.portable(name,req.template,scenario,ui,req.format)
        else:
            protocol=source['manifest'].get('ui_protocol') if source else None
            data=worlds.package(name,scenario,ui,protocol=protocol)
    except (ValueError, yaml.YAMLError, RecursionError) as exc:
        raise HTTPException(422, str(exc)) from exc
    return Response(data, media_type='application/octet-stream',
                    headers={'Content-Disposition': f'attachment; filename="{name}.{req.format}"'})


@app.post('/api/worlds/save')
def save_world(req: SaveRequest):
    """Persist a Pro draft as a user Mod; official templates stay read-only."""
    scenario, ui = req.scenario, req.ui
    if scenario is None or ui is None:
        entry = worlds.read(req.name)
        if entry is None:
            raise HTTPException(422, '缺少 scenario.yaml / ui.yaml')
        scenario = scenario or entry['scenario']
        ui = ui or entry['ui']
    try:
        return worlds.save_world(req.name, scenario, ui, req.assets)
    except (ValueError, TypeError, UnicodeDecodeError, OSError) as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post('/api/worlds/import')
async def import_world(request: HTTPRequest):
    content_type = request.headers.get('content-type', '')
    # Bound the envelope before buffering compressed or base64 payloads.
    chunks=bytearray()
    async for chunk in request.stream():
        if len(chunks)+len(chunk)>worlds.MAX_PACKAGE*4//3+4096:
            raise HTTPException(413,'包大小超出限制')
        chunks.extend(chunk)
    if 'application/json' in content_type:
        import json
        try:
            body=json.loads(chunks)
        except (ValueError,RecursionError) as exc:
            raise HTTPException(422,'invalid JSON') from exc
        if not isinstance(body,dict):
            raise HTTPException(422,'invalid upload')
        try:
            data = base64.b64decode(body.get('content', ''), validate=True)
        except (ValueError, TypeError) as exc:
            raise HTTPException(422, 'content 需为 base64') from exc
        filename = body.get('filename', 'world.megumi')
    else:
        data = bytes(chunks)
        filename = request.headers.get('x-filename','world.yaml' if 'yaml' in content_type else 'world.megumi')
    try:
        entry = worlds.import_package(filename, data)
    except (ValueError, OSError, TypeError, RecursionError, OverflowError, yaml.YAMLError) as exc:
        raise HTTPException(422, str(exc)) from exc
    return dict(**entry, worlds=worlds.listing())


# --- Deterministic replay bundles, god's-eye telemetry, one-click what-if ----
class ReplayExportRequest(Request):
    episode_id: int = Field(default=0, ge=0, le=2**32-1)
    interventions: list[dict] = Field(default_factory=list)


class ReplayImportRequest(Model):
    bundle: dict


class ReplayCounterfactualRequest(Request):
    bundle: dict | None = None
    at_step: int = Field(default=1, ge=0, le=24)
    actions: list[dict] = Field(default_factory=list)
    interventions: list[dict] = Field(default_factory=list)
    episode_id: int = Field(default=0, ge=0, le=2**32-1)


def _replay_context(req=None, world_id=None, data_only=False, settings=None, overrides=None, extension=None):
    """Resolve (scenario, bindings, do-ops, config hash, action tags)."""
    from megumi.runtime.adapter import build_runtime
    from megumi.replay.bundle import hash_config
    from megumi.kernel.sandbox import call_with_timeout
    docs = _world_docs(req) if req is not None else None
    if docs is None:
        entry = worlds.read(world_id)
        if entry is None:
            raise HTTPException(404, 'Unknown template')
        docs = dict(scenario=entry['scenario'], ui=entry['ui'],
                    manifest=entry.get('manifest', {}), folder=entry.get('path'))
    from megumi.runtime.loader import compile_docs
    try:
        s,b,ops,digest = call_with_timeout(compile_docs,docs,
            settings=(extension or {}).get('settings',settings),
            overrides=(extension or {}).get('overrides',overrides),
            sandbox=sandbox_mode,data_only=data_only,sandbox_mode=sandbox_mode)
    except (ValueError, TypeError, yaml.YAMLError, RecursionError) as exc:
        raise HTTPException(400 if settings else 422,str(exc)) from exc
    sandbox_limits(turns=b.rounds, episodes=req.paths if req and "paths" in req.model_fields_set else 1)
    return dict(s=s, bindings=b, ops=list(ops),config_hash=digest,
                action_tags=b.meta.get('action_tags',{}),
                manifest=docs['manifest'], folder=docs['folder'])


@app.post('/api/replay/export')
def replay_export(req: ReplayExportRequest):
    """Export the minimal deterministic battle-report bundle from a real run."""
    from megumi.runtime.session import scripted_history
    from megumi.replay.bundle import (describe_history, export_bundle,
                                      history_fingerprint)
    from megumi.kernel.sandbox import call_with_timeout
    from megumi.kernel.telemetry import telemetry_report
    ctx = _replay_context(req)
    from megumi.replay.bundle import validate_descriptor
    for item in req.interventions:
        validate_descriptor(item)
    ops = list(ctx['ops'])
    if req.interventions:
        hooks = engine_adapter.load_hooks(ctx['folder'], sandbox=sandbox_mode)
        ops += list(engine_adapter._parse_interventions(
            req.interventions, hooks, sandbox=sandbox_mode).ops)
    H = call_with_timeout(scripted_history, ctx['bindings'], seed=req.seed,
                          episode_id=req.episode_id, interventions=ops,
                          sandbox_mode=sandbox_mode)
    bundle = export_bundle(H, world_id=req.template,
                           config_hash=ctx['config_hash'], master_seed=req.seed,
                           interventions=req.interventions,
                           episode_id=req.episode_id)
    return dict(bundle=bundle.to_dict(), fingerprint=history_fingerprint(H),
                review=describe_history(H),
                telemetry=telemetry_report(H, bindings=ctx['bindings'],
                                           action_tags=ctx['action_tags'],
                                           seed=req.seed,
                                           episode_id=req.episode_id))


@app.post('/api/replay/import')
def replay_import(req: ReplayImportRequest):
    """Import a bundle and reproduce the whole history via coordinate CRN."""
    from megumi.replay.bundle import (describe_history, history_fingerprint,
                                      import_bundle, replay_bundle)
    from megumi.kernel.sandbox import call_with_timeout
    from megumi.kernel.telemetry import telemetry_report
    try:
        bundle = import_bundle(req.bundle)
    except (ValueError, TypeError, KeyError) as exc:
        raise HTTPException(422, str(exc)) from exc
    ctx = _replay_context(world_id=bundle.world_id, data_only=True, extension=bundle.extension)
    H = call_with_timeout(replay_bundle, bundle, ctx['bindings'],
                          config_hash=ctx['config_hash'],
                          interventions=ctx['ops'], sandbox=sandbox_mode,
                          sandbox_mode=sandbox_mode)
    return dict(bundle=bundle.to_dict(), fingerprint=history_fingerprint(H),
                review=describe_history(H),
                telemetry=telemetry_report(H, bindings=ctx['bindings'],
                                           action_tags=ctx['action_tags'],
                                           seed=bundle.master_seed,
                                           episode_id=bundle.episode_id),
                config_hash=ctx['config_hash'])


def stage_files(name):
    import re
    found=worlds.find(name)
    if not found or not found[0].is_dir():
        raise HTTPException(404,'unknown stage')
    roots=[found[0]/'assets']
    local=None
    if not engine_sandbox.effective(sandbox_mode):
        local=paths.user_data_dir()/'portraits'/name
        if not local.parent.is_symlink():
            roots.append(local)
    files={}
    for root in roots:
        if root.is_symlink() or not root.is_dir() or root.resolve().parent!=root.parent.resolve():
            continue
        for file in root.iterdir():
            if (re.fullmatch(r'[a-zA-Z][a-zA-Z0-9_-]{0,48}\.(?:jpg|webp|png)',file.name)
                    and not file.is_symlink() and file.is_file() and file.stat().st_size<=12_000_000):
                files[file.name]=file
    return files,local


@app.get('/api/stage/{name}')
def stage_inventory(name:str):
    files,local=stage_files(name)
    return dict(files=list(files),folder=str(local) if local else None)


@app.post('/api/stage/{name}/open')
def stage_open(name:str,request:HTTPRequest):
    _,local=stage_files(name)
    if not local or local.is_symlink() or local.parent.is_symlink():
        raise HTTPException(403,'只允许本地素材目录')
    if getattr(app.state,'desktop',False):
        local.mkdir(parents=True,exist_ok=True)
    return _open_local_folder(request,dict(path=str(local),opened=False))


@app.get('/api/stage/{name}/{asset}')
def stage_image(name:str,asset:str):
    from fastapi.responses import FileResponse
    files,_=stage_files(name)
    if asset not in files:
        raise HTTPException(404,'missing image')
    return FileResponse(files[asset],headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})


@app.post('/api/replay/counterfactual')
def replay_counterfactual(req: ReplayCounterfactualRequest):
    """Fork at ``at_step`` under locked CRN and return a structured TimelineDiff."""
    from megumi.replay.counterfactual import CounterfactualRunner
    from megumi.runtime.session import scripted_history
    from megumi.replay.bundle import history_fingerprint
    from megumi.kernel.sandbox import call_with_timeout
    from megumi.kernel.telemetry import telemetry_report
    if req.bundle is None:
        ctx = _replay_context(req)
        H = call_with_timeout(scripted_history, ctx['bindings'], seed=req.seed,
                              episode_id=req.episode_id, interventions=ctx['ops'],
                              sandbox_mode=sandbox_mode)
    else:
        from megumi.replay.bundle import import_bundle, replay_bundle, scripted_bindings
        bundle = import_bundle(req.bundle)
        sandbox_limits(episodes=req.paths if 'paths' in req.model_fields_set else 1)
        ctx = _replay_context(world_id=bundle.world_id, data_only=True, extension=bundle.extension)
        H = replay_bundle(bundle, ctx['bindings'], config_hash=ctx['config_hash'],
                          interventions=ctx['ops'], sandbox=True)
        ctx['ops'].extend(engine_adapter._parse_interventions(bundle.interventions, None, sandbox=True).ops)
        ctx['bindings'] = scripted_bindings(ctx['bindings'], bundle.action_map())
        if (bundle.extension or {}).get('version')==3:
            from megumi.schemas.continuation import Transfer
            ctx['bindings']=ctx['bindings'].replace_meta(fixed_transfers=tuple(
                Transfer.model_validate(row) for row in bundle.extension['transfers']))
        req = req.model_copy(update=dict(seed=bundle.master_seed, episode_id=bundle.episode_id))
    if req.bundle is None:
        from megumi.replay.bundle import scripted_bindings
        ctx['bindings']=scripted_bindings(ctx['bindings'],{(r.t,i):tuple(e.action_id for e in row)
            for r in H for i,row in r.events.items()})
    runner = CounterfactualRunner(
        H, req.at_step,
        dict(actions=req.actions, interventions=req.interventions),
        bindings=ctx['bindings'], seed=req.seed, episode_id=req.episode_id,
        sandbox=True if req.bundle is not None else sandbox_mode, base_ops=ctx['ops'])
    branch = runner.branch()
    diff = runner.run()
    return dict(**diff.to_dict(),
                state_values=dict(branch.world_state.state),
                branch_fingerprint=history_fingerprint(branch.history),
                telemetry=telemetry_report(branch.history,
                                           bindings=ctx['bindings'],
                                           action_tags=ctx['action_tags'],
                                           seed=req.seed,
                                           episode_id=req.episode_id))


from .seats import install
install(app, _replay_context, sandbox_limits, lambda: engine_sandbox.effective(sandbox_mode))


@app.exception_handler(ValueError)
async def invalid_value(request, exc):
    return JSONResponse({'detail':'invalid configuration or replay'},400)


from fastapi.exceptions import RequestValidationError


@app.exception_handler(RequestValidationError)
async def invalid_payload(request, exc):
    return JSONResponse({'detail':[{k:v for k,v in item.items() if k in ('loc','msg','type')}
                                    for item in exc.errors()]},422)


# Static mapping for images shipped inside user Mods: /mods/<id>/assets/<file>.
world_assets = worlds.WORLDS
if world_assets.is_dir():
    app.mount('/mods', StaticFiles(directory=world_assets, html=False), name='mods')

dist = paths.static_dir()
if dist.is_dir():
    app.mount('/', StaticFiles(directory=dist, html=True))

