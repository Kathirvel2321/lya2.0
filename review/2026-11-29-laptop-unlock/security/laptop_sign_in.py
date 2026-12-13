"""Send a status notification to the paired phone after Windows sign-in."""
from security import owner_push
from storage.store import get_owner_passkey


def main():
    try:
        owner = get_owner_passkey()
        record = owner_push.load(owner, None)
        if record is None:
            return 0  # No enrolled phone currently accepts notifications.
        owner_push.send_laptop_sign_in(record, owner['origin'])
    except Exception:
        return 1  # Let Task Scheduler retry without logging subscription data.
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
