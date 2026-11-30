#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
media-to-text: a local web UI for OpenAI Whisper (audio and video).

Uses only the Python standard library. The server is reachable only from this
computer (127.0.0.1); files are never sent anywhere.
"""
import codecs
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

APP_NAME = "media-to-text"
BASE = os.path.dirname(os.path.abspath(__file__))
VENV = os.path.join(BASE, ".venv")
IS_WIN = os.name == "nt"
VENV_PY = (os.path.join(VENV, "Scripts", "python.exe") if IS_WIN
           else os.path.join(VENV, "bin", "python"))
UPLOADS = os.path.join(BASE, "uploads")
OUTPUTS = os.path.join(BASE, "outputs")
START_PORT = 8765
TOKEN = secrets.token_urlsafe(24)
LOCK = threading.RLock()
SERVER = None

MODELS = ("small", "medium", "turbo", "large")
LANGS = {"tr": "Turkish", "en": "English", "de": "German", "fr": "French",
         "es": "Spanish", "ar": "Arabic", "auto": None}

# Apps launched by double-click get a short PATH; add the Homebrew paths.
_parts = os.environ.get("PATH", "").split(os.pathsep)
for _p in ("/usr/local/bin", "/opt/homebrew/sbin", "/opt/homebrew/bin"):
    if os.path.isdir(_p) and _p not in _parts:
        _parts.insert(0, _p)
os.environ["PATH"] = os.pathsep.join(_parts)

ENV = dict(os.environ,
           PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8", PYTHONUTF8="1",
           HOMEBREW_NO_AUTO_UPDATE="1", HOMEBREW_NO_INSTALL_CLEANUP="1",
           HOMEBREW_NO_ENV_HINTS="1", PIP_DISABLE_PIP_VERSION_CHECK="1",
           TOKENIZERS_PARALLELISM="false")


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------
# --------------------------------------------------------------------------
# Messages (UI language: "en" default, "tr")
# --------------------------------------------------------------------------
MSG = {
    "en": dict(
        py_old="3.8 or newer required", installed="installed", not_needed="not needed",
        not_installed="not installed", ready="ready", not_created="not created yet",
        version="version %s", installed_langs="installed (%s)",
        n_python="Python", n_brew="Homebrew", n_ffmpeg="ffmpeg (audio and video reader)",
        n_venv="Python environment", n_whisper="Whisper (speech recognition)",
        n_ocr="Tesseract (reads on-screen text, optional)",
        s_ffmpeg="Installing ffmpeg", s_venv="Preparing the environment",
        s_whisper="Installing Whisper (may take a few minutes)",
        s_ocr="Installing Tesseract (to read on-screen text)", s_prep="Preparing",
        opt_failed="(optional step failed; continuing)",
        err_step="\u201c%s\u201d failed. See the install log for details.",
        err_incomplete="Install finished but some requirements still look missing.",
        st_loading="Loading model", st_download="Downloading model (one time, on first use)",
        st_running="Transcribing", st_lang="Language detected: %s",
        st_frames="Analyzing video (scene frames)", st_ocr="Reading on-screen text (%d/%d)",
        err_whisper="Whisper failed (code %s).", err_nooutput="Output file not found.",
        err_frames="ffmpeg could not extract frames.",
        note_noframes="No scene frames could be extracted from the video.",
        note_vfail="Video analysis failed (the transcript is still ready): %s",
        note_noocr="Tesseract is not installed, so on-screen text was not read; only scene frames "
                   "and speech were extracted. Use \u201cInstall missing\u201d in step 1 to add it.",
        err_noaudio="This video has no audio track, so there is nothing to transcribe. Turn on video analysis to extract its scenes and on-screen text.",
        note_noaudio="This video has no audio track, so there is no speech to transcribe; only scenes and on-screen text were extracted.",
        join="%s %s",
        err_busy="Another transcription is already running.",
        err_installing="Cannot start while an installation is running.",
        err_nofile="File not found. Please add the file again.",
        err_badmodel="Invalid quality choice.", err_badlang="Invalid language choice.",
        err_reqmissing="Requirements are missing. Finish step 1 first.",
        denied="Access denied", notfound="Not found", unauth="Unauthorized request. Refresh the page.",
        out_nf="Output not found.", folder_nf="Folder not found.", empty="The file looks empty.",
        conn="connection lost", up_fail="Upload failed: %s",
        unreadable="This file could not be read as audio or video. Try another file.",
        l_raw="Download raw text", l_txt="Download text (.txt)",
        l_srt="Download with timestamps (.srt)", l_md="Visual timeline (.md)",
        md_title="Visual timeline: %s",
        md_meta="Source: %s \u00b7 %d scene frames \u00b7 on-screen text (OCR): %s",
        ocr_on="on", ocr_off="off (Tesseract not installed)",
        md_cap="_Note: frame limit (%d) reached; no frames were extracted for the rest of the video._",
        md_scene="Scene", md_same="_On-screen text is the same as the previous scene._",
        md_screen="**On screen:**", md_speech="**Speech:**",
    ),
    "tr": dict(
        py_old="3.8 veya \u00fcst\u00fc gerekli", installed="kurulu", not_needed="gerekmiyor",
        not_installed="kurulu de\u011fil", ready="haz\u0131r", not_created="hen\u00fcz olu\u015fturulmad\u0131",
        version="s\u00fcr\u00fcm %s", installed_langs="kurulu (%s)",
        n_python="Python", n_brew="Homebrew", n_ffmpeg="ffmpeg (ses ve video okuyucu)",
        n_venv="Program ortam\u0131", n_whisper="Whisper (konu\u015fma tan\u0131ma)",
        n_ocr="Tesseract (ekrandaki yaz\u0131y\u0131 okur, iste\u011fe ba\u011fl\u0131)",
        s_ffmpeg="ffmpeg kuruluyor", s_venv="Program ortam\u0131 haz\u0131rlan\u0131yor",
        s_whisper="Whisper kuruluyor (birka\u00e7 dakika s\u00fcrebilir)",
        s_ocr="Tesseract kuruluyor (ekrandaki yaz\u0131y\u0131 okumak i\u00e7in)", s_prep="Haz\u0131rlan\u0131yor",
        opt_failed="(iste\u011fe ba\u011fl\u0131 ad\u0131m ba\u015far\u0131s\u0131z; devam ediliyor)",
        err_step="\u201c%s\u201d ad\u0131m\u0131 hata verdi. Ayr\u0131nt\u0131lar i\u00e7in kurulum g\u00fcnl\u00fc\u011f\u00fcne bak.",
        err_incomplete="Kurulum bitti ama baz\u0131 gereklilikler h\u00e2l\u00e2 eksik g\u00f6r\u00fcn\u00fcyor.",
        st_loading="Model y\u00fckleniyor", st_download="Model indiriliyor (ilk kullan\u0131mda bir kez)",
        st_running="\u00c7eviriliyor", st_lang="Dil alg\u0131land\u0131: %s",
        st_frames="G\u00f6r\u00fcnt\u00fc inceleniyor (sahne framesi)", st_ocr="Ekrandaki yaz\u0131 okunuyor (%d/%d)",
        err_whisper="Whisper hata verdi (kod %s).", err_nooutput="\u00c7\u0131kt\u0131 dosyas\u0131 bulunamad\u0131.",
        err_frames="ffmpeg kare \u00e7\u0131karamad\u0131.",
        note_noframes="Videoda sahne karesi \u00e7\u0131kar\u0131lamad\u0131.",
        note_vfail="G\u00f6r\u00fcnt\u00fc analizi tamamlanamad\u0131 (metin yine de haz\u0131r): %s",
        note_noocr="Tesseract kurulu olmad\u0131\u011f\u0131 i\u00e7in ekrandaki yaz\u0131 okunmad\u0131; yaln\u0131zca sahne framesi "
                   "ve konu\u015fma \u00e7\u0131kar\u0131ld\u0131. Kurmak i\u00e7in 1. ad\u0131mdaki \u201cEksikleri y\u00fckle\u201dyi kullan.",
        err_noaudio="Bu videoda ses kanal\u0131 yok, \u00e7evrilecek bir \u015fey yok. Sahnelerini ve ekrandaki yaz\u0131y\u0131 \u00e7\u0131karmak i\u00e7in video analizini a\u00e7.",
        note_noaudio="Bu videoda ses kanal\u0131 yok, bu y\u00fczden \u00e7evrilecek konu\u015fma yok; yaln\u0131zca sahneler ve ekrandaki yaz\u0131 \u00e7\u0131kar\u0131ld\u0131.",
        join="%s %s",
        err_busy="\u015eu an ba\u015fka bir \u00e7eviri s\u00fcr\u00fcyor.",
        err_installing="Kurulum s\u00fcrerken \u00e7eviri ba\u015flat\u0131lamaz.",
        err_nofile="Dosya bulunamad\u0131. L\u00fctfen dosyay\u0131 yeniden ekle.",
        err_badmodel="Ge\u00e7ersiz kalite se\u00e7imi.", err_badlang="Ge\u00e7ersiz dil se\u00e7imi.",
        err_reqmissing="Gereklilikler eksik. \u00d6nce 1. ad\u0131m\u0131 tamamla.",
        denied="Eri\u015fim reddedildi", notfound="Bulunamad\u0131", unauth="Yetkisiz istek. Sayfay\u0131 yenile.",
        out_nf="\u00c7\u0131kt\u0131 bulunamad\u0131.", folder_nf="Klas\u00f6r bulunamad\u0131.", empty="Dosya bo\u015f g\u00f6r\u00fcn\u00fcyor.",
        conn="ba\u011flant\u0131 kesildi", up_fail="Y\u00fckleme tamamlanamad\u0131: %s",
        unreadable="Bu dosya ses ya da video olarak okunamad\u0131. Ba\u015fka bir dosya dene.",
        l_raw="Ham metni indir", l_txt="Metni indir (.txt)",
        l_srt="Zaman damgal\u0131 indir (.srt)", l_md="G\u00f6rsel zaman \u00e7izelgesi (.md)",
        md_title="G\u00f6rsel zaman \u00e7izelgesi: %s",
        md_meta="Kaynak: %s \u00b7 %d sahne karesi \u00b7 ekran yaz\u0131s\u0131 (OCR): %s",
        ocr_on="a\u00e7\u0131k", ocr_off="kapal\u0131 (Tesseract kurulu de\u011fil)",
        md_cap="_Not: Kare s\u0131n\u0131r\u0131na (%d) ula\u015f\u0131ld\u0131; videonun sonraki b\u00f6l\u00fcmleri i\u00e7in kare \u00e7\u0131kar\u0131lmad\u0131._",
        md_scene="Sahne", md_same="_Ekrandaki yaz\u0131 \u00f6nceki sahneyle ayn\u0131._",
        md_screen="**Ekranda yazan:**", md_speech="**Konu\u015fma:**",
    ),
}


class M(object):
    """A translatable message: key + args. Rendered per request language."""
    def __init__(self, key, *args):
        self.key, self.args = key, args


def T(ui, key, *args):
    d = MSG.get(ui) or MSG["en"]
    s = d.get(key) or MSG["en"][key]
    return s % args if args else s


def rm(x, ui):
    """Render a stored message (M, plain string or None) in the given language."""
    if isinstance(x, M):
        return T(ui, x.key, *[rm(a, ui) if isinstance(a, M) else a for a in x.args])
    return x


class UserError(Exception):
    """An error whose text is shown to the user, in their language."""
    def __init__(self, key, *args):
        Exception.__init__(self, key)
        self.msg = M(key, *args)


def run_quiet(cmd, timeout=30):
    try:
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           timeout=timeout, env=ENV)
        return r.returncode, r.stdout.decode("utf-8", "replace").strip()
    except Exception as e:  # noqa
        return 1, str(e)


def iter_lines(proc):
    """Split a child process's output on both \\n and \\r
    (pip and tqdm progress bars use \\r)."""
    dec = codecs.getincrementaldecoder("utf-8")("replace")
    buf = ""
    fd = proc.stdout.fileno()
    while True:
        try:
            chunk = os.read(fd, 4096)
        except OSError:
            break
        if not chunk:
            break
        buf += dec.decode(chunk)
        parts = re.split(r"[\r\n]", buf)
        buf = parts.pop()
        for p in parts:
            p = p.strip()
            if p:
                yield p
    buf += dec.decode(b"", final=True)
    if buf.strip():
        yield buf.strip()


def safe_name(n):
    n = os.path.basename((n or "").replace("\\", "/"))
    n = re.sub(r'[\x00-\x1f<>:"|?*]', "_", n).strip(" .")
    return (n or "kayit")[:150]


def unique_dir(parent, name):
    cand, i = os.path.join(parent, name), 2
    while os.path.exists(cand):
        cand = os.path.join(parent, "%s (%d)" % (name, i))
        i += 1
    return cand


def probe(path):
    """(readable, duration_seconds)"""
    if not shutil.which("ffprobe"):
        return True, None
    rc, out = run_quiet(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                         "-of", "default=nw=1:nk=1", path], 60)
    if rc != 0:
        return False, None
    try:
        return True, float(out.splitlines()[0])
    except Exception:  # noqa
        return True, None


def has_video(path):
    """Does the file have a real video stream? (mp3 cover art does not count)"""
    if not shutil.which("ffprobe"):
        return False
    rc, out = run_quiet(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                         "stream=codec_name:stream_disposition=attached_pic",
                         "-of", "default=nw=1", path], 60)
    if rc != 0 or "codec_name=" not in out:
        return False
    return "attached_pic=1" not in out


def has_audio(path):
    """Does the file have an audio stream? (screen recordings often do not)"""
    if not shutil.which("ffprobe"):
        return True
    rc, out = run_quiet(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
                         "stream=codec_type", "-of", "default=nw=1", path], 60)
    return rc != 0 or "codec_type=audio" in out


def ocr_langs():
    """Language string for Tesseract ('tur+eng' / 'eng') or None."""
    t = shutil.which("tesseract")
    if not t:
        return None
    rc, out = run_quiet([t, "--list-langs"], 20)
    have = set(out.split()) if rc == 0 else set()
    langs = [l for l in ("tur", "eng") if l in have]
    return "+".join(langs) or None


# --------------------------------------------------------------------------
# Gereklilikler ve kurulum
# --------------------------------------------------------------------------
def check_requirements(ui="en"):
    items = []
    py_ok = sys.version_info >= (3, 8)
    items.append(dict(id="python", name=T(ui, "n_python"), ok=py_ok,
                      detail=("%d.%d.%d" % sys.version_info[:3]) if py_ok
                      else T(ui, "py_old")))
    ffmpeg_ok = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
    brew = shutil.which("brew")
    items.append(dict(id="brew", name=T(ui, "n_brew"), ok=bool(brew) or ffmpeg_ok,
                      detail=T(ui, "installed") if brew else
                      (T(ui, "not_needed") if ffmpeg_ok else T(ui, "not_installed"))))
    items.append(dict(id="ffmpeg", name=T(ui, "n_ffmpeg"), ok=ffmpeg_ok,
                      detail=T(ui, "installed") if ffmpeg_ok else T(ui, "not_installed")))
    venv_ok = os.path.exists(VENV_PY)
    items.append(dict(id="venv", name=T(ui, "n_venv"), ok=venv_ok,
                      detail=T(ui, "ready") if venv_ok else T(ui, "not_created")))
    wh_ok, wh_detail = False, T(ui, "not_installed")
    if venv_ok:
        rc, out = run_quiet([VENV_PY, "-c",
                             "import importlib.metadata as m; print(m.version('openai-whisper'))"], 30)
        if rc == 0 and out:
            wh_ok, wh_detail = True, T(ui, "version", out.splitlines()[-1])
    items.append(dict(id="whisper", name=T(ui, "n_whisper"), ok=wh_ok, detail=wh_detail))
    all_ok = all(i["ok"] for i in items)
    ocr = ocr_langs()
    items.append(dict(id="ocr", name=T(ui, "n_ocr"), ok=bool(ocr), optional=True,
                      detail=T(ui, "installed_langs", ocr) if ocr else T(ui, "not_installed")))
    needs_brew = (not ffmpeg_ok) and (not brew)
    ocr_missing = (not ocr) and bool(brew)
    return dict(items=items, ok=all_ok, needs_brew=needs_brew, ocr_missing=ocr_missing,
                can_install=((not all_ok) or ocr_missing) and py_ok and not needs_brew)


INSTALL = dict(running=False, done=False, error=None, step="", step_no=0, step_total=0, log=[], ui="en")


def _ilog(line):
    with LOCK:
        INSTALL["log"].append(line)
        del INSTALL["log"][:-300]


def _stream(cmd):
    _ilog("$ " + " ".join(cmd))
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         bufsize=0, env=ENV, cwd=BASE)
    for line in iter_lines(p):
        _ilog(line)
    return p.wait()


def do_install():
    try:
        steps = []  # (title, command, optional)
        if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
            steps.append((M("s_ffmpeg"), ["brew", "install", "ffmpeg"], False))
        if not os.path.exists(VENV_PY):
            steps.append((M("s_venv"), [sys.executable, "-m", "venv", VENV], False))
        steps.append((M("s_whisper"),
                      [VENV_PY, "-m", "pip", "install", "--upgrade", "--progress-bar", "off",
                       "pip", "openai-whisper"], False))
        if not ocr_langs() and shutil.which("brew"):
            steps.append((M("s_ocr"),
                          ["brew", "install", "tesseract", "tesseract-lang"], True))
        with LOCK:
            INSTALL["step_total"] = len(steps)
        for i, (title, cmd, optional) in enumerate(steps, 1):
            with LOCK:
                INSTALL["step"], INSTALL["step_no"] = title, i
            rc = _stream(cmd)
            if rc != 0 and optional:
                _ilog(T(INSTALL["ui"], "opt_failed"))
            elif rc != 0:
                raise UserError("err_step", title)
        res = check_requirements()
        if not res["ok"]:
            raise UserError("err_incomplete")
        with LOCK:
            INSTALL["done"] = True
    except UserError as e:
        with LOCK:
            INSTALL["error"] = e.msg
    except Exception as e:  # noqa
        with LOCK:
            INSTALL["error"] = str(e)
    finally:
        with LOCK:
            INSTALL["running"] = False


def start_install(ui="en"):
    with LOCK:
        if INSTALL["running"]:
            return
        INSTALL.update(running=True, done=False, error=None, step=M("s_prep"), step_no=0,
                       step_total=0, log=[], ui=ui)
    threading.Thread(target=do_install, daemon=True).start()


def install_state(ui="en"):
    with LOCK:
        d = dict(INSTALL)
        d["log"] = list(INSTALL["log"][-40:])
        d["step"], d["error"] = rm(INSTALL["step"], ui), rm(INSTALL["error"], ui)
        d.pop("ui", None)
        return d


# --------------------------------------------------------------------------
# Uploads and waveform
# --------------------------------------------------------------------------
UPLOAD_REG = {}   # id -> dict(path, dir, name, size, duration, wave, video)
WAVE_BARS = 140


def compute_wave(path):
    """Read 100 ms audio levels and reduce them to WAVE_BARS bars. None on failure."""
    if not shutil.which("ffmpeg"):
        return None
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-i", path, "-vn", "-af",
           "aresample=8000,asetnsamples=n=800:p=0,astats=metadata=1:reset=1,"
           "ametadata=mode=print:key=lavfi.astats.Overall.RMS_level:file=-",
           "-f", "null", "-"]
    try:
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                           timeout=1800, env=ENV)
    except Exception:  # noqa
        return None
    levels = []
    for m in re.finditer(rb"RMS_level=(-?inf|-?[0-9.]+)", r.stdout):
        s = m.group(1)
        try:
            levels.append(-120.0 if s.endswith(b"inf") else float(s))
        except ValueError:
            pass
    n = len(levels)
    if n < 8:
        return None
    bars_n = min(WAVE_BARS, n)
    bars = []
    for i in range(bars_n):
        chunk = levels[i * n // bars_n:(i + 1) * n // bars_n] or [-120.0]
        bars.append(round(max(0.03, min(1.0, (max(chunk) + 60.0) / 50.0)), 3))
    silent = sum(1 for l in levels if l < -50.0) / float(n)
    return dict(bars=bars, silent=round(silent, 3))


def _wave_worker(uid):
    with LOCK:
        up = UPLOAD_REG.get(uid)
    if not up:
        return
    res = compute_wave(up["path"])
    with LOCK:
        if uid in UPLOAD_REG:
            UPLOAD_REG[uid]["wave"] = res if res else "none"


def drop_upload(uid):
    with LOCK:
        up = UPLOAD_REG.pop(uid, None)
    if up:
        shutil.rmtree(up["dir"], ignore_errors=True)


# --------------------------------------------------------------------------
# Transcription job
# --------------------------------------------------------------------------
JOB = None
SEG_RE = re.compile(r"^\[((?:\d+:)?\d{1,2}:\d{2}[.,]\d{3})\s*-->\s*((?:\d+:)?\d{1,2}:\d{2}[.,]\d{3})\]\s*(.*)$")
DL_RE = re.compile(r"(\d{1,3})%\|")
JUNK_RES = [re.compile(p, re.I) for p in
            (r"^altyaz[ıi]\s*m\.?\s?k\.?$", r"^m\.\s?k\.?$", r"^altyaz[ıi]\.?$")]
ACTIVE = ("starting", "downloading", "running", "analyzing")
SCENE_THRESHOLD = 0.2   # ffmpeg scene-change threshold (lower = more frames)
MAX_FRAMES = 240
SRT_RE = re.compile(r"(\d+):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(\d+):(\d{2}):(\d{2})[,.](\d{3})")


def _ts(s):
    p = [float(x) for x in s.replace(",", ".").split(":")]
    sec = 0.0
    for x in p:
        sec = sec * 60 + x
    return sec


def _norm(s):
    return re.sub(r"[\W_]+", " ", s.lower()).strip()


def clean_transcript(text):
    """Remove known "Altyazı M.K." subtitle-credit junk and collapse runs of 4+
    identical lines into one. (clean_text, removed_line_count)"""
    lines = text.split("\n")
    kept, removed = [], 0
    for ln in lines:
        if any(r.match(ln.strip()) for r in JUNK_RES):
            removed += 1
        else:
            kept.append(ln)
    out, i = [], 0
    while i < len(kept):
        key = _norm(kept[i])
        j = i
        while j < len(kept) and key and _norm(kept[j]) == key:
            j += 1
        run = max(1, j - i)
        if key and run >= 4:
            out.append(kept[i])
            removed += run - 1
        else:
            out.extend(kept[i:i + run])
        i += run
    return "\n".join(out), removed


def file_sort_key(f):
    return (2 if f.endswith((".raw.txt", ".ham.txt")) else 1 if f.endswith((".srt", ".visual.md")) else 0, f)


def list_files(d):
    """Files in the folder (subfolders such as frames/ excluded)."""
    return sorted((f for f in os.listdir(d) if os.path.isfile(os.path.join(d, f))),
                  key=file_sort_key)


def file_label(f, ui="en"):
    if f.endswith((".raw.txt", ".ham.txt")):
        return T(ui, "l_raw")
    if f.endswith(".txt"):
        return T(ui, "l_txt")
    if f.endswith(".srt"):
        return T(ui, "l_srt")
    if f.endswith(".visual.md"):
        return T(ui, "l_md")
    return f


def _job_log(j, line):
    with LOCK:
        j["log"].append(line)
        del j["log"][:-120]


# --------------------------------------------------------------------------
# Video analysis: scene frames + on-screen text (OCR) + speech timeline
# --------------------------------------------------------------------------
class Cancelled(Exception):
    pass


def _mmss(t):
    t = int(t)
    return ("%d:%02d:%02d" % (t // 3600, t % 3600 // 60, t % 60)) if t >= 3600 \
        else ("%02d:%02d" % (t // 60, t % 60))


def parse_srt(path):
    segs = []
    with open(path, encoding="utf-8") as f:
        blocks = re.split(r"\n\s*\n", f.read().replace("\r", ""))
    for b in blocks:
        lines = [l for l in b.split("\n") if l.strip()]
        for k, l in enumerate(lines):
            m = SRT_RE.search(l)
            if m:
                g = [int(x) for x in m.groups()]
                st = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000.0
                en = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000.0
                txt = " ".join(x.strip() for x in lines[k + 1:])
                if txt:
                    segs.append((st, en, txt))
                break
    return segs


def extract_frames(j, path, frames_dir):
    """Extract a frame at each scene change. Returns [(seconds, file_name)]."""
    os.makedirs(frames_dir)
    vf = ("select='eq(n,0)+gt(scene,%s)',showinfo,scale='min(1280,iw)':-2" % SCENE_THRESHOLD)
    times, rc = [], 1
    for vs in (["-fps_mode", "vfr"], ["-vsync", "vfr"]):  # fallback for old ffmpeg
        cmd = ["ffmpeg", "-v", "info", "-nostdin", "-i", path, "-an", "-vf", vf] + vs + \
              ["-frames:v", str(MAX_FRAMES), "-q:v", "4", os.path.join(frames_dir, "%04d.jpg")]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                bufsize=0, env=ENV)
        with LOCK:
            j["proc"] = proc
        times, tail = [], []
        for line in iter_lines(proc):
            m = re.search(r"pts_time:\s*(-?[0-9.]+)", line)
            if m and "Parsed_showinfo" in line:
                times.append(max(0.0, float(m.group(1))))
            tail.append(line)
            del tail[:-5]
        rc = proc.wait()
        with LOCK:
            j["proc"] = None
        if j.get("cancel"):
            raise Cancelled()
        if rc == 0 or not any("ption" in t for t in tail):
            break
    if rc != 0:
        raise UserError("err_frames")
    files = sorted(f for f in os.listdir(frames_dir) if f.endswith(".jpg"))
    return list(zip(times, files))[:len(files)]


def ocr_frame(frames_dir, fname, langs):
    """OCR one frame and rebuild its layout. Returns a list of ("text", [lines]) / ("table", [[cells]])."""
    img = os.path.join(frames_dir, fname)
    big = os.path.join(frames_dir, ".ocr.png")
    try:  # screen text is small: upscale 2x first
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", img, "-vf", "scale=iw*2:ih*2:flags=lanczos", big],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60, env=ENV)
        if not os.path.exists(big):
            big = img
        r = subprocess.run([shutil.which("tesseract"), big, "stdout", "-l", langs, "--dpi", "300", "tsv"],
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=120, env=ENV)
    except Exception:  # noqa
        return []
    finally:
        if os.path.exists(big) and big != img:
            os.remove(big)
    if r.returncode != 0:
        return []
    words = []
    for row in r.stdout.decode("utf-8", "replace").splitlines()[1:]:
        c = row.split("\t")
        if len(c) < 12 or c[0] != "5" or not c[11].strip():
            continue
        x, y, w, h, conf = int(c[6]), int(c[7]), int(c[8]), int(c[9]), float(c[10])
        t = c[11].strip()
        # icons read as short junk ("©", "Ea", "(|"): drop short, unsure, non-numeric words
        if conf < 60 and len(t) <= 3 and not t.isdigit():
            continue
        if not re.search(r"\w", t):
            continue
        words.append(dict(key=(int(c[2]), int(c[3]), int(c[4])), x0=x, y0=y, x1=x + w, y1=y + h, t=t, conf=conf))
    if not words:
        return []
    hs = sorted(wd["y1"] - wd["y0"] for wd in words)
    hm = max(hs[len(hs) // 2], 1)
    # cells: a tesseract line split wherever the gap between words is wide (panels, table columns)
    cells, cur = [], None
    for wd in sorted(words, key=lambda wd: (wd["key"], wd["x0"])):
        if cur and cur["key"] == wd["key"] and wd["x0"] - cur["x1"] <= hm * 1.6:
            cur["words"].append(wd)
            cur["x1"], cur["y0"], cur["y1"] = max(cur["x1"], wd["x1"]), min(cur["y0"], wd["y0"]), max(cur["y1"], wd["y1"])
        else:
            cur = dict(key=wd["key"], words=[wd], x0=wd["x0"], x1=wd["x1"], y0=wd["y0"], y1=wd["y1"])
            cells.append(cur)
    out = []
    for L in cells:
        L["text"] = " ".join(wd["t"] for wd in L["words"])
        conf = sum(wd["conf"] for wd in L["words"]) / len(L["words"])
        if len(re.findall(r"\w", L["text"])) < 2 or conf < 45:
            continue
        L["blk"], L["cy"] = L["key"][0], (L["y0"] + L["y1"]) / 2.0
        out.append(L)
    if not out:
        return []
    # columns: lines sharing a left edge
    cols = []
    for L in sorted(out, key=lambda L: L["x0"]):
        if cols and abs(cols[-1][0]["x0"] - L["x0"]) <= hm:
            cols[-1].append(L)
        else:
            cols.append([L])
    # link columns whose lines sit on the same rows -> tables
    parent = list(range(len(cols)))
    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]; a = parent[a]
        return a
    for a in range(len(cols)):
        for b in range(a + 1, len(cols)):
            n = sum(1 for p in cols[a] for q in cols[b] if abs(p["cy"] - q["cy"]) <= hm * 0.6)
            if n >= 3 and n >= 0.6 * min(len(cols[a]), len(cols[b])):
                parent[find(a)] = find(b)
    groups = {}
    for i, c in enumerate(cols):
        groups.setdefault(find(i), []).append(i)
    segs = []
    for g in groups.values():
        members = [L for i in g for L in cols[i]]
        if len(g) >= 2:
            rows = []
            for L in sorted(members, key=lambda L: L["cy"]):
                if rows and abs(rows[-1][0]["cy"] - L["cy"]) <= hm * 0.6:
                    rows[-1].append(L)
                else:
                    rows.append([L])
            rows = [r for r in rows if len(r) >= 2]
            if len(rows) >= 2:
                anchors = sorted(min(L["x0"] for L in cols[i]) for i in g)
                grid = []
                for r in rows:  # put each cell under its column so the table lines up
                    cells_ = [""] * len(anchors)
                    for L in r:
                        k = max([j for j, a in enumerate(anchors) if a <= L["x0"] + hm] or [0])
                        cells_[k] = (cells_[k] + " " + L["text"]).strip()
                    grid.append(cells_)
                keep = [j for j in range(len(anchors)) if sum(1 for row in grid if row[j]) >= 2]
                grid = [[row[j] for j in keep] for row in grid]
                y0 = min(L["y0"] for L in members)
                while grid and sum(1 for c in grid[0] if c) * 2 < len(grid[0]):  # breadcrumb-like first rows
                    segs.append(dict(kind="line", y=y0 - 1, x=hm * 99, blk=-1, text=" \u203a ".join(c for c in grid.pop(0) if c)))
                if len(grid) >= 2:
                    segs.append(dict(kind="table", y=y0, x=min(L["x0"] for L in members), rows=grid))
                continue
        for L in members:
            if len(re.findall(r"\w", L["text"])) < 3:
                continue
            segs.append(dict(kind="line", y=L["y0"], x=L["x0"], blk=L["blk"], text=L["text"]))
    # free text: cells sharing a left edge form a panel (sidebar, header, paragraph)
    panels = []
    for s in sorted((s for s in segs if s["kind"] == "line"), key=lambda s: s["x"]):
        if panels and s["x"] - panels[-1]["xs"][-1] <= hm * 2:
            panels[-1]["xs"].append(s["x"]); panels[-1]["items"].append(s)
        else:
            panels.append(dict(xs=[s["x"]], items=[s]))
    items, loose = [s for s in segs if s["kind"] == "table"], []
    for p in panels:
        its = sorted(p["items"], key=lambda s: (s["y"], s["x"]))
        if len(its) == 1:  # stray labels: gathered into one block below
            loose += its
        else:
            items.append(dict(kind="text", y=its[0]["y"], x=p["xs"][0], lines=[s["text"] for s in its]))
    # reading order: left panels first, then top to bottom; stray labels last
    items.sort(key=lambda s: (s["x"] > hm * 12, s["y"], s["x"]))
    if loose:
        loose.sort(key=lambda s: (s["y"] // (hm * 2), s["x"]))
        items.append(dict(kind="text", lines=[s["text"] for s in loose]))
    res = [[s["kind"], s["lines"] if s["kind"] == "text" else s["rows"], None] for s in items]
    return [(k, v) for k, v, _ in res]



def ocr_plain(segs):
    """Flat text of an OCR result (for duplicate detection and copying)."""
    out = []
    for kind, v in segs:
        out += ["\t".join(r) for r in v] if kind == "table" else v
    return "\n".join(out)


def ocr_md(segs):
    """Markdown for an OCR result: text panels as quotes, tables as tables."""
    md = []
    for kind, v in segs:
        if kind == "table":
            cell = lambda x: x.replace("|", "\\|") or " "
            md.append("| " + " | ".join(cell(x) for x in v[0]) + " |")
            md.append("|" + "---|" * len(v[0]))
            md += ["| " + " | ".join(cell(x) for x in r) + " |" for r in v[1:]]
        else:
            md += ["> " + l for l in v]
        md.append("")
    return md


def run_visual(j, up, out_dir, stem):
    """Write <name>.visual.md. Returns a short user-facing note (or None)."""
    with LOCK:
        j["status"], j["status_text"], j["vis_pct"] = "analyzing", M("st_frames"), 0.0
    frames_dir = os.path.join(out_dir, "frames")
    frames = extract_frames(j, up["path"], frames_dir)
    if not frames:
        shutil.rmtree(frames_dir, ignore_errors=True)
        return M("note_noframes")
    langs = ocr_langs()
    import difflib
    scenes, prev = [], ""
    for i, (t, fn) in enumerate(frames):
        if j.get("cancel"):
            raise Cancelled()
        with LOCK:
            j["vis_pct"] = i / float(len(frames))
            if langs:
                j["status_text"] = M("st_ocr", i + 1, len(frames))
        segs_ = ocr_frame(frames_dir, fn, langs) if langs else []
        text = ocr_plain(segs_)
        if len(re.findall(r"\w", text)) < 8:
            segs_, text = [], ""
        same = bool(text and prev and difflib.SequenceMatcher(None, prev, text).ratio() >= 0.9)
        if text:
            prev = text
        scenes.append(dict(t=t, file=fn, text=text, segs=segs_, same=same))
    segs = []
    srt = os.path.join(out_dir, stem + ".srt")
    if os.path.exists(srt):
        segs = parse_srt(srt)
        if j.get("clean"):  # same rules as the text cleanup
            segs = [g for g in segs if not any(r.match(g[2].strip()) for r in JUNK_RES)]
            segs = [g for k, g in enumerate(segs) if k == 0 or _norm(g[2]) != _norm(segs[k - 1][2])]
    ui = j.get("ui", "en")
    md = ["# " + T(ui, "md_title", stem), "",
          T(ui, "md_meta", up["name"], len(scenes), T(ui, "ocr_on" if langs else "ocr_off")), ""]
    if len(scenes) >= MAX_FRAMES:
        md += [T(ui, "md_cap", MAX_FRAMES), ""]
    for i, sc in enumerate(scenes):
        end = scenes[i + 1]["t"] if i + 1 < len(scenes) else float("inf")
        md += ["## %s \u00b7 %s %d" % (_mmss(sc["t"]), T(ui, "md_scene"), i + 1), "",
               "![%s %d](frames/%s)" % (T(ui, "md_scene"), i + 1, sc["file"]), ""]
        if sc["same"]:
            md += [T(ui, "md_same"), ""]
        elif sc["text"]:
            md += [T(ui, "md_screen"), ""] + ocr_md(sc["segs"])
        mine = [g for g in segs if (g[0] >= sc["t"] or i == 0) and g[0] < end]
        if mine:
            md += [T(ui, "md_speech"), ""] + ["- [%s] %s" % (_mmss(g[0]), g[2]) for g in mine] + [""]
    with open(os.path.join(out_dir, stem + ".visual.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(md))
    return None if langs else M("note_noocr")


def _whisper(j, up, out_dir, stem):
    """Run Whisper. Returns the .txt path, or None if the job was cancelled."""
    cmd = [VENV_PY, "-u", "-m", "whisper", up["path"], "--model", j["model"],
           "--output_dir", out_dir, "--output_format", "all", "--verbose", "True",
           "--fp16", "False", "--condition_on_previous_text", "False",
           "--no_speech_threshold", "0.6", "--task", "transcribe"]
    if LANGS.get(j["lang"]):
        cmd += ["--language", LANGS[j["lang"]]]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            bufsize=0, env=ENV, cwd=BASE)
    j["proc"] = proc
    if shutil.which("caffeinate"):  # keep the Mac awake
        try:
            subprocess.Popen(["caffeinate", "-i", "-w", str(proc.pid)])
        except Exception:  # noqa
            pass
    for line in iter_lines(proc):
        m = SEG_RE.match(line)
        with LOCK:
            if m:
                start, end, txt = _ts(m.group(1)), _ts(m.group(2)), m.group(3)
                if j["status"] != "running":
                    j["status"], j["status_text"], j["dl_pct"] = "running", M("st_running"), None
                    j["t_first"] = time.time()
                j["pos"] = max(j["pos"], end)
                j["preview"].append(txt)
                del j["preview"][:-6]
                continue
        dm = DL_RE.search(line)
        if dm and ("iB" in line or "MB" in line or "GB" in line) and j["status"] != "running":
            with LOCK:
                j["status"], j["dl_pct"] = "downloading", int(dm.group(1))
                j["status_text"] = M("st_download")
            continue
        if line.lower().startswith("detected language"):
            with LOCK:
                j["status_text"] = M("st_lang", line.split(":", 1)[-1].strip())
        _job_log(j, line)
    rc = proc.wait()
    if j.get("cancel"):
        shutil.rmtree(out_dir, ignore_errors=True)
        with LOCK:
            j["status"], j["folder"] = "cancelled", None
        return None
    if rc != 0:
        shutil.rmtree(out_dir, ignore_errors=True)
        raise UserError("err_whisper", rc)
    for ext in (".json", ".tsv", ".vtt"):
        p = os.path.join(out_dir, stem + ext)
        if os.path.exists(p):
            os.remove(p)
    txt_path = os.path.join(out_dir, stem + ".txt")
    if not os.path.exists(txt_path):
        raise UserError("err_nooutput")
    return txt_path


def run_job(j, up):
    proc = None
    out_dir = None
    try:
        stem = os.path.splitext(up["name"])[0]
        out_dir = unique_dir(OUTPUTS, safe_name(stem))
        os.makedirs(out_dir)
        j["folder"] = os.path.basename(out_dir)
        if up.get("audio", True):
            txt_path = _whisper(j, up, out_dir, stem)
            if txt_path is None:  # cancelled
                return
        else:  # video without an audio track: nothing to transcribe
            txt_path = os.path.join(out_dir, stem + ".txt")
            open(txt_path, "w", encoding="utf-8").close()
        with open(txt_path, encoding="utf-8") as f:
            raw = f.read()
        text, removed = raw, 0
        if j.get("clean"):
            text, removed = clean_transcript(raw)
            if removed:
                with open(os.path.join(out_dir, stem + ".raw.txt"), "w", encoding="utf-8") as f:
                    f.write(raw)
                with open(txt_path, "w", encoding="utf-8") as f:
                    f.write(text)
        if j.get("visual"):
            try:
                note = run_visual(j, up, out_dir, stem)
                if not up.get("audio", True):
                    note = M("note_noaudio") if note is None else M("join", M("note_noaudio"), note)
                j["visual_note"] = note
            except Cancelled:
                raise
            except Exception as e:  # noqa
                j["visual_note"] = M("note_vfail", e.msg if isinstance(e, UserError) else str(e))
        files = list_files(out_dir)
        with LOCK:
            j.update(status="done", text=text[:3000000], removed=removed, files=files,
                     pos=j.get("duration") or j["pos"], ended=time.time())
        drop_upload(j["upload_id"])
    except Exception as e:  # noqa
        if j.get("cancel") and out_dir:
            shutil.rmtree(out_dir, ignore_errors=True)
        with LOCK:
            if j.get("cancel"):
                j["status"], j["folder"] = "cancelled", None
            else:
                j["status"], j["error"] = "error", (e.msg if isinstance(e, UserError) else str(e))
                if out_dir:  # do not leave an empty/half-written output folder behind
                    shutil.rmtree(out_dir, ignore_errors=True)
                    j["folder"] = None
    finally:
        with LOCK:
            j["ended"] = j.get("ended") or time.time()
            j["proc"] = None


def start_job(uid, model, lang, clean, visual=False, ui="en"):
    global JOB
    with LOCK:
        if JOB and JOB["status"] in ACTIVE:
            raise UserError("err_busy")
        if INSTALL["running"]:
            raise UserError("err_installing")
        up = UPLOAD_REG.get(uid)
        if not up:
            raise UserError("err_nofile")
        if model not in MODELS:
            raise UserError("err_badmodel")
        if lang not in LANGS:
            raise UserError("err_badlang")
    if not check_requirements(ui)["ok"]:
        raise UserError("err_reqmissing")
    if not up.get("audio", True) and not (visual and up.get("video")):
        raise UserError("err_noaudio")
    j = dict(id=secrets.token_hex(4), upload_id=uid, status="starting", file=up["name"],
             model=model, lang=lang, ui=ui, clean=bool(clean), visual=bool(visual and up.get("video")),
             vis_pct=0.0, visual_note=None, started=time.time(), t_first=None,
             duration=up["duration"], pos=0.0, status_text=M("st_loading"), dl_pct=None,
             preview=[], log=[], folder=None, files=[], text=None, removed=0, error=None,
             cancel=False, proc=None, ended=None)
    with LOCK:
        JOB = j
    threading.Thread(target=run_job, args=(j, up), daemon=True).start()


def cancel_job():
    with LOCK:
        j = JOB
        if not j or j["status"] not in ACTIVE:
            return
        j["cancel"] = True
        p = j.get("proc")
    if p:
        try:
            p.terminate()
        except Exception:  # noqa
            pass


def job_state(ui="en"):
    with LOCK:
        j = JOB
        if not j:
            return dict(job=None)
        now = time.time()
        d = {k: j.get(k) for k in ("id", "upload_id", "status", "file", "model", "lang",
                                    "status_text", "dl_pct", "duration", "pos", "error",
                                    "folder", "files", "removed", "visual", "visual_note")}
        d["elapsed"] = (j.get("ended") or now) - j["started"]
        d["status_text"] = rm(j["status_text"], ui)
        d["error"] = rm(j["error"], ui)
        d["visual_note"] = rm(j.get("visual_note"), ui)
        d["files"] = [dict(name=f, label=file_label(f, ui)) for f in (j["files"] or [])]
        prog = None
        if j.get("duration"):
            prog = min(1.0, j["pos"] / j["duration"])
        if j["status"] == "analyzing":
            prog = j.get("vis_pct") or 0.0
        if j["status"] == "done":
            prog = 1.0
        d["progress"] = prog
        eta = None
        if j["status"] == "running" and prog and j.get("t_first") and j["pos"] > 5:
            rate = j["pos"] / max(0.5, now - j["t_first"])
            eta = max(0.0, (j["duration"] - j["pos"]) / rate)
        d["eta"] = eta
        d["preview"] = list(j["preview"])
        d["text"] = j["text"] if j["status"] == "done" else None
        d["log_tail"] = list(j["log"][-12:]) if j["status"] == "error" else []
        d["upload_ok"] = j["upload_id"] in UPLOAD_REG
        return dict(job=d)


def list_history(ui="en"):
    items = []
    if not os.path.isdir(OUTPUTS):
        return items
    for name in os.listdir(OUTPUTS):
        d = os.path.join(OUTPUTS, name)
        if not os.path.isdir(d):
            continue
        files = list_files(d)
        txt = [f for f in files if f.endswith(".txt") and not f.endswith((".raw.txt", ".ham.txt"))]
        if not txt:
            continue
        mt = max(os.path.getmtime(os.path.join(d, f)) for f in files)
        items.append(dict(folder=name, title=os.path.splitext(txt[0])[0], mtime=mt,
                          files=[dict(name=f, label=file_label(f, ui)) for f in files]))
    items.sort(key=lambda x: x["mtime"], reverse=True)
    return items[:30]


def safe_out_path(folder, fname=None):
    root = os.path.realpath(OUTPUTS)
    p = os.path.realpath(os.path.join(root, folder, fname) if fname else os.path.join(root, folder))
    if p != root and not p.startswith(root + os.sep):
        return None
    return p


def reveal(path):
    try:
        if sys.platform == "darwin":
            subprocess.Popen(["open", path])
        elif IS_WIN:
            os.startfile(path)  # noqa
        else:
            subprocess.Popen(["xdg-open", path])
        return True
    except Exception:  # noqa
        return False


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------
with open(os.path.join(BASE, "web", "index.html"), encoding="utf-8") as _f:
    INDEX_HTML = _f.read().replace("__TOKEN__", TOKEN)


class Handler(BaseHTTPRequestHandler):
    server_version = "MediaToText/1.0"

    def log_message(self, *a):
        pass

    # -- helpers
    ui = "en"

    def _ui(self):
        return "tr" if (self.headers.get("X-Lang") or "").lower().startswith("tr") else "en"

    def _send(self, code, body, ctype="application/json; charset=utf-8", headers=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False))

    def _err(self, msg, code=400):
        self._json(dict(error=rm(msg, self.ui)), code)

    def _host_ok(self):
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
        return host in ("localhost", "127.0.0.1", "::1")

    def _body_json(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0:
            return {}
        try:
            return json.loads(self.rfile.read(n).decode("utf-8"))
        except Exception:  # noqa
            return {}

    # -- GET
    def do_GET(self):
        self.ui = self._ui()
        if not self._host_ok():
            return self._send(403, T(self.ui, "denied"), "text/plain; charset=utf-8")
        u = urllib.parse.urlparse(self.path)
        path, q = u.path, urllib.parse.parse_qs(u.query)
        if path in ("/", "/index.html"):
            return self._send(200, INDEX_HTML, "text/html; charset=utf-8")
        if path == "/api/ping":
            return self._json(dict(app=APP_NAME))
        if path == "/api/check":
            return self._json(check_requirements(self.ui))
        if path == "/api/install":
            return self._json(install_state(self.ui))
        if path == "/api/job":
            return self._json(job_state(self.ui))
        if path == "/api/history":
            return self._json(dict(items=list_history(self.ui)))
        if path == "/api/wave":
            with LOCK:
                up = UPLOAD_REG.get((q.get("id") or [""])[0])
                w = up["wave"] if up else "none"
            if w is None:
                return self._json(dict(state="pending"))
            if w == "none":
                return self._json(dict(state="none"))
            return self._json(dict(state="ready", bars=w["bars"], silent=w["silent"]))
        if path == "/api/result":
            folder = (q.get("folder") or [""])[0]
            d = safe_out_path(folder)
            if not d or not os.path.isdir(d):
                return self._err(M("out_nf"), 404)
            files = list_files(d)
            txt = [f for f in files if f.endswith(".txt") and not f.endswith((".raw.txt", ".ham.txt"))]
            text = ""
            if txt:
                with open(os.path.join(d, txt[0]), encoding="utf-8") as f:
                    text = f.read(3000000)
            return self._json(dict(folder=folder, text=text,
                                   files=[dict(name=f, label=file_label(f, self.ui)) for f in files]))
        if path.startswith("/download/"):
            rest = urllib.parse.unquote(path[len("/download/"):])
            folder, _, fname = rest.partition("/")
            p = safe_out_path(folder, fname)
            if not p or not os.path.isfile(p):
                return self._send(404, T(self.ui, "notfound"), "text/plain; charset=utf-8")
            with open(p, "rb") as f:
                data = f.read()
            ctype = ("application/x-subrip; charset=utf-8" if p.endswith(".srt")
                     else "image/jpeg" if p.endswith(".jpg")
                     else "text/markdown; charset=utf-8" if p.endswith(".md")
                     else "text/plain; charset=utf-8")
            disp = "attachment; filename*=UTF-8''" + urllib.parse.quote(fname)
            return self._send(200, data, ctype, {"Content-Disposition": disp})
        return self._send(404, T(self.ui, "notfound"), "text/plain; charset=utf-8")

    # -- POST
    def do_POST(self):
        self.ui = self._ui()
        if not self._host_ok():
            return self._send(403, T(self.ui, "denied"), "text/plain; charset=utf-8")
        if self.headers.get("X-Token") != TOKEN:
            return self._err(M("unauth"), 403)
        u = urllib.parse.urlparse(self.path)
        path, q = u.path, urllib.parse.parse_qs(u.query)

        if path == "/api/upload":
            return self._upload(q)
        body = self._body_json()
        if path == "/api/install":
            start_install(self.ui)
            return self._json(install_state(self.ui))
        if path == "/api/discard":
            drop_upload(str(body.get("id", "")))
            return self._json(dict(ok=True))
        if path == "/api/start":
            try:
                start_job(str(body.get("id", "")), str(body.get("model", "medium")),
                          str(body.get("lang", "tr")), body.get("clean", True),
                          body.get("visual", False), self.ui)
            except UserError as e:
                return self._err(e.msg, 409)
            return self._json(job_state(self.ui))
        if path == "/api/cancel":
            cancel_job()
            return self._json(dict(ok=True))
        if path == "/api/clear":
            global JOB
            with LOCK:
                if JOB and JOB["status"] not in ACTIVE:
                    JOB = None
            return self._json(dict(ok=True))
        if path == "/api/reveal":
            folder = str(body.get("folder", ""))
            p = safe_out_path(folder) if folder else os.path.realpath(OUTPUTS)
            if not p or not os.path.exists(p):
                return self._err(M("folder_nf"), 404)
            return self._json(dict(ok=reveal(p)))
        if path == "/api/quit":
            self._json(dict(ok=True))
            cancel_job()
            threading.Thread(target=lambda: (time.sleep(0.4), SERVER.shutdown()), daemon=True).start()
            return
        return self._err(M("notfound"), 404)

    def _upload(self, q):
        name = safe_name((q.get("name") or [""])[0])
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return self._err(M("empty"))
        uid = secrets.token_hex(6)
        d = os.path.join(UPLOADS, uid)
        os.makedirs(d)
        path = os.path.join(d, name)
        try:
            remaining = length
            with open(path, "wb") as f:
                while remaining > 0:
                    chunk = self.rfile.read(min(1 << 20, remaining))
                    if not chunk:
                        raise IOError(T(self.ui, "conn"))
                    f.write(chunk)
                    remaining -= len(chunk)
        except Exception as e:  # noqa
            shutil.rmtree(d, ignore_errors=True)
            return self._err(M("up_fail", str(e)))
        ok, dur = probe(path)
        vid = ok and has_video(path)
        aud = ok and has_audio(path)
        if not ok:
            shutil.rmtree(d, ignore_errors=True)
            return self._err(M("unreadable"))
        with LOCK:
            UPLOAD_REG[uid] = dict(path=path, dir=d, name=name, size=length, duration=dur, video=vid, audio=aud,
                                   wave=None if shutil.which("ffmpeg") else "none")
        if shutil.which("ffmpeg"):
            threading.Thread(target=_wave_worker, args=(uid,), daemon=True).start()
        return self._json(dict(id=uid, name=name, size=length, duration=dur, video=vid, audio=aud))


def _is_ours(port):
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/api/ping" % port, timeout=1.5) as r:
            return json.loads(r.read().decode("utf-8")).get("app") == APP_NAME
    except Exception:  # noqa
        return False


def main():
    global SERVER
    if _is_ours(START_PORT):
        print("Already running; opening the browser...")
        webbrowser.open("http://localhost:%d" % START_PORT)
        return
    os.makedirs(UPLOADS, exist_ok=True)
    for _n in os.listdir(UPLOADS):  # delete old uploads, keep .keep
        if _n != ".keep":
            _p = os.path.join(UPLOADS, _n)
            shutil.rmtree(_p, ignore_errors=True) if os.path.isdir(_p) else os.remove(_p)
    os.makedirs(OUTPUTS, exist_ok=True)
    ThreadingHTTPServer.daemon_threads = True
    srv, port = None, START_PORT
    for port in range(START_PORT, START_PORT + 20):
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
            break
        except OSError:
            continue
    if not srv:
        print("No free port found."); return
    SERVER = srv
    url = "http://localhost:%d" % port
    print("")
    print("  media-to-text is running: " + url)
    print("  Your browser will open automatically. If not, type the address by hand.")
    print("  Do not close this window; closing it stops the program.")
    print("")
    if not os.environ.get("NO_BROWSER"):
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        cancel_job()
        srv.server_close()
        print("Stopped.")


if __name__ == "__main__":
    main()
