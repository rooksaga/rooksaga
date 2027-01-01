"""The command python migrate.py, as the guide says it. The work is done in core/migrate.py."""
import runpy

if __name__ == "__main__":
    runpy.run_module("core.migrate",run_name="__main__",alter_sys=True)
