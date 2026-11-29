"""Notify the paired phone of Windows sign-in or unlock."""
import argparse
from security import owner_push
from storage.store import get_owner_passkey


def main(*, unlock=False):
    try:
        owner = get_owner_passkey()
        record = owner_push.load(owner, None)
        if record is None:
            return 0  # No enrolled phone currently accepts notifications.
        send = owner_push.send_laptop_unlock if unlock else owner_push.send_laptop_sign_in
        send(record, owner['origin'])
    except Exception:
        return 1  # Let Task Scheduler retry without logging subscription data.
    return 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--unlock', action='store_true')
    raise SystemExit(main(unlock=parser.parse_args().unlock))
