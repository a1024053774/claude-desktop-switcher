"""Build in a fresh directory without renaming project configuration or deleting outputs."""
from pathlib import Path
import datetime
import subprocess
import sys

root=Path(__file__).resolve().parents[1]
name=datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
work=root/'work'/('build-'+name)
work.mkdir(parents=True)
setup=(root/'setup.py').read_text(encoding='utf-8')
for relative in ('src/claude_switcher/desktop_app.py','src/claude_switcher/resources','LICENSE','NOTICE'):
    setup=setup.replace(relative,str(root/relative))
(work/'setup.py').write_text(setup,encoding='utf-8')
dest=root/'builds'/name
with (work/'build.log').open('w',encoding='utf-8') as log:
    result=subprocess.run([sys.executable,'setup.py','py2app','--dist-dir',str(dest)],cwd=work,stdout=log,stderr=subprocess.STDOUT)
print('Build log:',work/'build.log')
if result.returncode:raise SystemExit(result.returncode)
print('App:',dest/'Claude Desktop Switcher.app')
