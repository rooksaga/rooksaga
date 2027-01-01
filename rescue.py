"""The command python rescue.py, as the guide says it. The work is done in core/rescue.py."""
import runpy

if __name__ == "__main__":
    runpy.run_module("core.rescue",run_name="__main__",alter_sys=True)
