# This the basic flow for getting from a JP2 to a jpg w/ kdu_expand and Pillow
# Useful for debugging the scenario independent of the server.

import subprocess
import sys
from pathlib import Path

from PIL.Image import Resampling
from PIL.ImageFile import Parser

KDU_EXPAND = "/usr/local/bin/kdu_expand"
LIB_KDU = "/usr/local/lib/libkdu_v72R.so"
TMP = "/tmp"
INPUT_JP2 = "/home/jstroop/workspace/loris/tests/img/corrupt.jp2"
OUT_JPG = "/tmp/test.jpg"
REDUCE = 0

### cmds, etc.
pipe_fp = f"{TMP}/mypipe.bmp"
kdu_cmd = f"{KDU_EXPAND} -i {INPUT_JP2} -o {pipe_fp} -num_threads 4 -reduce {REDUCE:d}"
mkfifo_cmd = f"/usr/bin/mkfifo {pipe_fp}"
rmfifo_cmd = f"/bin/rm {pipe_fp}"

# make a named pipe
mkfifo_resp = subprocess.check_call(mkfifo_cmd, shell=True)
if mkfifo_resp == 0:
    print("mkfifo OK")

# write kdu_expand's output to the named pipe
kdu_expand_proc = subprocess.Popen(
    kdu_cmd, shell=True, bufsize=-1, stderr=subprocess.PIPE, stdout=subprocess.PIPE, env={"LD_LIBRARY_PATH": LIB_KDU}
)

# open the named pipe and parse the stream
with Path(pipe_fp).open("rb") as f:
    p = Parser()
    while True:
        s = f.read(1024)
        if not s:
            break
        p.feed(s)
    im = p.close()

# finish kdu
kdu_exit = kdu_expand_proc.wait()
if kdu_exit != 0:
    if kdu_expand_proc.stderr is not None:
        sys.stderr.buffer.write(kdu_expand_proc.stderr.read())
else:
    # if kdu was successful, save to a jpg
    if kdu_expand_proc.stdout is not None:
        sys.stdout.buffer.write(kdu_expand_proc.stdout.read())
    im = im.resize((719, 900), resample=Resampling.LANCZOS)
    im.save(OUT_JPG, quality=95)

# remove the named pipe
rmfifo_resp = subprocess.check_call(rmfifo_cmd, shell=True)
if rmfifo_resp == 0:
    print("rm fifo OK")
