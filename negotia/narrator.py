"""Turns a decision made in code into a message (email / WhatsApp style text).

The narrator only receives what the speaker is allowed to say: the offer itself and a
tone. It never sees the speaker's private limits (red line, cost floor), so it cannot
leak them. TemplateNarrator needs no API; ClaudeNarrator writes natural messages;
SimNarrator is a free, varied narrator for simulated negotiations.
"""
from __future__ import annotations

import re
import zlib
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

    @staticmethod
    def packages(alternatives: Optional[List[Offer]]) -> str:
        """The alternative packages, as one sentence ('' when there are none)."""
        if not alternatives:
            return ""
        return " Alternatively, if it suits you better: " + "; or ".join(str(a) for a in alternatives) + "."

    def buyer(self, action: str, offer: Optional[Offer], item: Item, history: List[Turn],
              cites: Optional[Offer] = None, alternatives: Optional[List[Offer]] = None) -> str:
        if action == "accept":
            return f"Agreed: {offer} for {item.quantity:,} units of {item.sku}. A purchase order will follow after internal approval."
        if action == "walk_away":
            return f"Thank you for your time. We cannot reach terms on {item.sku} at this point."
        if cites:
            return (f"Thank you. We have received a competing quotation of {cites} for {item.sku}. "
                    f"For {item.quantity:,} units we can offer {offer}.{self.packages(alternatives)} Can you match this?")
        return f"Thank you. For {item.quantity:,} x {item.sku} we can offer {offer}.{self.packages(alternatives)} Can you confirm?"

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

    def buyer(self, action, offer, item, history, cites=None, alternatives=None):
        fallback = super().buyer(action, offer, item, history, cites=cites, alternatives=alternatives)
        counter = f"Make this counter-offer: {offer}."
        if alternatives:
            counter += (" Then offer these alternative packages, any of which you would also accept: "
                        + "; ".join(str(a) for a in alternatives) + ".")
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


