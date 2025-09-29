from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from typing import List, Optional

from app.services.trello_service import TrelloClient, TrelloAPIError

router = APIRouter()


class CreateBoardRequest(BaseModel):
    name: str = Field(..., description="Name of the Trello board")
    default_lists: bool = Field(
        True, description="Create default To Do/Doing/Done lists")
    prefs_permission_level: Optional[str] = Field(None, description='Permission level: "private" | "org" | "public"')


class CreateListRequest(BaseModel):
    board_id: str = Field(..., description="ID of the board to create the list in")
    name: str = Field(..., description="Name of the list")


class CreateCardRequest(BaseModel):
    list_id: str = Field(..., description="ID of the list to create the card in")
    name: str = Field(..., description="Card title")
    desc: Optional[str] = Field(None, description="Card description")
    due: Optional[str] = Field(None, description="ISO 8601 due date")
    labels: Optional[List[str]] = Field(None, description="Label IDs")
    member_ids: Optional[List[str]] = Field(None, description="Member IDs to assign")


@router.get("/ping")
async def trello_ping():
    return {"status": "ok"}


@router.get("/boards")
async def list_boards():
    try:
        client = TrelloClient.from_env()
        boards = client.list_boards()
        return boards
    except (ValueError, TrelloAPIError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/boards")
async def create_board(payload: CreateBoardRequest):
    try:
        client = TrelloClient.from_env()
        board = client.create_board(
            name=payload.name,
            default_lists=payload.default_lists,
            prefs_permission_level=payload.prefs_permission_level,
        )
        return board
    except (ValueError, TrelloAPIError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/lists")
async def create_list(payload: CreateListRequest):
    try:
        client = TrelloClient.from_env()
        trello_list = client.create_list(board_id=payload.board_id, name=payload.name)
        return trello_list
    except (ValueError, TrelloAPIError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/cards")
async def create_card(payload: CreateCardRequest):
    try:
        client = TrelloClient.from_env()
        card = client.create_card(
            list_id=payload.list_id,
            name=payload.name,
            desc=payload.desc,
            due=payload.due,
            labels=payload.labels,
            member_ids=payload.member_ids,
        )
        return card
    except (ValueError, TrelloAPIError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
