"""Static inventory and runtime evidence; an unhooked symbol is NOT an unsupported API."""
import collections
import pathlib
import re
import sys

UP = pathlib.Path(__file__).resolve().parent / 'totk-pc-recomp-0.5.1'
sys.path.insert(0, str(UP))


def family(name):
    # C entry points are not C++-mangled, but belong to the same SDK families.
    for prefix, group in (('nnssl', 'nn::ssl'), ('nnsocket', 'nn::socket'),
                          ('nnos', 'nn::os'), ('nnnifm', 'nn::nifm')):
        if name.startswith(prefix):
            return group
    if name.startswith('nvn'):
        return 'nvn'
    m = re.match(r'_ZNK?2nn(\d+)([A-Za-z_][A-Za-z_0-9]*)', name)
    if m:
        return 'nn::' + m[2][:int(m[1])]
    if name.startswith('_ZN2nv'):
        return 'nv'
    return 'other'


def inventory(exefs, loader_log):
    """Use actual validated ExeFS and bound hook names; no guest execution or mutation."""
    # Optional dependency: do not prevent boot probes or log consolidation.
    from recomp.nso import Nso
    text = loader_log.read_text(encoding='utf-8', errors='replace')
    if '[host] MORIA_LOADER_PASS' not in text:
        raise ValueError('loader not validated')
    bound = {k: set(re.findall(r'^\[host\] moria: bound '+k+r' (\S+)\s*$', text, re.M))
             for k in ('override', 'observer')}
    imports = []
    exports = collections.defaultdict(set)
    for mod in ('main', 'subsdk0', 'sdk'):
        nso = Nso(exefs / mod)
        for name, info, shndx, val, size in nso.syms:
            if not name or info >> 4 not in (1, 2):
                continue
            if shndx == 0:
                imports.append((mod, name, info >> 4))
            else:
                exports[name].add(mod)
        del nso
    groups = collections.defaultdict(collections.Counter)
    entries = []
    for mod, name, binding in sorted(set(imports)):
        # A bound-name match does not prove every relocation is intercepted.
        status = ('override_name_bound' if name in bound['override'] else
                  'observer_name_bound' if name in bound['observer'] else 'no_bound_hook_observed')
        group = family(name)
        groups[group][status] += 1
        entries.append({'module': mod, 'symbol': name, 'family': group, 'binding': 'weak' if binding == 2 else 'strong',
                        'status': status, 'guest_export_providers': sorted(exports.get(name, ()))})
    return {'scope': 'direct dynamic imports of main/subsdk0/sdk only; internal calls and actual ABI/behavior not proven',
            'warning': 'No bound hook observed is NOT an error: original guest code may work. Hook name match does not certify every relocation.',
            'import_entries': len(entries), 'bound_names': {k: sorted(v) for k,v in bound.items()},
            'families': {k: dict(v) for k,v in sorted(groups.items())}, 'entries': entries}


def findings(out):
    results = []
    for p in sorted(out.glob('*probe.log')) + ([out/'second_callback.log'] if (out/'second_callback.log').is_file() else []):
        counts = collections.Counter()
        first = {}
        with p.open(encoding='utf-8', errors='replace') as f:
            for i, line in enumerate(f, 1):
                s = line.strip()
                # Keep explicit failures and warning messages; do not infer missing hooks are errors.
                if 'FATAL:' in s or re.search(r'\b(?:warning|warn)\s*:', s, re.I) or ('gfx_shader:' in s and any(x in s for x in ('translation failed','translator not found','cannot start'))):
                    counts[s] += 1
                    first.setdefault(s, i)
        results.append({'log': p.name, 'messages': [{'line': first[s], 'count': n, 'text': s} for s,n in counts.items()]})
    return results
