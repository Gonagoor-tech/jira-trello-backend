"""
Basic Trello API client with board and card creation and simple error handling.

This module exposes:
- TrelloAPIError: exception for Trello API failures
- TrelloClient: minimal client supporting board creation and card creation

The client can be instantiated directly or via TrelloClient.from_env(), which
reads credentials from environment variables TRELLO_API_KEY and TRELLO_TOKEN.
"""

from __future__ import annotations

import os
from typing import Any, Dict, List, Mapping, Optional

import requests


class TrelloAPIError(Exception):
    """Raised when Trello API returns a non-successful response."""

    def __init__(self, message: str, status_code: Optional[int] = None, details: Optional[Any] = None) -> None:
        self.status_code = status_code
        self.details = details
        super().__init__(message)


class TrelloClient:
    """Minimal Trello API client.

    Attributes
    -----------
    api_key: Trello developer API key
    token: Trello API token
    base_url: Base URL for Trello API
    session: requests session reused for all calls
    """

    def __init__(self, api_key: Optional[str], token: Optional[str], base_url: str = "https://api.trello.com/1", use_dummy: Optional[bool] = None, mock_data: Optional[Mapping[str, Any]] = None) -> None:
        # Determine dummy mode from explicit flag or environment
        if use_dummy is None:
            env_val = os.getenv("TRELLO_USE_DUMMY", "").strip().lower()
            use_dummy = env_val in {"1", "true", "yes", "y", "on"}

        self.use_dummy = bool(use_dummy)

        if not self.use_dummy:
            if not api_key or not token:
                raise ValueError("api_key and token are required for TrelloClient unless TRELLO_USE_DUMMY is enabled")
        # Store possibly None in dummy mode (not used), else real values
        self.api_key = api_key or "dummy_key"
        self.token = token or "dummy_token"
        self.base_url = base_url.rstrip("/")
        self.session = requests.Session()
        # Optional mock dataset usable in dummy mode. Keys are endpoint signatures
        # like "GET /members/me/boards" or "POST /cards" mapping to either a
        # static response payload or a callable that receives (params, json) and returns a payload.
        self._mock_data: Dict[str, Any] = dict(mock_data) if mock_data else {}

    @classmethod
    def from_env(cls) -> "TrelloClient":
        """Create a client using environment variables.

        Required variables: TRELLO_API_KEY, TRELLO_TOKEN
        """
        api_key = os.getenv("TRELLO_API_KEY", "").strip()
        token = os.getenv("TRELLO_TOKEN", "").strip()
        env_val = os.getenv("TRELLO_USE_DUMMY", "").strip().lower()
        use_dummy = env_val in {"1", "true", "yes", "y", "on"}
        if not use_dummy and (not api_key or not token):
            raise ValueError("Missing TRELLO_API_KEY or TRELLO_TOKEN in environment. Set TRELLO_USE_DUMMY=1 to use dummy mode.")
        return cls(api_key=api_key or None, token=token or None, use_dummy=use_dummy)

    def with_mock(self, mock_data: Mapping[str, Any]) -> "TrelloClient":
        """Return a copy of the client configured with provided mock dataset.

        Only used in dummy mode. When not in dummy mode this has no effect.
        """
        self._mock_data = dict(mock_data)
        return self

    # ---------------------------
    # Public API
    # ---------------------------
    def list_boards(self) -> List[Dict[str, Any]]:
        """List boards accessible by the token's member.

        For real API calls this hits /members/me/boards. In dummy mode returns
        a fixed set of boards.
        """
        response = self._request("GET", "/members/me/boards")
        # Ensure list type
        if isinstance(response, list):
            return response
        return [response]

    def create_board(self, name: str, default_lists: bool = True, prefs_permission_level: Optional[str] = None) -> Dict[str, Any]:
        """Create a Trello board.

        Parameters
        ----------
        name: Name of the board
        default_lists: Whether to create default To Do/Doing/Done lists
        prefs_permission_level: Optional permission level (e.g., "private", "org", "public")
        """
        payload: Dict[str, Any] = {"name": name, "defaultLists": str(default_lists).lower()}
        if prefs_permission_level:
            payload["prefs_permissionLevel"] = prefs_permission_level
        return self._post("/boards", payload)

    def create_list(self, board_id: str, name: str) -> Dict[str, Any]:
        """Create a list on a board."""
        payload = {"name": name, "idBoard": board_id}
        return self._post("/lists", payload)

    def create_card(
        self,
        list_id: str,
        name: str,
        desc: Optional[str] = None,
        due: Optional[str] = None,
        labels: Optional[List[str]] = None,
        member_ids: Optional[List[str]] = None,
        extra_fields: Optional[Mapping[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Create a card in a list.

        Parameters
        ----------
        list_id: ID of the Trello list
        name: Card title
        desc: Optional description
        due: ISO 8601 datetime string or None
        labels: Label IDs to attach
        member_ids: Member IDs to assign to the card
        extra_fields: Additional fields to pass directly to Trello
        """
        payload: Dict[str, Any] = {"idList": list_id, "name": name}
        if desc is not None:
            payload["desc"] = desc
        if due is not None:
            payload["due"] = due
        if labels:
            payload["idLabels"] = ",".join(labels)
        if member_ids:
            payload["idMembers"] = ",".join(member_ids)
        if extra_fields:
            payload.update(dict(extra_fields))
        return self._post("/cards", payload)

    # ---------------------------
    # Internal helpers
    # ---------------------------
    def _auth_params(self) -> Dict[str, str]:
        return {"key": self.api_key, "token": self.token}

    def _request(self, method: str, path: str, params: Optional[Mapping[str, Any]] = None, json: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if self.use_dummy:
            return self._dummy_response(method=method, path=path, params=params, json=json)
        url = f"{self.base_url}{path}"
        query: Dict[str, Any] = {**self._auth_params()}
        if params:
            query.update(dict(params))

        try:
            response = self.session.request(method=method.upper(), url=url, params=query, json=json, timeout=30)
        except requests.RequestException as exc:
            raise TrelloAPIError("Network error while calling Trello API", details=str(exc)) from exc

        if not (200 <= response.status_code < 300):
            message: str
            try:
                data = response.json()
                message = data.get("message") or data.get("error") or str(data)
            except ValueError:
                message = response.text
            raise TrelloAPIError(message=message or "Unexpected Trello API error", status_code=response.status_code)

        try:
            return response.json()
        except ValueError as exc:
            raise TrelloAPIError("Invalid JSON in Trello API response", details=response.text) from exc

    def _post(self, path: str, json: Dict[str, Any]) -> Dict[str, Any]:
        return self._request("POST", path, json=json)

    def _get(self, path: str, params: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
        return self._request("GET", path, params=params)

    # ---------------------------
    # Dummy responses
    # ---------------------------
    def _dummy_response(self, method: str, path: str, params: Optional[Mapping[str, Any]], json: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        # If a mock dataset is provided, check for an override for this endpoint.
        endpoint_key = f"{method.upper()} {path}"
        if endpoint_key in self._mock_data:
            override = self._mock_data[endpoint_key]
            if callable(override):
                return override(params or {}, json or {})  # type: ignore[no-any-return]
            return override  # type: ignore[no-any-return]
        # Provide stable mock IDs for predictability in tests/demos
        if path == "/members/me/boards" and method.upper() == "GET":
            # Return a list in dummy mode
            return [
                {"id": "dummy_board_001", "name": "Migration Test Board", "url": "https://trello.com/b/dummy1"},
                {"id": "dummy_board_002", "name": "Development Board", "url": "https://trello.com/b/dummy2"},
            ]
        if path == "/boards" and method.upper() == "POST":
            board_name = (json or {}).get("name", "Dummy Board")
            return {
                "id": "dummy_board_001",
                "name": board_name,
                "url": "https://trello.com/b/dummy",
                "prefs": {
                    "permissionLevel": (json or {}).get("prefs_permissionLevel", "private")
                },
            }
        if path == "/lists" and method.upper() == "POST":
            list_name = (json or {}).get("name", "Dummy List")
            board_id = (json or {}).get("idBoard", "dummy_board_001")
            return {
                "id": "dummy_list_001",
                "name": list_name,
                "idBoard": board_id,
            }
        if path == "/cards" and method.upper() == "POST":
            payload = json or {}
            return {
                "id": "dummy_card_001",
                "idList": payload.get("idList", "dummy_list_001"),
                "name": payload.get("name", "Dummy Card"),
                "desc": payload.get("desc", ""),
                "due": payload.get("due"),
                "idLabels": payload.get("idLabels", "").split(",") if payload.get("idLabels") else [],
                "idMembers": payload.get("idMembers", "").split(",") if payload.get("idMembers") else [],
                "url": "https://trello.com/c/dummy",
            }
        # Default fallback for unimplemented endpoints
        return {
            "status": "dummy",
            "method": method.upper(),
            "path": path,
            "params": dict(params) if params else {},
            "json": dict(json) if json else {},
        }

# ---------------------------
# Mock dataset builders
# ---------------------------
def build_trello_mock_dataset(
    trello_rows: List[Mapping[str, Any]],
    board_id: str = "mock_board_001",
    board_name: str = "Dataset Board",
) -> Dict[str, Any]:
    """Create a mock dataset mapping for Trello endpoints from tabular rows.

    The input should be a list of row-like mappings with the following keys
    (case-insensitive, extra keys are ignored):
    - "Card ID"
    - "Name"
    - "Description"
    - "List"  (e.g., "To Do", "Doing", "Done")
    - "Labels" (comma-separated)
    - "Assignee" (ignored in Trello response unless mapped to idMembers)
    - "Created Date" (ISO or any string preserved as-is)
    - "Due Date" (ISO or any string preserved as-is)

    Returns a dict suitable for `TrelloClient.with_mock()` where keys are
    endpoint signatures like "GET /members/me/boards" or "POST /cards" and
    values are either static payloads or callables receiving (params, json).
    """
    # Normalize header access by lowercasing and trimming
    def getter(row: Mapping[str, Any], key: str) -> Any:
        for rk, rv in row.items():
            if isinstance(rk, str) and rk.strip().lower() == key:
                return rv
        return None

    # Build lists from unique list names
    list_name_to_id: Dict[str, str] = {}
    lists_payload: List[Dict[str, Any]] = []
    for row in trello_rows:
        list_name_raw = getter(row, "list") or "To Do"
        list_name = str(list_name_raw).strip() or "To Do"
        if list_name not in list_name_to_id:
            new_id = f"mock_list_{len(list_name_to_id) + 1:03d}"
            list_name_to_id[list_name] = new_id
            lists_payload.append({"id": new_id, "name": list_name, "idBoard": board_id})

    # Build initial cards state
    cards: List[Dict[str, Any]] = []
    def parse_labels(value: Any) -> List[str]:
        if value is None:
            return []
        if isinstance(value, list):
            return [str(v).strip() for v in value if str(v).strip()]
        return [s.strip() for s in str(value).split(",") if s.strip()]

    for row in trello_rows:
        list_name_raw = getter(row, "list") or "To Do"
        list_id = list_name_to_id[str(list_name_raw).strip() or "To Do"]
        card_id = str(getter(row, "card id") or f"mock_card_{len(cards)+1:03d}")
        name = str(getter(row, "name") or "Untitled")
        desc = str(getter(row, "description") or "")
        due = getter(row, "due date")
        labels = parse_labels(getter(row, "labels"))
        cards.append({
            "id": card_id,
            "idList": list_id,
            "name": name,
            "desc": desc,
            "due": due,
            # Represent labels as names since we don't model label IDs here.
            "labels": [{"name": label} for label in labels],
            "url": f"https://trello.com/c/{card_id}",
        })

    # Simple ID counters for new resources created via POST
    counters = {"boards": 1, "lists": len(lists_payload), "cards": len(cards)}

    def post_boards(_params: Mapping[str, Any], json_payload: Mapping[str, Any]) -> Dict[str, Any]:
        counters["boards"] += 1
        new_board_id = f"mock_board_{counters['boards']:03d}"
        return {
            "id": new_board_id,
            "name": str(json_payload.get("name", board_name)),
            "url": f"https://trello.com/b/{new_board_id}",
            "prefs": {"permissionLevel": str(json_payload.get("prefs_permissionLevel", "private"))},
        }

    def post_lists(_params: Mapping[str, Any], json_payload: Mapping[str, Any]) -> Dict[str, Any]:
        counters["lists"] += 1
        new_list_id = f"mock_list_{counters['lists']:03d}"
        list_name = str(json_payload.get("name", f"List {counters['lists']}"))
        list_name_to_id[list_name] = new_list_id
        lists_payload.append({"id": new_list_id, "name": list_name, "idBoard": str(json_payload.get("idBoard", board_id))})
        return lists_payload[-1]

    def post_cards(_params: Mapping[str, Any], json_payload: Mapping[str, Any]) -> Dict[str, Any]:
        counters["cards"] += 1
        new_card_id = f"mock_card_{counters['cards']:03d}"
        card = {
            "id": new_card_id,
            "idList": str(json_payload.get("idList")),
            "name": str(json_payload.get("name", f"Card {counters['cards']}")),
            "desc": str(json_payload.get("desc", "")),
            "due": json_payload.get("due"),
            "idLabels": str(json_payload.get("idLabels", "")).split(",") if json_payload.get("idLabels") else [],
            "idMembers": str(json_payload.get("idMembers", "")).split(",") if json_payload.get("idMembers") else [],
            "url": f"https://trello.com/c/{new_card_id}",
        }
        cards.append(card)
        return card

    # Provide minimal endpoints needed by our client and a basic boards listing
    mock_map: Dict[str, Any] = {
        "GET /members/me/boards": [
            {"id": board_id, "name": board_name, "url": f"https://trello.com/b/{board_id}"}
        ],
        "POST /boards": post_boards,
        "POST /lists": post_lists,
        "POST /cards": post_cards,
    }
    return mock_map

def build_jira_to_trello_mock_dataset(
    jira_rows: List[Mapping[str, Any]],
    board_id: str = "mock_board_jira_001",
    board_name: str = "JIRA Migration Board",
    status_to_list: Optional[Mapping[str, str]] = None,
) -> Dict[str, Any]:
    """Convert JIRA-like tabular rows into a Trello mock dataset map.

    Expected JIRA columns (case-insensitive):
    - "Issue ID"
    - "Summary"
    - "Description"
    - "Status"
    - "Priority" (ignored)
    - "Assignee" (ignored unless you provide id mapping later)
    - "Reporter" (ignored)
    - "Created Date" (preserved as string)
    - "Due Date" (preserved as string)
    - "Story Points" (ignored)
    - "Labels" (comma-separated)

    The status is mapped to Trello list names via `status_to_list`. Default mapping:
      - "to do" -> "To Do"
      - "in progress" -> "Doing"
      - "done" -> "Done"
      - "blocked" -> "Blocked"
      - any other -> "To Do"
    """

    def lower_get(row: Mapping[str, Any], key_lc: str) -> Any:
        for rk, rv in row.items():
            if isinstance(rk, str) and rk.strip().lower() == key_lc:
                return rv
        return None

    default_status_map = {
        "to do": "To Do",
        "todo": "To Do",
        "in progress": "Doing",
        "doing": "Doing",
        "done": "Done",
        "blocked": "Blocked",
    }
    status_map = {**default_status_map, **(status_to_list or {})}

    trello_like_rows: List[Dict[str, Any]] = []
    for row in jira_rows:
        issue_id = str(lower_get(row, "issue id") or "")
        summary = str(lower_get(row, "summary") or "Untitled")
        description = str(lower_get(row, "description") or "")
        status_raw = str(lower_get(row, "status") or "").strip().lower()
        list_name = status_map.get(status_raw, "To Do")
        labels_val = lower_get(row, "labels")
        labels: List[str]
        if labels_val is None:
            labels = []
        elif isinstance(labels_val, list):
            labels = [str(v).strip() for v in labels_val if str(v).strip()]
        else:
            labels = [s.strip() for s in str(labels_val).split(",") if s.strip()]
        due = lower_get(row, "due date")

        trello_like_rows.append({
            "Card ID": issue_id or None,
            "Name": summary,
            "Description": description,
            "List": list_name,
            "Labels": ", ".join(labels) if labels else "",
            "Assignee": lower_get(row, "assignee"),
            "Created Date": lower_get(row, "created date"),
            "Due Date": due,
        })

    return build_trello_mock_dataset(trello_like_rows, board_id=board_id, board_name=board_name)
