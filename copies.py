"""The command python copies.py, as the guide says it. The work is done in core/copies.py."""
import runpy

if __name__ == "__main__":
    runpy.run_module("core.copies",run_name="__main__",alter_sys=True)
