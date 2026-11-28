if __name__ == "__main__":
    import sys
    from multiprocessing import freeze_support

    freeze_support()
    from linjie_stage.core.paths import data_directory

    try:
        from linjie_stage.desktop.app import main

        main()
    except Exception:
        import traceback
        from pathlib import Path

        override = (
            Path(sys.argv[sys.argv.index("--data-dir") + 1]) if "--data-dir" in sys.argv else None
        )
        folder = data_directory(override)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "crash.log").write_text(traceback.format_exc(), encoding="utf-8")
        raise
