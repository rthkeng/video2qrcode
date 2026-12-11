from qr_uploader.gui.display_window import side_by_side_layout


def test_qr_and_thumbnail_share_the_same_height():
    qr_side, thumb_w, row_w, x0 = side_by_side_layout(1600, 800)
    assert thumb_w / qr_side == 16 / 9
    assert row_w == qr_side + max(24.0, (1600 - 72) * 0.03) + thumb_w
    assert x0 >= 35.99


def test_qr_stays_centered_with_margin_on_narrow_windows():
    qr_side, thumb_w, row_w, x0 = side_by_side_layout(900, 800)
    assert x0 >= 35.99
    assert row_w <= 900 - 72 + 1
    assert qr_side > 0 and thumb_w > qr_side
