import threading

import desktop

if __name__ == "__main__":
    t = threading.Thread(target=desktop.start_server, daemon=True)
    t.start()
    try:
        desktop.run_native_window()
    except Exception:
        desktop.run_browser_fallback()
