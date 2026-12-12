"""Collect installed distribution license files for binary redistribution."""
import importlib.metadata
import json
import pathlib
import sys

target = pathlib.Path(sys.argv[1] if len(sys.argv)>1 else 'release/licenses')
target.mkdir(parents=True,exist_ok=True)
packages = []
for dist in importlib.metadata.distributions():
    name = dist.metadata.get('Name','unknown')
    packages.append({'name':name,'version':dist.version,'license':dist.metadata.get('License-Expression') or dist.metadata.get('License','')})
    for file in dist.files or []:
        if any(word in str(file).lower() for word in ('license','licence','copying','notice')):
            source = pathlib.Path(dist.locate_file(file))
            if source.is_file():
                dest = target / name / str(file).replace('..','_').replace(':','_')
                dest.parent.mkdir(parents=True,exist_ok=True)
                dest.write_bytes(source.read_bytes())
(target/'packages.json').write_text(json.dumps(packages,indent=2),encoding='utf-8')
