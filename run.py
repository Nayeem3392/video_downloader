"""Start GrabReel:  python run.py   then open http://127.0.0.1:8000"""
import uvicorn

from backend import downloader

if __name__ == "__main__":
    runtime = downloader.js_runtime_status()
    print(f"yt-dlp {downloader.yt_dlp_version() or 'not installed'}")
    if runtime["supported"]:
        print(f"JS runtime: {runtime['name']} {runtime['version']} "
              f"({runtime['path']})")
    else:
        print("WARNING: " + str(runtime["message"]))
    print("GrabReel running at http://127.0.0.1:8000  (Ctrl+C to stop)")
    uvicorn.run("backend.main:app", host="127.0.0.1", port=8000)
