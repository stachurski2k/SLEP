class EntityInUseError(Exception):
    """The record cannot be deleted because other records still point to it."""

    def __init__(self, clips_count: int):
        super().__init__(f"Used by {clips_count} clips")
        self.clips_count = clips_count
