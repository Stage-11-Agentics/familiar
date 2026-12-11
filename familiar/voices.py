"""Voices (w13): a vector for a stretch of one voice, and the voices Familiar knows by it.

The embedding is WeSpeaker's ResNet34-LM (VoxCeleb, CC BY 4.0; 6.6 M weights, 256 numbers a voice), the model
pyannote's community-1 pipeline (which a transcription service may run) embeds with. It runs here on the CPU in plain
torch, on one thread of its own (`VOICE`), so the server's one MLX thread and its one Metal command queue stay
Whisper's. Its filterbank features (Kaldi's, 80 mel bins of 25 ms frames every 10 ms, mean-normalised over the stretch)
are computed in numpy. Measured on Atlas against pyannote.audio's own wrapper of the same weights:
`docs/research/w13-diarize.md`.

The weights are one `.npz` file of the model's tensors, made once by `scripts/voice-model` from the checkpoint in the
Hugging Face cache (never fetched by the server), and the voices are JSON files beside it:

    <FAMILIAR_VOICES>/wespeaker-resnet34-LM.npz
    <FAMILIAR_VOICES>/atin.json        {"slug", "name", "model", "centroid": [256 numbers], "enrolled_at", "from"}

`FAMILIAR_VOICES` unset, a folder without the weights, or torch missing: no voices, and the transcript has no speakers.
Unit tests never load the model.
"""
from __future__ import annotations

import concurrent.futures
import functools
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np

RATE = 16000
MODEL = "wespeaker-resnet34-LM"
WEIGHTS = MODEL + ".npz"
VOICES_ENV = "FAMILIAR_VOICES"
DIM = 256
FRAME, SHIFT, NFFT, MELS = 400, 160, 512, 80  # 25 ms frames every 10 ms, 80 mel bins
MIN_SAMPLES = FRAME + 9 * SHIFT  # ten frames: under this there is nothing to embed
THREADS = 2  # torch's CPU threads for one embedding

# Every embedding of the process runs on this one thread: torch is never entered twice at once, and never on the
# event loop or the MLX thread.
VOICE_THREAD = "familiar-voice"
VOICE = concurrent.futures.ThreadPoolExecutor(max_workers=1, thread_name_prefix=VOICE_THREAD)
_asked: concurrent.futures.Future | None = None   # the last job `ask` gave the voice thread


def ask(fn, *args) -> concurrent.futures.Future | None:
    """Run `fn(*args)` on the voice thread; None, at once, while it is still on an earlier job of any session. Called
    from the server's one loop."""
    global _asked
    if _asked is not None and not _asked.done():
        return None
    _asked = VOICE.submit(fn, *args)
    return _asked


def unit(vec) -> np.ndarray:
    """`vec` at length 1 (a zero vector stays zero)."""
    v = np.asarray(vec, dtype=np.float64)
    n = float(np.linalg.norm(v))
    return v / n if n > 0 else v


def cosine(a, b) -> float:
    return float(np.dot(unit(a), unit(b)))


# --- features --------------------------------------------------------------------------------------------------

def _mel(hz):
    return 1127.0 * np.log(1.0 + np.asarray(hz, dtype=np.float64) / 700.0)


