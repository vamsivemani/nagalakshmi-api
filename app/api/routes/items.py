from typing import List

from fastapi import APIRouter, HTTPException, status

from app.schemas.item import ItemCreate, ItemRead
from app.services import item_service

router = APIRouter(prefix="/items", tags=["items"])


@router.get("", response_model=List[ItemRead])
def list_items() -> List[ItemRead]:
    return item_service.list_items()


@router.post("", response_model=ItemRead, status_code=status.HTTP_201_CREATED)
def create_item(payload: ItemCreate) -> ItemRead:
    return item_service.create_item(payload)


@router.get("/{item_id}", response_model=ItemRead)
def get_item(item_id: int) -> ItemRead:
    item = item_service.get_item(item_id)
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Item not found")
    return item
