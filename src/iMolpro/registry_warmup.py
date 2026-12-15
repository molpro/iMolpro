"""
Query the Molpro registries in a background thread during start-up.

Each registry query runs `molpro --registry ...` as a subprocess, and the first project window needs two of them,
which delays it by a few tenths of a second. They are independent of building the chooser, so start them early,
and let whoever needs the registries first call :func:`wait`.

pymolpro caches the results in module-level dictionaries that it fills in place, so they are not safe to read while
another thread is still filling them: all the queries are made by one thread, one after the other, and everything
else calls :func:`wait` before it uses a registry.
"""
import logging
import threading
import time

logger = logging.getLogger(__name__)

_thread = None


def _warm():
    start = time.perf_counter()
    try:
        import pymolpro
        pymolpro.procedures_registry()
        pymolpro.registry('dfunc')
    except Exception:
        logger.debug('registry warm-up failed; the registries will be queried when needed', exc_info=True)
    logger.debug(f'start-up: registries read in {time.perf_counter() - start:.2f} s, in the background')


def start():
    """Begin reading the registries in the background. Does nothing if already started."""
    global _thread
    if _thread is None:
        _thread = threading.Thread(target=_warm, name='registry-warm-up', daemon=True)
        _thread.start()


def wait():
    """Wait for the background reading, if it was started, so that the registries are safe to use."""
    if _thread is not None:
        _thread.join()
