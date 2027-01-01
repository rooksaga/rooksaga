"""The command python bring_back.py, as the guide says it. The work is done in core/bring_back.py."""
import runpy

if __name__ == "__main__":
    runpy.run_module("core.bring_back",run_name="__main__",alter_sys=True)
