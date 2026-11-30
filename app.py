#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Medyadan metne: Whisper için yerel arayüz (ses ve video).

Yalnızca Python'un kendi kütüphanelerini kullanır. Sunucu sadece bu bilgisayardan
(127.0.0.1) erişilebilir; dosyalar internete gönderilmez.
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
UPLOADS = os.path.join(BASE, "yuklemeler")
OUTPUTS = os.path.join(BASE, "ciktilar")
START_PORT = 8765
TOKEN = secrets.token_urlsafe(24)
LOCK = threading.RLock()
SERVER = None

MODELS = ("small", "medium", "turbo", "large")
LANGS = {"tr": "Turkish", "en": "English", "de": "German", "fr": "French",
         "es": "Spanish", "ar": "Arabic", "auto": None}

# Çift tıklanarak açılan uygulamalarda PATH kısadır; Homebrew yollarını ekle.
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
# Yardımcılar
# --------------------------------------------------------------------------
def run_quiet(cmd, timeout=30):
    try:
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           timeout=timeout, env=ENV)
        return r.returncode, r.stdout.decode("utf-8", "replace").strip()
    except Exception as e:  # noqa
        return 1, str(e)


def iter_lines(proc):
    """Alt sürecin çıktısını hem \\n hem \\r'ye göre satırlara böler
    (pip ve tqdm ilerleme çubukları \\r kullanır)."""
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
    """(okunabildi_mi, süre_sn)"""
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
    """Dosyada gerçek bir görüntü akışı var mı? (mp3 kapak resmi sayılmaz)"""
    if not shutil.which("ffprobe"):
        return False
    rc, out = run_quiet(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                         "stream=codec_name:stream_disposition=attached_pic",
                         "-of", "default=nw=1", path], 60)
    if rc != 0 or "codec_name=" not in out:
        return False
    return "attached_pic=1" not in out


def ocr_langs():
    """Tesseract için kullanılacak dil dizisi ('tur+eng' / 'eng') ya da None."""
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
def check_requirements():
    items = []
    py_ok = sys.version_info >= (3, 8)
    items.append(dict(id="python", name="Python", ok=py_ok,
                      detail=("%d.%d.%d" % sys.version_info[:3]) if py_ok
                      else "3.8 veya üstü gerekli"))
    ffmpeg_ok = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
    brew = shutil.which("brew")
    items.append(dict(id="brew", name="Homebrew", ok=bool(brew) or ffmpeg_ok,
                      detail="kurulu" if brew else ("gerekmiyor" if ffmpeg_ok else "kurulu değil")))
    items.append(dict(id="ffmpeg", name="ffmpeg (ses ve video okuyucu)", ok=ffmpeg_ok,
                      detail="kurulu" if ffmpeg_ok else "kurulu değil"))
    venv_ok = os.path.exists(VENV_PY)
    items.append(dict(id="venv", name="Program ortamı", ok=venv_ok,
                      detail="hazır" if venv_ok else "henüz oluşturulmadı"))
    wh_ok, wh_detail = False, "kurulu değil"
    if venv_ok:
        rc, out = run_quiet([VENV_PY, "-c",
                             "import importlib.metadata as m; print(m.version('openai-whisper'))"], 30)
        if rc == 0 and out:
            wh_ok, wh_detail = True, "sürüm " + out.splitlines()[-1]
    items.append(dict(id="whisper", name="Whisper (konuşma tanıma)", ok=wh_ok, detail=wh_detail))
    all_ok = all(i["ok"] for i in items)
    ocr = ocr_langs()
    items.append(dict(id="ocr", name="Tesseract (ekrandaki yazıyı okur, isteğe bağlı)", ok=bool(ocr),
                      optional=True,
                      detail=("kurulu (" + ocr + ")") if ocr else "kurulu değil"))
    needs_brew = (not ffmpeg_ok) and (not brew)
    ocr_missing = (not ocr) and bool(brew)
    return dict(items=items, ok=all_ok, needs_brew=needs_brew, ocr_missing=ocr_missing,
                can_install=((not all_ok) or ocr_missing) and py_ok and not needs_brew)


