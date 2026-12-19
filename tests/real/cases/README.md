# Real-object reference notes

One `<case_id>.yaml` per real star (TESTING.md §5, TP-44). A note holds the
object's designation, the audit inputs, the query URLs and SHA-256 of the
recorded responses, and the expected outcome: references only, never response
content. The responses themselves live outside the repository in
`$VARSTAR_PREFLIGHT_REAL_DATA_DIR/<case_id>/`, written by
`tests/tools/record_fixture.py`.
