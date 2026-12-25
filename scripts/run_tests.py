"""Run every test in tests/, several test classes at a time.

The same tests as `python -m unittest discover -s tests`: each worker process loads the
whole suite once, then takes one test class after another until none is left. It fails when
a test fails, when a worker dies, or when fewer tests ran than were found.

Windows reads a project kept in WSL over a network share, several ms for every file: from
there the tests run in a temporary copy on the Windows disk, about twice as fast.
"""
import argparse
import contextlib
import io
import multiprocessing
import os
import shutil
import sys
import tempfile
import time
import unittest
from concurrent.futures import ProcessPoolExecutor, as_completed
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKERS = max(1, min(6, (os.cpu_count() or 2) - 2))  # leaves the computer usable meanwhile
# Never read by a test, and big. Anything else goes along: local test data is not in Git.
NOT_COPIED = shutil.ignore_patterns(".git", ".venv*", "build", "dist", ".impeccable",
                                    "__pycache__", ".ruff_cache")

_classes = {}  # a worker's own suite: class name -> its tests


def _load():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")  # no windows on the screen

    def tests(suite):
        for item in suite:
            if isinstance(item, unittest.TestSuite):
                yield from tests(item)
            else:
                yield item

    for test in tests(unittest.defaultTestLoader.discover("tests")):
        kind = type(test)
        # A module that cannot be imported is a test of its own, one per module.
        failed = kind.__module__ == "unittest.loader"
        name = test.id() if failed else f"{kind.__module__}.{kind.__qualname__}"
        _classes.setdefault(name, []).append(test)


def _sizes():
    return {name: len(tests) for name, tests in _classes.items()}


def _run(name):
    text, start = io.StringIO(), time.perf_counter()
    with contextlib.redirect_stdout(text), contextlib.redirect_stderr(text):
        result = unittest.TextTestRunner(stream=text, verbosity=2).run(
            unittest.TestSuite(_classes[name]))
    return (name, result.testsRun, len(result.skipped), result.wasSuccessful(),
            time.perf_counter() - start, text.getvalue())


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("-j", "--workers", type=int, default=WORKERS)
    parser.add_argument("--slowest", type=int, default=0, help="also list the N slowest classes")
    args = parser.parse_args()
    sys.stdout.reconfigure(errors="replace")  # a redirected Windows console has no UTF-8
    if not ROOT.drive.startswith("\\\\"):  # not a network share
        return run(ROOT, args)
    with tempfile.TemporaryDirectory(prefix="audio-tower-tests-",
                                     ignore_cleanup_errors=True) as folder:
        copy = Path(folder) / ROOT.name
        shutil.copytree(ROOT, copy, ignore=NOT_COPIED)
        try:
            return run(copy, args)
        finally:
            os.chdir(tempfile.gettempdir())  # Windows cannot delete the current folder


def run(root, args):
    os.chdir(root)
    sys.path.insert(0, str(root))
    start, ran, skipped, failed, times = time.perf_counter(), 0, 0, [], []
    context = multiprocessing.get_context("spawn")  # Qt does not survive a fork
    with ProcessPoolExecutor(args.workers, context, _load) as pool:
        sizes = pool.submit(_sizes).result()
        # The biggest first, so none is left running alone at the end.
        jobs = [pool.submit(_run, name) for name in sorted(sizes, key=lambda n: (-sizes[n], n))]
        for job in as_completed(jobs):
            try:
                name, count, skips, good, seconds, text = job.result()
            except BrokenProcessPool:
                break  # a crash takes the pool with it; the count below fails the run
            ran, skipped = ran + count, skipped + skips
            times.append((seconds, name))
            print(f"{'ok  ' if good else 'FAIL'} {name} ({count} tests, {seconds:.1f}s)", flush=True)
            if not good:
                failed.append(name)
                print(text, flush=True)
    for seconds, name in sorted(times, reverse=True)[:args.slowest]:
        print(f"{seconds:6.1f}s {name}")
    print(f"\nRan {ran} tests in {time.perf_counter() - start:.1f}s "
          f"({args.workers} at a time, {skipped} skipped)")
    if ran != sum(sizes.values()) or not ran:
        missing = sorted(sizes.keys() - {name for _, name in times})
        print(f"FAILED: found {sum(sizes.values())} tests but ran {ran}. A test process died or "
              f"tests were lost. Not finished: {', '.join(missing)}")
        return 1
    print(f"FAILED: {', '.join(sorted(failed))}" if failed else "OK")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
