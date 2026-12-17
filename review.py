"""The single way the automation stops: hand the case to a person, with the reason.

"When in doubt, skip": anything ambiguous, missing or inconsistent raises
ManualReview instead of guessing. run.py catches it, logs the reason, keeps
the screenshots and exits with a non-zero code.
"""


class ManualReview(Exception):
    pass
