"""Benchmark validation package.

Standalone trace validation uses only the frozen benchmarks_v2 case JSON and
an execution trace; it does not import or trust backend code, solver plans, or
reported metrics::

    python3 -m benchmarks.validator CASE.json TRACE.json

``TRACE.json`` may be a raw trace list or a full benchmark output object with a
``trace`` field. The command prints the validator result as JSON and exits
nonzero for an illegal trace. ``complete`` and ``deadline_ok`` are independent
outcome fields: a legal trace can be incomplete, and a complete legal trace can
still be late. JSON schemas for inputs, validator results, and full benchmark
outputs are in ``benchmarks/schemas/``.
"""

def __getattr__(name):
    if name == "validate":
        from .validator import validate

        return validate
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = ["validate"]
