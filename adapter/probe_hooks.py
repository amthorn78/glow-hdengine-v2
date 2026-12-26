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
  Gunicorn's. It also gives Gunicorn ``write_error`` below (HDE-CRD-0006
  WU-PR-05).
* ``worker_exit`` (in each worker, after its in-flight requests completed) sets
  the stopping state and writes the worker's final readiness snapshot, one
  keys-only line, when the worker had booted.

Nothing is imported at module level: the master loads this file at configuration
time and never builds the application.
"""


def write_error(sock, status_int, reason, mesg):
    """``gunicorn.util.write_error`` of Gunicorn 23.0.0, with the bytes it sends on Python 3.12.

    From Python 3.14, ``textwrap.dedent`` turns the template's blank ``\\r\\n`` line
    into ``\\n``, so Gunicorn's own error answers end their headers with
    ``\\r\\n\\n``, which strict HTTP clients reject. Newer Gunicorn releases, up to
    27.0.1, have the same code.
    """
    import html

    from gunicorn import util

    page = (
        "<html>\n  <head>\n    <title>%(reason)s</title>\n  </head>\n  <body>\n"
        "    <h1><p>%(reason)s</p></h1>\n    %(mesg)s\n  </body>\n</html>\n"
    ) % {"reason": reason, "mesg": html.escape(mesg)}
    head = (
        f"HTTP/1.1 {status_int} {reason}\r\nConnection: close\r\n"
        f"Content-Type: text/html\r\nContent-Length: {len(page)}\r\n\r\n"
    )
    util.write_nonblock(sock, (head + page).encode("latin1"))


def post_worker_init(worker):
    from gunicorn import util

    from adapter import probes

    util.write_error = write_error
    probes.bind_server_stopping(getattr(worker, "wsgi", None), lambda: not worker.alive)


def worker_exit(server, worker):
    if not getattr(worker, "booted", False):
        return
    from adapter import probes

    probes.record_stopping(getattr(worker, "wsgi", None))
