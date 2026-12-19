"""Download the pinned bge-m3 snapshot into the Hugging Face cache:
``python -m hadith_check.embed`` (the worker itself runs offline)."""

from hadith_check.embed.bge_m3 import model_dir


def main() -> None:
    print(model_dir())


if __name__ == "__main__":
    main()
