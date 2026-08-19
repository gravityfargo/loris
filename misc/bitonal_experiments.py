from PIL.Image import Dither
from PIL.Image import open as open_image

a_jpeg = "../tests/img/01/03/0001.jpg"

meth = "NONE"

im = open_image(a_jpeg).convert(mode="1", dither=Dither.NONE)
# im = open_image(a_jpeg).convert(mode='1', dither=Dither.FLOYDSTEINBERG)
im.show()
