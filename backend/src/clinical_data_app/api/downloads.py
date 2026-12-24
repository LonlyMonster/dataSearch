from fastapi.responses import StreamingResponse


class TemporaryDownload(StreamingResponse):
    def __init__(self, stream, *, media_type: str, disposition: str):
        self.stream = stream
        super().__init__(
            iter(lambda: stream.read(256 * 1024), b""),
            media_type=media_type,
            headers={"Content-Disposition": disposition},
        )

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            self.stream.close()
