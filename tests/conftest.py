import asyncio
import tkinter as tk

import pytest

from NiimPrintX.ui.widget.TabbedIconGrid import TabbedIconGrid

# shared_app replaces load_icons for the session; tests of the real one use this
REAL_LOAD_ICONS = TabbedIconGrid.load_icons


@pytest.fixture(scope="session")
def shared_app():
    """One LabelPrinterApp for the whole test session.

    Creating many Tk interpreters in one process intermittently fails on Windows
    ("Can't find a usable init.tcl"), so GUI tests share this one and reset what they change.
    """
    from NiimPrintX.ui.main import LabelPrinterApp
    from NiimPrintX.ui.widget.TabbedIconGrid import TabbedIconGrid
    with pytest.MonkeyPatch.context() as mp:
        # The icon grid fills itself from a thread that needs a running mainloop; tests do not run one.
        mp.setattr(TabbedIconGrid, "load_icons", lambda *a: None)
        try:
            application = LabelPrinterApp()
        except tk.TclError as e:
            if "display" in str(e).lower():
                pytest.skip(f"no display: {e}")
            raise
        application.load_resources()
        application.update()
        yield application
        loop = application.async_loop

        async def shutdown():
            # cancel the heartbeat loop and let it finish, so no task is destroyed while pending
            tasks = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

        asyncio.run_coroutine_threadsafe(shutdown(), loop).result(timeout=5)
        loop.call_soon_threadsafe(loop.stop)
        application.destroy()
