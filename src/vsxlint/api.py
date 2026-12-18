"""Orchestrator: the only module that calls adapters.

Resolves the target, passes typed adapter results into checks and plotting,
and maps adapter ``Unavailable`` results to ``NOT_CHECKED`` findings.
Must not import ``vsxlint.cli``. See AGENTS.md (Module Boundaries).
"""
