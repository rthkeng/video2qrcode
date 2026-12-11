import shutil
import subprocess

import pytest
from PIL import Image

from qr_uploader.thumbnails import extract_thumbnail, middle_seek, probe_duration


@pytest.mark.skipif(shutil.which('ffmpeg') is None, reason='ffmpeg not on PATH')
def test_extract_thumbnail_from_generated_video(tmp_path):
    video = tmp_path / 'clip.mp4'
    subprocess.run([
        shutil.which('ffmpeg'), '-hide_banner', '-loglevel', 'error', '-y',
        '-f', 'lavfi', '-i', 'testsrc=size=320x180:rate=5', '-t', '6',
        '-pix_fmt', 'yuv420p', str(video),
    ], check=True)
    out = extract_thumbnail(video, tmp_path / 'thumb.jpg')
    assert out is not None and out.exists()
    assert out.stat().st_size > 0
    assert out.suffix == '.jpg'


@pytest.mark.skipif(shutil.which('ffmpeg') is None, reason='ffmpeg not on PATH')
def test_thumbnail_comes_from_the_middle_not_the_first_frame(tmp_path):
    video = tmp_path / 'halves.mp4'
    subprocess.run([
        shutil.which('ffmpeg'), '-hide_banner', '-loglevel', 'error', '-y',
        '-f', 'lavfi', '-i', 'color=red:size=320x180:rate=10:duration=2',
        '-f', 'lavfi', '-i', 'color=blue:size=320x180:rate=10:duration=4',
        '-filter_complex', '[0:v][1:v]concat=n=2:v=1:a=0',
        '-pix_fmt', 'yuv420p', str(video),
    ], check=True)
    duration = probe_duration(video)
    assert duration is not None and 5.5 < duration < 6.5
    assert middle_seek(duration) == pytest.approx(duration / 2)

    out = extract_thumbnail(video, tmp_path / 'thumb.jpg')
    assert out is not None
    image = Image.open(out).convert('RGB')
    red, green, blue = image.getpixel((image.width // 2, image.height // 2))
    assert blue > red + 40, f'expected mid-video blue frame, got {(red, green, blue)}'


def test_middle_seek_handles_missing_duration():
    assert middle_seek(None) is None
    assert middle_seek(0) is None
    assert middle_seek(4.0) == 2.0
