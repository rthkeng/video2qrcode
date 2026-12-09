import shutil
import subprocess

import pytest

from qr_uploader.thumbnails import extract_thumbnail


@pytest.mark.skipif(shutil.which('ffmpeg') is None, reason='ffmpeg not on PATH')
def test_extract_thumbnail_from_generated_video(tmp_path):
    video = tmp_path / 'clip.mp4'
    subprocess.run([
        shutil.which('ffmpeg'), '-hide_banner', '-loglevel', 'error', '-y',
        '-f', 'lavfi', '-i', 'testsrc=size=320x180:rate=5', '-t', '2',
        '-pix_fmt', 'yuv420p', str(video),
    ], check=True)
    out = extract_thumbnail(video, tmp_path / 'thumb.jpg')
    assert out is not None and out.exists()
    assert out.stat().st_size > 0
    assert out.suffix == '.jpg'
