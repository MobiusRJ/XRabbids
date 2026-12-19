"""Check generation report without executing any generated game code."""
import json, sys
from pathlib import Path

EXPECTED = {'main': 131182, 'subsdk0': 17184, 'sdk': 28228}

def summarize(report):
    issues = []
    if report.get('mode') != 'full' or report.get('stage') != 'P1.1':
        issues.append('Relatorio nao corresponde ao modo integral P1.1')
    if report.get('generator_exit_code') != 0:
        issues.append('Gerador terminou com erro')
    modules = report.get('modules', [])
    if sorted(m['name'] for m in modules) != sorted(EXPECTED):
        issues.append('Conjunto de modulos inesperado')
    totals = dict.fromkeys(('functions','emitted_functions','instructions','unsupported','traps','patched_sites','c_bytes','external_calls','external_branches','spin_gates'), 0)
    for m in modules:
        name = m['name']; s = m.get('generation_stats')
        if not s or any(k not in s for k in totals):
            issues.append(f'{name}: estatisticas incompletas'); continue
        for k in totals: totals[k] += s[k]
        if s['functions'] != EXPECTED.get(name) or s['emitted_functions'] != s['functions']:
            issues.append(f'{name}: contagem de funcoes divergente ou incompleta')
        if s['patched_sites']:
            issues.append(f'{name}: patches aplicados inesperadamente')
    return {'stage':'P1.1','generation_complete':not issues,'issues':issues,'totals':totals,
            'requires_unsupported_review':bool(totals['unsupported']),
            'runtime_validated':False,'native_link_validated':False}

if __name__ == '__main__':
    p=Path(sys.argv[1]); result=summarize(json.loads(p.read_text(encoding='utf-8-sig')))
    out=p.with_name('resumo_integral.json'); out.write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result,indent=2)); sys.exit(0 if result['generation_complete'] else 1)
