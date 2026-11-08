"""Turns a decision made in code into a message (email / WhatsApp style text).

The narrator only receives what the speaker is allowed to say: the offer itself and a
tone. It never sees the speaker's private limits (red line, cost floor), so it cannot
leak them. TemplateNarrator needs no API; ClaudeNarrator writes natural messages.
"""
from __future__ import annotations

from typing import List, Optional

from .llm import LLMError, complete_text
from .models import Item, Offer, Turn

PERSONA_TONE = {
    "tough": "firm and brief, stresses the quality and demand for its product, concedes reluctantly",
    "balanced": "professional and cooperative",
    "flexible": "warm and eager to win the business",
    "slow": "polite but keeps pointing to its production schedule and backlog",
}


class TemplateNarrator:
    name = "template"

    def __init__(self, org: str = "IAI Procurement"):
        self.org = org

    def rfq(self, item: Item) -> str:
        return (
            f"Hello, {self.org} requests a quotation for {item.quantity:,} x {item.sku} "
            f"({item.description}), manufacturer {item.manufacturer}. "
            f"Required delivery within {item.need_by_days} days. Please quote unit price and lead time."
        )

    def buyer(self, action: str, offer: Optional[Offer], item: Item, history: List[Turn],
              cites: Optional[Offer] = None) -> str:
        if action == "accept":
            return f"Agreed: {offer} for {item.quantity:,} units of {item.sku}. A purchase order will follow after internal approval."
        if action == "walk_away":
            return f"Thank you for your time. We cannot reach terms on {item.sku} at this point."
        if cites:
            return (f"Thank you. We have received a competing quotation of {cites} for {item.sku}. "
                    f"For {item.quantity:,} units we can offer {offer}. Can you match this?")
        return f"Thank you. For {item.quantity:,} x {item.sku} we can offer {offer}. Can you confirm?"

    def supplier(self, action: str, offer: Optional[Offer], item: Item, persona: str, history: List[Turn]) -> str:
        if action == "accept":
            return f"Confirmed: {offer} for {item.sku}. We will wait for your purchase order."
        if action == "walk_away":
            return f"Unfortunately we cannot go lower on {item.sku}. We will have to decline."
        if not history:
            return f"Thank you for the RFQ. Our quote for {item.sku}: {offer}."
        return f"We have reviewed your offer. The best we can do on {item.sku} is {offer}."


class ClaudeNarrator(TemplateNarrator):
    """Writes the message with Claude; falls back to the template if the call fails."""

    name = "claude"

    def _write(self, speaker_desc: str, instruction: str, history: List[Turn], fallback: str) -> str:
        recent = "\n".join(f"[{t.speaker}] {t.message}" for t in history[-4:]) or "(no messages yet)"
        system = (
            f"You write one short business message (2-4 sentences, English) as {speaker_desc} "
            "in a procurement negotiation over email. State the numbers exactly as given, do not "
            "invent other numbers, terms, discounts or facts, and do not mention any internal limits. "
            "Do not add a sign-off or signature (it is appended automatically). Return only the message text."
        )
        prompt = f"Conversation so far:\n{recent}\n\nWrite the next message. {instruction}"
        try:
            return complete_text(system, prompt) or fallback
        except LLMError:
            return fallback

    def buyer(self, action, offer, item, history, cites=None):
        fallback = super().buyer(action, offer, item, history, cites=cites)
        counter = f"Make this counter-offer: {offer}."
        if cites:
            counter += (f" Mention that you have received a competing quotation of {cites} for the same part "
                        "and ask whether they can match it. Do not name the other supplier.")
        else:
            counter += " Give a brief, plausible business reason."
        instruction = {
            "accept": f"Accept the supplier's terms: {offer}. Say a PO follows after internal approval.",
            "walk_away": "Politely end the negotiation without a deal.",
        }.get(action, counter)
        desc = f"a buyer at {self.org} buying {item.quantity:,} x {item.sku} ({item.description})"
        return self._write(desc, instruction, history, fallback)

    def supplier(self, action, offer, item, persona, history):
        fallback = super().supplier(action, offer, item, persona, history)
        instruction = {
            "accept": f"Accept the buyer's terms: {offer}.",
            "walk_away": "Decline to continue; the price is too low for you.",
        }.get(action, f"Propose these terms: {offer}.")
        desc = f"a sales rep of a parts supplier selling {item.sku}; tone: {PERSONA_TONE.get(persona, 'professional')}"
        return self._write(desc, instruction, history, fallback)
