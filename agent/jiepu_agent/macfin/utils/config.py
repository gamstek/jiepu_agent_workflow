from pathlib import Path
from easydict import EasyDict as AttrDict
from importlib.machinery import SourceFileLoader
from typing import Dict


def load_config(fname: str):
    """Load configuration from a specific file."""
    name = Path(fname).stem
    mod = SourceFileLoader(name, fname).load_module()
    config = {}
    for n in dir(mod):
        if not n.startswith("__"):
            config[n] = getattr(mod, n)
    config = AttrDict(config)
    return config

def parse_override_args(unknown_args: list[str]) -> Dict[str, str]:
    """Convert CLI args like --key value into dict {'key': value}."""
    overrides = {}
    key = None
    for arg in unknown_args:
        if arg.startswith("--"):
            key = arg[2:]
            overrides[key] = True  # default placeholder
        else:
            if key is None:
                raise ValueError(f"Unexpected arg value without key: {arg}")
            overrides[key] = arg
            key = None
    return overrides

def apply_overrides(cfg: AttrDict, overrides: dict):
    """Apply overrides from dict to the config object."""
    for k, v in overrides.items():
        if hasattr(cfg, k):
            print(f"[INFO] Override config: {k} = {v}")
            # Auto convert types (if the default value in config is int/bool, follow that type)
            default_val = getattr(cfg, k)
            if isinstance(default_val, bool):
                v = str(v).lower() in ["1", "true", "yes"]
            elif isinstance(default_val, int):
                v = int(v)
            elif isinstance(default_val, float):
                v = float(v)
            # Can extend more types here
            setattr(cfg, k, v)
        else:
            print(f"[WARNING] Unknown config key: --{k} (ignored)")
