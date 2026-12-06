"""Domain exceptions. Everything user-correctable derives from BondError (HTTP 400)."""


class BondError(ValueError):
    """Invalid term sheet, market input, or unattainable price/yield."""
