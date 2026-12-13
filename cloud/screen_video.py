"""One receive-only WebRTC viewer for an approved laptop screen share."""
import asyncio
from concurrent.futures import Future
from fractions import Fraction
from ipaddress import IPv4Address, IPv4Network
from threading import Event, Lock, Thread
import time

import numpy as np
from aiortc import RTCConfiguration, RTCPeerConnection, RTCSessionDescription, VideoStreamTrack
from aiortc.mediastreams import MediaStreamError
from aiortc.sdp import SessionDescription
from av import VideoFrame


CAPTURE_INTERVAL_MS = 67
NEGOTIATION_TIMEOUT = 4
TAILNET_IPS = IPv4Network('100.64.0.0/10')
VIDEO_CLOCK = 90000


def tailnet_address(value):
    try:
        return IPv4Address(value) in TAILNET_IPS
    except ValueError:
        return False


def host_candidates(description, allowed, *, wait_for_peer=False):
    """Advertise only the selected private path. Never resolve supplied mDNS names."""
    lines = []
    for line in description.splitlines():
        if line.startswith('a=candidate:'):
            fields = line.split()
            if (len(fields) < 8 or fields[1] != '1' or fields[2].lower() != 'udp'
                    or fields[6:8] != ['typ', 'host'] or not allowed(fields[4])):
                continue
        if wait_for_peer and line == 'a=end-of-candidates':
            # A browser may hide its local addresses. Allow its inbound ICE check
            # to establish a peer-reflexive candidate after it receives our answer.
            continue
        lines.append(line)
    return '\r\n'.join(lines) + '\r\n'


def video_offer(sdp):
    if type(sdp) is not str or not 1 <= len(sdp) <= 16384:
        raise ValueError('Invalid screen video offer.')
    parsed = SessionDescription.parse(sdp)
    if (len(parsed.media) != 1 or parsed.media[0].kind != 'video'
            or parsed.media[0].direction != 'recvonly' or not parsed.media[0].port):
        raise ValueError('Only a receive-only screen video track can be negotiated.')
    return RTCSessionDescription(host_candidates(sdp, tailnet_address, wait_for_peer=True), 'offer')


class ScreenTrack(VideoStreamTrack):
    def __init__(self, source):
        super().__init__()
        self.source = source
        self.origin = time.monotonic()
        self.next_frame = self.origin

    async def recv(self):
        await asyncio.sleep(max(0, self.next_frame - time.monotonic()))
        while not self.source.stopped.is_set():
            image = self.source.latest()
            if image is not None:
                break
            await asyncio.sleep(.02)
        else:
            raise MediaStreamError
        self.next_frame = time.monotonic() + CAPTURE_INTERVAL_MS / 1000
        rgb = image.convertToFormat(image.Format.Format_RGB888)
        # H.264 requires even chroma dimensions. Preserve Qt's row padding.
        height, width = rgb.height() & ~1, rgb.width() & ~1
        rows = np.frombuffer(rgb.constBits(), dtype=np.uint8).reshape(rgb.height(), rgb.bytesPerLine())
        pixels = rows[:height, :width * 3].reshape(height, width, 3)
        frame = VideoFrame.from_ndarray(pixels, format='rgb24')
        if self.source.stopped.is_set():
            raise MediaStreamError
        frame.pts = int((time.monotonic() - self.origin) * VIDEO_CLOCK)
        frame.time_base = Fraction(1, VIDEO_CLOCK)
        return frame


class ScreenVideo:
    """Qt publishes the latest immutable image. A separate thread owns the peer."""
    capture_interval = CAPTURE_INTERVAL_MS

    def __init__(self, address, view, offer):
        self.view = view
        self.address = address
        self.offer = video_offer(offer)
        self.answer = Future()
        self.stopped = Event()
        self.finished = Event()
        self.connected = Event()
        self.lock = Lock()
        self.image = None

    def start(self):
        Thread(target=self._run, name='LYA screen video', daemon=True).start()
        return self.answer

    def publish(self, image):
        with self.lock:
            if not self.stopped.is_set():
                self.image = image

    def latest(self):
        with self.lock:
            return self.image

    def close(self):
        self.stopped.set()
        with self.lock:
            self.image = None

    def accepts_input(self, view):
        return view == self.view and self.connected.is_set() and not self.stopped.is_set()

    def _run(self):
        try:
            asyncio.run(self._serve())
        except Exception:
            pass  # SDP and network failures fall back to the private JPEG viewer.
        finally:
            if not self.answer.done() and self.answer.set_running_or_notify_cancel():
                self.answer.set_exception(InterruptedError('Screen video is unavailable.'))
            self.close()
            self.finished.set()

    async def _serve(self):
        peer = RTCPeerConnection(RTCConfiguration(iceServers=[]))
        track = ScreenTrack(self)

        @peer.on('connectionstatechange')
        def connection_changed():
            if peer.connectionState == 'connected':
                self.connected.set()
            else:
                self.connected.clear()

        try:
            async with asyncio.timeout(NEGOTIATION_TIMEOUT):
                await peer.setRemoteDescription(self.offer)
                peer.addTrack(track)
                await peer.setLocalDescription(await peer.createAnswer())
            description = SessionDescription.parse(host_candidates(
                peer.localDescription.sdp, lambda address: address == self.address,
            ))
            media = description.media[0]
            if not media.ice_candidates:
                raise InterruptedError('No private video route.')
            # Keep the media's default destination consistent with the offered candidate.
            media.host, media.port = self.address, media.ice_candidates[0].port
            if media.rtcp_host:
                media.rtcp_host, media.rtcp_port = self.address, media.port
            if self.stopped.is_set() or not self.answer.set_running_or_notify_cancel():
                return
            self.answer.set_result({'phase': 'video', 'answer': str(description)})
            deadline = time.monotonic() + 8
            while not self.stopped.is_set() and peer.connectionState not in ('failed', 'closed'):
                if peer.connectionState != 'connected' and time.monotonic() >= deadline:
                    break
                if peer.connectionState == 'connected':
                    deadline = time.monotonic() + 4
                await asyncio.sleep(.05)
        finally:
            track.stop()
            await peer.close()
