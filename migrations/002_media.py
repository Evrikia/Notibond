from server.db import media


def upgrade(c):
    media.create(c, checkfirst=True)
