"""The dataset archive format: one folder per gesture class with its videos."""
import io
import zipfile

import pytest

from app.services import dataset_archive
from app.services.dataset_archive import DatasetArchiveError, extract_video, read_archive


def make_zip(names: list[str], data: bytes = b"video") -> zipfile.ZipFile:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name in names:
            if name.endswith("/"):
                archive.writestr(zipfile.ZipInfo(name), b"")
            else:
                archive.writestr(name, data)
    buffer.seek(0)
    return zipfile.ZipFile(buffer)


def classes_and_files(videos):
    return [(video.class_name, video.file_name) for video in videos]


def test_reads_class_folders():
    archive = make_zip(["kot/b.MOV", "dom/", "dom/a.mp4", "dom/c.webm"])

    assert classes_and_files(read_archive(archive)) == [
        ("dom", "a.mp4"), ("dom", "c.webm"), ("kot", "b.MOV"),
    ]


def test_drops_one_common_top_folder():
    archive = make_zip(["zbior/", "zbior/dom/a.mp4", "zbior/kot/b.mp4"])

    assert classes_and_files(read_archive(archive)) == [("dom", "a.mp4"), ("kot", "b.mp4")]


def test_skips_hidden_files_and_macos_metadata():
    archive = make_zip(["dom/a.mp4", "dom/.DS_Store", "__MACOSX/dom/._a.mp4", ".hidden/x.txt"])

    assert classes_and_files(read_archive(archive)) == [("dom", "a.mp4")]


def test_decodes_polish_names_without_the_utf8_flag():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        # Windows writes names in its OEM code page (cp852 in Poland) without the UTF-8 flag.
        info = zipfile.ZipInfo("dzien/a.mp4")
        archive.writestr(info, b"video")
    raw = buffer.getvalue().replace(b"dzien", "dzień".encode("cp852")[:5])
    archive = zipfile.ZipFile(io.BytesIO(raw))

    assert classes_and_files(read_archive(archive)) == [("dzień", "a.mp4")]


@pytest.mark.parametrize(
    "names, message",
    [
        (["dom/sesja1/a.mp4", "kot/b.mp4"], "Folder inside a class folder: dom/sesja1/a.mp4"),
        (["zbior/dom/s1/a.mp4", "zbior/kot/b.mp4"], "Folder inside a class folder: dom/s1/a.mp4"),
        (["dom/a.mp4", "dom/sesja1/"], "Folder inside a class folder: dom/sesja1"),
        (["a.mp4", "dom/b.mp4"], "File outside a class folder: a.mp4"),
        (["dom/a.mp4", "dom/opis.txt"], "Not a video file: dom/opis.txt"),
        (["dom/a.mp4", "kot/"], "Class folder without videos: kot"),
        (["dom/"], "The archive contains no videos"),
        (["../dom/a.mp4"], "Unsafe path"),
    ],
)
def test_rejects_other_layouts(names, message):
    with pytest.raises(DatasetArchiveError, match=message.replace(".", r"\.")):
        read_archive(make_zip(names))


def test_rejects_too_much_unpacked_data(monkeypatch):
    monkeypatch.setattr(dataset_archive, "MAX_UNPACKED_BYTES", 8)

    with pytest.raises(DatasetArchiveError, match="unpacked videos take"):
        read_archive(make_zip(["dom/a.mp4", "dom/b.mp4"]))


def test_extracts_a_video(tmp_path):
    archive = make_zip(["dom/a.mp4"], data=b"frames")
    [video] = read_archive(archive)

    extract_video(archive, video, str(tmp_path / "a.mp4"))

    assert (tmp_path / "a.mp4").read_bytes() == b"frames"
