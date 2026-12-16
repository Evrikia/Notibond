"""Enable additional regional feeds on existing installs as well as new databases."""

from server.db import root
from server.registry import register, schedule_regional


def upgrade(c):
    register(c, root / "international.csv")
    schedule_regional(c, root / "regional.csv")
