"""Architecture conformance checks (Milestone 3: preventing architecture erosion).

Each test encodes one rule from the architecture views, by reading the real imports of the code
(Python: ast, frontend: import lines). A change that breaks a rule fails `python -m pytest`.

Known, documented exceptions are listed in KNOWN_EXCEPTIONS with the reason and the technical-debt
item they belong to. An exception that is no longer needed also fails the suite, so the list can only
shrink: nobody can quietly add a new violation, and fixed debt has to be removed from the list.
No model, database or network is needed, so this runs anywhere in under a second.
"""
import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / 'server'
FRONTEND = ROOT / 'frontend' / 'src'

# Layer of each file name inside server/services/<service>/ (Layered architecture).
LAYER_OF = {
    'controller.py': 'controller',      # HTTP routes, validation, role checks
    'service.py': 'service',            # business rules; the service's public interface
    'repository.py': 'repository',      # SQL / storage
    'mysql_repository.py': 'repository',
    'model.py': 'model',                # AI model adapters (YOLO, X3D, Haar)
    'identity_model.py': 'model',       # RetinaFace + ArcFace adapter
    'video_reader.py': 'model',         # OpenCV frame source (first filter of the pipeline)
    'evidence.py': 'model',             # OpenCV clip writer (last filter of the pipeline, FR-03)
    'permissions.py': 'auth',           # role checks shared by every controller
    'security.py': 'auth',              # password hashing and tokens
    'models.py': 'schema',              # request/response schemas (user_management)
}

# (rule, source, target) -> reason. Keep this list short and explained.
KNOWN_EXCEPTIONS = {
    ('service-boundary', 'server.services.person_detection.repository', 'server.services.video_processing.repository'):
        'TD-2: person results reuse the shared analysis_results table through ResultRepository.',
    ('service-boundary', 'server.services.incident_detection.repository', 'server.services.video_processing.repository'):
        'TD-2: incident results reuse the shared analysis_results table through ResultRepository.',
    ('service-boundary', 'server.services.student_verification.service', 'server.services.person_detection.model'):
        'TD-3: the camera builds its own PersonService(YoloModel) per session instead of receiving a factory.',
    ('frontend-api-modules', 'pages/Audit.jsx', 'services/api.js'):
        'TD-4: the Audit page calls api() directly; it should get an auditApi.js module.',
    ('frontend-api-modules', 'components/VideoUpload.jsx', 'services/api.js'):
        'TD-4: the upload component calls upload() directly instead of a function in incidentApi.js.',
}


# ---------- reading the backend ----------------------------------------------------------------

def _module_name(path):
    return '.'.join(path.relative_to(ROOT).with_suffix('').parts)


def _resolve(module, node):
    """Absolute module names imported by one ast Import/ImportFrom node."""
    if isinstance(node, ast.Import):
        return [a.name for a in node.names]
    package = module.rsplit('.', 1)[0]
    if node.level:  # relative import: from .model import X / from . import mysql_repository
        base = package.rsplit('.', node.level - 1)[0] if node.level > 1 else package
        base = f'{base}.{node.module}' if node.module else base
    else:
        base = node.module or ''
    targets = []
    for alias in node.names:  # "from pkg import submodule" imports the submodule itself
        candidate = ROOT.joinpath(*f'{base}.{alias.name}'.split('.')).with_suffix('.py')
        targets.append(f'{base}.{alias.name}' if candidate.exists() else base)
    return targets


def _backend_files():
    return [p for p in SERVER.rglob('*.py') if p.name != '__init__.py']


def _edges():
    """(source module, target module) for every import of server code by server code."""
    edges = []
    for path in _backend_files():
        module = _module_name(path)
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                edges += [(module, t) for t in _resolve(module, node) if t.startswith('server')]
    return edges


def _where(module):
    """(service, layer) of a server module."""
    parts = module.split('.')
    if module == 'server.database':
        return None, 'database'
    if module == 'server.main':
        return None, 'root'
    if parts[:2] == ['server', 'events']:
        return None, 'events'
    if parts[:2] == ['server', 'services'] and len(parts) >= 4:
        return parts[2], LAYER_OF.get(parts[3] + '.py', 'other')
    return None, 'other'


def _violations(rule, found):
    """Found violations minus the documented exceptions of this rule."""
    return sorted(f'{s} -> {t}' for s, t in set(found) if (rule, s, t) not in KNOWN_EXCEPTIONS)


# ---------- backend rules ---------------------------------------------------------------------

# Layered: a layer may only use the layers below it.
FORBIDDEN = {
    'controller': {'repository', 'model', 'database'},          # controllers go through the service
    'service': {'controller', 'database'},                      # services use repositories, not SQL
    'repository': {'controller', 'service', 'model', 'auth'},   # storage knows nothing above it
    'model': {'controller', 'service', 'repository', 'database'},  # AI adapters are pure
}