INSTALL = dict(running=False, done=False, error=None, step="", step_no=0, step_total=0, log=[])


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
        steps = []  # (başlık, komut, isteğe_bağlı)
        if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
            steps.append(("ffmpeg kuruluyor", ["brew", "install", "ffmpeg"], False))
        if not os.path.exists(VENV_PY):
            steps.append(("Program ortamı hazırlanıyor", [sys.executable, "-m", "venv", VENV], False))
        steps.append(("Whisper kuruluyor (birkaç dakika sürebilir)",
                      [VENV_PY, "-m", "pip", "install", "--upgrade", "--progress-bar", "off",
                       "pip", "openai-whisper"], False))
        if not ocr_langs() and shutil.which("brew"):
            steps.append(("Tesseract kuruluyor (ekrandaki yazıyı okumak için)",
                          ["brew", "install", "tesseract", "tesseract-lang"], True))
        with LOCK:
            INSTALL["step_total"] = len(steps)
        for i, (title, cmd, optional) in enumerate(steps, 1):
            with LOCK:
                INSTALL["step"], INSTALL["step_no"] = title, i
            rc = _stream(cmd)
            if rc != 0 and optional:
                _ilog("(isteğe bağlı adım başarısız; devam ediliyor)")
            elif rc != 0:
                raise RuntimeError("“%s” adımı hata verdi. Ayrıntılar için kurulum günlüğüne bak." % title)
        res = check_requirements()
        if not res["ok"]:
            raise RuntimeError("Kurulum bitti ama bazı gereklilikler hâlâ eksik görünüyor.")
        with LOCK:
            INSTALL["done"] = True
    except Exception as e:  # noqa
        with LOCK:
            INSTALL["error"] = str(e)
    finally:
        with LOCK:
            INSTALL["running"] = False


def start_install():
    with LOCK:
        if INSTALL["running"]:
            return
        INSTALL.update(running=True, done=False, error=None, step="Hazırlanıyor", step_no=0,
                       step_total=0, log=[])
    threading.Thread(target=do_install, daemon=True).start()


def install_state():
    with LOCK:
        d = dict(INSTALL)
        d["log"] = list(INSTALL["log"][-40:])
        return d


# --------------------------------------------------------------------------
# Yüklemeler ve ses dalgası
# --------------------------------------------------------------------------
UPLOAD_REG = {}   # id -> dict(path, dir, name, size, duration, wave, video)
WAVE_BARS = 140


def compute_wave(path):
    """100 ms'lik ses seviyelerini okuyup WAVE_BARS çubuğa indirir. Başarısızsa None."""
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
# Çeviri işi
# --------------------------------------------------------------------------
JOB = None
SEG_RE = re.compile(r"^\[((?:\d+:)?\d{1,2}:\d{2}[.,]\d{3})\s*-->\s*((?:\d+:)?\d{1,2}:\d{2}[.,]\d{3})\]\s*(.*)$")
DL_RE = re.compile(r"(\d{1,3})%\|")
JUNK_RES = [re.compile(p, re.I) for p in
            (r"^altyaz[ıi]\s*m\.?\s?k\.?$", r"^m\.\s?k\.?$", r"^altyaz[ıi]\.?$")]
ACTIVE = ("starting", "downloading", "running", "analyzing")
SCENE_THRESHOLD = 0.2   # ffmpeg sahne değişimi eşiği (düşük = daha çok kare)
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
    """Bilinen 'Altyazı M.K.' kalıntılarını siler ve art arda 4+ kez tekrar eden
    aynı satırları tek satıra indirir. (temiz_metin, silinen_satır_sayısı)"""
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
    return (2 if f.endswith(".ham.txt") else 1 if f.endswith((".srt", ".gorsel.md")) else 0, f)


def list_files(d):
    """Klasördeki dosyalar (alt klasörler, örn. kareler/, hariç)."""
    return sorted((f for f in os.listdir(d) if os.path.isfile(os.path.join(d, f))),
                  key=file_sort_key)


