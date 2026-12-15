import sys
import os

if getattr(sys, "frozen", False):
    os.chdir(os.path.dirname(sys.executable))
else:
    os.chdir(os.path.dirname(os.path.abspath(__file__)))

from ui.app import IDEApp

if __name__ == "__main__":
    app = IDEApp()
    app.run()
