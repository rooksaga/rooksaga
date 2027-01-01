"""The command python own_keys.py, as the guide says it. The work is done in core/own_keys.py."""
import runpy

if __name__ == "__main__":
    runpy.run_module("core.own_keys",run_name="__main__",alter_sys=True)
