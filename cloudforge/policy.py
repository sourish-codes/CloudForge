"""Small, deterministic autoscaling policy for a local educational cluster."""
import math

WINDOW_SECONDS = 5
COOLDOWN_SECONDS = 15

def recommendation(rate, current, minimum, maximum, target):
    """Scale by at most one replica per decision; use hysteresis for downscaling."""
    needed = min(maximum, max(minimum, math.ceil(rate / target)))
    if current < minimum: return current + 1
    if current > maximum: return current - 1
    if needed > current and rate > target * current: return current + 1
    if needed < current and rate < target * max(1,current-1) * .65: return current - 1
    return current

def validate_policy(enabled, minimum, maximum, target):
    if type(enabled) is not bool: raise ValueError("Autoscaling requires true or false")
    if type(minimum) is not int or type(maximum) is not int or not 1 <= minimum <= maximum <= 6:
        raise ValueError("Autoscaling must use 1–6 replicas, minimum no greater than maximum")
    if type(target) not in (int,float) or not 1 <= target <= 100:
        raise ValueError("Target must be 1–100 requests/second per replica")
