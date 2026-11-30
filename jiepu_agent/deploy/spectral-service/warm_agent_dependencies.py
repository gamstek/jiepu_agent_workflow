"""Resolve the six additional original skill environments without running spectra.

Run with the service user and its Python; installed chemical binaries are not
changed. Reusable maintenance entry point, not part of the agent's catalogue.
"""
import os
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from dotenv import load_dotenv

load_dotenv(ROOT.parent/'service.env',override=True)
from macfin.spectral_service.settings import Settings
from macfin.spectral_service.tools import SCRIPTS,ToolRunner


def main():
    settings=Settings.from_env()
    environment=ToolRunner(settings).environment()
    for name in ('preprocessing','mona','gnps','adduct','validation','coverage'):
        group,filename=SCRIPTS[name]
        print('Preparing original skill environment:',name,flush=True)
        subprocess.run([settings.uv_path,'run','--python',settings.python_path,'--script',str(settings.vendor_dir/'skills'/group/'scripts'/filename),'--help'],
                       check=True,timeout=900,env=environment,stdout=subprocess.DEVNULL)
    print('Agent skill dependencies ready',flush=True)


if __name__=='__main__':main()