def file_label(f):
    if f.endswith(".ham.txt"):
        return "Ham metni indir"
    if f.endswith(".txt"):
        return "Metni indir (.txt)"
    if f.endswith(".srt"):
        return "Zaman damgalı indir (.srt)"
    if f.endswith(".gorsel.md"):
        return "Görsel zaman çizelgesi (.md)"
    return f


def _job_log(j, line):
    with LOCK:
        j["log"].append(line)
        del j["log"][:-120]


# --------------------------------------------------------------------------
# Görüntü analizi: sahne kareleri + ekrandaki yazı (OCR) + konuşma zaman çizelgesi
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
    """Sahne değişimlerinde kare çıkarır. [(saniye, dosya_adı)] döner."""
    os.makedirs(frames_dir)
    vf = ("select='eq(n,0)+gt(scene,%s)',showinfo,scale='min(1280,iw)':-2" % SCENE_THRESHOLD)
    times, rc = [], 1
    for vs in (["-fps_mode", "vfr"], ["-vsync", "vfr"]):  # eski ffmpeg için yedek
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
        raise RuntimeError("ffmpeg kare çıkaramadı.")
    files = sorted(f for f in os.listdir(frames_dir) if f.endswith(".jpg"))
    return list(zip(times, files))[:len(files)]


def ocr_frame(frames_dir, fname, langs):
    try:  # stderr ("Estimating resolution...") metne karışmasın
        r = subprocess.run([shutil.which("tesseract"), os.path.join(frames_dir, fname), "stdout",
                            "-l", langs, "--dpi", "150"], stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, timeout=90, env=ENV)
    except Exception:  # noqa
        return ""
    if r.returncode != 0:
        return ""
    out = r.stdout.decode("utf-8", "replace")
    lines = [re.sub(r"\s+", " ", l).strip() for l in out.splitlines()]
    lines = [l for l in lines if len(re.findall(r"\w", l)) >= 3]
    text = "\n".join(lines)
    return text if len(re.findall(r"\w", text)) >= 8 else ""


