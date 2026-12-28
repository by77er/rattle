"""python isolate.py PREPARED_ROOT"""
import pathlib,sys,shutil
root=pathlib.Path(sys.argv[1])
n=0
for f in sorted((root/'explicit').glob('*/src/*.rt')):
    rel=f.relative_to(root/'explicit')
    lines=f.read_text().splitlines(True)
    previous=(root/'infer'/rel).read_text()
    if previous==''.join(lines): continue
    for i, line in enumerate(lines):
        if line.strip()!='effects {}' or 'quiet_' in ''.join(lines[max(0,i-4):i]): continue
        if f.name=='budget.rt' and 'fn ask(' in ''.join(lines[i-3:i]):continue
        n+=1
        target=root/('omit'+str(n))/'explicit'
        shutil.copytree(root/'explicit',target)
        (target/rel).write_text(''.join(lines[:i]+lines[i+1:]))
        print(n,rel,i+1)
assert n==6
