"""Private HTTPS proxy target: paired public conversation with opt-in research, no private vault.

Run behind Tailscale Serve on loopback. The optional linked-device mode retains
recent conversation encrypted on the server.
"""
from concurrent.futures import Future
from contextlib import contextmanager, nullcontext
import hashlib
import base64
import io
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import threading
import time
import wave
from urllib.parse import urlsplit
from cloud.answering import messages_for, completed_history, needs_current_sources
from cloud.web_research import research_mode, synthesis_prompt, render_research

from fido2.server import Fido2Server
from fido2.utils import websafe_decode, websafe_encode
from fido2.webauthn import AttestedCredentialData, AuthenticationResponse, RegistrationResponse, PublicKeyCredentialRpEntity

MAX_BODY=24000
MAX_AUDIO=120*32000+44
COOKIE='__Host-lya'
VOICE_STREAM='application/x-ndjson'


def checked_origin(origin):
    if type(origin) is not str or not re.fullmatch(r'https://[a-z0-9-]+\.[a-z0-9-]+\.ts\.net(?::8443)?',origin):
        raise ValueError('Configure the exact private Tailscale HTTPS origin.')
    return origin


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


class AuthStore:
    def __init__(self,path):
        self.path=Path(path)
        if self.path.is_symlink() or self.path.parent.is_symlink():
            raise ValueError('Authentication storage cannot be a link.')
        self.path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        with self.db() as db:
            db.execute('CREATE TABLE IF NOT EXISTS binding (id INTEGER PRIMARY KEY CHECK(id=1), owner TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS invite (id INTEGER PRIMARY KEY CHECK(id=1), hash TEXT, until REAL)')
            db.execute('CREATE TABLE IF NOT EXISTS credential (id INTEGER PRIMARY KEY CHECK(id=1), data TEXT, handle TEXT, counter INTEGER, eligible INTEGER, stamp TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS speech_usage (id INTEGER PRIMARY KEY CHECK(id=1), day TEXT, calls INTEGER)')
        if os.name!='nt':
            self.path.chmod(0o600)
            if self.path.parent.stat().st_mode & 0o077:
                raise PermissionError('Authentication directory must be private.')

    @contextmanager
    def db(self):
        db=sqlite3.connect(self.path,timeout=3)
        try:
            db.execute('BEGIN IMMEDIATE')
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:db.close()

    def credential(self):
        with self.db() as db:
            row=db.execute('SELECT data,handle,counter,eligible,stamp FROM credential WHERE id=1').fetchone()
            return dict(zip(('data','handle','counter','eligible','stamp'),row)) if row else None

    def reserve_speech(self,now):
        day=time.strftime('%Y-%m-%d',time.gmtime(now))
        with self.db() as db:
            row=db.execute('SELECT day,calls FROM speech_usage WHERE id=1').fetchone()
            calls=row[1] if row and row[0]==day else 0
            if calls>=100:raise PermissionError('Daily speech limit reached. Use text.')
            db.execute('INSERT OR REPLACE INTO speech_usage VALUES(1,?,?)',(day,calls+1))

    def control(self,op,binding,now):
        if op not in ('invite','revoke') or type(binding) is not str or not re.fullmatch('[a-f0-9]{64}',binding):
            raise ValueError('Invalid connection control operation.')
        with self.db() as db:
            row=db.execute('SELECT owner FROM binding WHERE id=1').fetchone()
            if row and row[0]!=binding:raise PermissionError('Owner binding changed; trusted review required.')
            db.execute('INSERT OR IGNORE INTO binding VALUES(1,?)',(binding,))
            if op=='revoke':
                db.execute('DELETE FROM credential');db.execute('DELETE FROM invite')
                return {'revoked':True}
            if db.execute('SELECT 1 FROM credential').fetchone():return {'paired':True}
            token=secrets.token_urlsafe(32)
            db.execute('INSERT OR REPLACE INTO invite VALUES(1,?,?)',(digest(token),now+180))
            return {'token':token}

    def invited(self,token,now):
        if type(token) is not str or not re.fullmatch('[A-Za-z0-9_-]{43}',token):return False
        with self.db() as db:
            row=db.execute('SELECT hash,until FROM invite WHERE id=1').fetchone()
            return bool(row and now<row[1] and secrets.compare_digest(row[0],digest(token))
                        and not db.execute('SELECT 1 FROM credential').fetchone())

    def commit(self,token,record,now):
        with self.db() as db:
            row=db.execute('SELECT hash,until FROM invite WHERE id=1').fetchone()
            if (not row or now>=row[1] or not secrets.compare_digest(row[0],digest(token))
                    or db.execute('SELECT 1 FROM credential').fetchone()):
                raise PermissionError('Pairing expired or already used.')
            stamp=secrets.token_hex(16)
            db.execute('INSERT INTO credential VALUES(1,?,?,?,?,?)',
                       (record['data'],record['handle'],record['counter'],record['eligible'],stamp))
            db.execute('DELETE FROM invite')
            return stamp

    def accept(self,record,counter,eligible):
        with self.db() as db:
            row=db.execute('SELECT data,counter,eligible,stamp FROM credential WHERE id=1').fetchone()
            if (not row or row[0]!=record['data'] or row[3]!=record['stamp'] or eligible!=bool(row[2])
                    or ((row[1] or counter) and counter<=row[1])):
                raise PermissionError('Credential revoked, changed or replayed.')
            db.execute('UPDATE credential SET counter=? WHERE id=1',(counter,))


