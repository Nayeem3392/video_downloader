"""GrabReel entry point (v2).

The old Streamlit + Cobalt-API version was replaced: Cobalt's public API
changed/broke and it only did MP3 with no quality picker. GrabReel v2 is a
FastAPI + yt-dlp app with a proper frontend. Run:  python run.py
"""
from run import *  # noqa: F401,F403

if __name__ == "__main__":
    import uvicorn
    print("GrabReel running at http://127.0.0.1:8000  (Ctrl+C to stop)")
    uvicorn.run("backend.main:app", host="127.0.0.1", port=8000)
