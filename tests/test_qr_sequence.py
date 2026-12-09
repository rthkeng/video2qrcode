from datetime import date, datetime

from qr_uploader.qr import DailySequence, display_id, parse_qr_id, qr_filename


class Clock:
    def __init__(self, moment: datetime):
        self.moment = moment

    def __call__(self) -> datetime:
        return self.moment


def test_daily_folder_layout(tmp_path):
    seq = DailySequence(tmp_path, now=Clock(datetime(2026, 12, 9, 10, 0, 0)))
    assert seq.day_dir() == tmp_path / '20261209'


def test_ids_start_at_one_each_day(tmp_path):
    seq = DailySequence(tmp_path, now=Clock(datetime(2026, 12, 9, 10, 0, 0)))
    first, first_dir = seq.reserve()
    second, _ = seq.reserve()
    assert (first, second) == (1, 2)
    assert first_dir == tmp_path / '20261209'

    seq._now = Clock(datetime(2026, 12, 10, 0, 0, 1))
    next_day, next_dir = seq.reserve()
    assert next_day == 1
    assert next_dir == tmp_path / '20261210'


def test_reserve_survives_restart_and_existing_files(tmp_path):
    seq = DailySequence(tmp_path, now=Clock(datetime(2026, 12, 9, 10, 0, 0)))
    directory = seq.day_dir()
    directory.mkdir(parents=True)
    (directory / '100000_0007_clip.png').write_bytes(b'x')

    restarted = DailySequence(tmp_path, now=Clock(datetime(2026, 12, 9, 11, 0, 0)))
    qr_id, _ = restarted.reserve()
    assert qr_id == 8


def test_release_only_rolls_back_latest(tmp_path):
    seq = DailySequence(tmp_path, now=Clock(datetime(2026, 12, 9, 10, 0, 0)))
    one, _ = seq.reserve()
    two, _ = seq.reserve()
    seq.release(two)
    assert seq.reserve()[0] == 2
    seq.release(one)  # not the latest reservation any more
    assert seq.reserve()[0] == 3


def test_qr_filename_and_parse(tmp_path):
    name = qr_filename(7, 'interview', when=datetime(2026, 12, 9, 14, 5, 6))
    assert name == '140506_0007_interview.png'
    assert parse_qr_id(name) == 7
    assert parse_qr_id('nope.png') is None
    assert display_id(7) == '#7'
    assert display_id(None) == ''


def test_release_uses_reservation_day_not_wall_clock(tmp_path):
    day_one = date(2026, 12, 9)
    seq = DailySequence(tmp_path, now=Clock(datetime(2026, 12, 10, 0, 5, 0)))
    qr_id, _ = seq.reserve(day_one)
    assert qr_id == 1
    seq.release(qr_id, day_one)
    assert seq.reserve(day_one)[0] == 1
    # The new day's counter was not touched by the rollback.
    assert (tmp_path / '20261210' / '.next_id').exists() is False
