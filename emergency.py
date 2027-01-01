"""The command python emergency.py, as the guide says it. The work is done in core/emergency.py."""
import runpy

if __name__ == "__main__":
    runpy.run_module("core.emergency",run_name="__main__",alter_sys=True)
