from __future__ import annotations

import array
import csv
import hashlib
import json
import math
import os
import queue
import re
import shutil
import socket
import ssl
import subprocess
import sys
import threading
import time
import uuid
from collections import deque
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

from soe_paths import ROOT, TOOLS_ROOT


SAMPLE_RATE = 16_000
SEGMENT_SECONDS = 6
DEFAULT_BUFFER_SECONDS = 300
DEFAULT_CLIP_BEFORE = 30
DEFAULT_CLIP_AFTER = 20
DEFAULT_COOLDOWN_SECONDS = 60
DEFAULT_CLIPS_PER_HOUR = 6
CHANNEL_PATTERN = re.compile(r"^[A-Za-z0-9_]{1,25}$")
BLOCKED_CHANNELS = {
    "about", "directory", "downloads", "inventory", "jobs", "login",
    "p", "payments", "settings", "signup", "subscriptions", "turbo",
    "videos", "wallet",
}


class LiveStreamError(RuntimeError):
    """A live stream could not be resolved, recorded, or clipped."""


def normalize_twitch_channel(value: str) -> tuple[str, str]:
    """Accept one public Twitch channel, not VODs, clips, or arbitrary URLs."""
    raw = str(value or "").strip()
    if not raw:
        raise ValueError("Enter a Twitch channel name or channel URL.")

    if "://" not in raw and "/" not in raw:
        channel = raw
    else:
        parsed = urlparse(raw if "://" in raw else "https://" + raw)
        if parsed.scheme not in {"http", "https"} or (parsed.hostname or "").lower() not in {
            "twitch.tv", "www.twitch.tv", "m.twitch.tv"
        }:
            raise ValueError("Use a public Twitch channel URL, such as https://www.twitch.tv/channel.")
        parts = [part for part in parsed.path.split("/") if part]
        if len(parts) != 1:
            raise ValueError("Enter the channel page only. VOD, clip, and directory URLs are not supported.")
        channel = parts[0]

    if not CHANNEL_PATTERN.fullmatch(channel) or channel.lower() in BLOCKED_CHANNELS:
        raise ValueError("That does not look like a valid Twitch channel name.")
    channel = channel.lower()
    return channel, f"https://www.twitch.tv/{channel}"



LIVE_REACTION_PHRASES = (
    "no way", "no shot", "oh my god", "are you serious", "are you kidding",
    "i can't believe", "i cannot believe", "what just happened", "that's insane",
    "thats insane", "that's crazy", "thats crazy", "holy crap", "holy shit",
    "let's go", "lets go", "we did it", "we actually did it", "got him",
    "clutch", "that was close", "one hp", "one shot", "no no no",
    "what the hell", "what the heck", "i'm dead", "im dead", "i'm cooked",
    "im cooked", "you're kidding", "you are kidding", "ain't no way",
    "aint no way", "that is wild", "that's wild", "thats wild",
)

REACTION_WORDS = {
    "wow", "whoa", "holy", "insane", "crazy", "clutch", "unbelievable",
    "ridiculous", "perfect", "beautiful", "no shot", "lets", "let's",
    "bro", "bruh", "damn", "what", "no", "nah", "wait",
}
 
STRONG_REACTION_PHRASES = frozenset({
    "no way", "no shot", "oh my god", "are you serious", "are you kidding",
    "i can't believe", "i cannot believe", "what just happened",
    "that's insane", "thats insane", "that's crazy", "thats crazy",
    "holy crap", "holy shit", "let's go", "lets go", "we did it",
    "we actually did it", "no no no", "what the hell", "what the heck",
    "i'm dead", "im dead", "i'm cooked", "im cooked", "you're kidding",
    "you are kidding", "ain't no way", "aint no way", "that is wild",
    "that's wild", "thats wild",
})



def score_live_transcript(text: str) -> dict[str, Any]:
    """Score streamer speech for surprise, excitement, disbelief, or payoff.

    Generic narration is intentionally low-scoring. Audio and chat spikes are
    corroborating evidence, not standalone permission to label gameplay as a
    streamer reaction.
    """
    original = re.sub(r"\s+", " ", str(text or "")).strip()
    normalized = original.lower()
    matches = list(dict.fromkeys(phrase for phrase in LIVE_REACTION_PHRASES if phrase in normalized))
    tokens = re.findall(r"[a-z']+", normalized)
    score = len(matches) * 3.0
    signals = matches[:4]

    reaction_word_hits = [
        word for word in REACTION_WORDS
        if (word in tokens if " " not in word else word in normalized)
    ]
    if reaction_word_hits and ("!" in original or "?" in original):
        score += min(2.4, 1.2 * len(reaction_word_hits))
        signals.extend(reaction_word_hits[:2])

    exclamations = original.count("!")
    if exclamations >= 2:
        score += 1.0
        signals.append("excited delivery")
    uppercase_words = re.findall(r"\b[A-Z]{2,}\b", original)
    if len(uppercase_words) >= 2:
        score += 0.8
        signals.append("emphatic speech")
    elif uppercase_words and len(original.split()) <= 5 and reaction_word_hits:
        score += 1.2
        signals.append("emphatic short reaction")

    strong_matches = [phrase for phrase in matches if phrase in STRONG_REACTION_PHRASES]
    strong_reaction = bool(strong_matches)
    return {
        "score": round(min(score, 12.0), 2),
        "signals": list(dict.fromkeys(strong_matches + signals))[:5],
        "strong_reaction": strong_reaction,
        "category": (
            "streamer_reaction" if strong_reaction
            else "gameplay_event" if matches
            else "commentary"
        ),
    }


