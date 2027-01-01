"""The command python local_accounts.py, as the guide says it. The work is done in core/local_accounts.py."""
import runpy

if __name__ == "__main__":
    runpy.run_module("core.local_accounts",run_name="__main__",alter_sys=True)
