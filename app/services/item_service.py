from typing import Dict, List, Optional

from app.schemas.item import ItemCreate, ItemRead

_ITEMS: Dict[int, ItemRead] = {}
_next_id = 1


def list_items() -> List[ItemRead]:
    return list(_ITEMS.values())


def get_item(item_id: int) -> Optional[ItemRead]:
    return _ITEMS.get(item_id)


def create_item(payload: ItemCreate) -> ItemRead:
    global _next_id
    item = ItemRead(id=_next_id, **payload.model_dump())
    _ITEMS[_next_id] = item
    _next_id += 1
    return item
