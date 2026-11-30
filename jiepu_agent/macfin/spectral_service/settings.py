import os
import runpy
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Settings:
    data_dir: Path
    tools_dir: Path
    cache_dir: Path
    vendor_dir: Path
    uv_path: str
    python_path: str
    model_url: str = ""
    model_name: str = ""
    model_key: str = field(default="", repr=False)
    api_token: str = field(default="", repr=False)
    auto_setup: bool = False
    tool_timeout: int = 300
    java_memory_mb: int = 1024
    max_pending: int = 8

    @classmethod
    def from_env(cls):
        root = Path(__file__).resolve().parents[2]
        from dotenv import load_dotenv
        load_dotenv(os.getenv("SPECTRAL_ENV_FILE", str(root / ".env")))
        legacy = os.getenv("SPECTRAL_MODEL_CONFIG")
        cfg = runpy.run_path(legacy) if legacy else {}
        return cls(data_dir=Path(os.getenv("SPECTRAL_DATA_DIR", str(root / "result/spectral_service"))).resolve(),
                   tools_dir=Path(os.getenv("SPECTRAL_TOOLS_DIR", str(root / "runtime/mass_spec_tools"))).resolve(),
                   cache_dir=Path(os.getenv("SPECTRAL_CACHE_DIR", str(root / "runtime/spectral_cache"))).resolve(),
                   vendor_dir=Path(os.getenv("SPECTRAL_VENDOR_DIR", str(root / "vendor/google_mass_spectrometry"))).resolve(),
                   uv_path=os.getenv("SPECTRAL_UV", shutil.which("uv") or "uv"),
                   python_path=os.getenv("SPECTRAL_TOOL_PYTHON", sys.executable),
                   model_url=os.getenv("DEEPSEEK_BASE_URL") or cfg.get("base_url", ""),
                   model_name=os.getenv("DEEPSEEK_MODEL") or cfg.get("model", ""),
                   model_key=os.getenv("DEEPSEEK_API_KEY") or cfg.get("api_key", ""),
                   api_token=os.getenv("SPECTRAL_API_TOKEN", ""),
                   auto_setup=os.getenv("SPECTRAL_AUTO_SETUP", "no").lower() == "yes",
                   tool_timeout=int(os.getenv("SPECTRAL_TOOL_TIMEOUT", "300")),
                   java_memory_mb=int(os.getenv("SPECTRAL_JAVA_MEMORY_MB", "1024")),
                   max_pending=int(os.getenv("SPECTRAL_MAX_PENDING", "8")))

    def initialize(self):
        for path in (self.data_dir, self.tools_dir, self.cache_dir):
            path.mkdir(parents=True, exist_ok=True)

    def capabilities(self):
        sirius = list(self.tools_dir.glob("sirius*/bin/sirius"))
        return dict(uv=bool(shutil.which(self.uv_path)), python=Path(self.python_path).is_file(),
                    sirius=bool(sirius), extract_trees=(self.tools_dir / "ExtractTrees.jar").is_file(),
                    metfrag=bool(list(self.tools_dir.rglob("MetFragCommandLine-2.6.11.jar"))),
                    magma=(self.tools_dir / "magma/job/magma/pars.py").is_file(),
                    vendor=(self.vendor_dir / "LICENSE").is_file(),
                    model=bool(self.model_url and self.model_name and self.model_key))