class Connection:
    laptop_hosted = False
    lock_workstation = None
    screen_share = None
    native_phone = None
    website_opener = None
    # The hosted bundle has no body module; the laptop service supplies its real parts.
    know_body = staticmethod(lambda text, spoken, session: (None, ''))
    owner_notes = None  # Set only on the laptop, where the encrypted store lives.
    website_researcher = None
    stream_speaker = None

    def __init__(self,origin,store,infer,clock=time.time,transcribe=None,speak=None,researcher=None,shared_memory=None,
                 device_links=None):
        self.origin=checked_origin(origin)
        self.store,self.infer,self.clock=store,infer,clock
        self.transcriber=transcribe
        self.researcher=researcher
        self.shared_memory=shared_memory
        self.links=device_links
        self.speaker=speak
        self.audio_slots=threading.BoundedSemaphore(1)
        self.rp=urlsplit(origin).hostname
        self.server=Fido2Server(PublicKeyCredentialRpEntity(id=self.rp,name='LYA Connection'),
                               attestation='none',verify_origin=lambda value:value==self.origin)
        self.server.allowed_algorithms=[p for p in self.server.allowed_algorithms if p.alg==-7]
        self.server.timeout=120000
        self.lock=threading.RLock()
        self.infer_slots=threading.BoundedSemaphore(2)
        self.ceremonies,self.sessions={},{}
        self.starts=[]
        self.timings=threading.local()

    @contextmanager
    def measure(self,stage):
        started=time.perf_counter()
        try:yield
        finally:
            values=getattr(self.timings,'values',None)
            if values is not None:values[stage]=max(0,(time.perf_counter()-started)*1000)

    def begin(self,mode,token=None,session_token=None):
        with self.lock:
            now=self.clock()
            self.ceremonies={k:v for k,v in self.ceremonies.items() if now<v['until']}
            self.sessions={k:v for k,v in self.sessions.items() if now<v['until']}
            self.starts=[t for t in self.starts if now-t<60]
            if len(self.starts)>=20 or len(self.ceremonies)>=8:raise PermissionError('Wait before retrying.')
            self.starts.append(now)
            handle=secrets.token_bytes(32)
            record=self.store.credential()
            if mode == 'lock-laptop' and self.lock_workstation is None:
                raise PermissionError('Laptop lock is not available on this connection.')
            if mode == 'share-screen' and self.screen_share is None:
                raise PermissionError('Laptop screen sharing is not available on this connection.')
            session_bound = mode in ('owner', 'lock-laptop', 'share-screen')
            if session_bound:self.session(session_token)
            if mode=='pair' and self.store.invited(token,now):
                options,state=self.server.register_begin(dict(id=handle,name='LYA owner',displayName='LYA owner'),
                    resident_key_requirement='required',user_verification='required')
            elif mode in ('login','owner','link','lock-laptop','share-screen') and record:
                if mode=='link':
                    self.link_request(token,record)
                handle=websafe_decode(record['handle'])
                challenge=hashlib.sha256(('LYA link\0'+token).encode()+secrets.token_bytes(32)).digest() if mode=='link' else None
                if mode in ('lock-laptop', 'share-screen'):
                    purpose = 'LYA lock laptop' if mode == 'lock-laptop' else 'LYA share screen'
                    challenge = hashlib.sha256(purpose.encode() + b'\0' + session_token.encode()
                                               + secrets.token_bytes(32)).digest()
                options,state=self.server.authenticate_begin([AttestedCredentialData(websafe_decode(record['data']))],
                                                              user_verification='required',challenge=challenge)
            else:raise PermissionError('Pair on the laptop first or sign in with the paired passkey.')
            ticket=secrets.token_urlsafe(32)
            self.ceremonies[ticket]=dict(mode=mode,token=token,handle=handle,record=record,state=state,until=now+120,
                                        session_token=session_token if session_bound else None)
            return dict(ticket=ticket,phase='create' if mode=='pair' else 'get',**dict(options))

    def complete(self,ticket,response,*,lock_session=None,screen_session=None,attended_screen=False):
        with self.lock:
            c=self.ceremonies.pop(ticket,None)
            if not c or self.clock()>=c['until']:raise PermissionError('Passkey attempt expired; retry.')
            if c['mode'] == 'lock-laptop':
                if self.lock_workstation is None or lock_session != c['session_token']:
                    raise PermissionError('Approve lock from the same phone session.')
                self.session(lock_session)
            elif lock_session is not None:
                raise PermissionError('This passkey proof does not authorize a laptop lock.')
            if c['mode'] == 'share-screen':
                if self.screen_share is None or screen_session != c['session_token']:
                    raise PermissionError('Request sharing from the same phone session.')
                self.session(screen_session)
            elif screen_session is not None:
                raise PermissionError('This passkey proof does not authorize screen sharing.')
            if c['mode']=='owner':self.session(c['session_token'])
            create=c['mode']=='pair'
            parsed=(RegistrationResponse if create else AuthenticationResponse).from_dict(response)
            client=parsed.response.client_data
            if client.cross_origin is not False or json.loads(bytes(client)).get('topOrigin') is not None:
                raise ValueError('Cross-origin proof is forbidden.')
            if create:
                auth=self.server.register_complete(c['state'],parsed)
                credential=auth.credential_data
                if (credential is None or credential.public_key.ALGORITHM!=-7 or not credential.credential_id
                        or parsed.raw_id!=credential.credential_id or len(bytes(credential))>8192):
                    raise ValueError('Invalid credential.')
                c['record']=dict(data=websafe_encode(bytes(credential)),handle=websafe_encode(c['handle']),
                                 counter=auth.counter,eligible=bool(auth.flags & auth.FLAG.BE))
                options,c['state']=self.server.authenticate_begin([credential],user_verification='required')
                c['mode']='confirm'
                self._flags(auth)
                self.ceremonies[ticket]=c
                return dict(ticket=ticket,phase='get',confirm=True,**dict(options)),None
            credential=AttestedCredentialData(websafe_decode(c['record']['data']))
            self.server.authenticate_complete(c['state'],[credential],parsed)
            auth=parsed.response.authenticator_data
            self._flags(auth)
            if parsed.response.user_handle is not None and parsed.response.user_handle!=c['handle']:
                raise ValueError('Wrong passkey user.')
            eligible=bool(auth.flags & auth.FLAG.BE)
            if c['mode']=='confirm':
                previous=c['record']['counter']
                if eligible!=c['record']['eligible'] or ((previous or auth.counter) and auth.counter<=previous):
                    raise ValueError('Invalid confirmation counter.')
                c['record']['counter']=auth.counter
                c['record']['stamp']=self.store.commit(c['token'],c['record'],self.clock())
            else:self.store.accept(c['record'],auth.counter,eligible)
            if c['mode'] == 'lock-laptop':
                self.session(lock_session)
                if self.screen_share is not None:
                    self.screen_share.stop()
                return {'lock_requested': self.lock_workstation()}, None
            if c['mode'] == 'share-screen':
                s = self.session(screen_session)
                return {'share': self.screen_share.request(screen_session, s['until'] - self.clock(),
                                                           owner_stamp=None if attended_screen else s['stamp'])}, None
            if c['mode']=='link':
                self.links.approve(c['token'],c['record']['stamp'])
                return {'linked':True},None
            if c['mode']=='owner':
                s=self.session(c['session_token'])
                s['owner_until']=s['until'] if self.laptop_hosted else min(s['until'],self.clock()+300)
                return self.status(c['session_token']),None
            if len(self.sessions)>=8:
                oldest=next(iter(self.sessions));old=self.sessions.pop(oldest)
                if old['active']:old['active'][1].set()
            session=secrets.token_urlsafe(32)
            until=self.clock()+900
            # Only verified phone sign-in reaches here. Linked devices use separate sessions.
            self.sessions[digest(session)]=dict(until=until,credential=c['record']['data'],stamp=c['record']['stamp'],active=None,
                                                history=[],used=set(),owner_until=until if self.laptop_hosted else 0)
            return {'verified':True},session

    @staticmethod
    def _flags(auth):
        if auth.flags & auth.FLAG.BS and not auth.flags & auth.FLAG.BE:
            raise ValueError('Invalid passkey backup flags.')

    def session(self,token):
        if type(token) is not str or not re.fullmatch('[A-Za-z0-9_-]{43}',token):raise PermissionError('Sign in first.')
        s=self.sessions.get(digest(token))
        record=self.store.credential()
        if (not s or self.clock()>=s['until'] or not record or record['data']!=s['credential']
                or record['stamp']!=s['stamp']):
            self.sessions.pop(digest(token),None)
            raise PermissionError('Session expired or revoked; sign in again.')
        if s.get('device'):
            self.links.check(s['device'])
        return s

    def status(self,token):
        with self.lock:
            s=self.session(token)
            result=dict(verified=True,expires_in=max(0,int(s['until']-self.clock())),
                        owner_verified=self.clock()<s['owner_until'],
                        owner_expires_in=max(0,int(s['owner_until']-self.clock())),
                        scope='public_chat',voice_available=self.transcriber is not None)
            if self.shared_memory is not None:result['shared_memory_demo']=True
            if self.links is not None:result['linked_history']=True
            if self.lock_workstation is not None:result['laptop_lock_available']=True
            if self.screen_share is not None:
                result['laptop_screen_available']=True
                result['laptop_video_available']=self.screen_share.video_factory is not None
            return result

    def screen_request(self, path, token, data):
        if self.screen_share is None:
            raise PermissionError('Screen sharing is unavailable.')
        with self.lock:
            try:
                self.session(token)
            except PermissionError:
                if token is not None:self.screen_share.stop(token)
                raise
            result = self.screen_share.phone(path, token, data)
        if isinstance(result, Future):
            video = path == '/screen/video'
            try:
                return result.result(timeout=5 if video else 1.25)
            except TimeoutError:
                result.cancel()
                if video:
                    raise InterruptedError('The private video offer timed out.') from None
                return {'phase': 'active', 'applied': False, 'timed_out': True}
        return result

    def link_request(self,link,record=None):
        record=record or self.store.credential()
        if self.links is None or not record:
            raise PermissionError('Set up the service phone passkey first.')
        row=self.links.request(link,record['stamp'])
        return {key:row[key] for key in ('name','code')}

    def device_request(self,path,data,bearer=None,phone=None):
        if self.links is None:
            raise PermissionError('Device linking is disabled.')
        with self.lock:
            if path=='/device/start' and set(data)=={'name'}:
                record=self.store.credential()
                if not record:raise PermissionError('Set up the service phone passkey first.')
                return self.links.start(data['name'],record['stamp'])
            if path=='/device/preview' and set(data)=={'link'}:
                return self.link_request(data['link'])
            if path=='/device/manage' and (not data or set(data)=={'remove'} and type(data['remove']) is str):
                session=self.session(phone)
                if self.clock()>=session['owner_until']:raise PermissionError('Verify owner first.')
                return {'devices':self.links.devices(session['stamp'],data.get('remove'))}
            if path=='/device/history' and not data:
                stamp=self.links.check(bearer) if bearer else self.session(phone)['stamp']
                return {'history':self.links.history(stamp)}
            if path!='/device/chat' or set(data)!={'id','text'}:
                raise ValueError('Unknown linked-device operation.')
            stamp=self.links.check(bearer)
            if type(data['text']) is not str or re.match(r'^shared memory\b',data['text'].strip(),re.I):
                raise ValueError('Linked devices can send conversation messages.')
            record=self.store.credential()
            if not record or record['stamp']!=stamp:raise PermissionError('Phone credential changed.')
            token=secrets.token_urlsafe(32)
            self.sessions[digest(token)]=dict(until=self.clock()+90,credential=record['data'],stamp=stamp,
                                             active=None,history=[],used=set(),owner_until=0,device=bearer)
        try:
            return self.chat(token,data['id'],data['text'])
        finally:
            with self.lock:self.sessions.pop(digest(token),None)

    @contextmanager
    def audio_job(self):
        # One heavy audio worker at a time keeps the existing service memory cap.
        if not self.audio_slots.acquire(blocking=False):raise ValueError('Audio is busy.')
        try:yield
        finally:self.audio_slots.release()

    @contextmanager
    def job(self,token,request_id,*,shared_digest=None):
        if type(request_id) is not str or not re.fullmatch('[a-f0-9]{32}',request_id):
            raise ValueError('Invalid request ID.')
        with self.lock:
            s=self.session(token)
            retry=shared_digest is not None and s.get('shared_used',{}).get(request_id)==shared_digest
            if s['active'] and s['active'][1].is_set() and request_id not in s['used']:
                raise InterruptedError('The previous turn is stopping.')
            if s['active'] or (request_id in s['used'] and not retry) or (len(s['used'])>=50 and not retry):
                raise PermissionError('Request already used, busy, or session limit reached. Sign in again if needed.')
            if not self.infer_slots.acquire(blocking=False):raise PermissionError('LYA is busy; try again shortly.')
            s['used'].add(request_id)
            if shared_digest is not None:s.setdefault('shared_used',{})[request_id]=shared_digest
            cancel=threading.Event();s['active']=(request_id,cancel)
        completed = False
        try:
            yield s,cancel
            completed = True
        finally:
            with self.lock:
                core = s.get('core')
                if ((cancel.is_set() or not completed) and core
                        and {'project_resume', 'natural_save'} & (core.waiting or {}).keys()):
                    core.waiting = None
                s['active']=None
            self.infer_slots.release()

    def transcribe(self,token,request_id,audio):
        if self.transcriber is None:raise ValueError('Phone hearing is not configured yet. Use text.')
        if type(audio) is not bytes or not 44<len(audio)<=MAX_AUDIO:raise ValueError('Invalid audio length.')
        try:
            with wave.open(io.BytesIO(audio),'rb') as sound:
                if (sound.getframerate(),sound.getnchannels(),sound.getsampwidth(),sound.getcomptype())!=(16000,1,2,'NONE'):
                    raise ValueError('Use mono 16 kHz PCM16.')
                frames=sound.getnframes()
                if not 1600<=frames<=120*16000 or len(sound.readframes(frames))!=frames*2:
                    raise ValueError('Use a complete recording of 0.1 to 120 seconds.')
        except (wave.Error,EOFError):raise ValueError('Invalid audio.') from None
        with self.job(token,request_id) as (s,cancel):
            with self.lock:
                self.session(token)
                if cancel.is_set():raise InterruptedError('Cancelled.')
                if not self.laptop_hosted:
                    self.store.reserve_speech(self.clock())
            with self.measure('asr'):
                with self.audio_job():text=self.transcriber(audio,cancel)
            with self.lock:
                if self.session(token) is not s or cancel.is_set():raise InterruptedError('Cancelled.')
                if self.laptop_hosted and text == '':return {'text':'','id':request_id}
                if type(text) is not str or not 1<=len(text.strip())<=4000:raise ValueError('No clear transcript.')
                return {'text':text.strip(),'id':request_id}

    def stop(self,token,request_id):
        if type(request_id) is not str or not re.fullmatch('[a-f0-9]{32}',request_id):raise ValueError('Invalid request ID.')
        with self.lock:
            s=self.session(token)
            if s['active'] and s['active'][0]==request_id:s['active'][1].set()
            elif len(s['used'])<50:s['used'].add(request_id)

    def logout(self,token):
        with self.lock:
            s=self.session(token)
            if s['active']:s['active'][1].set()
            self.sessions.pop(digest(token))
            if self.screen_share is not None:self.screen_share.stop(token)

    def chat(self,token,request_id,text,spoken=False,*,emit=None):
        if (type(text) is not str or not 1<=len(text.strip())<=4000 or type(request_id) is not str
                or not re.fullmatch('[a-f0-9]{32}',request_id)):
            raise ValueError('Use a question of up to 4000 characters.')
        if type(spoken) is not bool:raise ValueError('Invalid voice request.')
        if self.laptop_hosted and not spoken:
            from brain.typed_requests import typed_request
            text = typed_request(text)
        website = None
        if self.website_opener is not None:
            from brain import website_action
            website_text = re.sub(r'^\s*(?:private|secret):\s*', '', text, flags=re.I)
            website = website_action.parse(website_text)
            if website is not None and self.owner_notes is not None and self.owner_notes.plans(text):
                website = None  # "Open Chrome and search for ..." names an app, not a website.
        shared=re.match(r'^shared memory\b',text.strip(),re.I) is not None
        with (self.links.turn() if self.links and not shared else nullcontext(),
              self.job(token,request_id,shared_digest=digest(text) if shared else None) as (s,cancel)):
            with self.lock:
                self.session(token)
                if cancel.is_set():raise InterruptedError('Cancelled.')
                if shared or website is not None:
                    s['history'].clear()
                    if 'core' in s:s['core'].waiting=None  # A later "yes" must not answer an older question.
                system=('You are LYA. Give a direct, helpful answer. This is public conversation only. '
                'No tools, private memories, files, cameras or web search are connected to this phone route. '
                'Never claim you executed an action or saved a fact. Say clearly when a requested action is unavailable.')
                if self.laptop_hosted and spoken:
                    system += ' For ordinary spoken questions, reply conversationally in one or two short sentences. Give more detail when asked.'
                if self.researcher is not None:
                    system=system.replace('No tools, private memories, files, cameras or web search are connected to this phone route. ',
                        'Public web research is available for routed research requests. No new search was performed on this ordinary chat turn. '
                        'No private memories, files, cameras or device actions are connected. ')
                if self.owner_notes is not None:system=system.replace('private memories, ','')
                known,own_body=(None,'') if shared or website is not None else self.know_body(text,spoken,s)
                if known and 'core' in s and {'project_resume', 'natural_save'} & (s['core'].waiting or {}).keys():
                    s['core'].waiting = None
                system+=own_body
                if self.links and not shared:
                    self.links.check_turn(s['stamp'],request_id)
                    history=self.links.history(s['stamp'])
                else:history=s['history']
                messages=[] if shared else messages_for(system,history,text.strip())
            personal=self.owner_notes is not None and not shared and website is None and self.owner_notes.wants(text)
            own=None
            researching=research_mode(text) or ('smart' if needs_current_sources(text) else None)
            ask=lambda plan:self.infer(plan,cancel)
            if self.owner_notes is not None and not (shared or website is not None or personal or known):
                def check_notes():
                    with self.lock:
                        if self.session(token) is not s or cancel.is_set():raise InterruptedError('Cancelled.')
                def check_project_commit():
                    # Called under the owner store lock. No nested store or connection lock.
                    if self.sessions.get(digest(token)) is not s or cancel.is_set() or self.clock() >= s['until']:
                        raise InterruptedError('Cancelled.')
                    if self.clock() >= s['owner_until']:
                        raise PermissionError('Owner approval expired.')
                own=self.owner_notes.aside(text.strip(),s,check_notes,self.about_owner,None if researching else ask,
                                           check_project_commit=check_project_commit)
                if own.saved:
                    messages[0]['content']+=' LYA is saving this message by herself. Reply to it normally and do not mention saving or memory.'
            mode=None if shared or personal or known or own and own.answer else researching
            if website is not None:
                from cloud.web_research import private_query

                def check_website():
                    with self.lock:
                        if self.session(token) is not s or cancel.is_set():
                            raise InterruptedError('Cancelled.')
                        if self.clock() >= s['owner_until']:
                            raise PermissionError('Owner approval expired.')

                if private_query(text):
                    answer = 'Use a public topic when asking me to open and search a website.'
                elif website.address and self.clock() >= s['owner_until']:
                    answer = 'Choose Verify owner in Connection, then ask me to open the website again.'
                else:
                    answer = website_action.run(website, opener=self.website_opener,
                                                researcher=self.website_researcher, check=check_website)
            elif personal and not known:
                with self.lock:
                    if self.session(token) is not s or cancel.is_set():raise InterruptedError('Cancelled.')
                    fresh=self.clock()<s['owner_until']
                answer=(self.owner_notes.respond(text.strip(),s['stamp'],s['owner_until'],cancel,s,ask) if fresh else
                        'Choose Verify owner in Connection, then ask me again. Your notes stay on the laptop.')
            elif known:answer=known
            elif own and own.answer:answer=own.answer
            elif shared:
                if self.shared_memory is None:raise ValueError('Shared memory is not configured on this connection.')
                from brain.conversation import phone_turn
                turn=phone_turn(self,token,{'id':request_id,'text':text},cancel)
                shared_reply=self.shared_memory.respond(turn)
                answer=shared_reply['text']
            elif mode:
                if self.researcher is None:
                    raise ValueError('Current web research is not configured on this phone route; I cannot verify this answer.')
                def check():
                    with self.lock:
                        if self.session(token) is not s or cancel.is_set():raise InterruptedError('Cancelled.')
                with self.measure('research'):
                    report=self.researcher.investigate(text.strip(),mode=mode,
                        planner=lambda plan:self.infer(plan,cancel),check=check)
                check()
                messages=messages_for(synthesis_prompt(report.records,report),[],text.strip())
                with self.measure('inference'):raw=self.infer(messages,cancel)
                answer=render_research(raw,report)
            else:
                try:
                    with self.measure('inference'):answer=self.infer(messages,cancel)
                except (InterruptedError,PermissionError):raise
                except Exception:
                    if not own or not (own.before or own.after):raise
                    own.answer=answer='Chat did not answer just now.'  # The owner still hears what the notes say or what was saved.
            if type(answer) is not str or not answer.strip() or len(answer)>8000:raise ValueError('No usable answer.')
            said=answer  # The history below keeps only the model's own words.
            if own and (own.before or own.after):
                extra=len(own.before)+len(own.after)+4
                said='\n\n'.join(part for part in (own.before,answer[:8000-extra],own.after) if part)
            result={'text':said,'id':request_id}
            if (emit is not None and spoken and self.laptop_hosted and self.stream_speaker is not None
                    and self.links is None and not (shared or website is not None or mode)):
                def deliver(packet):
                    with self.lock:
                        if self.session(token) is not s or cancel.is_set():raise InterruptedError('Cancelled.')
                    emit(packet)

                deliver(result)
                try:
                    with self.measure('tts'):
                        with self.audio_job():
                            for audio in self.stream_speaker(said,cancel):
                                deliver({'audio':audio})
                except (InterruptedError,OSError,PermissionError):raise
                except Exception:result['voice_unavailable']=True
            elif spoken:
                with self.lock:
                    if self.session(token) is not s or cancel.is_set():raise InterruptedError('Cancelled.')
                    if shared:turn.check()
                try:
                    if self.speaker is None:raise ValueError('LYA voice unavailable.')
                    with self.measure('tts'):
                        with self.audio_job():audio=self.speaker(said,cancel)
                    if type(audio) is not str or len(audio)>10600000:raise ValueError('Oversize voice response.')
                    raw=base64.b64decode(audio,validate=True)
                    if not 44<len(raw)<=180*22050*2+44:raise ValueError('Invalid reply audio.')
                    with wave.open(io.BytesIO(raw),'rb') as wav:
                        if (wav.getframerate(),wav.getnchannels(),wav.getsampwidth())!=(22050,1,2):raise ValueError('Invalid reply format.')
                        if len(wav.readframes(wav.getnframes()))!=wav.getnframes()*2:raise ValueError('Incomplete reply audio.')
                    result['audio']=audio
                except InterruptedError:raise
                except Exception:result['voice_unavailable']=True
            with self.lock:
                if self.session(token) is not s or cancel.is_set():raise InterruptedError('Cancelled.')
                if shared:
                    turn.check()
                    expiry=shared_reply.get('expires_at')
                    if expiry is not None and self.clock()>=expiry:raise PermissionError('Shared memory expired before delivery.')
                if type(answer) is not str or not answer.strip() or len(answer)>8000:raise ValueError('No usable answer.')
                if shared or website is not None:s['history'].clear()
                elif personal or own and own.answer:pass  # Saved notes never join the history sent to the chat provider.
                elif self.links:
                    self.links.save(s['stamp'],completed_history(history,text.strip(),answer),request_id,s.get('device'))
                else:s['history']=completed_history(history,text.strip(),answer)
                return result


