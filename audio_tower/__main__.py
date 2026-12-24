"""Launch Audio Tower from Python or the packaged desktop app."""

import sys


def main() -> int:
    if sys.platform == "darwin":
        # macOS' words for the screens, before any of them is imported.
        from audio_tower import words
        from audio_tower.platforms.macos.words import PAIRS
        words.use(PAIRS)
    from audio_tower.bootstrap import select_platform

    try:
        platform = select_platform()
    except OSError as exc:
        print(exc, file=sys.stderr)
        return 1
    if sys.platform == "win32":
        platform.desktop.enable_dpi_awareness()

    from PySide6.QtWidgets import QApplication

    from audio_tower.config import APP_NAME
    from audio_tower.qtui import theme
    from audio_tower.qtui.dialogs import notice
    from audio_tower.qtui.kit import Root
    from audio_tower.ui.controller import RecorderApp

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    theme.apply(app)
    root = Root(platform=platform)
    try:
        import sounddevice as sd
        controller = RecorderApp(root, sd, platform=platform)
    except Exception as exc:
        notice(None, APP_NAME, f"앱을 시작할 수 없습니다.\n{exc}", "error")
        root.destroy()
        return 1

    root.show()
    if "--smoke-test" in sys.argv:
        from PySide6.QtCore import QTimer
        if sys.platform == "darwin":
            # The build must carry the Core Audio helper: without it the app opens, but
            # 소리 길 has no devices to show.
            from audio_tower.platforms.macos import coreaudio
            coreaudio.lib()
        QTimer.singleShot(1000, controller.shutdown)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
