"""Reading a dataset archive: a zip with one folder per gesture class and the class's videos in it.

    dom/nagranie1.mp4
    dom/nagranie2.webm
    kot/a.mov

The folders may also sit in one common top folder (zbior/dom/...), as when a folder is zipped.
Anything else is a format error: files outside a class folder, deeper folders, files that are not
videos, empty classes. Hidden files and macOS metadata (__MACOSX, .DS_Store) are skipped.
"""
import zipfile
from dataclasses import dataclass
from pathlib import PurePosixPath

# Uploaded archives wait under this S3 prefix until unpacked.
ARCHIVE_PREFIX = "dataset-imports/"
MAX_ARCHIVE_BYTES = 1024 ** 3
# Unpacked, the videos may not take more than this (a zip bomb would): videos barely compress.
MAX_UNPACKED_BYTES = 2 * MAX_ARCHIVE_BYTES

VIDEO_EXTENSIONS = {
    ".mp4", ".m4v", ".mov", ".webm", ".mkv", ".avi", ".wmv", ".flv", ".mpg", ".mpeg", ".3gp", ".ogv",
}
_UTF8_FLAG = 0x800


class DatasetArchiveError(Exception):
    """The archive is not a zip in the dataset format."""


@dataclass
class ArchiveVideo:
    class_name: str
    file_name: str
    member: zipfile.ZipInfo


def _member_path(info: zipfile.ZipInfo) -> str:
    """The member's path, also for names written in a local code page without the UTF-8 flag
    (Windows zips Polish names in cp852; macOS writes UTF-8 without setting the flag)."""
    name = info.filename
    if not info.flag_bits & _UTF8_FLAG:
        raw = name.encode("cp437")
        try:
            name = raw.decode("utf-8")
        except UnicodeDecodeError:
            name = raw.decode("cp852")
    return name.replace("\\", "/")


def _is_skipped(parts: tuple[str, ...]) -> bool:
    return any(part == "__MACOSX" or part.startswith(".") for part in parts)


def read_archive(archive: zipfile.ZipFile) -> list[ArchiveVideo]:
    """The archive's videos with their classes, in path order; DatasetArchiveError if the
    archive breaks the format."""
    entries: list[tuple[tuple[str, ...], zipfile.ZipInfo]] = []
    for info in archive.infolist():
        path = _member_path(info)
        parts = tuple(part for part in PurePosixPath(path).parts if part not in ("", "."))
        if path.startswith("/") or ".." in parts:
            raise DatasetArchiveError(f"Unsafe path in the archive: {path}")
        if parts and not _is_skipped(parts):
            entries.append((parts, info))

    files = [(parts, info) for parts, info in entries if not info.is_dir()]
    if not files:
        raise DatasetArchiveError("The archive contains no videos")
    unpacked = sum(info.file_size for _, info in files)
    if unpacked > MAX_UNPACKED_BYTES:
        raise DatasetArchiveError(
            f"The unpacked videos take {unpacked / 1024 ** 3:.1f} GB, more than the "
            f"{MAX_UNPACKED_BYTES / 1024 ** 3:.0f} GB allowed"
        )

    # One common top folder holding the class folders (a zipped folder) is dropped.
    roots = {parts[0] for parts, _ in files}
    if len(roots) == 1 and all(len(parts) >= 3 for parts, _ in files):
        entries = [(parts[1:], info) for parts, info in entries if len(parts) > 1]
        files = [(parts[1:], info) for parts, info in files]

    for parts, info in entries:
        if info.is_dir() and len(parts) > 1:
            raise DatasetArchiveError(
                f"Folder inside a class folder: {'/'.join(parts)} (only class/video files are allowed)"
            )

    videos: list[ArchiveVideo] = []
    for parts, info in files:
        path = "/".join(parts)
        if len(parts) == 1:
            raise DatasetArchiveError(f"File outside a class folder: {path}")
        if len(parts) > 2:
            raise DatasetArchiveError(
                f"Folder inside a class folder: {path} (only class/video files are allowed)"
            )
        class_name, file_name = parts[0].strip(), parts[1]
        if not class_name:
            raise DatasetArchiveError(f"Class folder without a name: {path}")
        if PurePosixPath(file_name).suffix.lower() not in VIDEO_EXTENSIONS:
            raise DatasetArchiveError(f"Not a video file: {path}")
        videos.append(ArchiveVideo(class_name, file_name, info))

    classes_with_videos = {video.class_name.lower() for video in videos}
    for parts, info in entries:
        if info.is_dir() and len(parts) == 1 and parts[0].strip().lower() not in classes_with_videos:
            raise DatasetArchiveError(f"Class folder without videos: {parts[0]}")

    return sorted(videos, key=lambda video: (video.class_name.lower(), video.file_name))


def extract_video(archive: zipfile.ZipFile, video: ArchiveVideo, target_path: str) -> None:
    """Write the video to target_path, refusing more data than the archive declared."""
    limit = video.member.file_size
    written = 0
    try:
        with archive.open(video.member) as source, open(target_path, "wb") as target:
            while chunk := source.read(1024 * 1024):
                written += len(chunk)
                if written > limit:
                    raise DatasetArchiveError(
                        f"{video.class_name}/{video.file_name} is larger than declared"
                    )
                target.write(chunk)
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError) as exc:
        # A damaged file, an unsupported compression method or encryption.
        raise DatasetArchiveError(f"Cannot unpack {video.class_name}/{video.file_name}: {exc}") from exc


def open_archive(path: str) -> zipfile.ZipFile:
    try:
        return zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as exc:
        raise DatasetArchiveError(f"Not a zip archive: {exc}") from exc

