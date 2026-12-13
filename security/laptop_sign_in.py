"""Notify the paired phone of Windows sign-in or unlock."""
import argparse
import time

from security import owner_push
from storage.store import get_owner_passkey


STORE_UNAVAILABLE = 10
PHONE_SUBSCRIPTION_UNAVAILABLE = 11
PUSH_UNREACHABLE = 12
PUSH_FAILED = 13


def _send_sign_in(record, origin):
    from pywebpush import WebPushException
    from requests.exceptions import ConnectionError, SSLError

    for delay in (0, 5, 10, 20):
        if delay:
            time.sleep(delay)
        try:
            owner_push.send_laptop_sign_in(record, origin)
        except SSLError:
            return PUSH_FAILED
        except ConnectionError:
            continue
        except WebPushException as exc:
            status = exc.response.status_code if exc.response is not None else None
            if status in (404, 410):
                return PHONE_SUBSCRIPTION_UNAVAILABLE
            if status not in (502, 503, 504):
                return PUSH_FAILED
        else:
            return 0
    return PUSH_UNREACHABLE


def main(*, unlock=False):
    try:
        owner = get_owner_passkey()
        record = owner_push.load(owner, None)
    except Exception:
        return 1 if unlock else STORE_UNAVAILABLE
    if record is None:
        return 0 if unlock else PHONE_SUBSCRIPTION_UNAVAILABLE

    try:
        if not unlock:
            return _send_sign_in(record, owner['origin'])
        owner_push.send_laptop_unlock(record, owner['origin'])
    except Exception:
        return 1 if unlock else PUSH_FAILED  # No private details in Task Scheduler.
    return 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--unlock', action='store_true')
    raise SystemExit(main(unlock=parser.parse_args().unlock))
