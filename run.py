import os
import sys
import webbrowser
import uvicorn

# Ensure backend directory is in python path
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(BASE_DIR, "backend"))

if __name__ == "__main__":
    print("\n=======================================================")
    print("  CREDIT CARD MANAGEMENT SYSTEM - CardVault")
    print("=======================================================")
    print("  Server URL: http://127.0.0.1:8000")
    print("  API Docs:   http://127.0.0.1:8000/docs")
    print("=======================================================\n")

    uvicorn.run("app.main:app", host="127.0.0.1", port=8000, reload=True)