def audio_level_db(pcm: bytes) -> float:
    """RMS level of little-endian 16-bit mono PCM, expressed in dBFS."""
    usable = len(pcm) - (len(pcm) % 2)
    if usable <= 0:
        return -100.0
    values = array.array("h")
    values.frombytes(pcm[:usable])
    if sys.byteorder != "little":
        values.byteswap()
    mean_square = sum(float(sample) * float(sample) for sample in values) / len(values)
    rms = math.sqrt(mean_square) / 32768.0
    return round(20.0 * math.log10(max(rms, 1e-6)), 2)


def detect_signal_spikes(
    levels_db: list[float],
    chat_counts: list[int] | None = None,
    *,
    loudness_jump: float = 0.60,
    chat_jump: float = 2.5,
    min_chat_rate: float = 0.25,
) -> list[str]:
    """Detect loudness/chat changes against the stream's own rolling baseline."""
    if len(levels_db) < 60:
        return []

    baseline_levels = levels_db[-190:-10]
    recent_levels = levels_db[-5:]
    if not baseline_levels or not recent_levels:
        return []

    baseline_amplitude = sum(10 ** (value / 20.0) for value in baseline_levels) / len(baseline_levels)
    recent_amplitude = sum(10 ** (value / 20.0) for value in recent_levels) / len(recent_levels)
    reasons: list[str] = []
    ratio = recent_amplitude / max(baseline_amplitude, 1e-6) - 1.0
    if ratio >= loudness_jump:
        reasons.append(f"audio +{round(ratio * 100)}%")

    if chat_counts is not None and len(chat_counts) >= 30:
        base = chat_counts[-190:-10]
        recent = chat_counts[-8:]
        if base and recent:
            baseline_rate = sum(base) / len(base)
            recent_rate = sum(recent) / len(recent)
            if recent_rate >= max(min_chat_rate, baseline_rate * chat_jump):
                reasons.append(f"chat +{round((recent_rate / max(baseline_rate, 0.01) - 1) * 100)}%")
    return reasons


def build_live_clip_window(
    event_second: float,
    duration_seconds: float,
    *,
    before: int = DEFAULT_CLIP_BEFORE,
    after: int = DEFAULT_CLIP_AFTER,
) -> tuple[float, float]:
    """Return a bounded pre-event/post-event window on the stream clock."""
    end = max(0.0, float(event_second) + max(0, int(after)))
    start = max(0.0, float(event_second) - max(0, int(before)))
    end = min(end, max(0.0, float(duration_seconds)))
    if end <= start:
        raise ValueError("There is not enough recorded stream to make a clip yet.")
    return round(start, 2), round(end, 2)


def concat_quote(path: Path) -> str:
    """Quote a local path for FFmpeg's concat demuxer."""
    normalized = path.resolve().as_posix().replace("\\", "\\\\").replace("'", "'\\''")
    return "'" + normalized + "'"


def _ffmpeg_path() -> Path:
    names = ("ffmpeg.exe", "ffmpeg") if os.name == "nt" else ("ffmpeg", "ffmpeg.exe")
    for name in names:
        candidate = TOOLS_ROOT / "ffmpeg" / name
        if candidate.is_file() and (os.name == "nt" or os.access(candidate, os.X_OK)):
            return candidate
    discovered = shutil.which("ffmpeg")
    if discovered:
        return Path(discovered).resolve()
    raise LiveStreamError("SOE cannot find FFmpeg. Reinstall the desktop app or install FFmpeg for development.")


def _yt_dlp_command() -> list[str]:
    names = ("yt-dlp.exe", "yt-dlp", "yt-dlp_macos") if os.name == "nt" else (
        "yt-dlp", "yt-dlp_macos", "yt-dlp.exe"
    )
    for name in names:
        candidate = TOOLS_ROOT / name
        if candidate.is_file() and (os.name == "nt" or os.access(candidate, os.X_OK)):
            return [str(candidate)]
    if getattr(sys, "frozen", False):
        raise LiveStreamError("SOE's bundled yt-dlp tool is missing. Reinstall the latest desktop build.")
    return [sys.executable, "-m", "yt_dlp"]


