"""Fake `python -m whisper` for tests: prints Whisper-style output and writes txt/srt/json/tsv/vtt."""
import os
import sys
import time

a = sys.argv[1:]


def opt(name, default=None):
    return a[a.index(name) + 1] if name in a else default


src, outd = a[0], opt("--output_dir")
os.makedirs(outd, exist_ok=True)
if opt("--language") == "Arabic":  # error-path test
    sys.stderr.write("RuntimeError: simulated failure\n")
    sys.exit(1)
sys.stderr.write("\r  0%|          | 0.00/1.42G [00:00<?, ?iB/s]\r 50%|#####     | 710M/1.42G [00:01<00:01, 9MiB/s]"
                 "\r100%|##########| 1.42G/1.42G [00:02<00:00, 9MiB/s]\n")
sys.stderr.flush()
time.sleep(1)
segs = ["Merhaba, toplantıya hoş geldiniz."] + ["Altyazı M.K."] * 5 + ["Tamam."] * 6 + ["Sınav koordinatörü nedir?", "Bilmiyoruz."]
t, lines, srt = 0.0, [], []
for i, s in enumerate(segs):
    e = t + 2.5
    print("[%02d:%06.3f --> %02d:%06.3f]  %s" % (t // 60, t % 60, e // 60, e % 60, s), flush=True)
    lines.append(s)
    srt.append("%d\n00:00:00,000 --> 00:00:02,500\n%s\n" % (i + 1, s))
    t = e
    time.sleep(float(os.environ.get("STUB_SLOW", "0.4")))
stem = os.path.splitext(os.path.basename(src))[0]
open(os.path.join(outd, stem + ".txt"), "w", encoding="utf-8").write("\n".join(lines) + "\n")
open(os.path.join(outd, stem + ".srt"), "w", encoding="utf-8").write("\n".join(srt))
for ext in (".json", ".tsv", ".vtt"):
    open(os.path.join(outd, stem + ext), "w").write("x")
