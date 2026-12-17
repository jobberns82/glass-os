class Fout(Exception):
    """Een fout in gewone taal die rechtstreeks in de interface mag."""

    def __init__(self, message, status=400, data=None):
        super().__init__(message)
        self.status = status
        self.data = data or {}
