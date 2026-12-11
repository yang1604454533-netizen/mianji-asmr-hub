import ctypes
import sys
import traceback


def main() -> int:
    try:
        from asmr_hub.main import main as app_main

        return app_main()
    except Exception:
        details = traceback.format_exc()
        try:
            from asmr_hub import config

            log = config.data_dir() / "startup-error.log"
            log.write_text(details, encoding="utf-8")
        except Exception:
            log = "无法写入日志"
        if sys.platform == "win32":
            ctypes.windll.user32.MessageBoxW(
                0,
                f"眠集启动失败。\n\n{details[-1600:]}\n\n日志：{log}",
                "眠集 · ASMR 聚合浏览器",
                0x10,
            )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
