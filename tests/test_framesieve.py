"""Comprehensive unit & integration tests for Frame by Frame (`fbf`) CLI."""

from __future__ import annotations

import io
import json
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from framesieve import __app_name__, __cli_name__, __hidden_aliases__
from framesieve.cli import _extract_dynamic_overrides, main
from framesieve.config import (
    DEFAULT_CONFIG,
    ConfigError,
    ensure_config_file_exists,
    format_config_json,
    get_max_threads,
    get_recommended_max_workers,
    load_config,
    open_config_in_default_editor,
    resolve_output_directory,
)
from framesieve.downloader import (
    YouTubeValidationError,
    download_youtube_video,
    is_youtube_host,
    looks_like_url_candidate,
    parse_and_normalize_url,
    resolve_and_verify_youtube_url,
)
from framesieve.logger import setup_logging
from framesieve.metadata import read_exif_from_jpeg
from framesieve.progress import DownloadProgressBar, InPlaceProgressBar, format_bitrate
from framesieve.win_context import (
    collect_multiselect_batch,
    generate_install_reg,
    generate_uninstall_reg,
)


class TestFrameByFrameIdentityAndDefaults(unittest.TestCase):
    def test_project_name_and_hidden_aliases(self) -> None:
        self.assertEqual(__app_name__, "Frame by Frame")
        self.assertEqual(__cli_name__, "fbf")
        self.assertEqual(__hidden_aliases__, ("framebyframe", "frame-by-frame", "frame-bf"))

    def test_required_defaults_outside_cmdline(self) -> None:
        cfg, _ = load_config(ignore_default_configs=True)
        self.assertTrue(cfg["extractor"]["recursive"])
        self.assertTrue(cfg["extractor"]["progress"]["batch-single-bar"])
        self.assertEqual(cfg["extractor"]["progress"]["mode"], "batch")
        self.assertTrue(cfg["extractor"]["overwrite"])
        self.assertFalse(cfg["extractor"]["skip-existing"])
        self.assertEqual(cfg["extractor"]["fps"], 5)
        self.assertEqual(cfg["extractor"]["jpeg-quality"], 90)
        self.assertEqual(cfg["extractor"]["chroma"], 2)
        self.assertEqual(cfg["extractor"]["chroma-subsampling"], "4:4:4")
        self.assertEqual(cfg["extractor"]["cpu"], 0)
        self.assertEqual(cfg["extractor"]["filename"], "{filename}-frame-{index:04d}.{extension}")
        self.assertEqual(cfg["batch"]["workers"], min(4, get_max_threads()))
        self.assertEqual(DEFAULT_CONFIG["extractor"]["recursive"], True)

    def test_recommended_max_workers_and_commented_config_json(self) -> None:
        self.assertEqual(get_recommended_max_workers(4), 4)
        self.assertEqual(get_recommended_max_workers(6), 4)
        self.assertEqual(get_recommended_max_workers(8), 4)
        self.assertEqual(get_recommended_max_workers(12), 8)
        self.assertEqual(get_recommended_max_workers(24), 20)

        rendered = format_config_json(DEFAULT_CONFIG, max_workers=12)
        expected_block = (
            '    "#max-workers": "12 max CPU threads available for your PC '
            '(Your CPU\'s total threads - 4) [4 minimum]",\n'
            '    "#max-workers": "DO NOT GO ABOVE THIS UNLESS YOU KNOW WHAT YOU\'RE DOING",\n'
            '    "workers":'
        )
        self.assertIn(expected_block, rendered)
        # Ensure JSON remains valid and strips '#' comment keys on load
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            self.assertEqual(
                main(["config", "--init", str(cfg_path), "--if-missing", "--max-workers", "12"]),
                0,
            )
            written = cfg_path.read_text(encoding="utf-8")
            self.assertIn(expected_block, written)
            loaded_cfg, _ = load_config(config_path=str(cfg_path), ignore_default_configs=True)
            self.assertNotIn("#max-workers", loaded_cfg["batch"])
            self.assertEqual(loaded_cfg["batch"]["workers"], min(4, get_max_threads()))


