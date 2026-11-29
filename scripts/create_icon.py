"""Create the original application ICO without external image assets."""
from pathlib import Path
from PIL import Image, ImageDraw

root = Path(__file__).resolve().parents[1]
image = Image.new("RGBA", (256, 256))
draw = ImageDraw.Draw(image)
draw.rounded_rectangle((0, 0, 255, 255), 54, fill="#171e29")
draw.ellipse((42, 42, 214, 214), outline="#72adff", width=14)
for points in ([(128, 44), (174, 128), (126, 210)], [(202, 86), (108, 86), (56, 166)], [(202, 170), (156, 86), (56, 86)]):
    draw.line(points, fill="#72adff", width=10, joint="curve")
draw.ellipse((98, 98, 158, 158), fill="#171e29")
image.save(root / "assets" / "icons" / "lenslab.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
