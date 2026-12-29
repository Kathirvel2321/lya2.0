"""Content-free stage timing checks with synthetic auth, audio and providers only."""
import base64
import http.client
import json
import re
import threading
import time
import unittest

import test_mobile as fixtures
from test_mobile_voice import sound


class TimingChecks(unittest.TestCase):
    setUp=fixtures.MobileChecks.setUp
    response=fixtures.MobileChecks.response
    start_pair=fixtures.MobileChecks.start_pair
    pair=fixtures.MobileChecks.pair

    def start_http(self):
        token=self.pair()
        self.http=fixtures.PrivateHTTP(('127.0.0.1',0),self.app)
        thread=threading.Thread(target=self.http.serve_forever,daemon=True);thread.start()
        self.addCleanup(lambda:(self.http.shutdown(),self.http.server_close(),thread.join(2)))
        return token

    def request(self,token,path,data,request_id='c'*32):
        connection=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=3)
        headers={'Host':'lya.synthetic.ts.net','Origin':fixtures.ORIGIN,
                 'Content-Type':'application/json','Cookie':fixtures.COOKIE+'='+token}
        if path=='/transcribe':
            headers.update({'Content-Type':'audio/wav','X-LYA-Request':request_id});body=data
        else:body=json.dumps(data)
        started=time.perf_counter()
        connection.request('POST',path,body,headers)
        reply=connection.getresponse();first=(time.perf_counter()-started)*1000
        raw=reply.read();elapsed=(time.perf_counter()-started)*1000
        header=reply.getheader('Server-Timing');connection.close()
        self.assertRegex(header,r'^(?:(?:asr|inference|tts|request);dur=\d+\.\d{3})(?:, (?:asr|inference|tts|request);dur=\d+\.\d{3})*$')
        values={name:float(value) for name,value in re.findall(r'(\w+);dur=([\d.]+)',header)}
        self.assertTrue(all(0<=n<=elapsed+1 for n in values.values()))
        return reply.status,json.loads(raw),values,first,elapsed

    def test_spoken_stages_and_content_free_header(self):
        token=self.start_http()
        self.app.speaker=lambda text,cancel:base64.b64encode(sound(rate=22050)).decode()
        code,body,values,_,_=self.request(token,'/chat',{'id':'a'*32,'text':'FAKE_PRIVATE_MARKER','spoken':True})
        self.assertEqual(code,200);self.assertIn('audio',body)
        self.assertEqual(set(values),{'inference','tts','request'})
        self.assertGreaterEqual(values['request']+.001,values['inference']+values['tts'])
        self.assertNotIn(b'FAKE_PRIVATE_MARKER',self.store.path.read_bytes())
        self.assertIsNone(getattr(self.app.timings,'values',None))

    def test_failures_cancellation_and_voice_fallback_are_measured(self):
        token=self.start_http()
        def fail(messages,cancel):raise RuntimeError('FAKE_SECRET')
        self.app.infer=fail
        code,body,values,_,_=self.request(token,'/chat',{'id':'a'*32,'text':'fake'})
        self.assertEqual(code,503);self.assertEqual(set(values),{'inference','request'})
        self.assertNotIn('FAKE_SECRET',json.dumps(body))
        def cancel(messages,event):event.set();return 'discard'
        self.app.infer=cancel
        code,_,values,_,_=self.request(token,'/chat',{'id':'b'*32,'text':'fake'})
        self.assertEqual(code,409);self.assertIn('inference',values)
        self.app.infer=lambda *args:'Synthetic reply.'
        self.app.speaker=lambda *args:(_ for _ in ()).throw(RuntimeError('FAKE_SECRET'))
        code,body,values,_,_=self.request(token,'/chat',{'id':'d'*32,'text':'fake','spoken':True})
        self.assertEqual(code,200);self.assertTrue(body['voice_unavailable']);self.assertIn('tts',values)

    def test_transcription_and_auth_rejection_do_not_reuse_other_stage_timings(self):
        token=self.start_http();self.app.transcriber=lambda *args:'Synthetic words'
        code,_,values,_,_=self.request(token,'/transcribe',sound())
        self.assertEqual(code,200);self.assertEqual(set(values),{'asr','request'})
        code,_,values,_,_=self.request('x'*43,'/chat',{'id':'a'*32,'text':'fake'})
        self.assertEqual(code,403);self.assertEqual(set(values),{'request'})
        code,_,values,_,_=self.request(token,'/chat',{'id':'b'*32,'text':'fake'})
        self.assertEqual(code,200);self.assertEqual(set(values),{'inference','request'})

    def test_laptop_voice_stream_delivers_first_clip_while_synthesis_is_still_running(self):
        token=self.start_http()
        self.app.laptop_hosted=True
        release=threading.Event()
        audio=base64.b64encode(sound(rate=22050)).decode()

        def synthesize(text,cancel):
            self.assertEqual(text,'Synthetic reply.')
            yield audio
            if release.wait(3):yield audio

        self.app.stream_speaker=synthesize
        connection=http.client.HTTPConnection('127.0.0.1',self.http.server_port,timeout=2)
        try:
            request_id='f'*32
            connection.request('POST','/chat',json.dumps({'id':request_id,'text':'Synthetic question','spoken':True}),{
                'Host':'lya.synthetic.ts.net','Origin':fixtures.ORIGIN,'Cookie':fixtures.COOKIE+'='+token,
                'Content-Type':'application/json','Accept':'application/x-ndjson'})
            reply=connection.getresponse()
            self.assertEqual(reply.getheader('Content-Type'),'application/x-ndjson')
            self.assertEqual(json.loads(reply.readline()),{'text':'Synthetic reply.','id':request_id})
            self.assertEqual(json.loads(reply.readline()),{'audio':audio})
            release.set()
            self.assertEqual(json.loads(reply.readline()),{'audio':audio})
            self.assertEqual(json.loads(reply.readline()),{'done':True,'voice_unavailable':False})
            self.assertEqual(reply.read(),b'')
        finally:
            release.set()
            connection.close()

    def test_stream_starts_with_shorter_phrase_and_preserves_rest(self):
        from cloud.mobile_tts import MAX_SPAN, speech_spans
        text = ('For this afternoon, review the chapter notes before going through the practice exercises '
                'you marked with questions, then write down the parts you want to go over tomorrow.')
        chunks = [part for part, _ in speech_spans(text, first_limit=84)]
        self.assertLessEqual(len(chunks[0]),84)
        self.assertGreater(len(chunks[1]),84)
        self.assertTrue(all(len(chunk) <= MAX_SPAN for chunk in chunks))
        self.assertEqual(' '.join(chunks),text)

    def test_laptop_voice_stream_rechecks_cancellation_before_each_clip(self):
        token=self.pair()
        self.app.laptop_hosted=True
        request_id='e'*32
        self.app.stream_speaker=lambda text,cancel:iter(['first','late'])
        packets=[]

        def emit(packet):
            packets.append(packet)
            if 'audio' in packet:self.app.stop(token,request_id)

        with self.assertRaises(InterruptedError):
            self.app.chat(token,request_id,'Synthetic question',True,emit=emit)
        self.assertEqual(packets,[{'text':'Synthetic reply.','id':request_id},{'audio':'first'}])
        self.assertEqual(self.app.session(token)['history'],[])

    def test_timers_are_thread_local_and_monotonic(self):
        from unittest.mock import patch
        self.app.timings.values={}
        seen=[]
        def worker():
            seen.append(getattr(self.app.timings,'values',None))
            self.app.timings.values={'tts':42}
        thread=threading.Thread(target=worker);thread.start();thread.join(2)
        self.assertEqual(seen,[None]);self.assertEqual(self.app.timings.values,{})
        with patch('cloud.mobile.time.perf_counter',side_effect=[10,10.025]):
            with self.app.measure('inference'):pass
        self.assertAlmostEqual(self.app.timings.values['inference'],25)

    def test_stop_can_cancel_while_stream_write_is_waiting(self):
        token = self.pair()
        self.app.laptop_hosted = True
        self.app.stream_speaker = lambda text, cancel: iter(['late clip'])
        writing, released, stopped = threading.Event(), threading.Event(), threading.Event()
        request_id = 'f' * 32
        packets = []
        failures = []

        def emit(packet):
            packets.append(packet)
            writing.set()
            released.wait(3)

        def reply():
            try:
                self.app.chat(token, request_id, 'Synthetic question', True, emit=emit)
            except Exception as error:
                failures.append(error)

        worker = threading.Thread(target=reply)
        stop = threading.Thread(target=lambda: (self.app.stop(token, request_id), stopped.set()))
        worker.start()
        try:
            self.assertTrue(writing.wait(2))
            stop.start()
            self.assertTrue(stopped.wait(1))
        finally:
            released.set()
            worker.join(3)
            if stop.ident:
                stop.join(3)
        self.assertEqual(len(packets), 1)
        self.assertEqual(len(failures), 1)
        self.assertIsInstance(failures[0], InterruptedError)


if __name__=='__main__':unittest.main()
