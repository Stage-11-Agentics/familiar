"""(w16) Opus audio frames from the phone, decoded to the PCM every reader keeps.

On cellular the phone's link carried between a fifth and a half of PCM's 256 kbit/s for a minute at a time (Atin's
session of Dec 3, 9:54 AM, on Tailscale's DERP relay): the transcript fell up to 77 s behind the room. A phone that
asks for it (`start` or `resume` with `codec` `opus`) and is answered `codec` `opus` sends each audio frame as Opus,
about 28 kbit/s, and the server decodes it at once, before anything is stored: `audio.pcm`, the transcriber, the
archive and every sample index stay as they were.

An Opus frame (PROTOCOL.md, "Audio frame"): the 8-byte big-endian sample index of its first sample, as a PCM frame;
then `>IH`, the samples it carries and the encoder's lead-in (`skip`); then the packets, each a 2-byte big-endian
length and an Opus packet (mono, 16 kHz). The phone encodes every frame on its own, from a fresh encoder, so any frame
decodes alone (a resend from `need` or `resumed` starts anywhere): the decoder's output, less its first `skip`
samples, holds the frame's `samples`, and anything after them is the encoder's padding.

The decoder is libopus, through ctypes: Homebrew's on the Macs, the system's on Linux. Where it cannot be loaded, or
FAMILIAR_OPUS is off (serve.sh's default is on), the server answers `codec` `pcm` and the phone sends PCM, as before.
"""
from __future__ import annotations

import ctypes
import ctypes.util
import os
import struct
import threading
from functools import cache

from familiar.protocol import FRAME_HEADER

RATE = 16_000
OPUS = "opus"
PCM = "pcm"
HEAD = struct.Struct(">IH")            # samples, skip
MAX_SAMPLES = RATE * 10                # a frame carries at most 10 s
MAX_SKIP = RATE // 10                  # an encoder's lead-in is a few milliseconds; 100 ms is plenty
MAX_PACKET = 1275 * 3                  # libopus' largest packet
MAX_PACKET_SAMPLES = RATE * 120 // 1000   # a packet decodes to at most 120 ms
CANDIDATES = ("/opt/homebrew/lib/libopus.0.dylib", "/usr/local/lib/libopus.0.dylib", "libopus.so.0")


PACKET_SAMPLES = RATE // 50           # the reference encoder's packets: 20 ms
LOOKAHEAD = RATE // 400 + RATE // 250  # libopus' lead-in at 16 kHz (2.5 ms + 4 ms): 104 samples, as Apple's encoder's
APPLICATION_VOIP = 2048


class _Lib:
    def __init__(self, cdll: ctypes.CDLL):
        self.enc_create = cdll.opus_encoder_create
        self.enc_create.restype = ctypes.c_void_p
        self.enc_create.argtypes = [ctypes.c_int32, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_int)]
        self.encode = cdll.opus_encode
        self.encode.restype = ctypes.c_int32
        self.encode.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_int16), ctypes.c_int, ctypes.c_char_p,
                                ctypes.c_int32]
        self.enc_destroy = cdll.opus_encoder_destroy
        self.enc_destroy.restype = None
        self.enc_destroy.argtypes = [ctypes.c_void_p]
        self.create = cdll.opus_decoder_create
        self.create.restype = ctypes.c_void_p
        self.create.argtypes = [ctypes.c_int32, ctypes.c_int, ctypes.POINTER(ctypes.c_int)]
        self.decode = cdll.opus_decode
        self.decode.restype = ctypes.c_int
        self.decode.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int32, ctypes.POINTER(ctypes.c_int16),
                                ctypes.c_int, ctypes.c_int]
        self.destroy = cdll.opus_decoder_destroy
        self.destroy.restype = None
        self.destroy.argtypes = [ctypes.c_void_p]


@cache
def _lib() -> _Lib | None:
    names = [n for n in (ctypes.util.find_library("opus"),) if n] + list(CANDIDATES)
    for name in names:
        try:
            return _Lib(ctypes.CDLL(name))
        except (OSError, AttributeError):
            continue
    return None


def available() -> bool:
    """True when libopus can be loaded: the server then answers a phone that asks for Opus with `codec` `opus`."""
    return _lib() is not None


def enabled() -> bool:
    """FAMILIAR_OPUS, the switch (serve.sh: on): on unless `off`, `0` or `false`. Off, every phone is answered `pcm`
    and sends PCM, as the 0.8 app does; read at each start and resume, so it holds from the next link."""
    return os.environ.get("FAMILIAR_OPUS", "on").strip().lower() not in ("off", "0", "false")


