#!/usr/bin/env python3 
import sys
 
 
def main() -> None:
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("LANFileShare.App")
        except Exception:
            pass
 
    from gui import LANFileShareApp
    LANFileShareApp().mainloop()
 
 
if __name__ == "__main__":
    main()
 