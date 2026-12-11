from datetime import date, datetime

from qr_uploader.qr import (QRSequence, display_id, parse_qr_id, qr_filename,
                            scan_qr_files)


class Clock:
    def __init__(self, moment: datetime):
        self.moment = moment

    def __call__(self) -> datetime:
        return self.moment


def _write_qr(directory, name: str):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / name).write_bytes(b'png')


def test_daily_folder_layout(tmp_path):
    seq = QRSequence(tmp_path, now=Clock(datetime(2026, 12, 9, 10, 0, 0)))
    assert seq.day_dir() == tmp_path / '20261209'


def test_numbers_continue_across_days(tmp_path):
    seq = QRSequence(tmp_path, now=Clock(datetime(2026, 12, 9, 10, 0, 0)))
    first, first_dir = seq.reserve()
    _write_qr(first_dir, qr_filename(first, 'a', datetime(2026, 12, 9, 10, 0, 0)))
    second, _ = seq.reserve()
    _write_qr(first_dir, qr_filename(second, 'b', datetime(2026, 12, 9, 10, 1, 0)))
    assert (first, second) == (1, 2)

    seq._now = Clock(datetime(2026, 12, 10, 8, 0, 0))
    third, next_dir = seq.reserve()
    assert third == 3
    assert next_dir == tmp_path / '20261210'


def test_next_id_uses_largest_existing_across_folders(tmp_path):
    _write_qr(tmp_path / '20261209', '100000_0002_a.png')
    _write_qr(tmp_path / '20261210', '110000_0007_b.png')
    seq = QRSequence(tmp_path, now=Clock(datetime(2026, 12, 11, 9, 0, 0)))
    assert seq.reserve()[0] == 8


def test_deleting_highest_qr_reuses_that_number(tmp_path):
    day = tmp_path / '20261209'
    _write_qr(day, '100000_0001_a.png')
    _write_qr(day, '100100_0002_b.png')
    seq = QRSequence(tmp_path, now=Clock(datetime(2026, 12, 9, 11, 0, 0)))
    assert seq.reserve()[0] == 3

    (day / '100100_0002_b.png').unlink()
    assert seq.reserve()[0] == 2
    (day / '100000_0001_a.png').unlink()
    assert seq.reserve()[0] == 1


def test_release_without_file_reuses_number(tmp_path):
    seq = QRSequence(tmp_path, now=Clock(datetime(2026, 12, 9, 10, 0, 0)))
    qr_id, _ = seq.reserve()
    seq.release(qr_id)
    assert seq.reserve()[0] == 1


def test_filenames_and_legacy_ids(tmp_path):
    assert qr_filename(7, 'interview', when=datetime(2026, 12, 9, 14, 5, 6)) == \
        '140506_0007_interview.png'
    assert parse_qr_id('140506_0007_interview.png') == 7
    assert parse_qr_id('20261209140506_7_interview.png') == 7
    assert parse_qr_id('7_20261209_140506_interview.png') == 7
    assert parse_qr_id('nope.png') is None
    assert display_id(7) == '#7'
    assert display_id(None) == ''


def test_scan_reads_history_metadata(tmp_path):
    _write_qr(tmp_path / '20261209', '140506_0003_interview.png')
    _write_qr(tmp_path / '20261210', '090000_0011_second.mp4.png')
    records = scan_qr_files(tmp_path)
    assert [r.qr_id for r in records] == [11, 3]
    newest = records[0]
    assert newest.video == 'second.mp4'
    assert newest.when == datetime(2026, 12, 10, 9, 0, 0)
    assert newest.label == '#11'
