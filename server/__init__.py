# Anki's modules import each other in a circle, which only works if this one comes first.
import anki.collection  # noqa: F401
