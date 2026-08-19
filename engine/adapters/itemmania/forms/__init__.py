"""Itemmania forms package: composed mixin for adapter."""

from __future__ import annotations

from .create_listing import CreateListingMixin
from .edit_qty import EditQtyMixin
from .popups import PopupsMixin
from .relist import RelistMixin


class ItemmaniaFormsMixin(PopupsMixin, EditQtyMixin, RelistMixin, CreateListingMixin):
    pass


__all__ = ["ItemmaniaFormsMixin"]