class TestFrameByFrameConfigAndFlags(unittest.TestCase):
    def test_three_equivalent_argument_forms(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            cfg_path.write_text(
                json.dumps({"extractor": {"fps": 2}, "batch": {"workers": 1}}),
                encoding="utf-8",
            )

            # Form 1: -o extractor.*
            rem1, ov1, _ = _extract_dynamic_overrides(
                [
                    "-o", "extractor.base-directory", "./out1",
                    "-o", "extractor.fps", "6",
                    "-o", "extractor.jpeg-quality=96",
                    "-o", "extractor.chroma", "1",
                    "-o", "extractor.cpu", "gpu",
                    "sample.mp4",
                ]
            )
            self.assertEqual(rem1, ["sample.mp4"])
            c1, _ = load_config(config_path=str(cfg_path), ignore_default_configs=True, overrides=ov1)
            self.assertEqual(c1["extractor"]["base-directory"], "./out1")
            self.assertEqual(c1["extractor"]["fps"], 6)
            self.assertEqual(c1["extractor"]["jpeg-quality"], 96)
            self.assertEqual(c1["extractor"]["chroma"], 1)
            self.assertEqual(c1["extractor"]["chroma-subsampling"], "4:2:2")
            self.assertEqual(c1["extractor"]["cpu"], "gpu")

            # Form 2: --long-option
            rem2, ov2, meta2 = _extract_dynamic_overrides(
                [
                    "--base-directory", "./out2",
                    "--fps", "8",
                    "--jpeg-quality", "92",
                    "--chroma", "0",
                    "--cpu", "1",
                    "--filename", "{filename}_f{index:04d}.{extension}",
                    "--threads", "2",
                    "--output-log", "custom.txt",
                    "--get-metadata",
                    "--exif", "exif.example.json",
                    "--debug",
                    "sample.mp4",
                ]
            )
            self.assertEqual(rem2, ["sample.mp4"])
            self.assertEqual(meta2["verbosity"], 2)
            c2, _ = load_config(config_path=str(cfg_path), ignore_default_configs=True, overrides=ov2)
            self.assertEqual(c2["extractor"]["base-directory"], "./out2")
            self.assertEqual(c2["extractor"]["fps"], 8)
            self.assertEqual(c2["extractor"]["jpeg-quality"], 92)
            self.assertEqual(c2["extractor"]["chroma"], 0)
            self.assertEqual(c2["extractor"]["chroma-subsampling"], "4:2:0")
            self.assertEqual(c2["extractor"]["cpu"], 1)
            self.assertEqual(c2["extractor"]["filename"], "{filename}_f{index:04d}.{extension}")
            self.assertEqual(c2["batch"]["workers"], 2)
            self.assertEqual(c2["output"]["log"]["file"], "custom.txt")
            self.assertTrue(c2["extractor"]["get-metadata"])
            self.assertEqual(c2["extractor"]["exif"], "exif.example.json")

            # Form 3: Case-sensitive single-letter arguments
            rem3, ov3, meta3 = _extract_dynamic_overrides(
                [
                    "-c", str(cfg_path),
                    "-C", "gpu",
                    "-f", "10",
                    "-q", "88",
                    "-n", "{filename}-{index:04d}.{extension}",
                    "-k", "1",
                    "-K",
                    "-E", "exif.example.json",
                    "-t", "2",
                    "-l",
                    "-vvv",
                    "sample.mp4",
                ]
            )
            self.assertEqual(rem3, ["sample.mp4"])
            self.assertTrue(meta3["config_flag_used"])
            self.assertEqual(meta3["config_path"], str(cfg_path))
            self.assertEqual(meta3["verbosity"], 3)
            c3, _ = load_config(config_path=str(cfg_path), ignore_default_configs=True, overrides=ov3)
            self.assertEqual(c3["extractor"]["cpu"], "gpu")
            self.assertEqual(c3["extractor"]["fps"], 10)
            self.assertEqual(c3["extractor"]["jpeg-quality"], 88)
            self.assertEqual(c3["extractor"]["filename"], "{filename}-{index:04d}.{extension}")
            self.assertEqual(c3["extractor"]["chroma"], 1)
            self.assertTrue(c3["extractor"]["get-metadata"])
            self.assertEqual(c3["extractor"]["exif"], "exif.example.json")
            self.assertEqual(c3["batch"]["workers"], 2)
            self.assertEqual(c3["output"]["log"]["file"], "output.txt")

    def test_case_sensitivity_between_c_C_k_K_h_H(self) -> None:
        _, ov_k, _ = _extract_dynamic_overrides(["-k", "0", "clip.mp4"])
        self.assertIn(("extractor.chroma", "0"), ov_k)

        _, ov_K, _ = _extract_dynamic_overrides(["-K", "clip.mp4"])
        self.assertIn(("extractor.get-metadata", "true"), ov_K)

        _, ov_C, meta_C = _extract_dynamic_overrides(["-C", "2", "clip.mp4"])
        self.assertIn(("extractor.cpu", "2"), ov_C)
        self.assertFalse(meta_C["config_flag_used"])

        _, _, meta_c = _extract_dynamic_overrides(["-c", "my.json", "clip.mp4"])
        self.assertTrue(meta_c["config_flag_used"])
        self.assertEqual(meta_c["config_path"], "my.json")

        buf_h = io.StringIO()
        with redirect_stdout(buf_h):
            self.assertEqual(main(["-h"]), 0)
        buf_H = io.StringIO()
        with redirect_stdout(buf_H):
            self.assertEqual(main(["-H"]), 0)
        self.assertIn("Common Options", buf_h.getvalue())
        self.assertIn("Detailed Reference (-H / --help-ext)", buf_H.getvalue())
        self.assertGreater(len(buf_H.getvalue()), len(buf_h.getvalue()))

    def test_active_directory_output_resolution(self) -> None:
        cfg, _ = load_config(ignore_default_configs=True)
        video = Path("/tmp/project_clips/interview_01.mp4")
        out_dir = resolve_output_directory(video, cfg)
        self.assertEqual(out_dir, Path("/tmp/project_clips/interview_01"))

    def test_validation_errors(self) -> None:
        with self.assertRaises(ConfigError):
            load_config(ignore_default_configs=True, overrides=[("jpeg-quality", "140")])
        with self.assertRaises(ConfigError):
            load_config(ignore_default_configs=True, overrides=[("chroma", "5")])
        with self.assertRaises(ConfigError):
            load_config(ignore_default_configs=True, overrides=[("cpu", "-1")])
        with self.assertRaises(ConfigError):
            load_config(ignore_default_configs=True, overrides=[("cpu", "tpu")])
        with self.assertRaises(ConfigError):
            load_config(ignore_default_configs=True, overrides=[("threads", "0")])
        with self.assertRaises(ConfigError):
            load_config(
                ignore_default_configs=True,
                overrides=[("threads", str(get_max_threads() + 10))],
            )

    def test_open_config_in_os_default_editor_mechanisms(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = ensure_config_file_exists(str(Path(tmp) / "custom_fbf.json"))
            self.assertTrue(cfg_path.is_file())

            win_calls: list[str] = []
            mech_win = open_config_in_default_editor(
                cfg_path,
                platform_override="win32",
                startfile_fn=lambda p: win_calls.append(p),
            )
            self.assertEqual(win_calls, [str(cfg_path)])
            self.assertIn("os.startfile", mech_win)

            launched: list[list[str]] = []

            def failing_startfile(_p: str) -> None:
                raise OSError("No application associated")

            mech_notepad = open_config_in_default_editor(
                cfg_path,
                platform_override="win32",
                startfile_fn=failing_startfile,
                launcher=lambda cmd: launched.append(cmd),
            )
            self.assertEqual(launched[-1], ["notepad.exe", str(cfg_path)])
            self.assertIn("notepad.exe", mech_notepad)

            mech_mac = open_config_in_default_editor(
                cfg_path,
                platform_override="darwin",
                launcher=lambda cmd: launched.append(cmd),
            )
            self.assertEqual(launched[-1], ["open", "-t", str(cfg_path)])
            self.assertIn("open -t", mech_mac)

    def test_cli_dash_c_and_double_dash_config_open_editor_when_no_inputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "fbf_test_config.json"
            with mock.patch("framesieve.cli.open_config_in_default_editor", return_value="os.startfile") as m_open:
                code_short = main(["-c", str(target)])
                self.assertEqual(code_short, 0)
                self.assertTrue(target.is_file())
                m_open.assert_called_once_with(target.resolve())

            with mock.patch("framesieve.cli.open_config_in_default_editor", return_value="open -t") as m_open2:
                code_long = main(["--config", str(target)])
                self.assertEqual(code_long, 0)
                m_open2.assert_called_once_with(target.resolve())


class TestProgressBar(unittest.TestCase):
    def test_per_file_and_batch_single_bar_in_place_updates(self) -> None:
        buf = io.StringIO()
        bar = InPlaceProgressBar(
            total_files=3,
            batch_single_bar=True,
            bar_width=20,
            ascii_only=True,
            stream=buf,
        )
        bar.start_file(2, "demo_clip.mp4", 10)
        bar.update(5)
        bar.finish_batch()
        rendered = buf.getvalue()
        self.assertIn("[2/3]", rendered)
        self.assertIn("\r\x1b[2K", rendered)
        self.assertIn("5/10 frames", rendered)

    def test_download_progress_bar_10hz_and_live_bitrate(self) -> None:
        import time

        self.assertIn("kbps", format_bitrate(50_000))
        self.assertIn("Mbps", format_bitrate(2_500_000))
        self.assertIn("Gbps", format_bitrate(250_000_000))

        buf = io.StringIO()
        dl = DownloadProgressBar(
            label="yt_demo.mp4",
            bar_width=20,
            ascii_only=True,
            enabled=True,
            refresh_hz=10.0,
            stream=buf,
        )
        self.assertAlmostEqual(dl.refresh_interval, 0.1, places=4)
        dl.start()
        try:
            dl.update(downloaded_bytes=5_000_000, total_bytes=10_000_000, speed_bytes_per_sec=2_500_000, eta_seconds=2.0)
            time.sleep(0.36)
        finally:
            dl.finish()

        rendered = buf.getvalue()
        self.assertIn("[DL]", rendered)
        self.assertIn("50.0%", rendered)
        self.assertIn("20.00 Mbps", rendered)
        self.assertIn("ETA 00:02", rendered)
        # 10 Hz over ~0.36s should produce at least 3 carriage-return ticks
        self.assertGreaterEqual(rendered.count("\r\x1b[2K"), 3)


class TestYouTubeDownloaderAndUrlParsing(unittest.TestCase):
    def test_looks_like_url_candidate_distinguishes_links_from_local_files(self) -> None:
        for valid in (
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "http://youtube.com/watch?v=dQw4w9WgXcQ",
            "http://www.youtu.be/dQw4w9WgXcQ",
            "www.youtube.com/watch?v=dQw4w9WgXcQ",
            "youtube.com/shorts/abc12345",
            "youtu.be/dQw4w9WgXcQ",
            "yt.be/dQw4w9WgXcQ",
            "bit.ly/3ytdemo",
        ):
            self.assertTrue(looks_like_url_candidate(valid), f"Expected URL candidate: {valid}")

        for local in (
            "clip.mp4",
            "my.vacation.mov",
            "missing_video.mkv",
            "*.mp4",
            "./footage/clip.mp4",
            "C:\\Videos\\clip.mp4",
            "file:///etc/passwd",
            "-v",
        ):
            self.assertFalse(looks_like_url_candidate(local), f"Expected non-URL: {local}")

    def test_parse_and_normalize_url_handles_prefixes_and_schemeless(self) -> None:
        self.assertEqual(
            parse_and_normalize_url("yt.be/abc123"),
            ["https://yt.be/abc123", "http://yt.be/abc123"],
        )
        self.assertEqual(
            parse_and_normalize_url("www.youtube.com/watch?v=abc"),
            ["https://www.youtube.com/watch?v=abc", "http://www.youtube.com/watch?v=abc"],
        )
        self.assertEqual(
            parse_and_normalize_url("http://www.youtu.be/abc123"),
            ["http://www.youtu.be/abc123"],
        )
        with self.assertRaises(YouTubeValidationError):
            parse_and_normalize_url("file:///tmp/video.mp4")
        with self.assertRaises(YouTubeValidationError):
            parse_and_normalize_url("http://127.0.0.1/watch?v=abc")

    def test_resolve_and_verify_youtube_server_and_short_redirects(self) -> None:
        self.assertTrue(is_youtube_host("www.youtube.com"))
        self.assertTrue(is_youtube_host("youtu.be"))
        self.assertTrue(is_youtube_host("yt.be"))
        self.assertFalse(is_youtube_host("notyoutube.com"))

        # Short URL `yt.be/abc` redirects to YouTube server -> accepted & normalized for yt-dlp
        resolved_short = resolve_and_verify_youtube_url(
            "yt.be/dQw4w9WgXcQ",
            probe_fn=lambda _u, _t: ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", 200),
        )
        self.assertEqual(resolved_short, "https://www.youtube.com/watch?v=dQw4w9WgXcQ")

        # Arbitrary third-party shortener redirecting to YouTube server -> valid!
        resolved_bitly = resolve_and_verify_youtube_url(
            "bit.ly/my-yt-link",
            probe_fn=lambda _u, _t: ("https://m.youtube.com/watch?v=xyz789", 200),
        )
        self.assertEqual(resolved_bitly, "https://m.youtube.com/watch?v=xyz789")

        # Consent redirect unwrapping
        resolved_consent = resolve_and_verify_youtube_url(
            "www.youtube.com/watch?v=abc123",
            probe_fn=lambda _u, _t: (
                "https://consent.youtube.com/m?continue=https%3A%2F%2Fwww.youtube.com%2Fwatch%3Fv%3Dabc123",
                200,
            ),
        )
        self.assertEqual(resolved_consent, "https://www.youtube.com/watch?v=abc123")

        # Non-YouTube server -> rejected
        with self.assertRaises(YouTubeValidationError):
            resolve_and_verify_youtube_url(
                "example.com/video",
                probe_fn=lambda _u, _t: ("https://example.com/video", 200),
            )

        # Unreachable host -> rejected
        def _fail_probe(_u: str, _t: float) -> tuple[str, int]:
            raise YouTubeValidationError("Connection refused")

        with self.assertRaises(YouTubeValidationError):
            resolve_and_verify_youtube_url("yt.be/offline", probe_fn=_fail_probe)

    def test_download_youtube_video_invokes_ytdlp_with_progress_hook(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            fake_video = tmp_dir / "Sample Video [abc123].mp4"
            captured_urls: list[str] = []

            class FakeYoutubeDL:
                def __init__(self, opts: dict) -> None:
                    self.opts = opts

                def __enter__(self) -> "FakeYoutubeDL":
                    return self

                def __exit__(self, *args: object) -> None:
                    return None

                def extract_info(self, url: str, download: bool = True) -> dict:
                    captured_urls.append(url)
                    fake_video.write_bytes(b"\x00\x00\x00\x18ftypmp42")
                    for hook in self.opts.get("progress_hooks", []):
                        hook(
                            {
                                "status": "downloading",
                                "filename": str(fake_video),
                                "downloaded_bytes": 512_000,
                                "total_bytes": 1_024_000,
                                "speed": 1_250_000.0,
                                "eta": 1.0,
                            }
                        )
                        hook(
                            {
                                "status": "finished",
                                "filename": str(fake_video),
                                "downloaded_bytes": 1_024_000,
                                "total_bytes": 1_024_000,
                            }
                        )
                    return {"requested_downloads": [{"filepath": str(fake_video)}]}

                def prepare_filename(self, _info: dict) -> str:
                    return str(fake_video)

            fake_mod = type("FakeYtDlpMod", (), {"YoutubeDL": FakeYoutubeDL})
            cfg, _ = load_config(ignore_default_configs=True)
            cfg["output"]["progress"] = False
            logger = setup_logging(cfg, verbosity=1, quiet=True)

            out_path = download_youtube_video(
                "http://www.yt.be/abc123",
                cfg,
                logger,
                download_dir=tmp_dir,
                probe_fn=lambda _u, _t: ("https://www.youtube.com/watch?v=abc123", 200),
                ytdlp_module=fake_mod,
            )
            self.assertEqual(out_path, fake_video.resolve())
            self.assertEqual(captured_urls, ["https://www.youtube.com/watch?v=abc123"])


class TestWindowsContextMenu(unittest.TestCase):
    def test_reg_generation_contains_multiselect_and_label(self) -> None:
        reg_text = generate_install_reg(
            label="Process with Frame by Frame",
            extensions=["mp4", "mkv"],
            scope="hkcu",
        )
        self.assertIn("Windows Registry Editor Version 5.00", reg_text)
        self.assertIn('@="Process with Frame by Frame"', reg_text)
        self.assertIn('"MultiSelectModel"="Player"', reg_text)
        self.assertIn("SystemFileAssociations\\.mp4\\shell\\FrameByFrame", reg_text)
        self.assertIn("Directory\\shell\\FrameByFrame", reg_text)

        uninst = generate_uninstall_reg(extensions=["mp4"], scope="hkcu")
        self.assertIn(
            "[-HKEY_CURRENT_USER\\Software\\Classes\\SystemFileAssociations\\.mp4\\shell\\FrameByFrame]",
            uninst,
        )

    def test_multiselect_collector_deduplicates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            batch = collect_multiselect_batch(
                ["C:\\Videos\\a.mp4", "C:\\Videos\\b.mp4", "C:\\Videos\\a.mp4"],
                queue_dir=Path(tmp),
                debounce_ms=60,
            )
            self.assertEqual(batch, ["C:\\Videos\\a.mp4", "C:\\Videos\\b.mp4"])


@unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg binary required for live extraction integration test")
class TestEndToEndFFmpegExtraction(unittest.TestCase):
    def test_real_video_batch_extraction_with_single_char_flags_metadata_and_exif(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            clip_a = tmp_dir / "alpha_test.mp4"
            clip_b = tmp_dir / "beta_test.mp4"

            for clip in (clip_a, clip_b):
                subprocess.run(
                    [
                        "ffmpeg",
                        "-y",
                        "-f",
                        "lavfi",
                        "-i",
                        "testsrc=duration=1:size=640x360:rate=10",
                        "-metadata",
                        "artist=StudioTestCam",
                        "-pix_fmt",
                        "yuv420p",
                        str(clip),
                    ],
                    check=True,
                    capture_output=True,
                )

            exif_schema = tmp_dir / "exif_schema.json"
            exif_schema.write_text(
                json.dumps(
                    {
                        "ImageDescription": "Frame {index:04d} of {filename} ({width}x{height})",
                        "Artist": "{tag.artist}",
                        "Software": "Frame by Frame (fbf) Q{quality}",
                    }
                ),
                encoding="utf-8",
            )

            log_path = tmp_dir / "output.txt"
            exit_code = main(
                [
                    "--config-ignore",
                    "-f", "3",
                    "-q", "92",
                    "-k", "1",
                    "-C", "0",
                    "-t", "2",
                    "-K",
                    "-E", str(exif_schema),
                    "-l", str(log_path),
                    "-vvv",
                    str(clip_a),
                    str(clip_b),
                ]
            )
            self.assertEqual(exit_code, 0)

            out_a = tmp_dir / "alpha_test"
            out_b = tmp_dir / "beta_test"
            self.assertTrue(out_a.is_dir())
            self.assertTrue(out_b.is_dir())

            # Default filename template: {filename}-frame-{index:04d}.{extension}
            jpegs_a = sorted(out_a.glob("alpha_test-frame-*.jpg"))
            jpegs_b = sorted(out_b.glob("beta_test-frame-*.jpg"))
            self.assertGreaterEqual(len(jpegs_a), 2)
            self.assertGreaterEqual(len(jpegs_b), 2)
            self.assertTrue(jpegs_a[0].read_bytes().startswith(b"\xff\xd8\xff"))

            # Verify -K metadata JSON written beside extracted frames
            meta_json_a = out_a / "alpha_test_metadata.json"
            self.assertTrue(meta_json_a.is_file())
            meta_payload = json.loads(meta_json_a.read_text(encoding="utf-8"))
            self.assertEqual(meta_payload["width"], 640)
            self.assertEqual(meta_payload["height"], 360)

            # Verify -E lossless EXIF embedding round-trip with native {tags}
            exif_tags = read_exif_from_jpeg(jpegs_a[0])
            self.assertIn("alpha_test", exif_tags.get("ImageDescription", ""))
            self.assertIn("640x360", exif_tags.get("ImageDescription", ""))
            self.assertEqual(exif_tags.get("Artist"), "StudioTestCam")
            self.assertEqual(exif_tags.get("Software"), "Frame by Frame (fbf) Q92")

            # Verify -vvv + -l log file captured debug + FFmpeg trace
            self.assertTrue(log_path.is_file())
            log_text = log_path.read_text(encoding="utf-8")
            self.assertIn("Starting batch extraction", log_text)
            self.assertIn("FFmpeg command:", log_text)

    def test_cli_youtube_short_url_downloads_and_extracts_frames(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            downloaded_clip = tmp_dir / "yt_demo_clip.mp4"
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-f",
                    "lavfi",
                    "-i",
                    "testsrc=duration=1:size=320x180:rate=6",
                    "-pix_fmt",
                    "yuv420p",
                    str(downloaded_clip),
                ],
                check=True,
                capture_output=True,
            )

            with mock.patch("framesieve.cli.download_youtube_video", return_value=downloaded_clip) as m_dl:
                rc = main(["--config-ignore", "-f", "2", "-q", "90", "--no-progress", "yt.be/demo123"])
                self.assertEqual(rc, 0)
                m_dl.assert_called_once()
                self.assertEqual(m_dl.call_args.args[0], "yt.be/demo123")

            out_dir = tmp_dir / "yt_demo_clip"
            self.assertTrue(out_dir.is_dir())
            self.assertGreaterEqual(len(list(out_dir.glob("*.jpg"))), 2)


class TestStagedPipelineAndResume(unittest.TestCase):
    def test_strip_youtube_prefix_removes_only_initial_video_id_bracket(self) -> None:
        from framesieve.checkpoint import (
            extract_uploader_from_filename,
            extract_youtube_video_id,
            strip_youtube_prefix,
        )

        # Must remove ONLY initial [<video_id>], preserving (<username>) <title>
        self.assertEqual(
            strip_youtube_prefix("[lHobJxs6rsE](JohnDoe) pretty much how the midterms went.mp4"),
            "(JohnDoe) pretty much how the midterms went.mp4",
        )
        self.assertEqual(
            strip_youtube_prefix("[q9NeN4AYNWc](ChannelX) Katie Carter's Take on Dating.mp4"),
            "(ChannelX) Katie Carter's Take on Dating.mp4",
        )
        # Also works when there is no uploader parenthetical
        self.assertEqual(
            strip_youtube_prefix("[q9NeN4AYNWc]Katie Carter's Take on Dating.mp4"),
            "Katie Carter's Take on Dating.mp4",
        )
        # Does not touch non-bracketed or later brackets
        self.assertEqual(
            strip_youtube_prefix("normal_clip [2026].mp4"),
            "normal_clip [2026].mp4",
        )
        self.assertEqual(
            extract_uploader_from_filename("[lHobJxs6rsE](JohnDoe) title.mp4"),
            "JohnDoe",
        )
        self.assertEqual(
            extract_youtube_video_id("https://www.youtube.com/watch?v=lHobJxs6rsE"),
            "lHobJxs6rsE",
        )
        self.assertEqual(
            extract_youtube_video_id("https://www.youtube.com/shorts/q9NeN4AYNWc"),
            "q9NeN4AYNWc",
        )
        self.assertEqual(
            extract_youtube_video_id("yt.be/dQw4w9WgXcQ"),
            "dQw4w9WgXcQ",
        )

    def test_structured_checkpoint_argv_object_and_vids_array_in_os_temp(self) -> None:
        from framesieve.checkpoint import (
            CheckpointManager,
            parse_structured_argv,
            reconstruct_cli_argv,
        )

        vids = [
            "local_interview.mp4",
            "https://www.youtube.com/watch?v=lHobJxs6rsE",
            "https://www.youtube.com/shorts/q9NeN4AYNWc",
        ]
        raw = [
            "-f", "5",
            "-q", "90",
            "-K",
            "-o", "extractor.chroma", "2",
            *vids,
        ]
        argv_obj = parse_structured_argv(raw, vids)
        self.assertIsInstance(argv_obj, dict)
        self.assertEqual(argv_obj["-f"], 5)
        self.assertIsInstance(argv_obj["-f"], int)
        self.assertEqual(argv_obj["-q"], 90)
        self.assertIs(argv_obj["-K"], True)
        self.assertEqual(argv_obj["-o:extractor.chroma"], 2)

        reconstructed = reconstruct_cli_argv(argv_obj, vids)
        self.assertIn("-f", reconstructed)
        self.assertIn("5", reconstructed)
        self.assertIn("-K", reconstructed)
        self.assertEqual(reconstructed[-3:], vids)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            with mock.patch("tempfile.gettempdir", return_value=str(tmp_dir)):
                mgr = CheckpointManager(argv_obj, vids)
                mgr.write_queues(
                    ["https://www.youtube.com/watch?v=lHobJxs6rsE"],
                    ["local_interview.mp4", "[lHobJxs6rsE]"],
                )
                mgr.save("scan")
                ckpt_file = tmp_dir / "fbf" / "fbf_checkpoint.json"
                self.assertTrue(ckpt_file.is_file())
                payload = json.loads(ckpt_file.read_text(encoding="utf-8"))
                self.assertEqual(payload["version"], 2)
                self.assertIsInstance(payload["argv"], dict)
                self.assertEqual(payload["argv"]["-f"], 5)
                self.assertIsInstance(payload["vids"], list)
                self.assertEqual(payload["vids"], vids)
                self.assertTrue(mgr.ytdlp_queue_path.is_file())
                self.assertTrue(mgr.extractor_queue_path.is_file())

                mgr.cleanup_completed()
                self.assertFalse(ckpt_file.exists())
                self.assertFalse(mgr.ytdlp_queue_path.exists())
                self.assertFalse(mgr.extractor_queue_path.exists())

    def test_truecolor_ansi_nomenclature_and_post_action_bar_erasure(self) -> None:
        from framesieve.progress import (
            AnimatedStatusLine,
            DownloadProgressBar,
            InPlaceProgressBar,
        )

        # 1. DownloadProgressBar TrueColor & green completed line after bar erasure
        dl_buf = io.StringIO()
        dl = DownloadProgressBar(
            label="[lHobJxs6rsE](JohnDoe) demo.mp4",
            item_index=1,
            total_items=2,
            bar_width=16,
            ascii_only=False,
            enabled=True,
            color_enabled=True,
            refresh_hz=20.0,
            stream=dl_buf,
        )
        dl.update(
            downloaded_bytes=11_400_000,
            total_bytes=11_400_000,
            speed_bytes_per_sec=4_518_750.0,  # 36.15 Mbps
            eta_seconds=0.0,
        )
        dl.render(force=True)
        dl.finish(final_label="[lHobJxs6rsE](JohnDoe) demo.mp4", success=True)
        dl_out = dl_buf.getvalue()

        # Active download colors
        self.assertIn("\x1b[38;2;255;255;255m", dl_out)  # White active text
        self.assertIn("\x1b[38;2;94;136;235m", dl_out)   # Blue bar & ETA
        self.assertIn("\x1b[38;2;255;48;48m", dl_out)    # Red sizes
        self.assertIn("\x1b[38;2;250;156;55m", dl_out)   # Orange bitrate
        # Completed line: erased bar + green text
        final_dl_line = dl_out.splitlines()[-1]
        self.assertIn("\x1b[38;2;59;161;80m", final_dl_line)
        self.assertIn("[DL 1/2]", final_dl_line)
        self.assertNotIn("█", final_dl_line)
        self.assertNotIn("ETA", final_dl_line)
        self.assertNotIn("Mbps", final_dl_line)

        # 2. InPlaceProgressBar (Extractor) shares EXACT same TrueColor nomenclature & erasure
        ext_buf = io.StringIO()
        bar = InPlaceProgressBar(
            total_files=3,
            batch_single_bar=True,
            bar_width=16,
            ascii_only=False,
            enabled=True,
            color_enabled=True,
            erase_bar_on_finish=True,
            stream=ext_buf,
        )
        bar.start_file(1, "local_interview.mp4", 10)
        bar.update(5)
        bar.finish_file(extracted_frames=10, success=True)
        ext_out = ext_buf.getvalue()

        self.assertIn("\x1b[38;2;255;255;255m", ext_out)  # White active text
        self.assertIn("\x1b[38;2;94;136;235m", ext_out)   # Blue bar & ETA
        self.assertIn("\x1b[38;2;255;48;48m", ext_out)    # Red frame counts
        self.assertIn("\x1b[38;2;250;156;55m", ext_out)   # Orange fps speed
        final_ext_line = ext_out.splitlines()[-1]
        self.assertIn("\x1b[38;2;59;161;80m", final_ext_line)
        self.assertIn("[1/3]", final_ext_line)
        self.assertNotIn("█", final_ext_line)
        self.assertNotIn("ETA", final_ext_line)

        # 3. AnimatedStatusLine uses 330ms interval and cycles '.', '..', '...'
        import time

        anim_buf = io.StringIO()
        anim = AnimatedStatusLine(
            message="Renaming Downloaded Videos to Proper Configurations",
            interval_sec=0.33,
            enabled=True,
            color_enabled=True,
            stream=anim_buf,
        )
        self.assertAlmostEqual(anim.interval_sec, 0.33, places=3)
        anim.start()
        try:
            time.sleep(0.75)
        finally:
            anim.finish()
        anim_out = anim_buf.getvalue()
        self.assertIn("Renaming Downloaded Videos to Proper Configurations.", anim_out)
        self.assertIn("Renaming Downloaded Videos to Proper Configurations..", anim_out)
        self.assertIn("\x1b[38;2;59;161;80m", anim_out.splitlines()[-1])

    def test_collision_path_starts_at_one(self) -> None:
        from framesieve.cli import _resolve_collision_path

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            source = tmp_dir / "[abc123](UserA) clip.mp4"
            source.write_bytes(b"new")
            existing = tmp_dir / "(UserA) clip.mp4"
            existing.write_bytes(b"existing")

            resolved1, collided1 = _resolve_collision_path(existing, source)
            self.assertTrue(collided1)
            self.assertEqual(resolved1.name, "(UserA) clip (1).mp4")

            resolved1.write_bytes(b"first_collision")
            resolved2, collided2 = _resolve_collision_path(existing, source)
            self.assertTrue(collided2)
            self.assertEqual(resolved2.name, "(UserA) clip (2).mp4")


@unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg binary required for staged pipeline integration tests")
class TestEndToEndStagedPipelineResumeAndSkip(unittest.TestCase):
    @staticmethod
    def _make_tiny_mp4(dest: Path) -> None:
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-f",
                "lavfi",
                "-i",
                "testsrc=duration=0.6:size=320x180:rate=6",
                "-pix_fmt",
                "yuv420p",
                str(dest),
            ],
            check=True,
            capture_output=True,
        )

    def test_mixed_local_and_youtube_pipeline_order_renaming_collision_and_cleanup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            temp_root = tmp_dir / "os_temp"
            temp_root.mkdir()

            local_clip = tmp_dir / "local_first.mp4"
            self._make_tiny_mp4(local_clip)

            # Pre-create collision file for YouTube #1 so Stage 4 must produce (1) + [warning]
            collision_existing = tmp_dir / "(JohnDoe) midterms.mp4"
            collision_existing.write_bytes(b"preexisting_video")

            yt1_file = tmp_dir / "[lHobJxs6rsE](JohnDoe) midterms.mp4"
            yt2_file = tmp_dir / "[q9NeN4AYNWc](ChannelX) dating.mp4"
            event_log: list[str] = []

            def fake_download(url: str, _cfg: dict, _logger: object, **_kwargs: object) -> Path:
                event_log.append(f"download:{url}")
                if "lHobJxs6rsE" in url:
                    self._make_tiny_mp4(yt1_file)
                    return yt1_file.resolve()
                self._make_tiny_mp4(yt2_file)
                return yt2_file.resolve()

            from framesieve.extractor import extract_with_ffmpeg as real_extract

            def tracked_extract(video_path: Path, *args: object, **kwargs: object):
                event_log.append(f"extract:{video_path.name}")
                return real_extract(video_path, *args, **kwargs)

            log_path = tmp_dir / "pipeline_log.txt"
            out_buf = io.StringIO()

            with mock.patch("tempfile.gettempdir", return_value=str(temp_root)), \
                 mock.patch("framesieve.cli.download_youtube_video", side_effect=fake_download), \
                 mock.patch("framesieve.extractor.extract_with_ffmpeg", side_effect=tracked_extract), \
                 redirect_stdout(out_buf):
                rc = main(
                    [
                        "--config-ignore",
                        "-f", "2",
                        "-q", "90",
                        "-t", "1",
                        "-l", str(log_path),
                        "--no-progress",
                        str(local_clip),
                        "https://www.youtube.com/watch?v=lHobJxs6rsE",
                        "https://www.youtube.com/shorts/q9NeN4AYNWc",
                    ]
                )

            self.assertEqual(rc, 0)

            # Verify ALL downloads ran BEFORE ALL extractions, and extractions followed exact user order
            self.assertEqual(
                event_log,
                [
                    "download:https://www.youtube.com/watch?v=lHobJxs6rsE",
                    "download:https://www.youtube.com/shorts/q9NeN4AYNWc",
                    "extract:local_first.mp4",
                    "extract:[lHobJxs6rsE](JohnDoe) midterms.mp4",
                    "extract:[q9NeN4AYNWc](ChannelX) dating.mp4",
                ],
            )

            # Verify output folders & frames stripped ONLY initial [<video_id>] (keeping (<username>))
            self.assertTrue((tmp_dir / "local_first").is_dir())
            yt1_out_dir = tmp_dir / "(JohnDoe) midterms"
            yt2_out_dir = tmp_dir / "(ChannelX) dating"
            self.assertTrue(yt1_out_dir.is_dir())
            self.assertTrue(yt2_out_dir.is_dir())
            self.assertGreaterEqual(len(list(yt1_out_dir.glob("(JohnDoe) midterms-frame-*.jpg"))), 1)
            self.assertGreaterEqual(len(list(yt2_out_dir.glob("(ChannelX) dating-frame-*.jpg"))), 1)

            # Verify Stage 4 renamed files cleanly (collision started at (1), non-collision stripped [id])
            self.assertFalse(yt1_file.exists())
            self.assertFalse(yt2_file.exists())
            self.assertTrue((tmp_dir / "(JohnDoe) midterms (1).mp4").is_file())
            self.assertTrue((tmp_dir / "(ChannelX) dating.mp4").is_file())

            # Verify Stage 4 did NOT spam per-file rename arrows to stdout
            stdout_text = out_buf.getvalue()
            self.assertNotIn("-> (ChannelX) dating.mp4", stdout_text)

            # Verify collision warning was logged with [warning] into the output log
            log_text = log_path.read_text(encoding="utf-8")
            self.assertIn("[warning]", log_text)
            self.assertIn("(JohnDoe) midterms (1).mp4", log_text)

            # Verify Stage 5 deleted checkpoint & temp queue files upon clean completion
            fbf_temp = temp_root / "fbf"
            self.assertFalse((fbf_temp / "fbf_checkpoint.json").exists())
            self.assertEqual(list(fbf_temp.glob("fbf_*.tmp")), [])

    def test_partial_failure_keeps_checkpoint_and_resumes_via_continue_and_same_command(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            temp_root = tmp_dir / "os_temp"
            temp_root.mkdir()

            yt1_file = tmp_dir / "[lHobJxs6rsE](JohnDoe) clip1.mp4"
            yt2_file = tmp_dir / "[q9NeN4AYNWc](ChannelX) clip2.mp4"

            attempt = {"yt2_calls": 0}
            download_calls: list[str] = []

            def flaky_download(url: str, _cfg: dict, _logger: object, **_kwargs: object) -> Path:
                download_calls.append(url)
                if "lHobJxs6rsE" in url:
                    self._make_tiny_mp4(yt1_file)
                    return yt1_file.resolve()
                attempt["yt2_calls"] += 1
                if attempt["yt2_calls"] == 1:
                    raise YouTubeValidationError("Temporary network failure")
                self._make_tiny_mp4(yt2_file)
                return yt2_file.resolve()

            cmd = [
                "--config-ignore",
                "-f", "2",
                "-t", "1",
                "--no-progress",
                "https://www.youtube.com/watch?v=lHobJxs6rsE",
                "https://www.youtube.com/shorts/q9NeN4AYNWc",
            ]

            with mock.patch("tempfile.gettempdir", return_value=str(temp_root)), \
                 mock.patch("framesieve.cli.download_youtube_video", side_effect=flaky_download):
                # Run 1: yt1 succeeds & renames, yt2 fails -> checkpoint MUST be preserved
                rc1 = main(cmd)
                self.assertEqual(rc1, 1)
                ckpt_path = temp_root / "fbf" / "fbf_checkpoint.json"
                self.assertTrue(ckpt_path.is_file())
                saved = json.loads(ckpt_path.read_text(encoding="utf-8"))
                self.assertIsInstance(saved["argv"], dict)
                self.assertEqual(saved["argv"]["-f"], 2)
                self.assertEqual(len(saved["vids"]), 2)
                self.assertEqual(saved["items"][0]["status"], "renamed")
                self.assertEqual(saved["items"][1]["status"], "failed")

                # Run 2: `fbf --continue` skips already-completed yt1 and completes yt2
                download_calls.clear()
                rc2 = main(["--continue"])
                self.assertEqual(rc2, 0)
                self.assertEqual(download_calls, ["https://www.youtube.com/shorts/q9NeN4AYNWc"])
                self.assertFalse(ckpt_path.exists())
                self.assertTrue((tmp_dir / "(JohnDoe) clip1.mp4").is_file())
                self.assertTrue((tmp_dir / "(ChannelX) clip2.mp4").is_file())

                # Run 3 -> 4: Re-running the EXACT SAME command after partial failure also resumes automatically
                yt3_file = tmp_dir / "[aaaa1111222](Alice) third.mp4"
                yt4_file = tmp_dir / "[bbbb3333444](Bob) fourth.mp4"
                same_cmd_attempts = {"yt4": 0}
                same_cmd_downloads: list[str] = []

                def flaky_same_cmd(url: str, _cfg: dict, _logger: object, **_kwargs: object) -> Path:
                    same_cmd_downloads.append(url)
                    if "aaaa1111222" in url:
                        self._make_tiny_mp4(yt3_file)
                        return yt3_file.resolve()
                    same_cmd_attempts["yt4"] += 1
                    if same_cmd_attempts["yt4"] == 1:
                        raise YouTubeValidationError("Transient error")
                    self._make_tiny_mp4(yt4_file)
                    return yt4_file.resolve()

                same_cmd = [
                    "--config-ignore",
                    "-f", "2",
                    "-t", "1",
                    "--no-progress",
                    "https://www.youtube.com/watch?v=aaaa1111222",
                    "https://www.youtube.com/watch?v=bbbb3333444",
                ]
                with mock.patch("framesieve.cli.download_youtube_video", side_effect=flaky_same_cmd):
                    self.assertEqual(main(same_cmd), 1)
                    self.assertTrue(ckpt_path.is_file())
                    same_cmd_downloads.clear()
                    # Re-run exact same command -> skips aaaa1111222, downloads only bbbb3333444
                    self.assertEqual(main(same_cmd), 0)
                    self.assertEqual(same_cmd_downloads, ["https://www.youtube.com/watch?v=bbbb3333444"])
                    self.assertFalse(ckpt_path.exists())
                    self.assertTrue((tmp_dir / "(Alice) third.mp4").is_file())
                    self.assertTrue((tmp_dir / "(Bob) fourth.mp4").is_file())

    def test_universal_skip_vid_errors_flag_skips_bad_local_and_youtube_inputs_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            temp_root = tmp_dir / "os_temp"
            temp_root.mkdir()

            good_clip = tmp_dir / "good_clip.mp4"
            self._make_tiny_mp4(good_clip)
            missing_clip = tmp_dir / "does_not_exist.mp4"
            log_path = tmp_dir / "skip_log.txt"

            def failing_yt(url: str, _cfg: dict, _logger: object, **_kwargs: object) -> Path:
                raise YouTubeValidationError(f"Unreachable URL: {url}")

            with mock.patch("tempfile.gettempdir", return_value=str(temp_root)), \
                 mock.patch("framesieve.cli.download_youtube_video", side_effect=failing_yt):
                rc = main(
                    [
                        "--config-ignore",
                        "-s",
                        "-f", "2",
                        "-t", "1",
                        "-l", str(log_path),
                        "--no-progress",
                        str(missing_clip),
                        "https://www.youtube.com/watch?v=deadlink123",
                        str(good_clip),
                    ]
                )

            self.assertEqual(rc, 0)
            self.assertTrue((tmp_dir / "good_clip").is_dir())
            self.assertGreaterEqual(len(list((tmp_dir / "good_clip").glob("*.jpg"))), 1)
            log_text = log_path.read_text(encoding="utf-8")
            self.assertIn("SKIP-VID", log_text)
            # Clean completion (only skipped, 0 failed) deletes checkpoint
            self.assertFalse((temp_root / "fbf" / "fbf_checkpoint.json").exists())

    def test_youtube_shorts_bd_B_V3S6a8_and_invisible_unicode_never_trigger_no_inputs(self) -> None:
        from framesieve import __version__
        from framesieve.checkpoint import extract_youtube_video_id

        self.assertEqual(__version__, "1.0.2")
        self.assertTrue((Path(__file__).resolve().parent.parent / "VERSIONS.md").is_file())

        raw_shorts = "\ufeffhttps://www.youtube.com/shorts/bd-B_V3S6a8\u200b"
        self.assertTrue(looks_like_url_candidate(raw_shorts))
        self.assertEqual(
            parse_and_normalize_url(raw_shorts),
            ["https://www.youtube.com/shorts/bd-B_V3S6a8"],
        )
        self.assertEqual(extract_youtube_video_id(raw_shorts), "bd-B_V3S6a8")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            temp_root = tmp_dir / "os_temp"
            temp_root.mkdir()
            dl_clip = tmp_dir / "[bd-B_V3S6a8](Creator) Short Demo.mp4"

            def fake_dl(url: str, _cfg: dict, _logger: object, **_kwargs: object) -> Path:
                self._make_tiny_mp4(dl_clip)
                return dl_clip.resolve()

            with mock.patch("tempfile.gettempdir", return_value=str(temp_root)), \
                 mock.patch("framesieve.cli.download_youtube_video", side_effect=fake_dl):
                rc = main(["--config-ignore", "-f", "2", "--no-progress", raw_shorts])

            self.assertEqual(rc, 0)
            self.assertTrue((tmp_dir / "(Creator) Short Demo").is_dir())
            self.assertTrue((tmp_dir / "(Creator) Short Demo.mp4").is_file())


class TestOpenModelDBEnhancementPipeline(unittest.TestCase):
    def test_all_nine_bundled_models_exist_match_scales_and_verify_sha256(self) -> None:
        from framesieve.enhancer import (
            ENHANCEMENT_MODEL_CATALOG,
            list_models_status,
        )

        expected_keys = [
            "denoise",
            "deblur",
            "decompression",
            "upscale",
            "dehalo",
            "dedither",
            "dehalftone",
            "colorize",
            "antialias",
        ]
        self.assertEqual(list(ENHANCEMENT_MODEL_CATALOG.keys()), expected_keys)

        # Strictly 1x for all 8 restoration models; ONLY upscale is 2x
        for key, spec in ENHANCEMENT_MODEL_CATALOG.items():
            if key == "upscale":
                self.assertEqual(spec.scale, 2, f"Expected upscale model to be 2x, got {spec.scale}x")
            else:
                self.assertEqual(spec.scale, 1, f"Expected restoration model '{key}' to be 1x, got {spec.scale}x")

        statuses = list_models_status()
        self.assertEqual(len(statuses), 9)
        for row in statuses:
            self.assertTrue(row["installed"], f"Bundled model missing on disk: {row['key']} ({row['path']})")
            self.assertGreater(row["size_mb"], 0.1)

        # CLI `fbf models list` and `fbf models verify` (SHA-256 verification of all 9 files) return 0
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(main(["models", "list"]), 0)
            self.assertEqual(main(["models", "verify"]), 0)
        out = buf.getvalue()
        self.assertIn("1x-DeNoise-realplksr-otf", out)
        self.assertIn("2x-LiveActionV1-SPAN", out)
        self.assertIn("OK", out)

    def test_parse_model_chain_aliases_and_strict_order_preservation(self) -> None:
        from framesieve.cli import _extract_dynamic_overrides
        from framesieve.enhancer import parse_model_chain

        # Aliases including user's 'deblue', 'remove-compression', 'x2', 'anti-aliasing'
        self.assertEqual(
            parse_model_chain("remove-compression, deblue, dehalftone, colorize, x2, anti-aliasing"),
            ["decompression", "deblur", "dehalftone", "colorize", "upscale", "antialias"],
        )

        # CLI repeated & comma-separated flags preserve exact user order
        rem, overrides, _meta = _extract_dynamic_overrides(
            ["-m", "dehalo,denoise", "--enhance", "deblue", "--models=x2,aa", "clip.mp4"]
        )
        self.assertEqual(rem, ["clip.mp4"])
        self.assertIn(
            ("extractor.enhance", ["dehalo", "denoise", "deblur", "upscale", "antialias"]),
            overrides,
        )

        # Different order produces different chain
        _, overrides_rev, _ = _extract_dynamic_overrides(
            ["-m", "upscale", "-m", "dedither", "-m", "denoise", "clip.mp4"]
        )
        self.assertIn(
            ("extractor.enhance", ["upscale", "dedither", "denoise"]),
            overrides_rev,
        )

        # Unknown model name raises ConfigError during config validation
        with self.assertRaises(ConfigError):
            load_config(ignore_default_configs=True, overrides=[("extractor.enhance", "not_a_real_model")])

    def test_ordered_execution_and_checkpoint_round_trip(self) -> None:
        from framesieve.checkpoint import parse_structured_argv, reconstruct_cli_argv
        from framesieve.cli import _extract_dynamic_overrides
        from framesieve.enhancer import ModelEnhancementPipeline

        # 1. Verify checkpoint v2 preserves ordered `-m` list faithfully
        vids = ["clip.mp4"]
        structured = parse_structured_argv(
            ["-f", "5", "-m", "decompression,deblur", "--enhance", "upscale", "clip.mp4"],
            vids,
        )
        self.assertEqual(structured["-m"], ["decompression,deblur", "upscale"])
        rebuilt = reconstruct_cli_argv(structured, vids)
        self.assertEqual(rebuilt, ["-f", "5", "-m", "decompression,deblur", "-m", "upscale", "clip.mp4"])
        _, rebuilt_overrides, _ = _extract_dynamic_overrides(rebuilt)
        self.assertIn(("extractor.enhance", ["decompression", "deblur", "upscale"]), rebuilt_overrides)

        # 2. Verify ModelEnhancementPipeline invokes models strictly in the user's chosen order
        with tempfile.TemporaryDirectory() as tmp:
            frame_a = Path(tmp) / "clip-frame-0001.jpg"
            frame_b = Path(tmp) / "clip-frame-0002.jpg"
            frame_a.write_bytes(b"frame-a")
            frame_b.write_bytes(b"frame-b")

            cfg, _ = load_config(ignore_default_configs=True)
            logger = setup_logging(cfg)

            trace1: list[tuple[str, str, str]] = []

            def runner1(model_key: str, model_path: Path, state: Path) -> Path:
                trace1.append((state.name, model_key, model_path.name))
                return state

            pipe1 = ModelEnhancementPipeline(
                ["decompression", "denoise", "upscale"],
                cfg,
                logger,
                model_runner=runner1,
            )
            pipe1.prepare()
            pipe1.enhance_frames([frame_a, frame_b], video_label="clip.mp4")

            self.assertEqual(
                [item[:2] for item in trace1],
                [
                    ("clip-frame-0001.jpg", "decompression"),
                    ("clip-frame-0001.jpg", "denoise"),
                    ("clip-frame-0001.jpg", "upscale"),
                    ("clip-frame-0002.jpg", "decompression"),
                    ("clip-frame-0002.jpg", "denoise"),
                    ("clip-frame-0002.jpg", "upscale"),
                ],
            )

            # Reverse order executes in the exact new order
            trace2: list[str] = []

            def runner2(model_key: str, _model_path: Path, state: Path) -> Path:
                trace2.append(model_key)
                return state

            pipe2 = ModelEnhancementPipeline(
                ["dehalftone", "colorize", "antialias"],
                cfg,
                logger,
                model_runner=runner2,
            )
            pipe2.prepare()
            pipe2.enhance_frames([frame_a], video_label="clip.mp4")
            self.assertEqual(trace2, ["dehalftone", "colorize", "antialias"])

    def test_missing_optional_ai_extras_gives_clear_install_instructions(self) -> None:
        from framesieve.enhancer import _require_enhancement_runtime

        with mock.patch("importlib.import_module", side_effect=ImportError("No module named 'spandrel'")):
            with self.assertRaises(RuntimeError) as ctx:
                _require_enhancement_runtime()
            self.assertIn('pip install -e ".[enhance]"', str(ctx.exception))
            self.assertIn("requirements-enhance.txt", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()



