"""Wait for a visible change instead of sleeping a fixed time."""
import time


def wait_until(condition, timeout=5.0, interval=0.1):
    """Poll condition() until it returns something truthy. Returns that value, or None on timeout."""
    deadline = time.time() + timeout
    while True:
        value = condition()
        if value:
            return value
        if time.time() >= deadline:
            return None
        time.sleep(interval)
