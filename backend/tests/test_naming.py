"""A16：文件名规则单元测试。"""

from __future__ import annotations

from app.naming import MAX_NAME_BYTES, clean, ext_for, folder_name, sniff_mime, work_file_name

AID = "7123456789012345678"


def test_long_chinese_title_fits_200_bytes():
    name = work_file_name("2026-01-02", "中" * 300, AID, None, "mp4")
    assert len(name.encode()) <= MAX_NAME_BYTES
    assert name == "2026-01-02_" + "中" * 50 + f"_{AID}.mp4"  # 标题前 50 字
    name = work_file_name("2026-01-02", "中" * 300, AID, 11, "jpeg")
    assert name.endswith(f"_{AID}_12.jpeg") and len(name.encode()) <= MAX_NAME_BYTES


def test_byte_limit_with_4_byte_chars():
    name = work_file_name("2026-01-02", "😀" * 50, AID, 0, "webp")
    assert len(name.encode()) <= MAX_NAME_BYTES and name.endswith(f"_{AID}_01.webp")


def test_illegal_chars_removed():
    assert clean('a<b>c:d"e/f\\g|h?i*j') == "abcdefghij"
    assert clean("x\x00y\x1fz\x7f") == "xyz"
    assert clean("  多个   空格\t换行\n  ") == "多个 空格 换行"
    assert clean("...结尾点...") == "结尾点"
    for ch in '<>:"/\\|?*':
        assert ch not in work_file_name("2026-01-02", f"a{ch}b", AID, None, "mp4")


def test_empty_title():
    assert work_file_name("2026-01-02", "", AID, None, "mp4") == f"2026-01-02_{AID}.mp4"
    assert work_file_name("2026-01-02", "???", AID, 0, "jpeg") == f"2026-01-02_{AID}_01.jpeg"


def test_folder_name():
    assert folder_name("昵称/坏:字符", "123", "fb") == "昵称坏字符_123"
    assert folder_name("", None, "fallback") == "未知博主_fallback"
    assert len(folder_name("长" * 300, "123", "fb").encode()) <= MAX_NAME_BYTES


def test_mime_and_ext():
    assert ext_for("image/jpeg", "image") == "jpeg"
    assert ext_for("video/mp4", "video") == "mp4"
    assert ext_for("application/octet-stream", "video") == "mp4"
    assert sniff_mime(b"\x00\x00\x00\x18ftypisom") == "video/mp4"
    assert sniff_mime(b"RIFF\x00\x00\x00\x00WEBPVP8 ") == "image/webp"
    assert sniff_mime(b"\xff\xd8\xff\xe0") == "image/jpeg"