@functools.cache
def _mel_bank() -> np.ndarray:
    """Kaldi's triangular mel filters, 20 Hz to Nyquist, as (MELS, NFFT // 2 + 1); the Nyquist bin has no weight."""
    low, high = _mel(20.0), _mel(RATE / 2)
    delta = (high - low) / (MELS + 1)
    k = np.arange(MELS, dtype=np.float64)[:, None]
    left, center, right = low + k * delta, low + (k + 1) * delta, low + (k + 2) * delta
    mel = _mel(RATE / NFFT * np.arange(NFFT // 2))[None, :]
    bank = np.maximum(0.0, np.minimum((mel - left) / (center - left), (right - mel) / (right - center)))
    return np.pad(bank, ((0, 0), (0, 1))).astype(np.float32)


@functools.cache
def _window() -> np.ndarray:
    return (0.54 - 0.46 * np.cos(2 * np.pi * np.arange(FRAME) / (FRAME - 1))).astype(np.float32)


def fbank(samples) -> np.ndarray:
    """Kaldi filterbank features of float samples in [-1, 1], as (frames, MELS) float32, mean-normalised over time:
    what `torchaudio.compliance.kaldi.fbank(x * 2**15, num_mel_bins=80, dither=0, window_type="hamming")` gives,
    less its mean. No frames for under 25 ms."""
    x = np.asarray(samples, dtype=np.float32) * 32768.0
    if len(x) < FRAME:
        return np.zeros((0, MELS), dtype=np.float32)
    count = 1 + (len(x) - FRAME) // SHIFT
    frames = np.lib.stride_tricks.sliding_window_view(x, FRAME)[::SHIFT][:count].astype(np.float32)
    frames = frames - frames.mean(axis=1, keepdims=True)
    frames = frames - 0.97 * np.concatenate([frames[:, :1], frames[:, :-1]], axis=1)
    power = np.abs(np.fft.rfft(frames * _window(), n=NFFT, axis=1)).astype(np.float32) ** 2
    feats = np.log(np.maximum(power @ _mel_bank().T, np.finfo(np.float32).eps))
    return (feats - feats.mean(axis=0, keepdims=True)).astype(np.float32)


# --- the model -------------------------------------------------------------------------------------------------

def _build(weights: dict[str, np.ndarray]):
    """WeSpeaker's ResNet34 (channels 32 to 256, blocks 3, 4, 6, 3, mean and deviation over time, one linear layer)
    with `weights` loaded, in eval mode."""
    import torch
    from torch import nn
    from torch.nn import functional as F

    class Block(nn.Module):
        def __init__(self, inp: int, out: int, stride: int) -> None:
            super().__init__()
            self.conv1 = nn.Conv2d(inp, out, 3, stride, 1, bias=False)
            self.bn1 = nn.BatchNorm2d(out)
            self.conv2 = nn.Conv2d(out, out, 3, 1, 1, bias=False)
            self.bn2 = nn.BatchNorm2d(out)
            self.shortcut = nn.Sequential()
            if stride != 1 or inp != out:
                self.shortcut = nn.Sequential(nn.Conv2d(inp, out, 1, stride, bias=False), nn.BatchNorm2d(out))

        def forward(self, x):
            y = F.relu(self.bn1(self.conv1(x)))
            return F.relu(self.bn2(self.conv2(y)) + self.shortcut(x))

    class ResNet34(nn.Module):
        def __init__(self) -> None:
            super().__init__()
            width = 32
            self.conv1 = nn.Conv2d(1, width, 3, 1, 1, bias=False)
            self.bn1 = nn.BatchNorm2d(width)
            layers, inp = [], width
            for i, blocks in enumerate((3, 4, 6, 3)):
                out = width * 2 ** i
                layers.append(nn.Sequential(*[Block(inp if b == 0 else out, out, (1 if i == 0 else 2) if b == 0 else 1)
                                              for b in range(blocks)]))
                inp = out
            self.layer1, self.layer2, self.layer3, self.layer4 = layers
            self.seg_1 = nn.Linear(2 * (MELS // 8) * width * 8, DIM)

        def forward(self, feats):                       # (batch, frames, MELS)
            x = feats.permute(0, 2, 1).unsqueeze(1)
            x = F.relu(self.bn1(self.conv1(x)))
            x = self.layer4(self.layer3(self.layer2(self.layer1(x))))
            x = x.reshape(x.shape[0], -1, x.shape[-1])
            return self.seg_1(torch.cat([x.mean(dim=-1), x.std(dim=-1)], dim=-1))

    model = ResNet34()
    state = {k: torch.from_numpy(np.asarray(v)) for k, v in weights.items()}
    model.load_state_dict(state, strict=True)
    model.eval()
    return model


class Embedder:
    """The embedding model, loaded once. `embed` is called on the `VOICE` thread."""

    def __init__(self, weights_path: Path) -> None:
        import torch

        with np.load(weights_path) as z:
            self.model = _build({k: z[k] for k in z.files})
        self.torch = torch

    def embed(self, samples) -> np.ndarray | None:
        """The voice in `samples` (float32, 16 kHz, one voice) as a unit vector, or None when it is too short."""
        if len(samples) < MIN_SAMPLES:
            return None
        feats = fbank(samples)
        torch = self.torch
        torch.set_num_threads(THREADS)
        with torch.inference_mode():
            out = self.model(torch.from_numpy(feats)[None])
        return _vector(out[0].numpy())

    def embed_many(self, clips: list[np.ndarray]) -> list[np.ndarray | None]:
        """`embed` of every clip, in order; clips of one length go through the model together."""
        out: list[np.ndarray | None] = [None] * len(clips)
        by_length: dict[int, list[int]] = {}
        for i, clip in enumerate(clips):
            if len(clip) >= MIN_SAMPLES:
                by_length.setdefault(len(clip), []).append(i)
        torch = self.torch
        torch.set_num_threads(THREADS)
        for members in by_length.values():
            feats = np.stack([fbank(clips[i]) for i in members])
            with torch.inference_mode():
                vecs = self.model(torch.from_numpy(feats)).numpy()
            for i, vec in zip(members, vecs, strict=True):
                out[i] = _vector(vec)
        return out


def _vector(raw: np.ndarray) -> np.ndarray | None:
    """A model output as a unit vector; None for one that is not a number throughout (it would match nothing and
    spoil the mean of any voice it joined)."""
    return unit(raw) if np.all(np.isfinite(raw)) else None


# --- the voices Familiar knows -----------------------------------------------------------------------------------

@dataclass(frozen=True)
class Voice:
    """An enrolled voice: who it is and where their voice sits."""

    slug: str
    name: str
    centroid: np.ndarray


def folder() -> Path | None:
    """FAMILIAR_VOICES, or None when unset."""
    raw = (os.environ.get(VOICES_ENV) or "").strip()
    return Path(raw).expanduser() if raw else None


SLUG = re.compile(r"[a-z][a-z0-9-]{0,39}")
SESSION_ID = re.compile(r"s\d+")


def valid_slug(slug: str) -> bool:
    """An enrolled voice's id: lower-case letters, digits and hyphens, and never the form of a session's own voices
    (`s2`), which would let a stranger's voice take its place."""
    return bool(SLUG.fullmatch(slug)) and not SESSION_ID.fullmatch(slug)


def load_voices(root: Path) -> list[Voice]:
    """Every readable voice file of `root` made with this model, in file-name order. A file that cannot be read, is
    of another model, has a centroid of another size or a slug that is not one is left out."""
    out: list[Voice] = []
    for path in sorted(root.glob("*.json")):
        try:
            d = json.loads(path.read_text())
            centroid = unit(np.asarray(d["centroid"], dtype=np.float64))
            slug = str(d.get("slug") or path.stem)
            if d.get("model") != MODEL or centroid.shape != (DIM,) or not np.any(centroid) or not valid_slug(slug):
                continue
            out.append(Voice(slug, str(d.get("name") or path.stem), centroid))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return out


def write_voice(root: Path, slug: str, name: str, vectors: list[np.ndarray], source: list[str], at: str) -> Path:
    """Enrol `slug`: its centroid is the unit mean of `vectors` (each a unit vector of one stretch of the voice)."""
    if not valid_slug(slug):
        raise ValueError(f"{slug!r} is not a voice id: lower-case letters, digits and hyphens, and not s<number>")
    if not vectors:
        raise ValueError("no stretch of the voice was long enough to enrol")
    centroid = unit(np.mean(np.stack([unit(v) for v in vectors]), axis=0))
    root.mkdir(parents=True, exist_ok=True, mode=0o700)    # a voiceprint is private: the owner's alone
    path = root / f"{slug}.json"
    tmp = path.with_suffix(".json.tmp")
    body = json.dumps({"slug": slug, "name": name, "model": MODEL, "stretches": len(vectors), "enrolled_at": at,
                       "from": source, "centroid": [round(float(x), 6) for x in centroid]}) + "\n"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        f.write(body)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
    return path


ENROLL_MIN_S = 2.0   # a line shorter than this is not used to enrol a voice
ENROLL_APART = 0.40  # a line this far from the rest of its own voice is left out (another voice, or noise)


def _ranges(text: str) -> list[int]:
    """`1-42,127,130-138` as line numbers."""
    out: list[int] = []
    for part in text.split(","):
        a, _, b = part.strip().partition("-")
        out += range(int(a), int(b or a) + 1)
    return out


def enroll_vectors(embedder: Embedder, sources: list[str], home: Path | None = None) -> tuple[list[np.ndarray], int]:
    """The vectors of the transcript lines `sources` name (`<session id>:<line numbers>`, a line's number as in its
    id: `t7` is 7), each line of ENROLL_MIN_S or more embedded whole from the session's audio, less those ENROLL_APART
    from the others' mean; and how many were left out for that."""
    from familiar.store import AUDIO, TRANSCRIPT, Session

    vectors: list[np.ndarray] = []
    for source in sources:
        sid, _, lines = source.partition(":")
        session = Session.find(sid, home)
        if session is None or not lines:
            raise ValueError(f"no session {sid!r}, or no lines named (use <session id>:<line numbers>)")
        rows = {str(r.get("id")): r for r in session.rows(TRANSCRIPT)}
        pcm = np.memmap(session.path / AUDIO, dtype="<i2", mode="r")
        for n in _ranges(lines):
            row = rows.get(f"t{n}")
            if row is None or float(row["audio_end"]) - float(row["audio_start"]) < ENROLL_MIN_S:
                continue
            a, b = int(float(row["audio_start"]) * RATE), int(float(row["audio_end"]) * RATE)
            vec = embedder.embed(np.asarray(pcm[a:b], dtype=np.float32) / 32768.0)
            if vec is not None:
                vectors.append(vec)
    if len(vectors) < 3:
        return vectors, 0
    total = np.sum(vectors, axis=0)
    kept = [v for v in vectors if float(v @ unit(total - v)) >= ENROLL_APART]
    return kept, len(vectors) - len(kept)


def main(args) -> int:
    """`familiar voice list` and `familiar voice enroll <slug> <name> --from <session id>:<line numbers> ...`."""
    import sys

    from familiar.protocol import EXIT_FAILED, EXIT_OK, now_local

    root = Path(args.voices).expanduser() if args.voices else folder()
    if root is None:
        print(f"familiar voice: name the folder with --voices or {VOICES_ENV}", file=sys.stderr)
        return EXIT_FAILED
    if args.voice_command == "list":
        print(f"{root}: model {'present' if (root / WEIGHTS).is_file() else 'missing'} ({WEIGHTS})")
        for v in load_voices(root):
            print(f"{v.slug}\t{v.name}")
        return EXIT_OK
    embedder = load_embedder(root)
    if embedder is None:
        print(f"familiar voice: {root / WEIGHTS} is missing (make it with scripts/voice-model {root})", file=sys.stderr)
        return EXIT_FAILED
    try:
        vectors, apart = enroll_vectors(embedder, args.source)
        path = write_voice(root, args.slug, args.name, vectors, args.source, now_local())
    except (ValueError, OSError) as e:
        print(f"familiar voice: {e}", file=sys.stderr)
        return EXIT_FAILED
    centroid = unit(np.mean(vectors, axis=0))
    near = sorted(float(v @ centroid) for v in vectors)
    print(f"{path}: {args.name} enrolled from {len(vectors)} lines ({apart} left out as unlike the rest); each line's "
          f"closeness to the voice: lowest {near[0]:.2f}, middle {near[len(near) // 2]:.2f}")
    return EXIT_OK


def load_embedder(root: Path | None = None) -> Embedder | None:
    """The embedder for the weights in `root` (default FAMILIAR_VOICES), or None when there are none to load."""
    root = root or folder()
    if root is None or not (root / WEIGHTS).is_file():
        return None
    return Embedder(root / WEIGHTS)
