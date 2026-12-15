"""Gestionnaire pur multi-conversations (creation, fermeture, suppression, pagination) pour l'Assistant IA."""

import math
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import uuid4

MESSAGES_PER_PAGE = 6


def _short_title(prompt: str, max_len: int = 42) -> str:
    """Genere un titre court et lisible a partir de la premiere question utilisateur."""
    cleaned = " ".join(prompt.split()).strip()
    if not cleaned:
        return "Nouvelle conversation"
    if len(cleaned) <= max_len:
        return cleaned
    return f"{cleaned[: max_len - 1].rstrip()}..."


@dataclass
class Conversation:
    """Fil de discussion individuel pouvant etre ouvert, ferme (lecture seule) ou supprime."""

    conv_id: str
    title: str = "Nouvelle conversation"
    created_at: str = field(default_factory=lambda: datetime.now().strftime("%H:%M"))
    is_closed: bool = False
    messages: list[dict[str, Any]] = field(default_factory=list)


class ChatWorkspace:
    """Conteneur multi-conversations stocke dans la session Streamlit."""

    def __init__(self) -> None:
        self.conversations: dict[str, Conversation] = {}
        self.order: list[str] = []
        self.active_id: str = ""
        self.create_conversation()

    def create_conversation(self, title: str = "Nouvelle conversation") -> Conversation:
        """Ouvre une nouvelle conversation vierge et la definit comme active."""
        conv = Conversation(conv_id=uuid4().hex[:8], title=title)
        self.conversations[conv.conv_id] = conv
        self.order.insert(0, conv.conv_id)
        self.active_id = conv.conv_id
        return conv

    def get_active(self) -> Conversation:
        """Retourne la conversation active (ou en cree une si le registre est vide)."""
        if self.active_id not in self.conversations:
            if self.order:
                self.active_id = self.order[0]
            else:
                return self.create_conversation()
        return self.conversations[self.active_id]

    def list_conversations(self) -> list[Conversation]:
        """Retourne toutes les conversations dans l'ordre le plus recent en premier."""
        return [self.conversations[cid] for cid in self.order if cid in self.conversations]

    def set_active(self, conv_id: str) -> None:
        """Selectionne une conversation existante."""
        if conv_id in self.conversations:
            self.active_id = conv_id

    def close_conversation(self, conv_id: str) -> None:
        """Ferme une conversation (passage en lecture seule)."""
        if conv_id in self.conversations:
            self.conversations[conv_id].is_closed = True

    def reopen_conversation(self, conv_id: str) -> None:
        """Reouvre une conversation fermee pour reprendre l'echange."""
        if conv_id in self.conversations:
            self.conversations[conv_id].is_closed = False

    def delete_conversation(self, conv_id: str) -> Conversation:
        """Supprime une conversation et retourne la nouvelle conversation active."""
        self.conversations.pop(conv_id, None)
        self.order = [cid for cid in self.order if cid != conv_id]
        if not self.order:
            return self.create_conversation()
        if self.active_id == conv_id or self.active_id not in self.conversations:
            self.active_id = self.order[0]
        return self.conversations[self.active_id]

    def append_turn(
        self,
        conv_id: str,
        *,
        user_msg: dict[str, Any],
        assistant_msg: dict[str, Any],
    ) -> None:
        """Ajoute un echange Q/R a une conversation ouverte et met a jour son titre si initial."""
        conv = self.conversations.get(conv_id)
        if conv is None or conv.is_closed:
            return
        if not conv.messages and conv.title == "Nouvelle conversation":
            conv.title = _short_title(str(user_msg.get("content", "")))
        conv.messages.append(user_msg)
        conv.messages.append(assistant_msg)
        # Remonte la conversation recemment active en tete de liste.
        self.order = [conv_id, *[cid for cid in self.order if cid != conv_id]]


def paginate_messages(
    messages: list[dict[str, Any]],
    *,
    page: int | None = None,
    page_size: int = MESSAGES_PER_PAGE,
) -> tuple[list[dict[str, Any]], int, int]:
    """Pagine la liste de messages (1-indexee). Si page est None, affiche la derniere page."""
    size = max(int(page_size), 1)
    total_pages = max(1, math.ceil(len(messages) / size))
    current_page = total_pages if page is None else min(max(int(page), 1), total_pages)
    start = (current_page - 1) * size
    end = start + size
    return messages[start:end], current_page, total_pages
