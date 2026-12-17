import functools
import json
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, Optional

DEFAULT_SHIELD_URL = "https://meridianliquidity.com"

class ToxicLiquidityHalted(RuntimeError):
    """Raised when Meridian MLSI exceeds the configured execution threshold."""

class MeridianShield:
    def __init__(self, base_url: str = DEFAULT_SHIELD_URL, max_mlsi: float = 65.0, timeout: float = 2.0, fail_open: bool = False):
        self.base_url = base_url.rstrip("/")
        self.max_mlsi = max_mlsi
        self.timeout = timeout
        self.fail_open = fail_open

    def check(self, asset: Optional[str] = None, max_mlsi: Optional[float] = None) -> Dict[str, Any]:
        params = {"max_mlsi": max_mlsi if max_mlsi is not None else self.max_mlsi}
        if asset:
            params["asset"] = asset
        url = f"{self.base_url}?{urllib.parse.urlencode(params)}"
        req = urllib.request.Request(url, headers={"User-Agent": "meridian-shield-py/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            return {
                "protocol": "MERIDIAN-SHIELD-V1",
                "status": "UNREACHABLE",
                "safe_to_execute": self.fail_open,
                "recommended_action": "EXECUTE" if self.fail_open else "PAUSE_EXECUTION",
                "error": str(exc)
            }

    def is_safe(self, asset: Optional[str] = None, max_mlsi: Optional[float] = None) -> bool:
        return bool(self.check(asset=asset, max_mlsi=max_mlsi).get("safe_to_execute", False))

def shield_guard(asset: Optional[str] = None, max_mlsi: float = 65.0, fail_open: bool = False):
    client = MeridianShield(max_mlsi=max_mlsi, fail_open=fail_open)
    def decorator(fn: Callable):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            verdict = client.check(asset=asset, max_mlsi=max_mlsi)
            if not verdict.get("safe_to_execute", False):
                raise ToxicLiquidityHalted(
                    f"Execution paused by Meridian Shield [{verdict.get('status')}] "
                    f"MLSI={verdict.get('mlsi')} (threshold={max_mlsi})"
                )
            return fn(*args, **kwargs)
        return wrapper
    return decorator