def chosen(asked: object) -> str:
    """The codec a connection's audio frames use, from its `start` or `resume`: Opus when asked for, switched on and
    decodable."""
    return OPUS if asked == OPUS and enabled() and available() else PCM


_local = threading.local()


def _buffer() -> ctypes.Array:
    buf = getattr(_local, "buf", None)
    if buf is None:
        buf = _local.buf = (ctypes.c_int16 * MAX_PACKET_SAMPLES)()
    return buf


def pack(first: int, pcm: bytes) -> bytes:
    """An Opus audio frame of `pcm` (s16le mono 16 kHz) at sample `first`, as the phone sends one: a fresh encoder
    (libopus, its default rate for voice), 20 ms packets, the last padded with silence past the lead-in. The tests'
    and checks' phone; the app encodes with AudioToolbox."""
    lib = _lib()
    if lib is None:
        raise ValueError("libopus is not available")
    samples = len(pcm) // 2
    if not 0 < samples <= MAX_SAMPLES or len(pcm) % 2:
        raise ValueError(f"an Opus frame carries 1 to {MAX_SAMPLES} whole samples")
    packets = -(-(samples + LOOKAHEAD) // PACKET_SAMPLES)
    padded = pcm + bytes(2 * (packets * PACKET_SAMPLES - samples))
    err = ctypes.c_int()
    enc = lib.enc_create(RATE, 1, APPLICATION_VOIP, ctypes.byref(err))
    if not enc or err.value != 0:
        raise ValueError(f"libopus could not make an encoder ({err.value})")
    out = bytearray(FRAME_HEADER.pack(first) + HEAD.pack(samples, LOOKAHEAD))
    packet = ctypes.create_string_buffer(MAX_PACKET)
    frame = (ctypes.c_int16 * PACKET_SAMPLES)()
    try:
        for i in range(packets):
            ctypes.memmove(frame, padded[2 * i * PACKET_SAMPLES:2 * (i + 1) * PACKET_SAMPLES], 2 * PACKET_SAMPLES)
            n = lib.encode(enc, frame, PACKET_SAMPLES, packet, MAX_PACKET)
            if n <= 0:
                raise ValueError(f"libopus could not encode a packet ({n})")
            out += struct.pack(">H", n) + packet.raw[:n]
    finally:
        lib.enc_destroy(enc)
    return bytes(out)


def unpack(data: bytes) -> tuple[int, bytes]:
    """(first sample index, PCM s16le) of an Opus audio frame. Raises ValueError on a malformed frame or one that does
    not decode to its samples."""
    lib = _lib()
    if lib is None:
        raise ValueError("this server cannot decode Opus")
    if len(data) < FRAME_HEADER.size + HEAD.size:
        raise ValueError("Opus audio frame shorter than its header")
    first = FRAME_HEADER.unpack_from(data)[0]
    samples, skip = HEAD.unpack_from(data, FRAME_HEADER.size)
    if not 0 < samples <= MAX_SAMPLES:
        raise ValueError(f"Opus audio frame carries {samples} samples (1 to {MAX_SAMPLES})")
    if skip > MAX_SKIP:
        raise ValueError(f"Opus audio frame's skip {skip} is over {MAX_SKIP}")
    packets: list[bytes] = []
    at = FRAME_HEADER.size + HEAD.size
    while at < len(data):
        if at + 2 > len(data):
            raise ValueError("Opus audio frame ends inside a packet's length")
        (n,) = struct.unpack_from(">H", data, at)
        if not 0 < n <= MAX_PACKET or at + 2 + n > len(data):
            raise ValueError("Opus audio frame holds a packet of a wrong length")
        packets.append(data[at + 2:at + 2 + n])
        at += 2 + n
    need = skip + samples
    if len(packets) * MAX_PACKET_SAMPLES < need:
        raise ValueError("Opus audio frame holds too few packets for its samples")
    err = ctypes.c_int()
    dec = lib.create(RATE, 1, ctypes.byref(err))
    if not dec or err.value != 0:
        raise ValueError(f"libopus could not make a decoder ({err.value})")
    out = bytearray()
    buf = _buffer()
    try:
        for p in packets:
            k = lib.decode(dec, p, len(p), buf, MAX_PACKET_SAMPLES, 0)
            if k < 0:
                raise ValueError(f"an Opus packet did not decode ({k})")
            out += ctypes.string_at(buf, 2 * k)
            if len(out) >= 2 * need:
                break
    finally:
        lib.destroy(dec)
    if len(out) < 2 * need:
        raise ValueError(f"Opus audio frame decoded to {len(out) // 2} samples, under its {need}")
    return first, bytes(out[2 * skip:2 * need])
