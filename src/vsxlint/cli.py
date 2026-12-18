"""Command-line wrapper over ``vsxlint.api``.

Parses flags, calls the library, writes outputs, sets the exit code. Holds no
check logic and does no catalog I/O. May import only ``vsxlint.api``,
``vsxlint.report`` and ``vsxlint.models``. See AGENTS.md (Module Boundaries).
"""
