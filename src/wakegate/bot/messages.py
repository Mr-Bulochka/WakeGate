from wakegate.wol.service import Status, WakeResult


def describe(result: WakeResult) -> str:
    name = result.host.name if result.host else ""
    match result.status:
        case Status.SENT:
            return f"{name}: sent"
        case Status.COOLDOWN:
            return f"{name}: cooldown {result.retry_after}s"
        case Status.RATE_LIMITED:
            return f"Rate limit: {result.retry_after}s"
        case Status.FAILED:
            return f"{name}: send failed"
        case Status.UNKNOWN_HOST:
            return "Unknown host"