def resolve_twitch_stream(
    channel_url: str, *, stop_event: threading.Event | None = None
) -> dict[str, Any]:
    """Resolve a public live Twitch channel using SOE's bundled yt-dlp runtime."""
    command = _yt_dlp_command() + [
        "--no-warnings",
        "--quiet",
        "--no-playlist",
        "--skip-download",
        "--socket-timeout",
        "20",
        "--format",
        "b[height<=720]/bv*[height<=720]+ba/b",
        "--dump-single-json",
        channel_url,
    ]
    options: dict[str, Any] = {}
    if os.name == "nt":
        options["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            **options,
        )
        deadline = time.monotonic() + 40
        while True:
            if stop_event is not None and stop_event.is_set():
                proc.terminate()
                try:
                    proc.communicate(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.communicate(timeout=2)
                raise InterruptedError("Live capture was stopped during stream lookup.")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                proc.terminate()
                try:
                    proc.communicate(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.communicate(timeout=2)
                raise LiveStreamError("Twitch stream lookup timed out. Check the channel and try again.")
            try:
                stdout, stderr = proc.communicate(timeout=min(0.25, remaining))
                break
            except subprocess.TimeoutExpired:
                continue
    except OSError as exc:
        raise LiveStreamError(f"SOE could not start yt-dlp: {exc}") from exc

    if proc.returncode:
        detail = (stderr or stdout or "yt-dlp could not resolve this stream.").strip()
        raise LiveStreamError(detail[-600:])
    try:
        info = json.loads(stdout)
    except json.JSONDecodeError as exc:
        raise LiveStreamError("Twitch returned an unexpected response while resolving the stream.") from exc

    if not isinstance(info, dict) or info.get("is_live") is not True:
        raise LiveStreamError("That Twitch channel is not live right now.")

    formats = info.get("requested_formats")
    formats = formats if isinstance(formats, list) else []
    usable = [item for item in formats if isinstance(item, dict) and item.get("url")]
    if not usable and info.get("url"):
        usable = [info]

    if not usable:
        raise LiveStreamError("Twitch did not provide a playable stream format.")
    video_index = next(
        (index for index, item in enumerate(usable) if item.get("vcodec") not in {None, "none"}),
        0,
    )
    audio_index = next(
        (index for index, item in enumerate(usable) if item.get("acodec") not in {None, "none"}),
        video_index,
    )
    return {
        "urls": [str(item["url"]) for item in usable],
        "video_input": video_index,
        "audio_input": audio_index,
        "title": str(info.get("title") or "Twitch live stream")[:180],
        "uploader": str(info.get("uploader") or info.get("channel") or "")[:100],
    }


class LiveTwitchSession:
    """One local Twitch live capture with a bounded rolling video buffer.

    Capture and clip-processing workers are independent. Stopping live capture
    does not cancel a manual or scheduled SOE scan, and already queued clips can
    finish processing after capture stops.
    """

    def __init__(
        self,
        channel: str,
        channel_url: str,
        clip_callback: Callable[..., Any],
        *,
        buffer_seconds: int = DEFAULT_BUFFER_SECONDS,
        max_clips_per_hour: int = DEFAULT_CLIPS_PER_HOUR,
    ) -> None:
        normalized_channel, normalized_url = normalize_twitch_channel(channel_url)
        if normalized_channel != channel.lower():
            raise ValueError("The Twitch channel name did not match the supplied URL.")
        if buffer_seconds not in {180, 300, 600}:
            raise ValueError("Choose a 3, 5, or 10 minute live buffer.")
        if not 1 <= int(max_clips_per_hour) <= 20:
            raise ValueError("The automatic clip limit must be between 1 and 20 per hour.")

        self.channel = normalized_channel
        self.channel_url = normalized_url
        self.clip_callback = clip_callback
        self.buffer_seconds = int(buffer_seconds)
        self.max_clips_per_hour = int(max_clips_per_hour)
        self.session_id = uuid.uuid4().hex[:12]
        self.work_dir = ROOT / "live_sessions" / self.session_id
        self.buffer_dir = self.work_dir / "buffer"
        self.clip_dir = self.work_dir / "clips"
        self.log_path = self.work_dir / "ffmpeg.log"

        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._ingest_done = threading.Event()
        self._clip_queue: queue.Queue[dict[str, Any] | None] = queue.Queue()
        self._proc: subprocess.Popen[bytes] | None = None
        self._chat_socket: ssl.SSLSocket | None = None
        self._ingest_thread: threading.Thread | None = None
        self._clip_thread: threading.Thread | None = None
        self._chat_thread: threading.Thread | None = None

        self._state = "idle"
        self._message = "Live monitor is ready."
        self._error = ""
        self._title = ""
        self._started_at = 0.0
        self._samples = 0
        self._pending_audio = bytearray()
        self._levels: deque[tuple[int, float]] = deque(maxlen=self.buffer_seconds + 240)
        self._chat_messages: dict[int, int] = {}
        self._chat_total = 0
        self._chat_connected = False
        self._part = 0
        self._segment_clock = 0.0
        self._segments: list[dict[str, Any]] = []
        self._csv_seen: dict[str, int] = {}
        self._pending_windows: list[dict[str, Any]] = []
        self._active_windows: list[dict[str, Any]] = []
        self._clip_history: deque[float] = deque()
        self._clips_created = 0
        self._trigger_count = 0
        self._last_trigger = ""
        self._last_clip_at: float | None = None
        self._last_clip_error = ""
        self._last_trigger_at = -999.0
        self._last_reaction_event_end = -1.0
        self._speech_queue: queue.Queue[dict[str, Any] | None] = queue.Queue(maxsize=6)
        self._speech_thread: threading.Thread | None = None
        self._speech_pending = bytearray()
        self._speech_chunk_seconds = 6
        self._speech_chunk_overlap_seconds = 1
        self._transcript_events: deque[dict[str, Any]] = deque(maxlen=120)
        self._transcription_error = ""
        self._transcription_model = "base (CPU int8)"

    def start(self) -> None:
        with self._lock:
            if self._state in {"connecting", "live", "reconnecting", "stopping"}:
                raise LiveStreamError("A live stream is already being monitored.")
            self.work_dir.mkdir(parents=True, exist_ok=True)
            self.buffer_dir.mkdir(parents=True, exist_ok=True)
            self.clip_dir.mkdir(parents=True, exist_ok=True)
            self._state = "connecting"
            self._message = f"Connecting to {self.channel}…"
            self._started_at = time.time()

        self._clip_thread = threading.Thread(
            target=self._clip_worker, daemon=True, name=f"SOE-live-clips-{self.session_id}"
        )
        self._ingest_thread = threading.Thread(
            target=self._ingest_worker, daemon=True, name=f"SOE-live-capture-{self.session_id}"
        )
        self._chat_thread = threading.Thread(
            target=self._chat_worker, daemon=True, name=f"SOE-live-chat-{self.session_id}"
        )
        self._clip_thread.start()
        self._speech_thread = threading.Thread(
            target=self._transcription_worker, daemon=True, name=f"SOE-live-speech-{self.session_id}"
        )
        self._speech_thread.start()
        self._chat_thread.start()
        self._ingest_thread.start()

    def is_active(self) -> bool:
        with self._lock:
            return self._state in {"connecting", "live", "reconnecting", "stopping"}

    def is_finishing_clips(self) -> bool:
        """A stopped live stream can still have clip jobs in its queue."""
        with self._lock:
            return bool(self._active_windows or self._clip_queue.unfinished_tasks)

    def stop(self) -> None:
        with self._lock:
            if self._state in {"stopped", "error", "idle"}:
                return
            self._state = "stopping"
            self._message = "Stopping live capture. Clips already queued will finish."
            proc = self._proc
            chat = self._chat_socket
        self._stop.set()
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                try:
                    proc.kill()
                except OSError:
                    pass
        if chat is not None:
            try:
                chat.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                chat.close()
            except OSError:
                pass

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            elapsed = max(0.0, self._samples / SAMPLE_RATE)
            return {
                "active": self._state in {"connecting", "live", "reconnecting", "stopping"},
                "status": self._state,
                "message": self._message,
                "channel": self.channel,
                "title": self._title,
                "elapsed_seconds": round(elapsed),
                "buffer_seconds": min(round(elapsed), self.buffer_seconds),
                "buffer_limit_seconds": self.buffer_seconds,
                "chat_connected": self._chat_connected,
                "chat_messages": self._chat_total,
                "clips_created": self._clips_created,
                "clips_pending": len(self._pending_windows) + len(self._active_windows) + self._clip_queue.qsize(),
                "trigger_count": self._trigger_count,
                "last_trigger": self._last_trigger,
                "last_clip_at": self._last_clip_at,
                "last_clip_error": self._last_clip_error,
                "transcription_model": self._transcription_model,
                "transcription_error": self._transcription_error,
                "transcript_segments": len(self._transcript_events),
                "last_transcript": str(self._transcript_events[-1]["text"])[:220] if self._transcript_events else "",
                "error": self._error,
                "log_file": str(self.log_path) if self.log_path.exists() else "",
            }

    def _set_state(self, status: str, message: str = "", error: str = "") -> None:
        with self._lock:
            self._state = status
            if message:
                self._message = message
            if error:
                self._error = error[:650]

    def _ffmpeg_command(self, info: dict[str, Any], csv_path: Path, segment_pattern: str) -> list[str]:
        command = [
            str(_ffmpeg_path()), "-hide_banner", "-loglevel", "error",
            "-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_delay_max", "10",
        ]
        for url in info["urls"]:
            command.extend(["-thread_queue_size", "512", "-i", url])
        video_input = int(info["video_input"])
        audio_input = int(info["audio_input"])
        command.extend([
            "-map", f"{video_input}:v:0",
            "-map", f"{audio_input}:a:0",
            "-c", "copy",
            "-f", "segment",
            "-segment_time", str(SEGMENT_SECONDS),
            "-reset_timestamps", "1",
            "-segment_format", "mpegts",
            "-segment_list", str(csv_path),
            "-segment_list_type", "csv",
            segment_pattern,
            "-map", f"{audio_input}:a:0",
            "-vn", "-ac", "1", "-ar", str(SAMPLE_RATE),
            "-f", "s16le", "pipe:1",
        ])
        return command

    def _ingest_worker(self) -> None:
        failures = 0
        try:
            while not self._stop.is_set():
                try:
                    info = resolve_twitch_stream(self.channel_url, stop_event=self._stop)
                except Exception as exc:
                    failures += 1
                    self._set_state("reconnecting", f"Could not resolve the live stream ({failures}/3).", str(exc))
                    if failures >= 3:
                        self._set_state("error", "Live stream could not be started. Check the channel and diagnostics.", str(exc))
                        break
                    self._stop.wait(12)
                    continue

                if not self._title:
                    self._title = info["title"]
                self._set_state("live", f"Monitoring {self.channel}. SOE is watching audio and public chat signals.")
                self._part += 1
                list_path = self.buffer_dir / f"part_{self._part:02d}.csv"
                pattern = f"part_{self._part:02d}_%05d.ts"
                command = self._ffmpeg_command(info, list_path, pattern)
                options: dict[str, Any] = {
                    "cwd": str(self.buffer_dir),
                    "stdin": subprocess.DEVNULL,
                    "stdout": subprocess.PIPE,
                    "stderr": None,
                    "bufsize": 0,
                }
                if os.name == "nt":
                    options["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                else:
                    options["start_new_session"] = True

                try:
                    with self.log_path.open("ab") as log:
                        options["stderr"] = log
                        proc = subprocess.Popen(command, **options)
                        with self._lock:
                            self._proc = proc
                            self._segment_clock = max(self._segment_clock, self._samples / SAMPLE_RATE)
                        failures = 0
                        pending = bytearray()
                        assert proc.stdout is not None
                        while not self._stop.is_set():
                            block = proc.stdout.read(SAMPLE_RATE * 2)
                            if not block:
                                break
                            pending.extend(block)
                            while len(pending) >= SAMPLE_RATE * 2:
                                second_pcm = bytes(pending[:SAMPLE_RATE * 2])
                                del pending[:SAMPLE_RATE * 2]
                                self._record_audio_second(second_pcm)
                                self._scan_segment_list(list_path)
                                self._detect_triggers()
                                self._queue_ready_windows()
                        if pending and not self._stop.is_set():
                            self._pending_audio.extend(pending)
                        if proc.poll() is None:
                            proc.terminate()
                        try:
                            proc.wait(timeout=5)
                        except subprocess.TimeoutExpired:
                            proc.kill()
                            proc.wait(timeout=3)
                except (OSError, subprocess.SubprocessError) as exc:
                    failures += 1
                    self._set_state("reconnecting", f"Live capture disconnected ({failures}/3).", str(exc))
                finally:
                    with self._lock:
                        self._proc = None

                self._scan_segment_list(list_path)
                self._queue_ready_windows()
                if self._stop.is_set():
                    break
                failures += 1
                if failures >= 3:
                    self._set_state("error", "The live stream repeatedly disconnected. Capture has stopped.", "FFmpeg could not maintain the Twitch stream.")
                    break
                self._set_state("reconnecting", "Twitch stream disconnected. SOE is trying to reconnect.")
                self._stop.wait(4)
        except Exception as exc:
            self._set_state("error", "Live capture stopped because of an unexpected error.", str(exc))
        finally:
            self._stop.set()
            self._ingest_done.set()
            if self._speech_pending:
                pending = bytes(self._speech_pending)
                self._speech_pending.clear()
                if len(pending) >= SAMPLE_RATE * 2:
                    try:
                        self._speech_queue.put_nowait({
                            "pcm": pending,
                            "start_second": max(0.0, self._samples / SAMPLE_RATE - len(pending) / (SAMPLE_RATE * 2)),
                        })
                    except queue.Full:
                        pass
            try:
                self._speech_queue.put_nowait(None)
            except queue.Full:
                try:
                    self._speech_queue.get_nowait()
                    self._speech_queue.task_done()
                except queue.Empty:
                    pass
                self._speech_queue.put_nowait(None)
            self._clip_queue.put(None)
            with self._lock:
                if self._state == "stopping" or self._stop.is_set():
                    self._state = "stopped"
                    self._message = "Live capture stopped. Finished clips remain in the SOE library."
                elif self._state != "error":
                    self._state = "stopped"
                    self._message = "Live stream capture ended."
    def _record_audio_second(self, pcm: bytes) -> None:
        level = audio_level_db(pcm)
        queued_chunk = None
        with self._lock:
            second = self._samples // SAMPLE_RATE
            self._levels.append((int(second), level))
            self._samples += len(pcm) // 2
            self._speech_pending.extend(pcm)
            chunk_size = SAMPLE_RATE * 2 * self._speech_chunk_seconds
            if len(self._speech_pending) >= chunk_size:
                queued_chunk = bytes(self._speech_pending[:chunk_size])
                overlap_size = SAMPLE_RATE * 2 * self._speech_chunk_overlap_seconds
                consume_size = max(1, chunk_size - overlap_size)
                del self._speech_pending[:consume_size]
            cutoff = max(0, int(self._samples / SAMPLE_RATE) - self.buffer_seconds - 240)
            for old_second in [key for key in self._chat_messages if key < cutoff]:
                self._chat_messages.pop(old_second, None)
        if queued_chunk:
            try:
                self._speech_queue.put_nowait({
                    "pcm": queued_chunk,
                    "start_second": max(0.0, second + 1 - self._speech_chunk_seconds),
                })
            except queue.Full:
                # Prefer the most recent speech over a backlog that is no longer live.
                try:
                    self._speech_queue.get_nowait()
                    self._speech_queue.task_done()
                    self._speech_queue.put_nowait({
                        "pcm": queued_chunk,
                        "start_second": max(0.0, second + 1 - self._speech_chunk_seconds),
                    })
                except queue.Empty:
                    pass

    def _transcription_worker(self) -> None:
        """Transcribe short live audio windows off the capture thread."""
        model = None
        try:
            from faster_whisper import WhisperModel
            model = WhisperModel("base", device="cpu", compute_type="int8")
        except Exception as exc:
            with self._lock:
                self._transcription_error = f"Speech detection unavailable: {str(exc)[:300]}"
            return

        while True:
            item = self._speech_queue.get()
            try:
                if item is None:
                    return
                import numpy as np
                pcm = item.get("pcm") or b""
                if not pcm:
                    continue
                audio = np.frombuffer(pcm[:len(pcm) - (len(pcm) % 2)], dtype=np.int16)
                audio = audio.astype(np.float32) / 32768.0
                segments, _info = model.transcribe(
                    audio,
                    beam_size=1,
                    word_timestamps=False,
                    vad_filter=True,
                    condition_on_previous_text=False,
                )
                origin = float(item.get("start_second") or 0.0)
                now = self._samples / SAMPLE_RATE
                for segment in segments:
                    text = str(segment.text or "").strip()
                    if not text:
                        continue
                    try:
                        no_speech_probability = float(getattr(segment, "no_speech_prob", 0.0) or 0.0)
                        average_log_probability = float(getattr(segment, "avg_logprob", 0.0) or 0.0)
                    except (TypeError, ValueError):
                        no_speech_probability = 0.0
                        average_log_probability = 0.0
                    if no_speech_probability > 0.65 or average_log_probability < -1.6:
                        continue
                    signal = score_live_transcript(text)
                    event = {
                        "start": round(origin + float(segment.start), 2),
                        "end": round(origin + float(segment.end), 2),
                        "text": text[:500],
                        "score": signal["score"],
                        "signals": signal["signals"],
                        "strong_reaction": signal.get("strong_reaction") is True,
                        "category": signal.get("category", "commentary"),
                    }
                    with self._lock:
                        self._transcript_events.append(event)
                        self._transcription_error = ""
                        self._message = (
                            "Live speech analyzed. " + text[:120]
                            if signal.get("strong_reaction") is True else self._message
                        )
            except Exception as exc:
                with self._lock:
                    self._transcription_error = f"Live speech transcription error: {str(exc)[:300]}"
            finally:
                self._speech_queue.task_done()


    def _scan_segment_list(self, list_path: Path) -> None:
        if not list_path.is_file():
            return
        key = str(list_path)
        try:
            with list_path.open("r", encoding="utf-8", errors="replace", newline="") as handle:
                rows = list(csv.reader(handle))
        except OSError:
            return
        with self._lock:
            first = self._csv_seen.get(key, 0)
            for row in rows[first:]:
                if len(row) < 3:
                    continue
                try:
                    name = row[0].strip()
                    start_value, end_value = float(row[1]), float(row[2])
                except (TypeError, ValueError):
                    continue
                duration = max(0.0, end_value - start_value)
                if not name or duration <= 0:
                    continue
                candidate = Path(name)
                segment_path = candidate if candidate.is_absolute() else self.buffer_dir / candidate
                segment_start = self._segment_clock
                segment_end = segment_start + duration
                self._segments.append({
                    "path": segment_path,
                    "start": segment_start,
                    "end": segment_end,
                })
                self._segment_clock = segment_end
            self._csv_seen[key] = len(rows)
            elapsed = self._samples / SAMPLE_RATE
            keep_from = max(0.0, elapsed - self.buffer_seconds)
            active_starts = [
                float(window["start"])
                for window in self._pending_windows + self._active_windows
            ]
            if active_starts:
                keep_from = min(keep_from, min(active_starts) - 2.0)
            retained = []
            for segment in self._segments:
                if segment["end"] < keep_from:
                    try:
                        segment["path"].unlink(missing_ok=True)
                    except OSError:
                        retained.append(segment)
                else:
                    retained.append(segment)
            self._segments = retained

    def _detect_triggers(self) -> None:
        with self._lock:
            samples = list(self._levels)
            elapsed = self._samples / SAMPLE_RATE
            current_second = int(elapsed)
            chat = [self._chat_messages.get(second, 0) for second, _level in samples]
            levels = [level for _second, level in samples]
            recent_speech = [
                dict(event) for event in self._transcript_events
                if current_second - 45 <= float(event.get("end", 0)) <= current_second + 2
                and event.get("strong_reaction") is True
                and float(event.get("score", 0)) >= 3.0
                and float(event.get("end", 0)) > self._last_reaction_event_end
            ]

        # Loud game audio or fast chat alone is a gameplay signal, not proof of
        # a streamer reaction. A reaction clip must have speech evidence.
        support = detect_signal_spikes(levels, chat)
        if not recent_speech:
            return

        latest = max(recent_speech, key=lambda item: (float(item.get("score", 0)), float(item.get("end", 0))))
        speech_score = float(latest.get("score", 0))
        has_audio_support = any(reason.startswith("audio ") for reason in support)
        has_chat_support = any(reason.startswith("chat ") for reason in support)
        if latest.get("strong_reaction") is not True or speech_score < 3.0:
            return
        if elapsed - self._last_trigger_at < DEFAULT_COOLDOWN_SECONDS:
            return

        speech_signals = latest.get("signals") or []
        speech_label = ", ".join(str(value) for value in speech_signals[:3]) or str(latest.get("text") or "")[:100]
        reasons = ["streamer reaction: " + speech_label]
        if has_audio_support:
            reasons.append("voice/audio energy spike")
        if has_chat_support:
            reasons.append("live chat spike")
        event_second = float(latest.get("end") or elapsed)
        reaction_context = {
            "kind": "streamer_reaction",
            "strong_reaction": True,
            "score": round(speech_score + (0.6 if has_audio_support else 0) + (0.6 if has_chat_support else 0), 2),
            "transcript": str(latest.get("text") or "")[:500],
            "signals": [str(value) for value in speech_signals[:5]],
            "supporting_signals": [reason for reason in support if reason.startswith(("audio ", "chat "))],
            "event_second": round(event_second, 2),
        }

        with self._lock:
            while self._clip_history and elapsed - self._clip_history[0] > 3600:
                self._clip_history.popleft()
            if len(self._clip_history) >= self.max_clips_per_hour:
                return
            start, end = build_live_clip_window(
                event_second,
                elapsed + DEFAULT_CLIP_AFTER,
                before=DEFAULT_CLIP_BEFORE,
                after=DEFAULT_CLIP_AFTER,
            )
            if any(abs(start - float(item["start"])) < DEFAULT_COOLDOWN_SECONDS for item in self._pending_windows):
                return
            self._pending_windows.append({
                "start": start,
                "end": end,
                "reason": ", ".join(reasons),
                "event_second": round(event_second, 2),
                "reaction_context": reaction_context,
            })
            self._clip_history.append(elapsed)
            self._last_trigger_at = elapsed
            self._last_reaction_event_end = event_second
            self._last_trigger = ", ".join(reasons)
            self._trigger_count += 1
            self._message = f"Streamer reaction detected ({self._last_trigger}). Waiting for the moment to finish."

    def _queue_ready_windows(self) -> None:
        with self._lock:
            elapsed = self._samples / SAMPLE_RATE
            ready = [item for item in self._pending_windows if elapsed >= float(item["end"]) + 1.0]
            self._pending_windows = [item for item in self._pending_windows if item not in ready]
        for item in ready:
            self._clip_queue.put(item)

    def _clip_worker(self) -> None:
        try:
            while True:
                try:
                    item = self._clip_queue.get(timeout=0.5)
                except queue.Empty:
                    continue
                if item is None:
                    self._clip_queue.task_done()
                    return
                try:
                    self._make_clip(item)
                except Exception as exc:
                    with self._lock:
                        self._last_clip_error = str(exc)[:500]
                finally:
                    self._clip_queue.task_done()
        finally:
            shutil.rmtree(self.buffer_dir, ignore_errors=True)

    def _make_clip(self, window: dict[str, Any]) -> None:
        list_path: Path | None = None
        source_path: Path | None = None
        with self._lock:
            self._active_windows.append(window)
            segments = [
                dict(item) for item in self._segments
                if float(item["end"]) > float(window["start"])
                and float(item["start"]) < float(window["end"])
                and Path(item["path"]).is_file()
            ]
        try:
            if not segments:
                raise LiveStreamError("The required part of the rolling buffer is no longer available.")
            first = segments[0]
            last = segments[-1]
            if float(first["start"]) > float(window["start"]) + SEGMENT_SECONDS:
                raise LiveStreamError("The beginning of this moment has already left the rolling buffer.")
            if float(last["end"]) < float(window["end"]) - 1.0:
                raise LiveStreamError("The end of this moment is not fully recorded yet.")

            clip_start = float(window["start"])
            clip_end = min(float(window["end"]), float(last["end"]))
            duration = clip_end - clip_start
            if duration < 5:
                raise LiveStreamError("The recorded moment was too short to process.")

            clip_id = f"live_{int(time.time())}_{hashlib.sha1(str(clip_start).encode()).hexdigest()[:8]}"
            list_path = self.clip_dir / f"{clip_id}.concat.txt"
            source_path = self.clip_dir / f"{clip_id}.mp4"
            list_path.write_text(
                "".join(f"file {concat_quote(Path(item['path']))}\n" for item in segments),
                encoding="utf-8",
            )
            seek = max(0.0, clip_start - float(first["start"]))
            command = [
                str(_ffmpeg_path()), "-nostdin", "-hide_banner", "-loglevel", "error",
                "-y", "-f", "concat", "-safe", "0", "-i", str(list_path),
                "-ss", f"{seek:.3f}", "-t", f"{duration:.3f}",
                "-map", "0:v:0", "-map", "0:a:0?",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
                "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart",
                str(source_path),
            ]
            result = subprocess.run(
                command, capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=240, check=False,
                **({"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if os.name == "nt" else {}),
            )
            list_path.unlink(missing_ok=True)
            if result.returncode or not source_path.is_file() or source_path.stat().st_size < 100_000:
                raise LiveStreamError((result.stderr or "FFmpeg could not assemble the live clip.")[-700:])

            self.clip_callback(
                source_path,
                self.channel,
                clip_id,
                self.channel_url,
                self._title or f"{self.channel} live stream",
                window.get("reaction_context") if isinstance(window.get("reaction_context"), dict) else {},
            )
            source_path.unlink(missing_ok=True)
            with self._lock:
                self._clips_created += 1
                self._last_clip_at = time.time()
                self._message = f"Created live clip {self._clips_created}. SOE added it to the editor and publishing review."
        finally:
            if list_path is not None:
                list_path.unlink(missing_ok=True)
            if source_path is not None:
                source_path.unlink(missing_ok=True)
            with self._lock:
                self._active_windows = [item for item in self._active_windows if item is not window]

    def _chat_worker(self) -> None:
        nick = f"justinfan{int(time.time()) % 90000 + 10000}"
        while not self._stop.is_set():
            raw = None
            wrapped = None
            try:
                raw = socket.create_connection(("irc.chat.twitch.tv", 6697), timeout=15)
                wrapped = ssl.create_default_context().wrap_socket(raw, server_hostname="irc.chat.twitch.tv")
                with self._lock:
                    self._chat_socket = wrapped
                    self._chat_connected = True
                wrapped.sendall(f"NICK {nick}\r\nJOIN #{self.channel}\r\n".encode("ascii"))
                wrapped.settimeout(20)
                rest = b""
                while not self._stop.is_set():
                    try:
                        chunk = wrapped.recv(8192)
                    except socket.timeout:
                        continue
                    if not chunk:
                        break
                    lines = (rest + chunk).split(b"\r\n")
                    rest = lines.pop()
                    for line in lines:
                        if line.startswith(b"PING"):
                            wrapped.sendall(b"PONG :tmi.twitch.tv\r\n")
                        elif b" PRIVMSG #" in line:
                            with self._lock:
                                second = int(self._samples / SAMPLE_RATE)
                                self._chat_messages[second] = self._chat_messages.get(second, 0) + 1
                                self._chat_total += 1
            except (OSError, ssl.SSLError):
                pass
            finally:
                with self._lock:
                    self._chat_connected = False
                    self._chat_socket = None
                for sock in (wrapped, raw):
                    if sock is not None:
                        try:
                            sock.close()
                        except OSError:
                            pass
            self._stop.wait(5)

