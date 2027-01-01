#!/usr/bin/python3
"""Draws the icons into the folder given: NAME.svg in amber, NAME-w.svg in white, NAME-k.svg in dark."""
import os, sys
F = "M4 20h16a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-8l-2-3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2z"
D = "M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8zM14 2v6h6"
I = {
 "folder": F, "file": D, "text": D + "M8 13h8M8 17h6", "code": D + "M10 12l-2.5 2.5L10 17M14 12l2.5 2.5L14 17", "archive": D + "M10 6h1M10 9h1M10 12h1M9 15h3v3H9z",
 "image": "M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2zM21 15l-5-5L5 21M10 8.5a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0z",
 "documents": F, "downloads": "M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3",
 "music": "M9 18V5l12-2v13M9 18a3 3 0 1 1-6 0 3 3 0 0 1 6 0zM21 16a3 3 0 1 1-6 0 3 3 0 0 1 6 0z",
 "pictures": "M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2zM16 13a4 4 0 1 1-8 0 4 4 0 0 1 8 0z",
 "projects": "M3 21L21 3v18zM13 17h4v-4zM21 8h-2M21 12h-2M21 16h-2", "videos": "M4 4h16a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2zM2 10h20M6 4l3 6M11 4l3 6M16 4l3 6",
 "work": "M4 7h16a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V9a2 2 0 0 1 2-2zM8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2M2 13c6 3 14 3 20 0M10 13h4v3h-4z",
 "desktop": "M4 3h16a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2zM8 21h8M12 17v4", "drive": "M9 2h6v6H9zM7 8h10v11a3 3 0 0 1-3 3h-4a3 3 0 0 1-3-3z",
 "phone": "M7 2h10a2 2 0 0 1 2 2v16a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2zM11 18h2", "trash": "M3 6h18M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2M10 11v6M14 11v6",
 "home": "M3 10l9-7 9 7v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM9 22v-6a3 3 0 0 1 6 0v6", "panel": "M5 4h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2zM9 4v16M5.5 8H7M5.5 11H7",
 "newfolder": "M12 20H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h6l2 3h8a2 2 0 0 1 2 2v4M19 15v6M16 18h6", "close": "M6 6l12 12M18 6L6 18", "back": "M15 5l-7 7 7 7", "forward": "M9 5l7 7-7 7", "down": "M5 9l7 7 7-7", "up": "M5 15l7-7 7 7",
 "list": "M9 5h12M9 12h12M9 19h12M3.5 5h1M3.5 12h1M3.5 19h1", "grid": "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z", "dots": "M12 4.5v.01M12 12v.01M12 19.5v.01",
 "edit": "M11 4H5a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h13a2 2 0 0 0 2-2v-6M18.5 2.5a2.1 2.1 0 0 1 3 3L12 15l-4 1 1-4z", "video": "M4 5h10a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2zM16 10.5l6-4v11l-6-4",
 "json": D + "M10.5 11.5q-1.5 0-1.5 1.3T7.8 14.5Q9 14.5 9 16.200T10.500 17.500M13.500 11.500q1.500 0 1.500 1.300T16.200 14.500Q15 14.500 15 16.200T13.500 17.500", "foldersearch": "M10 20H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h6l2 3h8a2 2 0 0 1 2 2v2M20 16a3.500 3.500 0 1 1-7 0 3.500 3.500 0 0 1 7 0zM22 21l-3-2.500",
 "search": "M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 0 1 15 0zM21 21l-5.2-5.2", "copy": "M11 9h9a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-9a2 2 0 0 1-2-2v-9a2 2 0 0 1 2-2zM5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1",
 "move": F + "M8 13h8M13 10l3 3-3 3", "rename": "M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z", "info": "M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0zM12 16v-5M12 8v.01", "check": "M4 12l5 5L20 6", "plus": "M12 5v14M5 12h14", "restore": "M3 4v6h6M3.5 10a9 9 0 1 1-1 5",
}
if __name__ == "__main__":
    os.makedirs(sys.argv[1], exist_ok=True)
    for n, d in I.items():
        for tail, c in (("", "#E0A04C"), ("-w", "#F4F2EE"), ("-k", "#1A1408")):
            w = 3 if n == "dots" else 2
            open(f"{sys.argv[1]}/{n}{tail}.svg", "w").write(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24"><path d="{d}" fill="none" stroke="{c}" stroke-width="{w}" stroke-linecap="round" stroke-linejoin="round"/></svg>')