class PrivateHTTP(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,address,app):
        self.app=app
        self.slots=threading.BoundedSemaphore(8)
        super().__init__(address,Handler)

    def process_request(self,request,address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request);return
        try:super().process_request(request,address)
        except BaseException:self.slots.release();raise

    def process_request_thread(self,request,address):
        try:super().process_request_thread(request,address)
        finally:self.slots.release()


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup();self.connection.settimeout(5)

    def log_message(self,*_):pass

    def send(self,code,body,mime='application/json',cookie=None,frame_revision=None):
        nonce=secrets.token_urlsafe(20)
        if isinstance(body, bytes):
            pass
        elif type(body) is str:
            body=body.replace('__NONCE__',nonce).encode()
        else:body=json.dumps(body).encode()
        self.start_response(code,mime,nonce,len(body),cookie,frame_revision)
        self.wfile.write(body)

    def start_response(self,code,mime,nonce,length=None,cookie=None,frame_revision=None):
        self.send_response(code)
        if hasattr(self,'started'):
            values=getattr(self.server.app.timings,'values',{})
            values['request']=max(0,(time.perf_counter()-self.started)*1000)
            # Only fixed stage names and numbers leave the worker; no content or IDs.
            self.send_header('Server-Timing',', '.join(f'{stage};dur={values[stage]:.3f}'
                for stage in ('asr','research','inference','tts','request') if stage in values))
        images = "'self' blob:" if self.server.app.screen_share is not None and mime.startswith('text/html') else "'self'"
        if length is not None:self.send_header('Content-Length',str(length))
        else:self.close_connection=True
        for name,value in {'Content-Type':mime,
            'Cache-Control':'no-store','Referrer-Policy':'no-referrer','X-Content-Type-Options':'nosniff',
            'X-Frame-Options':'DENY','Permissions-Policy':'camera=(), microphone=(self)',
            'Content-Security-Policy':f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; img-src {images}; connect-src 'self'; manifest-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"}.items():
            self.send_header(name,value)
        if cookie is not None:
            self.send_header('Set-Cookie',f'{COOKIE}={cookie}; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age={900 if cookie else 0}')
        if frame_revision is not None:
            self.send_header('X-LYA-Frame',str(frame_revision))
        self.end_headers()

    def send_chat(self,app,token,data):
        started=False

        def emit(packet):
            nonlocal started
            if not started:
                started=True
                self.start_response(200,VOICE_STREAM,secrets.token_urlsafe(20))
            self.wfile.write((json.dumps(packet)+'\n').encode())

        args=(token,data['id'],data['text'],data.get('spoken',False))
        if (self.headers.get('Accept')!=VOICE_STREAM or not app.laptop_hosted
                or app.stream_speaker is None or args[-1] is not True):
            return self.send(200,app.chat(*args))
        try:
            result=app.chat(*args,emit=emit)
        except Exception:
            if not started:raise
            try:emit({'error':'Voice reply interrupted.'})
            except OSError:pass
            return
        if not started:return self.send(200,result)
        try:emit({'done':True,'voice_unavailable':result.get('voice_unavailable',False)})
        except OSError:pass

    def boundary(self,post=False):
        app=self.server.app
        if (self.headers.get_all('Host')!=[urlsplit(app.origin).netloc]
                or post and self.headers.get_all('Origin')!=[app.origin]):
            raise PermissionError('Wrong origin or host.')
        if self.headers.get('Sec-Fetch-Site') in ('cross-site','same-site'):
            raise PermissionError('Cross-site request forbidden.')

    def token(self):
        headers=self.headers.get_all('Cookie',[])
        if len(headers)!=1 or headers[0].count(COOKIE+'=')!=1:raise PermissionError('Sign in first.')
        cookie=SimpleCookie();cookie.load(headers[0])
        return cookie[COOKIE].value if COOKIE in cookie else None

    def do_GET(self):
        try:
            self.boundary()
            laptop = self.server.app.laptop_hosted
            if (self.path == '/native/authorize' and self.server.app.native_phone is not None
                    and self.server.app.screen_share is not None):
                page = Path(__file__).with_name('native_phone.html').read_text(encoding='utf-8')
                return self.send(200, page, 'text/html; charset=utf-8')
            if self.path=='/':
                page = Path(__file__).with_name('mobile.html').read_text(encoding='utf-8')
                if laptop:
                    page = page.replace('data-laptop="false"', 'data-laptop="true"')
                    page = page.replace('<!-- home screen icon -->', '<link rel="apple-touch-icon" href="/lya-icon.png">')
                return self.send(200,page,'text/html; charset=utf-8')
            if self.path=='/manifest.webmanifest':
                manifest = dict(name='LYA',short_name='LYA',start_url='/',display='standalone',background_color='#091016',theme_color='#091016')
                if laptop:
                    manifest['icons'] = [dict(src='/lya-icon.png', sizes='180x180', type='image/png')]
                return self.send(200,manifest,'application/manifest+json')
            if laptop and self.path in ('/lya-icon.png', '/lya-crystal.png'):
                assets = Path(__file__).resolve().parents[1] / 'desktop/assets'
                name = 'lya-phone-icon.png' if self.path == '/lya-icon.png' else 'lya-phone-crystal.png'
                return self.send(200,(assets / name).read_bytes(),'image/png')
            self.send(404,{'error':'Not available.'})
        except (ValueError,PermissionError):self.send(403,{'error':'Private connection required.'})

    def do_POST(self):
        self.started=time.perf_counter()
        self.server.app.timings.values={}
        try:
            self.boundary(post=True)
            length=self.headers.get_all('Content-Length',[])
            audio=self.path=='/transcribe'
            if (self.headers.get('Transfer-Encoding') or len(length)!=1 or not length[0].isdigit()
                    or not 2<=int(length[0])<=(MAX_AUDIO if audio else MAX_BODY)
                    or self.headers.get_all('Content-Type')!=['audio/wav' if audio else 'application/json']):
                raise ValueError('Invalid request size or format.')
            if audio:
                token=self.token();self.server.app.status(token)
                ids=self.headers.get_all('X-LYA-Request',[])
                if len(ids)!=1:raise ValueError('Invalid request ID.')
            raw=self.rfile.read(int(length[0]))
            if len(raw)!=int(length[0]):raise ValueError('Incomplete request.')
            if audio:return self.send(200,self.server.app.transcribe(token,ids[0],raw))
            def unique(pairs):
                d={}
                for k,v in pairs:
                    if k in d:raise ValueError('Duplicate field.')
                    d[k]=v
                return d
            data=json.loads(raw,object_pairs_hook=unique)
            if type(data) is not dict:raise ValueError('Invalid request.')
            app=self.server.app
            if self.path in ('/native/start', '/native/options', '/native/prove', '/native/exchange'):
                if app.native_phone is None:
                    raise PermissionError('Native screen sharing is unavailable.')
                body,cookie=app.native_phone.request(self.path.removeprefix('/native/'),data)
                return self.send(200,body,cookie=cookie)
            if self.path=='/auth/begin' and set(data)<= {'mode','token'} and 'mode' in data:
                session = self.token() if data['mode'] in ('owner', 'lock-laptop', 'share-screen') else None
                return self.send(200,app.begin(data['mode'],data.get('token'),session))
            if (self.path == '/auth/lock-laptop' and set(data) == {'ticket','response'}
                    and type(data['ticket']) is str):
                body, _ = app.complete(data['ticket'], data['response'], lock_session=self.token())
                return self.send(200,body)
            if (self.path == '/auth/share-screen' and set(data) == {'ticket','response'}
                    and type(data['ticket']) is str):
                body, _ = app.complete(data['ticket'], data['response'], screen_session=self.token())
                return self.send(200,body)
            if self.path=='/auth/complete' and set(data)=={'ticket','response'} and type(data['ticket']) is str:
                body,cookie=app.complete(data['ticket'],data['response']);return self.send(200,body,cookie=cookie)
            if self.path.startswith('/device/'):
                auth=self.headers.get_all('Authorization',[])
                if auth and (len(auth)!=1 or not auth[0].startswith('Bearer ')):
                    raise PermissionError('Device credential required.')
                bearer=auth[0][7:] if auth else None
                phone=self.token() if self.path=='/device/manage' or self.path=='/device/history' and not auth else None
                return self.send(200,app.device_request(self.path,data,bearer,phone))
            token=self.token()
            if self.path in ('/screen/frame', '/screen/input', '/screen/stop',
                             '/screen/video', '/screen/video/stop'):
                body = app.screen_request(self.path, token, data)
                if self.path == '/screen/frame' and isinstance(body, tuple):
                    frame, revision = body
                    return self.send(200, frame, 'image/jpeg', frame_revision=revision)
                return self.send(200, body)
            if self.path=='/session' and not data:return self.send(200,app.status(token))
            if self.path=='/chat' and {'id','text'}<=set(data)<= {'id','text','spoken'}:
                return self.send_chat(app,token,data)
            if self.path=='/stop' and set(data)=={'id'} and type(data['id']) is str:
                app.stop(token,data['id']);return self.send(200,{'stopped':True})
            if self.path=='/logout' and not data:
                app.logout(token);return self.send(200,{'locked':True},cookie='')
            raise ValueError('Unknown operation or fields.')
        except InterruptedError:self.send(409,{'error':'Cancelled.'})
        except PermissionError:self.send(403,{'error':'Sign in or retry the approved pairing.'})
        except (ValueError,KeyError,TypeError,RecursionError,UnicodeError) as exc:
            if getattr(exc,'shared_memory_uncertain',False):self.send(503,{'error':str(exc)})
            else:self.send(400,{'error':'Request rejected; retry.'})
        except Exception:self.send(503,{'error':'Connection unavailable; no action was taken.'})
        finally:self.server.app.timings.values=None

