# Here's why we can't use PIL's API for OpenJPEG
# See http://pillow.readthedocs.org/en/latest/handbook/image-file-formats.html#jpeg-2000
import subprocess
import sys
import timeit
from pathlib import Path

from PIL.Image import Image
from PIL.Image import open as open_image
from PIL.ImageFile import Parser


def mk_tile_with_pil() -> None:
    jp2_with_tiles_fp = "../tests/img/01/02/0001.jp2"
    im: Image = open_image(jp2_with_tiles_fp)
    im.reduce = 2  # type: ignore[method-assign, assignment]
    im = im.crop((0, 0, 256, 256))
    im.save("/tmp/out.jpg")


setup = "from __main__ import mk_tile_with_pil"
t = timeit.timeit("mk_tile_with_pil()", setup=setup, number=3)
print(f"Average with PIL: {t:0.6f}")


def mk_tile_subproc() -> None:
    opj_bin = "/usr/local/bin/opj_decompress"
    opj_lib = "/usr/local/lib/libopenjp2.so"
    pipe_o = "/tmp/mypipe.bmp"
    out_jpg = "/tmp/test.jpg"
    mkfifo_cmd = f"/usr/bin/mkfifo {pipe_o}"
    rmfifo_cmd = f"/bin/rm {pipe_o}"
    i = "../tests/img/01/02/0001.jp2"
    r = 2  # reduce
    # d = '256,256,512,512'
    d = "0,0,256,256"

    opj_cmd = f"{opj_bin} -i {i} -o {pipe_o} -d {d} -r {r}"

    # make a named pipe
    mkfifo_resp = subprocess.check_call(mkfifo_cmd, shell=True)
    if mkfifo_resp != 0:
        sys.stderr.write("mkfifo not OK\n")

    # write opj_decompress's output to the named pipe
    opj_proc = subprocess.Popen(
        opj_cmd,
        shell=True,
        bufsize=-1,
        stderr=subprocess.PIPE,
        stdout=subprocess.PIPE,
        env={"LD_LIBRARY_PATH": opj_lib},
    )

    # open the named pipe and parse the stream
    im = None
    with Path(pipe_o).open("rb") as f:
        p = Parser()
        while True:
            s = f.read(1024)
            if not s:
                break
            p.feed(s)
        im = p.close()

    # finish opj
    opj_exit = opj_proc.wait()
    if opj_exit != 0:
        if opj_proc.stderr is not None:
            sys.stderr.buffer.write(opj_proc.stderr.read())
    else:
        # opj was successful, save to a jpg
        # map(sys.stdout.write, opj_proc.stdout)
        im.save(out_jpg, quality=95)

    # remove the named pipe
    rmfifo_resp = subprocess.check_call(rmfifo_cmd, shell=True)
    if rmfifo_resp != 0:
        sys.stderr.write("rm fifo not OK\n")


setup = "from __main__ import mk_tile_subproc"
t = timeit.timeit("mk_tile_subproc()", setup=setup, number=3)
print(f"Average with shellout to subprocess: {t:0.6f}")
