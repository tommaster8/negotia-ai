from negotia.telegram import FakeTelegram, TelegramBot
from test_live import SID, SKU, make_engine, offer_reply  # noqa: F401  (fixture)

ME, STRANGER = 111, 999


def press(tg, data, message_id=1, chat=ME, uid=1):
    tg.queue.append({"update_id": uid, "callback_query": {
        "id": f"cb{uid}", "data": data, "message": {"message_id": message_id, "chat": {"id": chat}, "text": "alert"}}})


def say(tg, text, chat=ME, uid=1):
    tg.queue.append({"update_id": uid, "message": {"chat": {"id": chat}, "text": text}})


def test_pending_draft_sends_alert_with_buttons(make_engine):
    e = make_engine()
    tg = FakeTelegram()
    TelegramBot(e, tg, [ME])
    e.start(SKU, SID)
    [alert] = tg.sent
    assert "ממתין לאישור" in alert["text"] and SKU in alert["text"] and "מייל ראשון" in alert["text"]
    labels = [label for row in alert["buttons"] for label, _ in row]
    assert "✅ שלח" in labels and "❌ דחה" in labels


def test_approve_button_sends_the_email(make_engine):
    e = make_engine()
    tg = FakeTelegram()
    bot = TelegramBot(e, tg, [ME])
    e.start(SKU, SID)
    [d] = e.store.drafts("pending_approval")
    press(tg, f"approve:{d['id']}")
    bot.poll_once()
    assert len(e.channel.outbox) == 1 and e.store.draft(d["id"])["status"] == "sent"
    assert "נשלח" in tg.edited[-1]["text"]
    press(tg, f"approve:{d['id']}", uid=2)  # pressing again does not send twice
    bot.poll_once()
    assert len(e.channel.outbox) == 1 and tg.answers[-1] == "כבר טופל"


def test_strangers_cannot_approve_or_command(make_engine):
    e = make_engine()
    tg = FakeTelegram()
    bot = TelegramBot(e, tg, [ME])
    e.start(SKU, SID)
    [d] = e.store.drafts("pending_approval")
    sent_before = len(tg.sent)
    press(tg, f"approve:{d['id']}", chat=STRANGER)
    say(tg, "/pause", chat=STRANGER, uid=2)
    bot.poll_once()
    assert e.channel.outbox == [] and not e.store.paused
    assert len(tg.sent) == sent_before


def test_pause_command_and_deal_alert(make_engine):
    e = make_engine([offer_reply(0.05, 20)])
    tg = FakeTelegram()
    bot = TelegramBot(e, tg, [ME])
    say(tg, "/pause")
    bot.poll_once()
    assert e.store.paused
    say(tg, "/resume", uid=2)
    bot.poll_once()
    assert not e.store.paused
    e.start(SKU, SID)
    e.approve(e.store.drafts("pending_approval")[0]["id"])
    out = e.channel.outbox[-1]
    e.channel.reply(out["message_id"], out["to"], "Re: " + out["subject"], "(cheap)")
    e.tick()  # the offer is below target: the buyer accepts, which needs approval
    [d] = e.store.drafts("pending_approval")
    assert d["action"] == "accept"
    press(tg, f"approve:{d['id']}", uid=3)
    bot.poll_once()
    assert any("נסגרה עסקה" in m["text"] for m in tg.sent)


def test_daily_summary_once_a_day_after_the_hour(make_engine):
    from datetime import datetime

    e = make_engine([offer_reply(0.05, 20)])
    tg = FakeTelegram()
    bot = TelegramBot(e, tg, [ME])
    e.start(SKU, SID)
    e.approve(e.store.drafts("pending_approval")[0]["id"])
    out = e.channel.outbox[-1]
    e.channel.reply(out["message_id"], out["to"], "Re: " + out["subject"], "(cheap)")
    e.tick()
    text = bot.summary()
    assert "סיכום יומי" in text and "תשובות מספקים: 1" in text and "ממתינים לאישור: 1" in text

    hour = e.policy_cfg["daily_summary_hour"] = 8
    early = datetime.now().astimezone().replace(hour=hour - 1, minute=0)
    late = early.replace(hour=hour + 1)
    sent = len(tg.sent)
    assert not bot.maybe_send_daily(early)
    assert bot.maybe_send_daily(late) and len(tg.sent) == sent + 1
    assert not bot.maybe_send_daily(late.replace(minute=30))  # only once a day
    e.policy_cfg["daily_summary_hour"] = None
    assert not bot.maybe_send_daily(late.replace(day=late.day % 28 + 1))


def test_summary_command(make_engine):
    e = make_engine()
    tg = FakeTelegram()
    bot = TelegramBot(e, tg, [ME])
    say(tg, "/summary")
    bot.poll_once()
    assert "יום שקט" in tg.sent[-1]["text"]
