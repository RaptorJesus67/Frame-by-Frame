"""Backwards-compatible setuptools entry point for pip packaging of Frame by Frame (fbf)."""

from setuptools import find_packages, setup

if __name__ == "__main__":
    setup(
        name="frame-by-frame",
        version="1.0.2",
        packages=find_packages(include=["fbf", "fbf.*", "framesieve", "framesieve.*"]),
        install_requires=[
            "Pillow>=10.0.0",
            "opencv-python>=4.8.0",
            "colorama>=0.4.6",
            "yt-dlp>=2024.8.0",
        ],
        extras_require={
            "enhance": [
                "torch>=2.1.0",
                "spandrel>=0.4.0",
                "spandrel-extra-arches>=0.2.0",
                "safetensors>=0.4.0",
                "numpy>=1.24.0",
            ],
        },
        entry_points={
            "console_scripts": [
                "fbf=framesieve.cli:main",
                "framebyframe=framesieve.cli:main",
                "frame-by-frame=framesieve.cli:main",
                "frame-bf=framesieve.cli:main",
                "fbf-context=framesieve.win_context:context_entry_main",
            ]
        },
    )
