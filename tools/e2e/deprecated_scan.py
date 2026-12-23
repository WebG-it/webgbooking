#!/usr/bin/env python3
"""Fixed gate: no use of anything Joomla marks `@deprecated` (Marco's rule: Joomla 6 and ready for Joomla 7).

The list is built from the sources of a Joomla 6 (libraries/src and the Joomla framework in libraries/vendor/joomla): every class, interface, trait,
method, property and constant whose docblock carries `@deprecated`. The code of the core (src/) and, with --also, of other folders (e.g. the private
repository of Studio) is then searched for:
  - a `use` of a deprecated class, or its fully qualified name;
  - a call `->name(` / `::name(` of a deprecated method, a `->name` property access or `Class::NAME` constant of a deprecated member.
A method name is reported only when EVERY definition of that name in the Joomla sources is deprecated (a name that also exists undeprecated, like
`get` or `set`, cannot be told apart without types: those are listed apart as "ambiguous" and do not fail the gate, but are printed for a human look
when --ambiguous is given). Exit 1 when something is found.

Usage:
  python tools/e2e/deprecated_scan.py [--joomla <folder holding src/ (libraries/src) and optionally vendor/>] [--container <name>] [--also <dir> ...] [--ambiguous]
Without --joomla the sources are copied out of a running test container (default es1-r-6-j, then wgbtest-6-j, then any container named *-6-j).
"""
import argparse, os, re, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
ENV = dict(os.environ, MSYS_NO_PATHCONV='1', MSYS2_ARG_CONV_EXCL='*')

DOC = re.compile(r'/\*\*(.*?)\*/\s*((?:#\[[^\]]*\]\s*)*)((?:(?:abstract|final|public|protected|private|static|readonly)\s+)*(?:class|interface|trait|function|const|\$)\s*&?\s*[A-Za-z_][A-Za-z0-9_]*)', re.S)
NS = re.compile(r'^namespace\s+([^;]+);', re.M)
CLASS = re.compile(r'^(?:abstract\s+|final\s+)*(?:class|interface|trait)\s+([A-Za-z_][A-Za-z0-9_]*)', re.M)


def docker(args, **kw):
    return subprocess.run(['docker'] + args, capture_output=True, text=True, env=ENV, **kw)


def fetch_sources(container):
    tmp = tempfile.mkdtemp(prefix='joomla-src-')
    cands = [container] if container else ['es1-r-6-j', 'wgbtest-6-j']
    r = docker(['ps', '--format', '{{.Names}}'])
    names = r.stdout.split()
    cands += [n for n in names if n.endswith('-6-j')]
    for c in cands:
        if c in names:
            ok = docker(['cp', c + ':/var/www/html/libraries/src', tmp + '/src']).returncode == 0
            docker(['cp', c + ':/var/www/html/libraries/vendor/joomla', tmp + '/vendor'])
            if ok:
                return tmp
    sys.exit('deprecated_scan: no Joomla 6 container running and no --joomla folder given')


def collect(folder):
    """Returns (classes: {fqcn: note}, members: {name: [(kind, owner, note)]}, defs: {name: count of ALL definitions of that member name})."""
    classes, members, alldefs = {}, {}, {}
    for base, _, files in os.walk(folder):
        for f in files:
            if not f.endswith('.php'):
                continue
            p = os.path.join(base, f)
            try:
                t = open(p, encoding='utf-8', errors='replace').read()
            except OSError:
                continue
            m = NS.search(t)
            ns = m.group(1).strip() if m else ''
            cm = CLASS.search(t)
            owner = (ns + '\\' + cm.group(1)) if cm else ns
            for fm in re.finditer(r'(?:function\s+&?\s*([A-Za-z_][A-Za-z0-9_]*)\s*\()', t):
                alldefs[fm.group(1)] = alldefs.get(fm.group(1), 0) + 1
            for pm in re.finditer(r'^\s*(?:public|protected|private)\s+(?:static\s+)?(?:readonly\s+)?(?:\??[A-Za-z_\\|]+\s+)?\$([A-Za-z_][A-Za-z0-9_]*)', t, re.M):
                alldefs['$' + pm.group(1)] = alldefs.get('$' + pm.group(1), 0) + 1
            for d in DOC.finditer(t):
                doc, decl = d.group(1), d.group(3)
                if '@deprecated' not in doc:
                    continue
                note = ' '.join(re.sub(r'\s*\*\s*', ' ', doc[doc.index('@deprecated'):]).split())[:150]
                dm = re.match(r'(?:(?:abstract|final|public|protected|private|static|readonly)\s+)*(class|interface|trait|function|const|\$)\s*&?\s*([A-Za-z_][A-Za-z0-9_]*)', decl)
                kind, name = dm.group(1), dm.group(2)
                if kind in ('class', 'interface', 'trait'):
                    classes[(ns + '\\' + name) if ns else name] = note
                elif kind == 'function':
                    if name.startswith('__'):
                        continue
                    members.setdefault(name, []).append(('method', owner, note))
                elif kind == '$':
                    members.setdefault('$' + name, []).append(('property', owner, note))
                else:
                    members.setdefault('const:' + name, []).append(('const', owner, note))
    return classes, members, alldefs


