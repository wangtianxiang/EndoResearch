"""Baseline tracked-file check. Run before staging and again before sharing."""
import pathlib,re,subprocess,sys
blocked = re.compile(r'(^|/)(prototype|private-context|\.codex-private|tasks)(/|$)|(^|/)(STATUS\.md|PRODUCT\.md|ENGINE\.md|PLAN\.md|ACCEPTANCE\.md|prototype\.cjs|\.env(\..*)?)$|\.(zip|pem|pfx|p12|key|sqlite|sqlite3)$',re.I)
pattern = re.compile(rb'github_pat_[a-zA-Z0-9_]{20,}|gh[pousr]_[a-zA-Z0-9]{24,}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----')
bad = False
for p in subprocess.check_output(['git','ls-files','-z']).decode().split('\0'):
    if not p: continue
    f=pathlib.Path(p)
    if blocked.search(p) or f.is_symlink() or (f.is_file() and pattern.search(f.read_bytes())):
        bad=True
        print('Review restricted path or credential in',repr(p))
if bad: sys.exit(1)
print('Baseline tracked-file checks passed')