def test_layers_only_depend_downwards():
    found = []
    for source, target in _edges():
        (_, src_layer), (_, dst_layer) = _where(source), _where(target)
        if dst_layer in FORBIDDEN.get(src_layer, ()):
            found.append((source, target))
    assert not _violations('layers', found), 'Layered rule broken (upper layer used from below or layer skipped)'


def test_services_meet_only_through_service_interfaces():
    """Service-based: another service is used only through its service.py, or the shared role checks."""
    found = []
    for source, target in _edges():
        (src_svc, _), (dst_svc, dst_layer) = _where(source), _where(target)
        if src_svc and dst_svc and src_svc != dst_svc and dst_layer not in ('service', 'auth'):
            found.append((source, target))
    assert not _violations('service-boundary', found), 'Service boundary broken'


def test_only_the_composition_root_wires_controllers():
    found = [(s, t) for s, t in _edges() if _where(t)[1] == 'controller' and s != 'server.main']
    assert not _violations('composition-root', found), 'Only server/main.py may import controllers'


def test_event_bus_knows_no_publisher_or_subscriber():
    """Event-Driven: publishers and subscribers depend on the bus, never the other way round."""
    found = [(s, t) for s, t in _edges() if _where(s)[1] == 'events' and t.startswith('server.services')]
    assert not _violations('event-bus', found), 'server/events must not import any service'


SQL = re.compile(r'\b(SELECT\s.+\sFROM|INSERT\s+INTO|UPDATE\s+\w+\s+SET|DELETE\s+FROM|CREATE\s+TABLE|ALTER\s+TABLE)\b', re.S)


def test_sql_lives_only_in_repositories():
    found = []
    for path in _backend_files():
        module = _module_name(path)
        if _where(module)[1] in ('repository', 'database'):
            continue
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and SQL.search(node.value):
                found.append((module, 'SQL text'))
    assert not _violations('sql', found), 'SQL found outside the repository layer'


# ---------- reading the frontend --------------------------------------------------------------

IMPORT = re.compile(r"""^\s*import\s+(?:[^'"]+?\s+from\s+)?['"](\.[^'"]+)['"]""", re.M)


def _frontend_files():
    return [p for p in FRONTEND.rglob('*') if p.suffix in ('.js', '.jsx')]


def _code(path):
    """Source without comments, so a comment that mentions fetch() is not counted."""
    text = re.sub(r'/\*.*?\*/', '', path.read_text(), flags=re.S)
    return re.sub(r'(^|\s)//.*', r'\1', text)


def _frontend_edges():
    edges = []
    for path in _frontend_files():
        for spec in IMPORT.findall(_code(path)):
            target = (path.parent / spec).resolve()
            for candidate in (target, target.with_suffix('.js'), target.with_suffix('.jsx')):
                if candidate.is_file():
                    edges.append((path.relative_to(FRONTEND).as_posix(), candidate.relative_to(FRONTEND).as_posix()))
                    break
    return edges


# ---------- frontend rules --------------------------------------------------------------------

def test_only_api_js_talks_http():
    """Client–Server: one place sends requests to the backend (base URL, token, error handling)."""
    found = [(p.relative_to(FRONTEND).as_posix(), 'HTTP call') for p in _frontend_files()
             if p.relative_to(FRONTEND).as_posix() != 'services/api.js'
             and re.search(r'\bfetch\s*\(|XMLHttpRequest|axios', _code(p))]
    assert not _violations('http', found), 'Only services/api.js may call the backend'


def test_screens_use_feature_api_modules():
    """Pages and components call services/<feature>Api.js, not the low-level api.js."""
    found = [(s, t) for s, t in _frontend_edges()
             if s.startswith(('pages/', 'components/')) and t == 'services/api.js']
    assert not _violations('frontend-api-modules', found), 'Screens must use a feature API module'


def test_pages_are_only_routed_by_app():
    found = [(s, t) for s, t in _frontend_edges() if t.startswith('pages/') and s != 'App.jsx']
    assert not _violations('pages', found), 'Only App.jsx may import pages'


# ---------- the exception list itself ---------------------------------------------------------

def test_every_known_exception_still_exists():
    """Fixed debt must be removed from KNOWN_EXCEPTIONS, so the list stays true."""
    backend = set(_edges())
    frontend = set(_frontend_edges())
    stale = [key for key in KNOWN_EXCEPTIONS if (key[1], key[2]) not in backend | frontend]
    assert not stale, f'Remove fixed exceptions from KNOWN_EXCEPTIONS: {stale}'
