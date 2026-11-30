"""Allowlisted subprocess adapters for the licensed, pinned Google wrappers."""
import json
import hashlib
import os
import signal
import subprocess
import time
from pathlib import Path

from macfin.retrieval.transport import digest, write_json

SCRIPTS = {
    "sirius": ("sirius", "sirius_fragmentation.py"),
    "metfrag": ("metfrag", "metfrag_search.py"),
    "magma": ("magma", "run_magma.py"),
    "neutral_loss": ("neutral_loss_lookup", "lookup_losses.py"),
    "preprocessing": ("spectrum_preprocessing", "preprocess_spectrum.py"),
    "adduct": ("adduct_mass", "adduct_mass.py"),
    "mona": ("mona_spectral_search", "mona_search.py"),
    "gnps": ("gnps_spectral_search", "gnps_search.py"),
    "validation": ("rdkit_smiles_validation", "validate_smiles.py"),
    "coverage": ("spectral_coverage", "compute_spectral_coverage.py"),
}


class Cancelled(Exception):
    pass


class ToolRunner:
    def __init__(self, settings, cancelled=lambda: False):
        self.settings = settings
        self.cancelled = cancelled

    def check_cancelled(self):
        if self.cancelled():
            raise Cancelled("Task cancelled by user")

    def environment(self):
        env = dict(os.environ)
        env.update(UV_CACHE_DIR=str(self.settings.cache_dir / "uv"), UV_NO_PROGRESS="1",
                   UV_PYTHON_DOWNLOADS="never", PYTHONIOENCODING="utf-8",
                   SIRIUS_OPTS=f"-Xms128m -Xmx{self.settings.java_memory_mb}m",
                   JAVA_TOOL_OPTIONS=f"-Xmx{self.settings.java_memory_mb}m -XX:ActiveProcessorCount=2 -Duser.home={self.settings.data_dir / 'home'}")
        # Reuse the SIRIUS-bundled Java 21 for MetFrag instead of a second JRE.
        choices = list(self.settings.tools_dir.glob("sirius*/jre/bin/java"))
        choices += list(self.settings.tools_dir.glob("sirius*/runtime/bin/java"))
        choices += list(self.settings.tools_dir.glob("sirius*/lib/runtime/bin/java"))
        if choices:
            env["JAVA_HOME"] = str(choices[0].parent.parent)
            env["PATH"] = str(choices[0].parent) + os.pathsep + env.get("PATH", "")
        compatibility = self.settings.tools_dir / "compat/lib"
        if compatibility.is_dir():
            env["LD_LIBRARY_PATH"] = str(compatibility) + (os.pathsep + env["LD_LIBRARY_PATH"] if env.get("LD_LIBRARY_PATH") else "")
        return env

    @staticmethod
    def stop(process):
        if process.poll() is not None:
            return
        if os.name == "posix":
            os.killpg(process.pid, signal.SIGTERM)
        else:
            process.terminate()
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            if os.name == "posix":
                os.killpg(process.pid, signal.SIGKILL)
            else:
                process.kill()
            process.wait(timeout=5)

    def run(self, name, arguments, output, *, subcommand=None, timeout=None):
        self.check_cancelled()
        group, filename = SCRIPTS[name]
        script = self.settings.vendor_dir / "skills" / group / "scripts" / filename
        output = Path(output).resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        flags = {**arguments, "output": str(output)}
        if name in ("sirius", "metfrag", "magma"):
            flags.update(binary_install_directory=str(self.settings.tools_dir),
                         auto_setup="yes" if self.settings.auto_setup else "no",
                         timeout_s=self.settings.tool_timeout)
        command = [self.settings.uv_path, "run", "--python", self.settings.python_path, "--script", str(script)]
        if subcommand:
            command.append(subcommand)
        command.extend(f"--{key}={value}" for key, value in flags.items())
        record = dict(tool=name, arguments=flags, script_sha256=hashlib.sha256(script.read_bytes()).hexdigest(),
                      status="error", output_file=output.name)
        started = time.monotonic()
        process = None
        try:
            with output.with_suffix(".stdout.log").open("w", encoding="utf-8") as stdout, output.with_suffix(".stderr.log").open("w", encoding="utf-8") as stderr:
                process = subprocess.Popen(command, cwd=output.parent, env=self.environment(), stdout=stdout, stderr=stderr,
                                           start_new_session=os.name == "posix")
                while process.poll() is None:
                    self.check_cancelled()
                    if time.monotonic() - started > (timeout or self.settings.tool_timeout + 60):
                        raise TimeoutError(name + " exceeded subprocess time budget")
                    time.sleep(.25)
                record["exit_code"] = process.returncode
            if output.is_file():
                record["data"] = json.loads(output.read_text(encoding="utf-8"))
            if process.returncode != 0:
                tail = output.with_suffix(".stderr.log").read_text(encoding="utf-8", errors="replace")[-1500:]
                raise RuntimeError(f"{name} exited {process.returncode}: {tail}")
            if not isinstance(record.get('data'),dict):
                raise RuntimeError(f'{name} did not produce an output JSON object')
            record["status"] = "completed"
        except Cancelled:
            record["error"] = "Task cancelled"
            raise
        except Exception as exc:
            record["error"] = f"{type(exc).__name__}: {exc}"
        finally:
            if process is not None:
                self.stop(process)
            record["elapsed_seconds"] = round(time.monotonic() - started, 3)
            write_json(output.with_suffix(".call.json"), record)
        return record