def php_files(folder):
    for base, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if d not in ('.git', '__pycache__', 'node_modules', 'dist')]
        for f in files:
            if f.endswith('.php'):
                yield os.path.join(base, f)


def strip_comments(t):
    t = re.sub(r'/\*.*?\*/', lambda m: re.sub(r'[^\n]', ' ', m.group(0)), t, flags=re.S)
    t = re.sub(r'(?m)(^|[^:])//.*$', lambda m: m.group(1), t)
    return re.sub(r'(?m)^\s*#(?!\[).*$', '', t)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--joomla')
    ap.add_argument('--container')
    ap.add_argument('--also', nargs='*', default=[])
    ap.add_argument('--ambiguous', action='store_true')
    ap.add_argument('--src', default=os.path.join(ROOT, 'src'))
    a = ap.parse_args()
    tmp = None
    jroot = a.joomla
    if not jroot:
        tmp = jroot = fetch_sources(a.container)
    classes, members, alldefs = collect(jroot)
    print('deprecated_scan: %d deprecated classes, %d deprecated member names read from %s' % (len(classes), len(members), jroot))
    found, ambiguous = [], []
    short = {fq.rsplit('\\', 1)[-1]: fq for fq in classes}
    for folder in [a.src] + a.also:
        for p in php_files(folder):
            raw = open(p, encoding='utf-8', errors='replace').read()
            t = strip_comments(raw)
            rel = os.path.relpath(p, os.path.dirname(folder))
            uses = {}
            for um in re.finditer(r'^use\s+([^;]+?)(?:\s+as\s+([A-Za-z_][A-Za-z0-9_]*))?;', t, re.M):
                uses[um.group(2) or um.group(1).rsplit('\\', 1)[-1]] = um.group(1).strip()
            for i, line in enumerate(t.split('\n'), 1):
                for alias, fq in uses.items():
                    if fq in classes and re.search(r'(?<![A-Za-z0-9_\\])' + re.escape(alias) + r'(?![A-Za-z0-9_])', line) and not line.startswith('use '):
                        found.append((rel, i, 'class ' + fq, classes[fq]))
                for fq in classes:
                    if ('\\' + fq) in line and not line.lstrip().startswith('use '):
                        found.append((rel, i, 'class ' + fq, classes[fq]))
                for m in re.finditer(r'(?:->|::|\?->)\s*([A-Za-z_][A-Za-z0-9_]*)\s*(\()?', line):
                    name, call = m.group(1), bool(m.group(2))
                    key = name if call else '$' + name
                    cands = members.get(key) or ([] if call else members.get('const:' + name))
                    if not cands and not call:
                        cands = members.get(name) if False else None
                    if not cands:
                        continue
                    total = alldefs.get(key, 0)
                    dep_n = len(cands)
                    item = (rel, i, '%s %s (%s)' % (cands[0][0], name, cands[0][1].rsplit('\\', 1)[-1]), cands[0][2])
                    if dep_n >= total:
                        found.append(item)
                    else:
                        ambiguous.append(item)
    # own methods with the same name as a deprecated one (defined in our code) are not Joomla calls
    own = {}
    for folder in [a.src] + a.also:
        for p in php_files(folder):
            for fm in re.finditer(r'function\s+&?\s*([A-Za-z_][A-Za-z0-9_]*)\s*\(', open(p, encoding='utf-8', errors='replace').read()):
                own[fm.group(1)] = own.get(fm.group(1), 0) + 1
    found = [f for f in found if not (f[2].startswith('method ') and f[2].split()[1] in own and f[2].split()[1] not in ('getDbo',))]
    seen = set()
    out = []
    for f in found:
        if f[:3] in seen:
            continue
        seen.add(f[:3])
        out.append(f)
    for f in sorted(out):
        print('DEPRECATED %s:%d %s  [%s]' % f)
    if a.ambiguous:
        for f in sorted(set(ambiguous)):
            print('ambiguous  %s:%d %s  [%s]' % f)
    print('deprecated_scan: %d use(s) of deprecated API found (%d ambiguous names not counted)' % (len(out), len(set(ambiguous))))
    if tmp:
        shutil.rmtree(tmp, ignore_errors=True)
    return 1 if out else 0


if __name__ == '__main__':
    sys.exit(main())