class SimNarrator(TemplateNarrator):
    """Free, varied wording for simulated negotiations: reacts to what just happened (how far the
    other side moved, delivery time, a cited competitor) and to the supplier's persona.

    Simulation only: live emails keep TemplateNarrator as their fallback, because the reasons
    here are made up for the fictional suppliers. Wording never changes a number, and the same
    run always reads the same.
    """

    name = "sim"

    @staticmethod
    def _price(offer: Offer) -> str:
        return f"${offer.unit_price:,.{4 if offer.unit_price < 1 else 2}f}"

    @staticmethod
    def _pick(options: List[str], item: Item, history: List[Turn], salt: str = "") -> str:
        """Same input, same choice; prefers the wording used least recently in this conversation,
        ignoring the numbers."""
        wording = lambda text: re.sub(r"\$?\d[\d,.]*\d|\d", "#", text)  # noqa: E731
        said = " ".join(wording(t.message) for t in history)
        start = zlib.crc32(f"{item.sku}|{salt}|{len(history)}".encode())
        ordered = [options[(start + i) % len(options)] for i in range(len(options))]
        return min(ordered, key=lambda o: said.rfind(wording(o)))

    def rfq(self, item: Item) -> str:
        return self._pick([
            f"Hello, {self.org} is sourcing {item.quantity:,} units of {item.sku} ({item.description}, {item.manufacturer}). "
            f"We need delivery within {item.need_by_days} days. Could you send your unit price and lead time?",
            f"Good morning. We have a requirement for {item.quantity:,} x {item.sku} ({item.description}) from {item.manufacturer}, "
            f"to be delivered within {item.need_by_days} days. Please let us know your best price and lead time. {self.org}",
            f"Hello from {self.org}. We would like a quotation for {item.quantity:,} pieces of {item.sku} ({item.description}, "
            f"manufacturer {item.manufacturer}). Delivery is required within {item.need_by_days} days.",
        ], item, [])

    def buyer(self, action: str, offer: Optional[Offer], item: Item, history: List[Turn],
              cites: Optional[Offer] = None, alternatives: Optional[List[Offer]] = None) -> str:
        pick = lambda options, salt="": self._pick(options, item, history, salt)  # noqa: E731
        if action == "accept":
            return pick([
                f"That works for us: {self._price(offer)} per unit, delivery in {offer.lead_time_days} days. "
                "We will send the purchase order once it clears internal approval.",
                f"Thank you, we can accept {self._price(offer)} per unit with {offer.lead_time_days} days delivery. "
                "A purchase order will follow after internal approval.",
                f"Agreed at {self._price(offer)} and {offer.lead_time_days} days. Thanks for working with us on this; "
                "the purchase order follows after internal approval.",
            ])
        if action == "walk_away":
            return pick([
                f"Thank you for your time. We are too far apart on {item.sku} to continue, so we will stop here.",
                f"We appreciate the effort, but we could not reach workable terms on {item.sku}. We will close this request for now.",
                f"Unfortunately these terms don't work for us on {item.sku}. Thanks for quoting, and we hope to work together another time.",
            ])

        quotes = [t.offer for t in history if t.speaker == "supplier" and t.offer]
        mine = [t.offer for t in history if t.speaker == "buyer" and t.offer]
        last = quotes[-1]
        prev = quotes[-2] if len(quotes) > 1 else None

        if cites:
            opening = pick([
                f"We have received a competing quotation of {cites} for this part.",
                f"I should mention we now hold another quote for {item.sku}: {cites}.",
                f"To be open with you, a competing offer has come in at {cites}.",
                f"Another supplier has now quoted us {cites} for the same part.",
                f"The best offer we hold elsewhere is currently {cites}.",
            ], "cite")
        elif prev is None:
            opening = pick([
                f"Thanks for the quick quotation. {self._price(last)} is above what we have budgeted for this part.",
                f"Thank you for quoting. At {self._price(last)} we are some way from where this purchase needs to be.",
                f"We have looked at your quote of {self._price(last)}, and we would need to see a better price to place this order.",
            ], "first")
        elif last.unit_price < prev.unit_price:
            opening = pick([
                f"I can see you came down from {self._price(prev)} to {self._price(last)}, and we appreciate that.",
                f"Thanks for moving to {self._price(last)}. That is progress, though there is still a gap.",
                f"{self._price(last)} is closer, thank you. We are not quite there yet.",
                f"Good to see the price at {self._price(last)} now, but it is still above our budget.",
            ], "moved")
        else:
            opening = pick([
                f"Your price has stayed at {self._price(last)}, so we still have a gap to close.",
                f"We were hoping to see some movement from {self._price(last)}.",
            ], "stuck")

        if mine and offer.unit_price == mine[-1].unit_price:
            ask = pick([
                f"We can't go above {self._price(offer)} at this stage.",
                f"Our position stays at {self._price(offer)} for now.",
                f"{self._price(offer)} remains the most we can do at the moment.",
            ], "hold")
        elif mine and offer.unit_price > mine[-1].unit_price:
            ask = pick([
                f"We can raise our offer to {self._price(offer)}.",
                f"On our side, we can move up to {self._price(offer)}.",
                f"To meet you partway, we can go to {self._price(offer)}.",
                f"We have found a little more room and can offer {self._price(offer)}.",
            ], "raise")
        else:
            ask = pick([
                f"For {item.quantity:,} units we can offer {self._price(offer)}.",
                f"Our offer for the {item.quantity:,} units is {self._price(offer)}.",
                f"We would like to propose {self._price(offer)} per unit.",
            ], "offer")

        if offer.lead_time_days < last.lead_time_days:
            delivery = f"We also need delivery in {offer.lead_time_days} days rather than {last.lead_time_days}."
        elif offer.lead_time_days > last.lead_time_days:
            delivery = f"We can accept {offer.lead_time_days} days for delivery if that helps you on price."
        else:
            delivery = pick([
                f"Your {offer.lead_time_days}-day delivery works for us, so price is the open point.",
                f"Delivery in {offer.lead_time_days} days is fine.",
                f"We are comfortable with {offer.lead_time_days} days.",
            ], "lead")
        close = pick(["Can you match this?"] if cites else
                     ["Can you confirm?", "Would that work for you?", "Let me know what you think.", "Can you get there?"], "close")
        return f"{opening} {ask} {delivery}{self.packages(alternatives)} {close}"

    def supplier(self, action: str, offer: Optional[Offer], item: Item, persona: str, history: List[Turn]) -> str:
        text = self._supplier(action, offer, item, persona, history)
        if offer is not None and offer.payment_days is not None:
            text += f" This is with payment within {offer.payment_days} days."
        return text

    def _supplier(self, action: str, offer: Optional[Offer], item: Item, persona: str, history: List[Turn]) -> str:
        pick = lambda options, salt="": self._pick(options, item, history, f"{persona}{salt}")  # noqa: E731
        if action == "accept":
            return pick({
                "tough": [f"Very well, {self._price(offer)} and {offer.lead_time_days} days. Send your purchase order.",
                          f"We can accept {offer}. We will wait for your purchase order."],
                "flexible": [f"Great, happy to confirm {self._price(offer)} per unit and {offer.lead_time_days} days. Thank you for the business!",
                             f"Wonderful, we have a deal at {self._price(offer)} with delivery in {offer.lead_time_days} days."],
                "slow": [f"We can confirm {self._price(offer)} and {offer.lead_time_days} days, and we will reserve a production slot once we have your order.",
                         f"Confirmed at {offer}. Please send the order soon so we can hold the slot."],
            }.get(persona, [f"Confirmed: {offer}. We look forward to your purchase order.",
                            f"That is acceptable. We agree to {self._price(offer)} per unit, delivery in {offer.lead_time_days} days."]))
        if action == "walk_away":
            return pick({
                "tough": [f"We have been clear about our pricing on {item.sku}. We won't go lower, so we withdraw.",
                          f"That price doesn't reflect the quality of our product. We will pass on {item.sku}."],
                "flexible": [f"I wish we could do more, but this is below what we can sustain on {item.sku}. Sorry we couldn't make it work.",
                             f"We tried hard on this one, but we can't go that low on {item.sku}. Please keep us in mind next time."],
                "slow": [f"With our current backlog we can't take {item.sku} at that price. We will have to decline.",
                         f"Given our schedule, this order doesn't work for us at that level. We must decline {item.sku}."],
            }.get(persona, [f"Unfortunately we cannot go that low on {item.sku}, so we will have to decline.",
                            f"That is below what we can accept for {item.sku}. We will step back from this one."]))

        if not history:
            return pick({
                "tough": [f"Our price for {item.sku} is {self._price(offer)} per unit, {offer.lead_time_days} days. Our product and our quality speak for themselves.",
                          f"We quote {offer} for {item.sku}. Demand for this part is strong."],
                "flexible": [f"Thanks for reaching out! We can offer {item.sku} at {self._price(offer)} per unit with delivery in {offer.lead_time_days} days, and we would love to win this order.",
                             f"Happy to help. Our quote for {item.sku} is {offer}. Tell us if you need anything adjusted."],
                "slow": [f"Thank you for the request. Our quote for {item.sku} is {self._price(offer)} per unit. With our current backlog, delivery would be {offer.lead_time_days} days.",
                         f"We can supply {item.sku} at {self._price(offer)}. Our production schedule puts delivery at {offer.lead_time_days} days."],
            }.get(persona, [f"Thank you for the request. Our quote for {item.sku} is {offer}.",
                            f"We can offer {item.quantity:,} x {item.sku} at {self._price(offer)} per unit, delivery in {offer.lead_time_days} days."]))

        theirs = next((t for t in reversed(history) if t.speaker == "buyer"), None)
        ours = [t.offer for t in history if t.speaker == "supplier" and t.offer]
        prev = ours[-1] if ours else offer
        drop = (prev.unit_price - offer.unit_price) / prev.unit_price
        price = self._price(offer)

        if drop <= 0.0005:
            opening = pick({
                "tough": [f"Our answer is the same: {price}.", f"We won't move from {price}.", f"{price} stands."],
                "flexible": [f"I'm sorry, we really can't go below {price}.", f"We have reached our limit at {price}, I'm afraid.",
                             f"I wish we could do better, but {price} is where we have to stay."],
                "slow": [f"We have to stay at {price}.", f"We can't change {price} at the moment.", f"{price} is unchanged on our side."],
            }.get(persona, [f"We can't go below {price}.", f"We have to hold at {price}.", f"{price} is the best we can do right now."]), "hold")
        elif theirs is not None and theirs.cites and drop >= 0.003:
            opening = pick({
                "tough": [f"Other quotes don't always mean the same quality. Still, we can come to {price}.",
                          f"We don't usually react to competing quotes, but for this order we can do {price}.",
                          f"Compare the quality as well as the price. We can go to {price}."],
                "flexible": [f"Thanks for telling us. We really want this order, so we can sharpen our price to {price}.",
                             f"We would hate to lose this one. How about {price}?",
                             f"Let us try to beat that. We can go to {price}."],
                "slow": [f"Understood. We can look again at the price and offer {price}.",
                         f"We hear you on the other quote. {price} is what we can do.",
                         f"Noted. In light of that we can come to {price}."],
            }.get(persona, [f"We understand you have another offer. We would like to keep this business and can come to {price}.",
                            f"Thanks for being open about it. We can improve to {price}.",
                            f"That is helpful to know. We can respond with {price}."]), "cite")
        elif drop >= 0.01:
            opening = pick({
                "tough": [f"{theirs.offer and self._price(theirs.offer)} is well below our cost structure. We can come down to {price}, no further for now.",
                          f"That is too low for this quality. We can do {price}.",
                          f"We have limited room here. {price} is what we can offer."],
                "flexible": [f"We are getting closer! We can come down to {price}.",
                             f"Let's see if we can meet in the middle. We can do {price}.",
                             f"Sure, we can work with you on this. How about {price}?"],
                "slow": [f"We have looked at it again and can offer {price}.",
                         f"We can adjust the price to {price}.",
                         f"After reviewing the costs, {price} is possible."],
            }.get(persona, [f"We have reviewed your offer and can come down to {price}.",
                            f"Thanks. We can't reach your number, but we can improve to {price}.",
                            f"We have checked with our team, and {price} is possible."]), "drop")
        else:
            opening = pick({
                "tough": [f"We have very little room left. {price} is about as low as this goes.",
                          f"We have already moved a long way. {price}."],
                "flexible": [f"We are nearly at our limit, but we can still do {price}.",
                             f"We are stretching here: {price}."],
                "slow": [f"There is not much left to give. We can do {price}.",
                         f"We can make one small adjustment, to {price}."],
            }.get(persona, [f"We are close to our limit on this one. We can do {price}.",
                            f"There isn't much room left, but we can offer {price}."]), "small")

        asked = theirs.offer.lead_time_days if theirs is not None and theirs.offer else offer.lead_time_days
        if offer.lead_time_days > asked:
            delivery = (f"Our production schedule doesn't allow {asked} days; the earliest is {offer.lead_time_days} days."
                        if persona == "slow" else f"We can't commit to {asked} days. {offer.lead_time_days} days is the earliest we can do.")
        elif offer.lead_time_days < prev.lead_time_days:
            delivery = f"We can bring delivery forward to {offer.lead_time_days} days, which does add expediting cost on our side."
        else:
            delivery = pick([f"Delivery stays at {offer.lead_time_days} days.", f"Lead time is still {offer.lead_time_days} days.",
                             f"{offer.lead_time_days} days on delivery is fine for us."], "lead")
        return f"{opening} {delivery}"
