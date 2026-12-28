"""Points GGFAT at throwaway folders and unused ports. Every test imports this, or project_folder, before the server.

It replaces what the shell has set: someone whose shell exports NONOS_LOCAL_HOME has their real chats and undo history there."""
import os
import tempfile
from pathlib import Path

_folder = tempfile.TemporaryDirectory(prefix="ggfat-test-", ignore_cleanup_errors=True)      # goes when the tests end
HOME = Path(_folder.name).resolve()
for name in [n for n in os.environ if n.startswith("NONOS_LOCAL_")]:
    del os.environ[name]
os.environ["NONOS_LOCAL_HOME"] = str(HOME)
for name, folder in (("SANDBOX", "workspace"), ("JOBS", "agent-jobs"), ("MEMORY", "agent-memory"), ("PROJECTS", "agent-projects")):
    (HOME / folder).mkdir()
    os.environ[f"NONOS_LOCAL_{name}"] = str(HOME / folder)
os.environ["NONOS_LOCAL_PORT"], os.environ["NONOS_LOCAL_BACKEND_PORT"] = "47777", "48801"      # never the running dashboard
