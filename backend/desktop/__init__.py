"""Direct, local control of this Windows computer. Nothing here uses the network."""


class DesktopError(RuntimeError):
    """A failed desktop action whose text can be shown to the user."""