def run_visual(j, up, out_dir, stem):
    """.gorsel.md üretir. Kullanıcıya gösterilecek kısa bir not döner (ya da None)."""
    with LOCK:
        j["status"], j["status_text"], j["vis_pct"] = "analyzing", "Görüntü inceleniyor (sahne kareleri)", 0.0
    frames_dir = os.path.join(out_dir, "kareler")
    frames = extract_frames(j, up["path"], frames_dir)
    if not frames:
        shutil.rmtree(frames_dir, ignore_errors=True)
        return "Videoda sahne karesi çıkarılamadı."
    langs = ocr_langs()
    import difflib
    scenes, prev = [], ""
    for i, (t, fn) in enumerate(frames):
        if j.get("cancel"):
            raise Cancelled()
        with LOCK:
            j["vis_pct"] = i / float(len(frames))
            if langs:
                j["status_text"] = "Ekrandaki yazı okunuyor (%d/%d)" % (i + 1, len(frames))
        text = ocr_frame(frames_dir, fn, langs) if langs else ""
        same = bool(text and prev and difflib.SequenceMatcher(None, prev, text).ratio() >= 0.9)
        if text:
            prev = text
        scenes.append(dict(t=t, file=fn, text=text, same=same))
    segs = []
    srt = os.path.join(out_dir, stem + ".srt")
    if os.path.exists(srt):
        segs = parse_srt(srt)
        if j.get("clean"):  # metin temizliğiyle aynı kurallar
            segs = [g for g in segs if not any(r.match(g[2].strip()) for r in JUNK_RES)]
            segs = [g for k, g in enumerate(segs) if k == 0 or _norm(g[2]) != _norm(segs[k - 1][2])]
    md = ["# Görsel zaman çizelgesi: %s" % stem, "",
          "Kaynak: %s · %d sahne karesi · ekran yazısı (OCR): %s" %
          (up["name"], len(scenes), "açık" if langs else "kapalı (Tesseract kurulu değil)"), ""]
    if len(scenes) >= MAX_FRAMES:
        md += ["_Not: Kare sınırına (%d) ulaşıldı; videonun sonraki bölümleri için kare çıkarılmadı._" % MAX_FRAMES, ""]
    for i, sc in enumerate(scenes):
        end = scenes[i + 1]["t"] if i + 1 < len(scenes) else float("inf")
        md += ["## %s · Sahne %d" % (_mmss(sc["t"]), i + 1), "",
               "![Sahne %d](kareler/%s)" % (i + 1, sc["file"]), ""]
        if sc["same"]:
            md += ["_Ekrandaki yazı önceki sahneyle aynı._", ""]
        elif sc["text"]:
            md += ["**Ekranda yazan:**", ""] + ["> " + l for l in sc["text"].splitlines()] + [""]
        mine = [g for g in segs if (g[0] >= sc["t"] or i == 0) and g[0] < end]
        if mine:
            md += ["**Konuşma:**", ""] + ["- [%s] %s" % (_mmss(g[0]), g[2]) for g in mine] + [""]
    with open(os.path.join(out_dir, stem + ".gorsel.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(md))
    return None if langs else ("Tesseract kurulu olmadığı için ekrandaki yazı okunmadı; yalnızca sahne kareleri "
                               "ve konuşma çıkarıldı. Kurmak için 1. adımdaki “Eksikleri yükle”yi kullan.")


def run_job(j, up):
    proc = None
    out_dir = None
    try:
        stem = os.path.splitext(up["name"])[0]
        out_dir = unique_dir(OUTPUTS, safe_name(stem))
        os.makedirs(out_dir)
        j["folder"] = os.path.basename(out_dir)
        cmd = [VENV_PY, "-u", "-m", "whisper", up["path"], "--model", j["model"],
               "--output_dir", out_dir, "--output_format", "all", "--verbose", "True",
               "--fp16", "False", "--condition_on_previous_text", "False",
               "--no_speech_threshold", "0.6", "--task", "transcribe"]
        if LANGS.get(j["lang"]):
            cmd += ["--language", LANGS[j["lang"]]]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                bufsize=0, env=ENV, cwd=BASE)
        j["proc"] = proc
        if shutil.which("caffeinate"):  # Mac uyumasın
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
                        j["status"], j["status_text"], j["dl_pct"] = "running", "Çeviriliyor", None
                        j["t_first"] = time.time()
                    j["pos"] = max(j["pos"], end)
                    j["preview"].append(txt)
                    del j["preview"][:-6]
                    continue
            dm = DL_RE.search(line)
            if dm and ("iB" in line or "MB" in line or "GB" in line) and j["status"] != "running":
                with LOCK:
                    j["status"], j["dl_pct"] = "downloading", int(dm.group(1))
                    j["status_text"] = "Model indiriliyor (ilk kullanımda bir kez)"
                continue
            if line.lower().startswith("detected language"):
                with LOCK:
                    j["status_text"] = "Dil algılandı: " + line.split(":", 1)[-1].strip()
            _job_log(j, line)
        rc = proc.wait()
        if j.get("cancel"):
            shutil.rmtree(out_dir, ignore_errors=True)
            with LOCK:
                j["status"], j["folder"] = "cancelled", None
            return
        if rc != 0:
            shutil.rmtree(out_dir, ignore_errors=True)
            raise RuntimeError("Whisper hata verdi (kod %s)." % rc)
        for ext in (".json", ".tsv", ".vtt"):
            p = os.path.join(out_dir, stem + ext)
            if os.path.exists(p):
                os.remove(p)
        txt_path = os.path.join(out_dir, stem + ".txt")
        if not os.path.exists(txt_path):
            raise RuntimeError("Çıktı dosyası bulunamadı.")
        with open(txt_path, encoding="utf-8") as f:
            raw = f.read()
        text, removed = raw, 0
        if j.get("clean"):
            text, removed = clean_transcript(raw)
            if removed:
                with open(os.path.join(out_dir, stem + ".ham.txt"), "w", encoding="utf-8") as f:
                    f.write(raw)
                with open(txt_path, "w", encoding="utf-8") as f:
                    f.write(text)
        if j.get("visual"):
            try:
                j["visual_note"] = run_visual(j, up, out_dir, stem)
            except Cancelled:
                raise
            except Exception as e:  # noqa
                j["visual_note"] = "Görüntü analizi tamamlanamadı (metin yine de hazır): %s" % e
        files = [dict(name=f, label=file_label(f)) for f in list_files(out_dir)]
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
                j["status"], j["error"] = "error", str(e)
    finally:
        with LOCK:
            j["ended"] = j.get("ended") or time.time()
            j["proc"] = None


def start_job(uid, model, lang, clean, visual=False):
    global JOB
    with LOCK:
        if JOB and JOB["status"] in ACTIVE:
            raise ValueError("Şu an başka bir çeviri sürüyor.")
        if INSTALL["running"]:
            raise ValueError("Kurulum sürerken çeviri başlatılamaz.")
        up = UPLOAD_REG.get(uid)
        if not up:
            raise ValueError("Dosya bulunamadı. Lütfen dosyayı yeniden ekle.")
        if model not in MODELS:
            raise ValueError("Geçersiz kalite seçimi.")
        if lang not in LANGS:
            raise ValueError("Geçersiz dil seçimi.")
    if not check_requirements()["ok"]:
        raise ValueError("Gereklilikler eksik. Önce 1. adımı tamamla.")
    j = dict(id=secrets.token_hex(4), upload_id=uid, status="starting", file=up["name"],
             model=model, lang=lang, clean=bool(clean), visual=bool(visual and up.get("video")),
             vis_pct=0.0, visual_note=None, started=time.time(), t_first=None,
             duration=up["duration"], pos=0.0, status_text="Model yükleniyor", dl_pct=None,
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


def job_state():
    with LOCK:
        j = JOB
        if not j:
            return dict(job=None)
        now = time.time()
        d = {k: j.get(k) for k in ("id", "upload_id", "status", "file", "model", "lang",
                                    "status_text", "dl_pct", "duration", "pos", "error",
                                    "folder", "files", "removed", "visual", "visual_note")}
        d["elapsed"] = (j.get("ended") or now) - j["started"]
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


def list_history():
    items = []
    if not os.path.isdir(OUTPUTS):
        return items
    for name in os.listdir(OUTPUTS):
        d = os.path.join(OUTPUTS, name)
        if not os.path.isdir(d):
            continue
        files = list_files(d)
        txt = [f for f in files if f.endswith(".txt") and not f.endswith(".ham.txt")]
        if not txt:
            continue
        mt = max(os.path.getmtime(os.path.join(d, f)) for f in files)
        items.append(dict(folder=name, title=os.path.splitext(txt[0])[0], mtime=mt,
                          files=[dict(name=f, label=file_label(f)) for f in files]))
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

    # -- yardımcılar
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
        self._json(dict(error=msg), code)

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
        if not self._host_ok():
            return self._send(403, "Erişim reddedildi", "text/plain; charset=utf-8")
        u = urllib.parse.urlparse(self.path)
        path, q = u.path, urllib.parse.parse_qs(u.query)
        if path in ("/", "/index.html"):
            return self._send(200, INDEX_HTML, "text/html; charset=utf-8")
        if path == "/api/ping":
            return self._json(dict(app=APP_NAME))
        if path == "/api/check":
            return self._json(check_requirements())
        if path == "/api/install":
            return self._json(install_state())
        if path == "/api/job":
            return self._json(job_state())
        if path == "/api/history":
            return self._json(dict(items=list_history()))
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
                return self._err("Çıktı bulunamadı.", 404)
            files = list_files(d)
            txt = [f for f in files if f.endswith(".txt") and not f.endswith(".ham.txt")]
            text = ""
            if txt:
                with open(os.path.join(d, txt[0]), encoding="utf-8") as f:
                    text = f.read(3000000)
            return self._json(dict(folder=folder, text=text,
                                   files=[dict(name=f, label=file_label(f)) for f in files]))
        if path.startswith("/download/"):
            rest = urllib.parse.unquote(path[len("/download/"):])
            folder, _, fname = rest.partition("/")
            p = safe_out_path(folder, fname)
            if not p or not os.path.isfile(p):
                return self._send(404, "Bulunamadı", "text/plain; charset=utf-8")
            with open(p, "rb") as f:
                data = f.read()
            ctype = ("application/x-subrip; charset=utf-8" if p.endswith(".srt")
                     else "image/jpeg" if p.endswith(".jpg")
                     else "text/markdown; charset=utf-8" if p.endswith(".md")
                     else "text/plain; charset=utf-8")
            disp = "attachment; filename*=UTF-8''" + urllib.parse.quote(fname)
            return self._send(200, data, ctype, {"Content-Disposition": disp})
        return self._send(404, "Bulunamadı", "text/plain; charset=utf-8")

    # -- POST
    def do_POST(self):
        if not self._host_ok():
            return self._send(403, "Erişim reddedildi", "text/plain; charset=utf-8")
        if self.headers.get("X-Token") != TOKEN:
            return self._err("Yetkisiz istek. Sayfayı yenile.", 403)
        u = urllib.parse.urlparse(self.path)
        path, q = u.path, urllib.parse.parse_qs(u.query)

        if path == "/api/upload":
            return self._upload(q)
        body = self._body_json()
        if path == "/api/install":
            start_install()
            return self._json(install_state())
        if path == "/api/discard":
            drop_upload(str(body.get("id", "")))
            return self._json(dict(ok=True))
        if path == "/api/start":
            try:
                start_job(str(body.get("id", "")), str(body.get("model", "medium")),
                          str(body.get("lang", "tr")), body.get("clean", True),
                          body.get("visual", False))
            except ValueError as e:
                return self._err(str(e), 409)
            return self._json(job_state())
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
                return self._err("Klasör bulunamadı.", 404)
            return self._json(dict(ok=reveal(p)))
        if path == "/api/quit":
            self._json(dict(ok=True))
            cancel_job()
            threading.Thread(target=lambda: (time.sleep(0.4), SERVER.shutdown()), daemon=True).start()
            return
        return self._err("Bulunamadı", 404)

    def _upload(self, q):
        name = safe_name((q.get("name") or [""])[0])
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return self._err("Dosya boş görünüyor.")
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
                        raise IOError("bağlantı kesildi")
                    f.write(chunk)
                    remaining -= len(chunk)
        except Exception as e:  # noqa
            shutil.rmtree(d, ignore_errors=True)
            return self._err("Yükleme tamamlanamadı: %s" % e)
        ok, dur = probe(path)
        vid = ok and has_video(path)
        if not ok:
            shutil.rmtree(d, ignore_errors=True)
            return self._err("Bu dosya ses ya da video olarak okunamadı. Başka bir dosya dene.")
        with LOCK:
            UPLOAD_REG[uid] = dict(path=path, dir=d, name=name, size=length, duration=dur, video=vid,
                                   wave=None if shutil.which("ffmpeg") else "none")
        if shutil.which("ffmpeg"):
            threading.Thread(target=_wave_worker, args=(uid,), daemon=True).start()
        return self._json(dict(id=uid, name=name, size=length, duration=dur, video=vid))


def _is_ours(port):
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/api/ping" % port, timeout=1.5) as r:
            return json.loads(r.read().decode("utf-8")).get("app") == APP_NAME
    except Exception:  # noqa
        return False


def main():
    global SERVER
    if _is_ours(START_PORT):
        print("Program zaten açık; tarayıcıda açılıyor…")
        webbrowser.open("http://localhost:%d" % START_PORT)
        return
    os.makedirs(UPLOADS, exist_ok=True)
    for _n in os.listdir(UPLOADS):  # eski yüklemeleri sil, .keep'i koru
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
        print("Boş port bulunamadı."); return
    SERVER = srv
    url = "http://localhost:%d" % port
    print("")
    print("  Medyadan metne çalışıyor: " + url)
    print("  Tarayıcı kendiliğinden açılacak. Açılmazsa adresi elle yaz.")
    print("  Bu pencereyi kapatma; kapatırsan program durur.")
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
        print("Program kapandı.")


if __name__ == "__main__":
    main()
