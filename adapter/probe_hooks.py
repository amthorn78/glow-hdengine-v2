"""Gunicorn server hooks for the production probes (HDE-EPIC044 WU-PR-09).

Hooks only: this module states no start setting (no bind, workers, threads,
timeout or any other Gunicorn setting), so it is not a start definition. A start
loads it with ``--config python:adapter.probe_hooks``; Gunicorn applies every
module attribute whose name is a setting, and the only two here are the hooks.
Implementation Audit EC-10; review note N-4.

* ``post_worker_init`` (in each worker, after it built the application) binds
  the worker's ``alive`` flag to the application's probe state. Gunicorn's own
  SIGTERM handler clears that flag, so from then on the probes the worker still
  serves report ``stopping``. Nothing here handles a signal; draining stays
  Gunicorn's.
* ``worker_exit`` (in each worker, after its in-flight requests completed) sets
  the stopping state and writes the worker's final readiness snapshot, one
  keys-only line, when the worker had booted.

Nothing is imported at module level: the master loads this file at configuration
time and never builds the application.
"""


def post_worker_init(worker):
    from adapter import probes

    probes.bind_server_stopping(getattr(worker, "wsgi", None), lambda: not worker.alive)


def worker_exit(server, worker):
    if not getattr(worker, "booted", False):
        return
    from adapter import probes

    probes.record_stopping(getattr(worker, "wsgi", None))
