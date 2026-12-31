"""The shared look: styles, fonts and the frame of every page."""
from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse

# Nothing else can be asked for, so a name never becomes a path.
FONTS = frozenset(("familjen-grotesk.woff2", "familjen-grotesk-ext.woff2", "newsreader-italic.woff2"))


def register_look(app, identity):
    @app.get("/look.css")
    def styles(user=Depends(identity)):
        return FileResponse("look.css", media_type="text/css")

    @app.get("/look.js")
    def script(user=Depends(identity)):
        return FileResponse("look.js", media_type="text/javascript")

    @app.get("/together.js")
    def together(user=Depends(identity)):
        return FileResponse("together.js", media_type="text/javascript")

    @app.get("/pick.js")
    def lists(user=Depends(identity)):
        return FileResponse("pick.js", media_type="text/javascript")

    @app.get("/fonts/{name}")
    def font(name: str, user=Depends(identity)):
        if name not in FONTS:
            raise HTTPException(404, "Not Found")
        return FileResponse("fonts/" + name, media_type="font/woff2")
