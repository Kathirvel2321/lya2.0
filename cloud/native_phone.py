"""One-use handoff from the iOS system passkey sheet to the native client."""
import hmac
import re
import secrets

from cloud.mobile import digest


def token(value):
    return type(value) is str and re.fullmatch(r'[A-Za-z0-9_-]{43}', value) is not None


class NativePhone:
    def __init__(self, connection):
        self.connection = connection
        self.flows = {}

    def request(self, operation, data):
        app = self.connection
        if not app.laptop_hosted or app.screen_share is None:
            raise PermissionError('Native screen sharing is unavailable.')
        with app.lock:
            now = app.clock()
            self.flows = {key: flow for key, flow in self.flows.items() if now < flow['until']}
            if operation == 'start':
                if (set(data) != {'challenge'}
                        or type(data['challenge']) is not str
                        or not re.fullmatch(r'[0-9a-f]{64}', data['challenge'])):
                    raise ValueError('Invalid handoff.')
                if len(self.flows) >= 8:
                    raise PermissionError('Wait before retrying.')
                options = app.begin('login')
                flow_id = secrets.token_urlsafe(32)
                self.flows[digest(flow_id)] = dict(until=now + 240, options=options,
                    challenge=data['challenge'], session=None)
                return {'flow': flow_id}, None
            if not token(data.get('flow')):
                raise ValueError('Invalid handoff.')
            key = digest(data['flow'])
            flow = self.flows.get(key)
            if flow is None:
                raise PermissionError('Sign-in expired.')
            if operation == 'options' and set(data) == {'flow'} and 'options' in flow:
                return self._options(flow), None
            if operation == 'prove' and set(data) == {'flow', 'response'} and 'options' in flow:
                options = flow.pop('options')
                session = flow['session']
                try:
                    body, cookie = app.complete(options['ticket'], data['response'],
                                               screen_session=session, attended_screen=bool(session))
                    if session:
                        flow.update(share=body['share'], until=now + 10)
                        return {'ready': True}, None
                    flow['session'] = cookie
                    flow['options'] = app.begin('share-screen', session_token=cookie)
                    return self._options(flow), None
                except Exception:
                    self.flows.pop(key, None)
                    if flow['session']:
                        app.logout(flow['session'])
                    raise
            if operation == 'exchange' and set(data) == {'flow', 'verifier'}:
                verifier = data['verifier']
                if ('share' not in flow or not token(verifier)
                        or not hmac.compare_digest(digest(verifier), flow['challenge'])):
                    raise PermissionError('Device verification failed.')
                self.flows.pop(key)
                app.session(flow['session'])
                return {'share': flow['share']}, flow['session']
            raise ValueError('Invalid handoff operation.')

    @staticmethod
    def _options(flow):
        return {key: value for key, value in flow['options'].items() if key != 'ticket'}
