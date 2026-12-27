# Regression fixtures

The Python tests replay three pairs of local benchmark reviews using public CPython
summaries. The verification folders keep the two decisions, token counts, source
removal results and SDK timing needed to check the ledger. The last pair also
includes the timing of browser actions. The story fixture lets the tests check
that a recorded browser run is distinct from the original tracing experiment.

Trace and span IDs in these five test fixtures are synthetic. They preserve
relationships across records and cannot be used to open Sentry traces.
The SDK timestamps use an artificial time origin, preserving the measured
intervals. Source file paths and frame names have been removed.
No images, credentials or private dashboard links are required for these tests.
